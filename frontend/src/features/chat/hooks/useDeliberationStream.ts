import { useEffect } from 'react'
import { getDecisionDetail, openDeliberationStream } from '../../../api/endpoints'
import { expireRejectedSession } from '../../../queryClient'
import { useRunStore } from '../../../stores/useRunStore'
import type { AgentOutputMessage, DeliberationEvent } from '../../../api/types'

/**
 * Owns the streaming connection lifecycle for one run (connect/parse/append/close). No card
 * component ever touches the stream directly — they only read `activeRun.events` off the store.
 * Backed by a mocked SSE-like player today (src/api/mock/mockEventSource.ts); swapping to a real
 * `EventSource` later only changes what `openDeliberationStream` returns, not this hook.
 */
export function useDeliberationStream(runId: string | null): void {
  const appendEvent = useRunStore((state) => state.appendEvent)
  const setLiveOutput = useRunStore((state) => state.setLiveOutput)
  const setRunStatus = useRunStore((state) => state.setRunStatus)

  useEffect(() => {
    if (!runId) return
    const activeRunId = runId

    const controller = useRunStore.getState().activeRun?.abortController
    if (!controller) return

    const stream = openDeliberationStream(runId)
    setRunStatus('streaming')

    function handleMessage(event: { data: string }) {
      const parsed = JSON.parse(event.data) as DeliberationEvent | AgentOutputMessage
      if (parsed.type === 'agent_output') {
        setLiveOutput(parsed)
        return
      }
      appendEvent(parsed)
      // Close on either terminal event. The server ends the response right after it, which
      // EventSource reports as an error, and handleError would then mark a finished run failed.
      if (parsed.type === 'synthesis_completed') {
        stream.close()
        setRunStatus('complete')
      }
      // Terminal too: without this the run sits at 'streaming' forever, so the
      // stop button and streaming indicator persist on a run that already died.
      if (parsed.type === 'error_occurred') {
        stream.close()
        setRunStatus('error')
      }
    }

    function handleError() {
      // Close before flipping status. A real EventSource reconnects on its own after any
      // transport error and the backend replays the whole stored history from the top on
      // every connect (no Last-Event-ID handling in backend/app/routers/events.py), so
      // leaving it open means an endless reconnect loop underneath a UI that already says
      // the run failed. The dedup guard in useRunStore stops that loop from duplicating
      // cards, but only closing stops the requests -- and only a closed stream can be
      // safely replaced by a retry.
      stream.close()
      setRunStatus('error')
      // An EventSource error carries no HTTP status, so a rejected session looks like any
      // other dropped connection. Ask over fetch, which does say 401, so the visitor gets the
      // sign-in page instead of a transcript that silently stopped.
      getDecisionDetail(activeRunId).catch(expireRejectedSession)
    }

    function handleAbort() {
      stream.close()
      setRunStatus('stopped')
    }

    stream.addEventListener('message', handleMessage)
    stream.addEventListener('error', handleError)
    controller.signal.addEventListener('abort', handleAbort)

    return () => {
      stream.close()
      controller.signal.removeEventListener('abort', handleAbort)
    }
  }, [runId, appendEvent, setLiveOutput, setRunStatus])
}
