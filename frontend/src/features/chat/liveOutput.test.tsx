// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import * as endpoints from '../../api/endpoints'
import type { DecisionDetail, DeliberationEvent } from '../../api/types'
import { useRunStore } from '../../stores/useRunStore'
import { ChatPage } from './ChatPage'
import { projectEventsToCards } from './projectEventsToCards'
import { readableOutput } from './readableOutput'
import type { PhaseCardData } from './chat.types'

let send: (message: object) => void

function openRunningDecision() {
  vi.spyOn(endpoints, 'getDecisionDetail').mockResolvedValue({
    runId: 'run-live',
    status: 'running',
    prompt: 'Raise prices?',
    agent_reports: {},
    deliberation_rounds: {},
  } as unknown as DecisionDetail)
  vi.spyOn(endpoints, 'openDeliberationStream').mockReturnValue({
    addEventListener: (type: string, listener: unknown) => {
      if (type === 'message') {
        send = (message) =>
          act(() => (listener as (e: { data: string }) => void)({ data: JSON.stringify(message) }))
      }
    },
    close: vi.fn(),
  } as unknown as ReturnType<typeof endpoints.openDeliberationStream>)
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={['/chat/run-live']}>
        <Routes>
          <Route path="/chat/:runId" element={<ChatPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

const event = (event_id: string, type: string, rest = {}) =>
  ({ event_id, type, timestamp: '', aggregate_id: 'run-live', ...rest }) as DeliberationEvent

beforeEach(() => useRunStore.getState().resetActiveRun())
afterEach(() => vi.restoreAllMocks())

describe('a run in progress, opened by refreshing the page', () => {
  it('rejoins the stream and shows what the agent is writing', async () => {
    openRunningDecision()

    expect(await screen.findByText('Waiting for the board to start…')).toBeInTheDocument()
    expect(screen.getByText('Raise prices?')).toBeInTheDocument()
    expect(screen.queryByText(/did not record a decision/)).not.toBeInTheDocument()

    send(event('e1', 'inception_started'))
    send(event('e2', 'agent_speaking', { agent_name: 'ceo' }))
    // Once in the progress strip, once beside the CEO in the transcript.
    expect(screen.getAllByText('CEO is thinking')).toHaveLength(2)

    send({ type: 'agent_output', agent_name: 'ceo', stage: 'thinking', text: 'Weighing churn' })
    expect(screen.getByText('Weighing churn')).toBeInTheDocument()

    send({ type: 'agent_output', agent_name: 'ceo', stage: 'writing', text: '{"summary": "Not y' })
    expect(screen.getAllByText('CEO is writing')).toHaveLength(2)
    expect(screen.getByText('summary: Not y')).toBeInTheDocument()
    expect(useRunStore.getState().activeRun?.events).toHaveLength(2)

    send(event('e3', 'inception_completed'))
    expect(useRunStore.getState().liveOutput).toBeNull()
  })
})

describe('projectEventsToCards — who is still speaking', () => {
  it('stops an agent whose round ended without a report, and the scribe at the next round', () => {
    const events = [
      event('e1', 'deliberation_started'),
      event('e2', 'deliberation_round_started', { round_number: 1 }),
      event('e3', 'agent_speaking', { agent_name: 'ceo' }),
      event('e4', 'deliberation_round_completed', { round_number: 1 }),
      event('e5', 'agent_speaking', { agent_name: 'scribe' }),
    ]
    const phase = () => projectEventsToCards(events)[0] as PhaseCardData

    expect(phase().rounds[0].speaking).toEqual([])
    expect(phase().speaking).toEqual([{ agentName: 'scribe' }])

    events.push(event('e6', 'deliberation_round_started', { round_number: 2 }))
    expect(phase().speaking).toEqual([])
  })
})

describe('readableOutput', () => {
  it('turns a half-written JSON answer into plain lines', () => {
    const json = `{
  "summary": "Say \\"no\\" for now.",
  "key_findings": [
    "Churn is [unknown]",
    "Runway is sh`
    expect(readableOutput(json)).toBe(
      'summary: Say "no" for now.\nkey findings:\n• Churn is [unknown]\n• Runway is sh',
    )
  })
})
