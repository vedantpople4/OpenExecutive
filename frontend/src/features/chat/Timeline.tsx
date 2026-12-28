import { useEffect, useState, type RefObject } from 'react'
import { Progress } from '@base-ui/react/progress'
import { motion, useReducedMotion, useScroll, useSpring, type MotionStyle } from 'motion/react'
import { useRunStore } from '../../stores/useRunStore'
import type { TranscriptCard } from './chat.types'
import { currentSpeaker, describeStages, eventTime, speakerName, stageAnchor, STAGE_LABELS, type StageKind } from './stages'
import './Timeline.css'

interface TimelineProps {
  cards: TranscriptCard[]
  /** Sections in the order they stand on the page. */
  sections: StageKind[]
  isStreaming: boolean
  /** From history, so whatever run the store holds is a different one. */
  isPastDecision: boolean
  scrollRef: RefObject<HTMLDivElement | null>
}

/** How far down the visible page a section has to come to count as the one being read. */
const READING_LINE = 0.35

function formatElapsed(ms: number): string {
  const seconds = Math.max(0, Math.floor(ms / 1000))
  const minutes = Math.floor(seconds / 60)
  return minutes > 0 ? `${minutes}m ${String(seconds % 60).padStart(2, '0')}s` : `${seconds}s`
}

function Elapsed({ since }: { since: number }) {
  const [now, setNow] = useState(Date.now)
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(id)
  }, [])
  return <span className="timeline__detail">{formatElapsed(now - since)}</span>
}

/**
 * The margin beside the document. While the board works it is the process from first to last,
 * filling in as reports arrive; afterwards it is the contents, filling in as you read.
 */
export function Timeline({ cards, sections, isStreaming, isPastDecision, scrollRef }: TimelineProps) {
  return (
    <aside className="timeline" aria-label={isStreaming ? 'Progress' : 'Contents'}>
      {isStreaming ? (
        <Process cards={cards} />
      ) : (
        <>
          {!isPastDecision && sections.includes('decision') && <Finished />}
          {sections.length > 0 && <Contents sections={sections} scrollRef={scrollRef} />}
        </>
      )}
    </aside>
  )
}

function Process({ cards }: { cards: TranscriptCard[] }) {
  const events = useRunStore((s) => s.activeRun?.events) ?? []
  const withTeams = useRunStore((s) => s.teamModeEnabled)
  const writer = useRunStore((s) => (s.liveOutput?.stage === 'writing' ? s.liveOutput.agent_name : null))
  const opening = events.find((event) => event.type === 'simulation_initialized')
  const isDeciding = events.some((event) => event.type === 'synthesis_started')
  const stages = describeStages(cards, {
    isStreaming: true,
    agentCount: opening?.agent_names.length ?? 0,
    withTeams,
    isDeciding,
  })
  const running = stages.find((stage) => stage.status === 'running')
  const total = stages.reduce((sum, stage) => sum + stage.progress, 0) / stages.length
  const startedAt = events.length > 0 ? eventTime(events[0].timestamp) : NaN
  const speaker = currentSpeaker(cards)

  let doing = events.length === 0 ? 'Getting the board together' : 'Waiting for the next speaker'
  if (speaker) doing = `${speakerName(speaker)} is ${writer === speaker ? 'writing' : 'thinking'}`
  else if (isDeciding) doing = 'Writing the decision'

  return (
    <>
      <Progress.Root
        className="timeline__status"
        value={Math.round(total * 100)}
        aria-label="Deliberation progress"
        getAriaValueText={() => [running?.label, running?.detail, doing].filter(Boolean).join(', ')}
      >
        <strong>{doing}</strong>
        {!Number.isNaN(startedAt) && <Elapsed since={startedAt} />}
      </Progress.Root>
      <ol className="timeline__stages">
        {stages.map((stage) => (
          <li
            key={stage.kind}
            data-status={stage.status}
            aria-current={stage.status === 'running' ? 'step' : undefined}
          >
            <span className="timeline__line" aria-hidden="true">
              <motion.span
                initial={false}
                animate={{ '--filled': stage.progress }}
                transition={{ duration: 0.6, ease: [0.22, 1, 0.36, 1] }}
              />
            </span>
            {stage.label}
            {stage.detail && <span className="timeline__detail">{stage.detail}</span>}
          </li>
        ))}
      </ol>
    </>
  )
}

function Finished() {
  const events = useRunStore((s) => s.activeRun?.events) ?? []
  const tookMs = events.length > 0 ? eventTime(events[events.length - 1].timestamp) - eventTime(events[0].timestamp) : NaN
  return (
    <p className="timeline__status">
      <strong>
        <svg className="timeline__tick" viewBox="0 0 20 20" aria-hidden="true">
          <motion.path
            d="M3 10.5 8 15.5 17 5"
            initial={{ pathLength: 0 }}
            animate={{ pathLength: 1 }}
            transition={{ duration: 0.45, delay: 0.3, ease: 'easeOut' }}
          />
        </svg>
        Decision reached
      </strong>
      {!Number.isNaN(tookMs) && <span className="timeline__detail">in {formatElapsed(tookMs)}</span>}
    </p>
  )
}

function Contents({ sections, scrollRef }: { sections: StageKind[]; scrollRef: RefObject<HTMLDivElement | null> }) {
  const reading = useSectionInView(sections, scrollRef)
  const reduceMotion = useReducedMotion()
  const { scrollYProgress } = useScroll({ container: scrollRef })
  const eased = useSpring(scrollYProgress, { stiffness: 260, damping: 40 })

  function goTo(kind: StageKind) {
    const section = document.getElementById(stageAnchor(kind))
    section?.focus({ preventScroll: true })
    section?.scrollIntoView?.({ behavior: reduceMotion ? 'auto' : 'smooth', block: 'start' })
  }

  return (
    <nav className="timeline__contents" aria-label="Sections of this decision">
      <span className="timeline__line" aria-hidden="true">
        <motion.span style={{ '--filled': reduceMotion ? scrollYProgress : eased } as MotionStyle} />
      </span>
      <ol>
        {sections.map((kind) => (
          <li key={kind}>
            <button type="button" aria-current={reading === kind ? 'step' : undefined} onClick={() => goTo(kind)}>
              {STAGE_LABELS[kind]}
            </button>
          </li>
        ))}
      </ol>
    </nav>
  )
}

/** The section at the reading line, kept up to date as the page scrolls. */
function useSectionInView(sections: StageKind[], scrollRef: RefObject<HTMLDivElement | null>) {
  const [inView, setInView] = useState<StageKind | null>(null)
  const key = sections.join()

  useEffect(() => {
    const container = scrollRef.current
    if (!container) return
    function update() {
      if (!container) return
      const line = container.getBoundingClientRect().top + container.clientHeight * READING_LINE
      const passed = (key.split(',') as StageKind[]).filter((kind) => {
        const top = document.getElementById(stageAnchor(kind))?.getBoundingClientRect().top
        return top !== undefined && top <= line
      })
      // Above the first section there is only the question, so that section is next.
      setInView(passed.at(-1) ?? (key.split(',')[0] as StageKind))
    }
    update()
    container.addEventListener('scroll', update, { passive: true })
    return () => container.removeEventListener('scroll', update)
  }, [key, scrollRef])

  return inView
}
