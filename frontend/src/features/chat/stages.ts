import { formatAgentName } from '../../lib/formatAgentName'
import type { CardStatus, PhaseCardData, PhaseKind, TranscriptCard } from './chat.types'

export type StageKind = PhaseKind | 'decision'

export interface Stage {
  kind: StageKind
  label: string
  status: 'waiting' | CardStatus
  /** How much of this stage has arrived, 0 to 1. */
  progress: number
  /** What has arrived, in words. Empty until there is something to say. */
  detail: string
}

/** What each stage is called everywhere: the timeline, the document and announcements. */
export const STAGE_LABELS: Record<StageKind, string> = {
  inception: 'Opening',
  analysis: 'First positions',
  team_analysis: 'Team reports',
  deliberation: 'Discussion',
  decision: 'Decision',
}

/** The board usually settles in five rounds but may take ten, so the length of the
 * deliberation is an estimate. It stops short of full until the board really is done. */
const TYPICAL_ROUNDS = 5
const MAX_ESTIMATE = 0.95

export const stageAnchor = (kind: StageKind) => `stage-${kind}`

function describePhase(card: PhaseCardData, agentCount: number): Pick<Stage, 'progress' | 'detail'> {
  if (card.phase === 'deliberation') {
    const finished = card.rounds.filter((round) => round.status === 'done').length
    const latest = card.rounds.at(-1)
    return {
      progress: Math.min(finished / TYPICAL_ROUNDS, MAX_ESTIMATE),
      detail: latest ? `Round ${latest.roundNumber}` : '',
    }
  }
  if (card.phase === 'analysis' && agentCount > 0) {
    const reported = Math.min(card.reports.length, agentCount)
    return { progress: reported / agentCount, detail: `${reported} of ${agentCount} reports` }
  }
  const reports = card.reports.length
  return { progress: 0.5, detail: reports > 0 ? `${reports} ${reports === 1 ? 'report' : 'reports'}` : '' }
}

interface RunContext {
  isStreaming: boolean
  agentCount: number
  withTeams: boolean
  /** The deliberation is over and the final answer is being written. */
  isDeciding?: boolean
}

/** The run as a short list of steps. While live it includes the ones still to come; once over,
 * only the ones that happened. */
export function describeStages(
  cards: TranscriptCard[],
  { isStreaming, agentCount, withTeams, isDeciding = false }: RunContext,
): Stage[] {
  const phases = new Map(
    cards.filter((card): card is PhaseCardData => card.kind === 'phase').map((card) => [card.phase, card]),
  )
  const hasDecision = cards.some((card) => card.kind === 'board_decision')
  const order: StageKind[] = ['inception', 'analysis', 'team_analysis', 'deliberation', 'decision']

  return order.flatMap((kind): Stage[] => {
    const label = STAGE_LABELS[kind]
    if (kind === 'decision') {
      if (hasDecision) return [{ kind, label, status: 'done', progress: 1, detail: '' }]
      if (!isStreaming) return []
      return [{ kind, label, status: isDeciding ? 'running' : 'waiting', progress: 0, detail: '' }]
    }
    const card = phases.get(kind)
    if (card) {
      const { progress, detail } = describePhase(card, agentCount)
      return [{ kind, label, status: card.status, progress: card.status === 'done' ? 1 : progress, detail }]
    }
    const isExpected = isStreaming && (kind !== 'team_analysis' || withTeams)
    return isExpected ? [{ kind, label, status: 'waiting', progress: 0, detail: '' }] : []
  })
}

/** "CFO", but "Scribe" and "Financial analyst": only the executives go by initials. */
export const speakerName = (name: string) =>
  name.length <= 3 ? name.toUpperCase() : formatAgentName(name)

/** The backend sends UTC without saying so, which `Date` would read as local time. */
export function eventTime(timestamp: string): number {
  return Date.parse(/(Z|[+-]\d\d:\d\d)$/.test(timestamp) ? timestamp : `${timestamp}Z`)
}

/** Who has the floor right now, if anyone. */
export function currentSpeaker(cards: TranscriptCard[]): string | null {
  const phase = cards.filter((card): card is PhaseCardData => card.kind === 'phase').at(-1)
  if (!phase || phase.status === 'done') return null
  return (phase.rounds.at(-1)?.speaking.at(-1) ?? phase.speaking.at(-1))?.agentName ?? null
}
