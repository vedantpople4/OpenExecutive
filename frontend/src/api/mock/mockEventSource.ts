import type { AgentOutputMessage, AgentReport, CXOName, DeliberationEvent } from '../types'
import type { DeliberationStreamHandle } from '../dto'
import { buildMockTimeline } from './timeline'

export type { DeliberationStreamHandle } from '../dto'

type MessageListener = (event: { data: string }) => void

/**
 * Mimics the subset of the browser EventSource interface that useDeliberationStream needs
 * (addEventListener('message'|'error', ...) + close()), but plays back a scripted timeline on
 * a timer instead of opening a real connection. Paced like the CLI's own `demo` narration
 * (~0.15-0.25s between lines) so the mocked stream feels like watching a real run.
 *
 * The real implementation (api/endpoints.real.ts) wraps an actual `EventSource`, which already
 * satisfies this same shape structurally — see dto.ts.
 */

// VITE_MOCK_DELAY_MS slows this towards the pace of a real model, for working on the live view.
const MIN_DELAY_MS = Number(import.meta.env.VITE_MOCK_DELAY_MS ?? 150)
const MAX_DELAY_MS = MIN_DELAY_MS * 1.7
/** Updates per stage, thinking and then writing, while an agent has the floor. */
const OUTPUT_STEPS = 6

function randomDelay(): number {
  return MIN_DELAY_MS + Math.random() * (MAX_DELAY_MS - MIN_DELAY_MS)
}

export function createMockDeliberationStream(
  runId: string,
  prompt: string,
  agents: CXOName[],
  parentRunId?: string,
): DeliberationStreamHandle {
  const events = buildMockTimeline(runId, prompt, agents, parentRunId)
  const messageListeners: MessageListener[] = []
  let closed = false
  let timer: ReturnType<typeof setTimeout> | null = null

  function scheduleNext(index: number) {
    if (closed) return
    if (index >= events.length) return

    timer = setTimeout(() => {
      if (closed) return
      const event = events[index]
      // The timeline is written up front, so its own timestamps all say the same moment.
      emit({ ...event, timestamp: new Date().toISOString() })
      const report = events[index + 1]
      if (event.type === 'agent_speaking' && report?.type === 'agent_report_generated') {
        speak(event.agent_name, report.report_data, index + 1)
      } else {
        scheduleNext(index + 1)
      }
    }, randomDelay())
  }

  function emit(message: DeliberationEvent | AgentOutputMessage) {
    const data = JSON.stringify(message)
    for (const listener of messageListeners) listener({ data })
  }

  /** The agent's words as its model produces them: some thinking, then the report as JSON. */
  function speak(agentName: string, report: AgentReport, nextIndex: number) {
    const thinking = [...(report.key_findings ?? []), ...(report.risks ?? [])].join('\n')
    const writing = JSON.stringify(
      { summary: report.summary, recommendations: report.recommendations },
      null,
      2,
    )
    let step = 0
    function next() {
      if (closed) return
      if (step === OUTPUT_STEPS * 2) return scheduleNext(nextIndex)
      const [stage, text] = step < OUTPUT_STEPS ? (['thinking', thinking] as const) : (['writing', writing] as const)
      const share = ((step % OUTPUT_STEPS) + 1) / OUTPUT_STEPS
      emit({ type: 'agent_output', agent_name: agentName, stage, text: text.slice(0, Math.ceil(text.length * share)) })
      step += 1
      timer = setTimeout(next, (randomDelay() * 3) / (OUTPUT_STEPS * 2))
    }
    next()
  }

  scheduleNext(0)

  return {
    addEventListener(type, listener) {
      if (type === 'message') messageListeners.push(listener as MessageListener)
      // No error path in the mock — the scripted timeline never fails.
    },
    close() {
      closed = true
      if (timer) clearTimeout(timer)
    },
  }
}
