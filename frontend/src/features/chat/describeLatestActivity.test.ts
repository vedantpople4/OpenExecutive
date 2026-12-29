import { describe, it, expect } from 'vitest'
import { describeLatestActivity } from './describeLatestActivity'
import { projectEventsToCards } from './projectEventsToCards'
import { buildMockTimeline } from '../../api/mock/timeline'
import type { AgentReportGeneratedEvent } from '../../api/types'

const AGENTS = ['ceo', 'cfo', 'cto', 'cmo'] as const

function cardsAfter(predicate: (type: string) => boolean, prompt = 'test prompt') {
  const timeline = buildMockTimeline('run-1', prompt, [...AGENTS])
  const cut = timeline.findIndex((e) => predicate(e.type))
  return projectEventsToCards(timeline.slice(0, cut + 1))
}

describe('describeLatestActivity', () => {
  it('has nothing to announce before the first phase starts', () => {
    expect(describeLatestActivity([])).toBeNull()
  })

  it('names the agent currently working', () => {
    const cards = cardsAfter((t) => t === 'agent_speaking')
    expect(describeLatestActivity(cards)).toMatch(/^[\w ]+: [A-Z]+ is thinking\.$/)
  })

  it('reports the alignment score once a report lands', () => {
    const cards = cardsAfter((t) => t === 'agent_report_generated')
    const said = describeLatestActivity(cards)
    expect(said).toMatch(/[A-Z]+ reported, \d+ percent alignment\.$/)
  })

  it('announces a placeholder as no answer, without a score', () => {
    const timeline = buildMockTimeline('run-1', 'test prompt', [...AGENTS])
    const at = timeline.findIndex((e) => e.type === 'agent_report_generated')
    const event = timeline[at] as AgentReportGeneratedEvent
    const failed = { ...event, report_data: { ...event.report_data, is_fallback: true } }
    const said = describeLatestActivity(projectEventsToCards([...timeline.slice(0, at), failed]))
    expect(said).toMatch(/: [A-Z]+ did not answer\.$/)
  })

  it.each([null, undefined, 85])('does not announce %s as a score', (score) => {
    const timeline = buildMockTimeline('run-1', 'test prompt', [...AGENTS])
    const at = timeline.findIndex((e) => e.type === 'agent_report_generated')
    const event = timeline[at] as AgentReportGeneratedEvent
    const unscored = { ...event, report_data: { ...event.report_data, alignment_score: score as null } }
    const said = describeLatestActivity(projectEventsToCards([...timeline.slice(0, at), unscored]))
    expect(said).toMatch(/: [A-Z]+ reported\.$/)
  })

  it('announces the decision once the board converges, over any phase detail', () => {
    const cards = projectEventsToCards(buildMockTimeline('run-1', 'test prompt', [...AGENTS]))
    expect(describeLatestActivity(cards)).toBe('The board reached a decision.')
  })

  it('locates activity inside a deliberation round rather than just the phase', () => {
    const timeline = buildMockTimeline('run-1', 'test prompt', [...AGENTS])
    const cut = timeline.findIndex((e) => e.type === 'deliberation_round_started')
    const cards = projectEventsToCards(timeline.slice(0, cut + 1))
    expect(describeLatestActivity(cards)).toContain('round 1')
  })

  it('never announces a full report body -- only the frontier', () => {
    const cards = cardsAfter((t) => t === 'agent_report_generated')
    // The longest sensible announcement is one short sentence; a report body would blow past this.
    expect(describeLatestActivity(cards)!.length).toBeLessThan(80)
  })
})
