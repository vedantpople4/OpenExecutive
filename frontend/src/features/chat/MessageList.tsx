import { useEffect, useMemo, useRef, useState } from 'react'
import { useFollowScroll } from '../../lib/useFollowScroll'
import { useRunStore } from '../../stores/useRunStore'
import { AgentReportCard } from './cards/AgentReportCard'
import { AgentSpeakingIndicator } from './cards/AgentSpeakingIndicator'
import { BoardDecisionCard } from './cards/BoardDecisionCard'
import { ContinueDecisionButton } from './cards/ContinueDecisionButton'
import { ErrorCard } from './cards/ErrorCard'
import { QuestionHeading } from './cards/QuestionHeading'
import { describeLatestActivity } from './describeLatestActivity'
import { stageAnchor, STAGE_LABELS, type StageKind } from './stages'
import { Timeline } from './Timeline'
import type { AgentReportEntry, PhaseCardData, SpeakingEntry, TranscriptCard } from './chat.types'
import './MessageList.css'

interface MessageListProps {
  prompt: string | null
  cards: TranscriptCard[]
  /** True while a persisted decision is being fetched for replay (distinct from a fresh, empty "/"). */
  isLoadingReplay?: boolean
  /** True when that fetch failed — distinct from "no decision yet" so we don't show the
   * empty page for what's actually a load failure. */
  isErrorReplay?: boolean
  onContinueDecision?: (sourceRunId: string, sourcePrompt: string) => void
  /** Re-asks the prompt as a fresh run. Absent when there is no prompt to re-ask with. */
  onRetry?: () => void
  /** Gates the live region: announcements are for a run unfolding, not a replayed transcript
   * that arrives all at once. */
  isStreaming?: boolean
  isPastDecision?: boolean
}

const NEAR_END_PX = 200

/**
 * The run as a document. While the board works it is written from top to bottom; once they
 * decide, the decision goes first, because that is the order anyone wants to read it in.
 */
export function MessageList({
  prompt,
  cards,
  isLoadingReplay,
  isErrorReplay,
  onContinueDecision,
  onRetry,
  isStreaming = false,
  isPastDecision = false,
}: MessageListProps) {
  // Set for good once a run is seen live. The decision and the end of the stream arrive in one
  // render, so anything that must react to the decision cannot depend on still being live.
  const [wasLive, setWasLive] = useState(false)
  if (isStreaming && !wasLive) setWasLive(true)
  const isLiveView = wasLive && !isPastDecision

  const latestActivity = useMemo(
    () => (isLiveView ? describeLatestActivity(cards) : null),
    [isLiveView, cards],
  )
  const phases = useMemo(
    () =>
      cards.filter(
        (card): card is PhaseCardData =>
          card.kind === 'phase' && card.reports.length + card.speaking.length + card.rounds.length > 0,
      ),
    [cards],
  )
  const decision = cards.find((card) => card.kind === 'board_decision')
  const hasDecision = decision !== undefined
  const sections: StageKind[] = [...(hasDecision ? (['decision'] as const) : []), ...phases.map((p) => p.phase)]

  const scrollRef = useRef<HTMLDivElement>(null)
  const isMounted = prompt !== null && !isLoadingReplay && !isErrorReplay
  const followingRef = useFollowScroll(scrollRef, isMounted, NEAR_END_PX)
  const liveLength = useRunStore((s) => s.liveOutput?.text.length ?? 0)

  useEffect(() => {
    const container = scrollRef.current
    // Someone who has scrolled up to read is left where they are.
    if (!isLiveView || !followingRef.current || typeof container?.scrollTo !== 'function') return
    const reduceMotion = globalThis.matchMedia?.('(prefers-reduced-motion: reduce)').matches
    if (hasDecision) container.scrollTo({ top: 0, behavior: reduceMotion ? 'auto' : 'smooth' })
    else container.scrollTo({ top: container.scrollHeight })
  }, [cards, liveLength, hasDecision, isLiveView, followingRef])

  if (isLoadingReplay) {
    return <p className="message-list__loading" role="status">Loading decision…</p>
  }

  if (isErrorReplay) {
    return (
      <p className="message-list__loading" role="alert">
        Couldn't load this decision. It may have been removed.
      </p>
    )
  }

  if (!prompt) return null

  return (
    <div className="message-list" ref={scrollRef}>
      {/* Polite, so it waits for a gap rather than cutting across whatever the user is reading.
          role="status" carries the same politeness on the browsers that ignore a bare aria-live
          on a non-live-region element. */}
      <div className="sr-only" role="status" aria-live="polite">
        {latestActivity}
      </div>

      <Timeline
        cards={cards}
        sections={sections}
        isStreaming={isStreaming}
        isPastDecision={isPastDecision}
        scrollRef={scrollRef}
      />

      <article className="paper">
        <QuestionHeading prompt={prompt} />
        {isStreaming && cards.length === 0 && (
          <p className="message-list__waiting">Waiting for the board to start…</p>
        )}

        {decision && (
          <div id={stageAnchor('decision')} tabIndex={-1} className="document-section">
            <BoardDecisionCard boardDecision={decision.boardDecision} isNew={isLiveView}>
              {onContinueDecision && (
                <ContinueDecisionButton
                  onContinue={() => onContinueDecision(decision.sourceRunId, decision.sourcePrompt)}
                />
              )}
            </BoardDecisionCard>
          </div>
        )}

        {phases.map((phase) => (
          <section key={phase.id} id={stageAnchor(phase.phase)} tabIndex={-1} className="document-section">
            <h2>{STAGE_LABELS[phase.phase]}</h2>
            <Passage {...phase} isLive={isStreaming} headingLevel={3} />
            {phase.rounds.map((round) => (
              <section key={round.id} className="document-round">
                <h3>Round {round.roundNumber}</h3>
                <Passage {...round} isLive={isStreaming} headingLevel={4} />
              </section>
            ))}
          </section>
        ))}

        {cards.map(
          (card) =>
            card.kind === 'error' && (
              // Not on a stopped run: the user stopped it themselves, so the way to continue
              // is the prompt box, not a button that implies something went wrong.
              <ErrorCard
                key={card.id}
                error={card}
                onRetry={card.variant === 'stopped' ? undefined : onRetry}
              />
            ),
        )}
      </article>
    </div>
  )
}

interface PassageProps {
  reports: AgentReportEntry[]
  speaking: SpeakingEntry[]
  /** A stopped or failed run never says that its last speaker finished. */
  isLive: boolean
  headingLevel: 3 | 4
}

/** What was said, in the order it was said, ending with whoever has the floor. */
function Passage({ reports, speaking, isLive, headingLevel }: PassageProps) {
  return (
    <>
      {reports.map((entry) => (
        <AgentReportCard key={entry.agentName} entry={entry} headingLevel={headingLevel} />
      ))}
      {isLive && speaking.map((entry) => <AgentSpeakingIndicator key={entry.agentName} entry={entry} />)}
    </>
  )
}
