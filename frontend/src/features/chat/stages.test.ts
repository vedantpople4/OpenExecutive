import { describe, expect, it } from 'vitest'
import { buildMockTimeline } from '../../api/mock/timeline'
import { projectEventsToCards } from './projectEventsToCards'
import { currentSpeaker, describeStages, eventTime } from './stages'

const timeline = buildMockTimeline('r1', 'Hire?', ['ceo', 'cfo', 'cto', 'cmo'])
const live = { isStreaming: true, agentCount: 4, withTeams: false }

/** The run as it stands just after the nth event of a type. */
function cardsAfter(type: string, nth = 1) {
  let seen = 0
  const end = timeline.findIndex((event) => event.type === type && ++seen === nth)
  return projectEventsToCards(timeline.slice(0, end + 1))
}

describe('describeStages', () => {
  it('lists the steps to come before anything has happened', () => {
    expect(describeStages([], live).map((s) => [s.kind, s.status])).toEqual([
      ['inception', 'waiting'],
      ['analysis', 'waiting'],
      ['deliberation', 'waiting'],
      ['decision', 'waiting'],
    ])
    expect(describeStages([], { ...live, withTeams: true })).toHaveLength(5)
  })

  it('counts reports against the executives taking part', () => {
    const analysis = describeStages(cardsAfter('agent_report_generated', 2), live)[1]
    expect(analysis).toMatchObject({ status: 'running', progress: 0.5, detail: '2 of 4 reports' })
  })

  it('names the round, and never claims deliberation is full before it ends', () => {
    const cards = cardsAfter('deliberation_round_completed', 5)
    const deliberation = describeStages(cards, live)[2]
    expect(deliberation.detail).toBe('Round 5')
    expect(deliberation.progress).toBeLessThan(1)
  })

  it('never goes backwards during a run', () => {
    const totals = timeline.map((_, i) =>
      describeStages(projectEventsToCards(timeline.slice(0, i + 1)), live).reduce((sum, s) => sum + s.progress, 0),
    )
    expect(totals).toEqual([...totals].sort((a, b) => a - b))
    expect(totals.at(-1)).toBe(4)
  })

  it('shows the decision being written after the deliberation ends', () => {
    const decision = describeStages(cardsAfter('synthesis_started'), { ...live, isDeciding: true }).at(-1)
    expect(decision).toMatchObject({ kind: 'decision', status: 'running' })
  })

  it('leaves out steps that never happened once the run is over', () => {
    const stopped = describeStages(cardsAfter('analysis_started'), { ...live, isStreaming: false })
    expect(stopped.map((s) => s.kind)).toEqual(['inception', 'analysis'])
  })
})

it('eventTime reads a timestamp with no timezone as UTC', () => {
  expect(eventTime('2026-08-10T14:12:00.123456')).toBe(Date.UTC(2026, 7, 10, 14, 12, 0, 123))
  expect(eventTime('2026-08-10T14:12:00Z')).toBe(Date.UTC(2026, 7, 10, 14, 12))
})

it('currentSpeaker follows the floor and clears once the report lands', () => {
  expect(currentSpeaker(cardsAfter('agent_speaking', 2))).toBe('cfo')
  expect(currentSpeaker(cardsAfter('agent_report_generated', 2))).toBeNull()
  expect(currentSpeaker(projectEventsToCards(timeline))).toBeNull()
})
