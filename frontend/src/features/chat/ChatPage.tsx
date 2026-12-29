import { useEffect, useMemo, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { useQueryClient } from '@tanstack/react-query'
import { ChatHeader } from './ChatHeader'
import { ChatPanel } from './ChatPanel'
import { useDeliberationStream } from './hooks/useDeliberationStream'
import { useDecisionDetail } from './hooks/useDecisionDetail'
import { useChatTab } from './hooks/useChatTab'
import { projectEventsToCards } from './projectEventsToCards'
import { projectDecisionDetailToCards } from './projectDecisionDetailToCards'
import { expireRejectedSession } from '../../queryClient'
import { useDocumentTitle } from '../../lib/useDocumentTitle'
import { useRunStore } from '../../stores/useRunStore'
import { ApiError } from '../../api/client'
import { submitPrompt, stopDecision } from '../../api/endpoints'
import type { BoardDecisionCardData, ErrorCardData, TranscriptCard } from './chat.types'
import './ChatPage.css'

const STOPPED_MESSAGE = 'You stopped this deliberation before the board reached a decision.'

/**
 * Handles both `/` (new decision) and `/chat/:runId` (resume/view a run — either the one
 * currently streaming in this session, or a past, persisted decision loaded from history).
 * Owns the submit -> stream -> render wiring and the live-vs-replay branch; ChatPanel and
 * everything below it only receive plain props (a prompt string and a card tree).
 */
export function ChatPage() {
  const { runId: routeRunId } = useParams<{ runId?: string }>()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [tab, setTab] = useChatTab()

  const [pendingPrompt, setPendingPrompt] = useState<string | null>(null)
  const [isSubmitting, setIsSubmitting] = useState(false)
  // A submit that never reaches the server produces no run and therefore no events, so no
  // projector can ever surface it. Without this the prompt bubble just hangs there forever
  // with no indication anything went wrong.
  const [lastSubmitError, setSubmitError] = useState<{
    message: string
    parentRunId?: string
    onRunId?: string
  } | null>(null)
  // Only on the page where the submit failed: on another run's page, "Try again" is about that run.
  const submitError = lastSubmitError?.onRunId === routeRunId ? lastSubmitError : null
  // The *next* submission's pending parent. The live run keeps its own in activeRun.
  const [continuingFrom, setContinuingFrom] = useState<{ runId: string; prompt: string } | null>(null)

  const selectedAgents = useRunStore((s) => s.selectedAgents)
  const teamModeEnabled = useRunStore((s) => s.teamModeEnabled)
  const activeRun = useRunStore((s) => s.activeRun)
  const startRun = useRunStore((s) => s.startRun)
  const resetActiveRun = useRunStore((s) => s.resetActiveRun)

  const isViewingActiveRun = activeRun !== null && activeRun.runId === routeRunId
  useDeliberationStream(isViewingActiveRun ? routeRunId! : null)

  // A route pointing at a runId that isn't the in-session active run means the user opened a
  // past, already-persisted decision from history (Sidebar/HistoryItem) — fetch and replay it.
  const isReplayingPastRun = !isViewingActiveRun && routeRunId !== undefined
  const {
    data: decisionDetail,
    isLoading: isDecisionLoading,
    isError: isDecisionError,
  } = useDecisionDetail(isReplayingPastRun ? routeRunId! : null)

  // A run that is still going is not a past one: after a refresh, or when opened from history,
  // rejoin its stream. The server replays everything so far, then carries on live.
  const rejoinPrompt = decisionDetail?.status === 'running' ? decisionDetail.prompt : null
  const rejoinParentId = decisionDetail?.parentRunId
  useEffect(() => {
    if (isReplayingPastRun && routeRunId && rejoinPrompt !== null) {
      startRun(routeRunId, new AbortController(), rejoinPrompt, rejoinParentId)
    }
  }, [isReplayingPastRun, routeRunId, rejoinPrompt, rejoinParentId, startRun])

  // pendingPrompt/continuingFrom are sticky across the submit -> startRun ->
  // navigate sequence so nothing flashes away mid-transition (see plan Section 9). They only
  // clear on an explicit reset (Sidebar's "New Decision", which bumps resetSignal), not on the
  // ordinary null->run transition — so this compares resetSignal during render (React's
  // documented pattern for adjusting state from an external signal) rather than in an effect.
  const resetSignal = useRunStore((s) => s.resetSignal)
  const [seenResetSignal, setSeenResetSignal] = useState(resetSignal)
  if (resetSignal !== seenResetSignal) {
    // React discards this render and immediately retries with the state below already
    // updated, per https://react.dev/reference/react/useState#storing-information-from-previous-renders
    setSeenResetSignal(resetSignal)
    setPendingPrompt(null)
    setContinuingFrom(null)
    setSubmitError(null)
  }

  const cards = useMemo(() => {
    if (isViewingActiveRun && activeRun) {
      const live = projectEventsToCards(activeRun.events)
      if (activeRun.status !== 'stopped') return live
      return [
        ...live,
        { kind: 'error', id: 'stopped', variant: 'stopped', message: STOPPED_MESSAGE } satisfies ErrorCardData,
      ]
    }
    if (isReplayingPastRun && decisionDetail) return projectDecisionDetailToCards(decisionDetail)
    return []
  }, [isViewingActiveRun, activeRun, isReplayingPastRun, decisionDetail])

  // Appended rather than folded into the projectors: a failed submit is a client-side fact
  // about a run that never existed, not an event any projector could have produced. Rendered
  // inline as an ErrorCard for the same reason run errors are (see ErrorCard) -- and that
  // reuse means the retry button already works here.
  const cardsWithSubmitError: TranscriptCard[] = useMemo(() => {
    if (!submitError) return cards
    const card: ErrorCardData = { kind: 'error', id: 'submit-error', message: submitError.message }
    return [...cards, card]
  }, [cards, submitError])

  const displayPrompt = isReplayingPastRun
    ? (decisionDetail?.prompt ?? null)
    : ((isViewingActiveRun ? activeRun.prompt : undefined) ?? pendingPrompt)
  useDocumentTitle(displayPrompt ?? 'New decision')
  const isLoadingReplay = isReplayingPastRun && isDecisionLoading
  const isErrorReplay = isReplayingPastRun && isDecisionError
  const isStreaming =
    isViewingActiveRun && (activeRun.status === 'connecting' || activeRun.status === 'streaming')
  // Only show a parent breadcrumb when actually viewing a run that has one.
  const currentParentRunId = isReplayingPastRun
    ? decisionDetail?.parentRunId
    : isViewingActiveRun
      ? activeRun.parentRunId
      : null
  const boardDecisionCard = cards.find(
    (c): c is BoardDecisionCardData => c.kind === 'board_decision',
  )

  async function handleSubmit(prompt: string, parentRunId: string | undefined) {
    setPendingPrompt(prompt)
    setSubmitError(null)
    setIsSubmitting(true)
    try {
      const { runId } = await submitPrompt({
        prompt,
        agents: selectedAgents,
        teamModeEnabled,
        parentRunId,
      })
      const controller = new AbortController()
      startRun(runId, controller, undefined, parentRunId)
      setContinuingFrom(null)
      navigate(`/chat/${runId}`)
      // The history list and the dashboard count each run from its start.
      void queryClient.invalidateQueries({ queryKey: ['decision-history'] })
      void queryClient.invalidateQueries({ queryKey: ['register-dashboard'] })
    } catch (err) {
      expireRejectedSession(err)
      // continuingFrom is deliberately left alone: the branch the user set up is still what
      // they want, and clearing it would silently downgrade the retry to an unparented run.
      setSubmitError({
        message:
          // Any other error is the browser's own text, such as "Failed to fetch".
          err instanceof ApiError
            ? `Couldn't start this deliberation: ${err.message}`
            : "Couldn't start this deliberation. Check your connection and try again.",
        parentRunId,
        onRunId: routeRunId,
      })
    } finally {
      setIsSubmitting(false)
    }
  }

  function handleStop() {
    activeRun?.abortController.abort()
    // Best-effort: tell the server to stop too. Never blocks or reverts the local abort above,
    // which already gives instant feedback regardless of network latency/failure.
    if (activeRun) void stopDecision(activeRun.runId).catch(() => {})
  }

  // Re-asks the same question as a brand new run. Deliberately not a branch of the failed run,
  // because a retry is the same question asked again. A follow-up keeps its own parent: without
  // it, the board would not know the earlier decision. displayPrompt already resolves to the
  // right string for both sources -- the live run's pendingPrompt, or a replayed run's
  // persisted prompt.
  function handleRetry() {
    if (!displayPrompt) return
    const parentRunId = submitError ? submitError.parentRunId : currentParentRunId
    void handleSubmit(displayPrompt, parentRunId ?? undefined)
  }

  function handleContinueDecision(sourceRunId: string, sourcePrompt: string) {
    setPendingPrompt(null)
    setContinuingFrom({ runId: sourceRunId, prompt: sourcePrompt })
    navigate('/')
  }

  function handleNewDecision() {
    resetActiveRun()
    navigate('/')
  }

  function handleCancelContinue() {
    setContinuingFrom(null)
    setSubmitError((error) => error && { ...error, parentRunId: undefined })
  }

  return (
    <div className="chat-page">
      <ChatHeader
        parentRunId={currentParentRunId}
        hasDecision={boardDecisionCard !== undefined}
        tab={tab}
        onTabChange={setTab}
      />
      <ChatPanel
        prompt={displayPrompt}
        cards={cardsWithSubmitError}
        isLoadingReplay={isLoadingReplay}
        isErrorReplay={isErrorReplay}
        isStreaming={isStreaming}
        isSubmitting={isSubmitting}
        isPastDecision={isReplayingPastRun}
        continuingFromPrompt={continuingFrom?.prompt}
        tab={tab}
        boardDecisionCard={boardDecisionCard}
        onSubmit={(prompt) => handleSubmit(prompt, continuingFrom?.runId)}
        onStop={handleStop}
        onNewDecision={handleNewDecision}
        onContinueDecision={handleContinueDecision}
        onCancelContinue={handleCancelContinue}
        onRetry={displayPrompt ? handleRetry : undefined}
      />
    </div>
  )
}
