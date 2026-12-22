// @vitest-environment jsdom
import { describe, expect, it } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import type { AgentReport } from '../../../api/types'
import type { RoundCardData } from '../chat.types'
import { AgentReportCard } from './AgentReportCard'
import { RoundCard } from './RoundCard'

const report = (overrides: Partial<AgentReport> = {}): AgentReport => ({
  title: 'Budget view',
  summary: 'We can afford it.',
  key_findings: ['18 months of runway'],
  recommendations: [],
  risks: [],
  alignment_score: 0.8,
  round_number: 0,
  is_fallback: false,
  contingencies: [],
  agreements: [],
  conflicts: [],
  required_changes: [],
  revised_recommendations: [],
  challenged_by: [],
  ...overrides,
})

describe('AgentReportCard', () => {
  it('keeps details collapsed until asked, and leaves out empty lists', () => {
    render(<AgentReportCard entry={{ agentName: 'cfo', report: report() }} />)
    expect(screen.getByText('We can afford it.')).toBeInTheDocument()
    expect(screen.getByText('80%')).toBeInTheDocument()
    expect(screen.queryByText('18 months of runway')).not.toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /Details/ }))
    expect(screen.getByText('18 months of runway')).toBeInTheDocument()
    expect(screen.queryByText('Risks')).not.toBeInTheDocument()
  })

  it('flags fallback responses and names the specialist and their executive', () => {
    render(
      <AgentReportCard
        entry={{ agentName: 'financial_analyst', parentCXO: 'cfo', report: report({ is_fallback: true }) }}
      />,
    )
    expect(screen.getByText('fallback response')).toBeInTheDocument()
    expect(screen.getByText('Financial Analyst')).toBeInTheDocument()
    expect(screen.getByText('reporting to CFO')).toBeInTheDocument()
  })

  it.each([
    [1.4, '100%'],
    [-0.2, '0%'],
  ])('clamps an alignment score of %s to %s', (score, shown) => {
    render(<AgentReportCard entry={{ agentName: 'cfo', report: report({ alignment_score: score }) }} />)
    expect(screen.getByText(shown)).toBeInTheDocument()
  })

  it('renders a round report whose empty lists the backend left out', () => {
    const sparse = { title: 'T', summary: 'Still no.', alignment_score: 0.5, round_number: 5 } as AgentReport
    render(<AgentReportCard entry={{ agentName: 'ceo', report: sparse }} />)
    fireEvent.click(screen.getByRole('button', { name: /Details/ }))
    expect(screen.getByText('Still no.')).toBeInTheDocument()
  })

  it('shows position changes only for deliberation rounds', () => {
    const conflicts = ['Too expensive']
    const { rerender } = render(<AgentReportCard entry={{ agentName: 'cfo', report: report({ conflicts }) }} />)
    expect(screen.queryByText('Too expensive')).not.toBeInTheDocument()

    rerender(<AgentReportCard entry={{ agentName: 'cfo', report: report({ conflicts, round_number: 2 }) }} />)
    expect(screen.getByText('Too expensive')).toBeInTheDocument()
    expect(screen.queryByText('Agreements')).not.toBeInTheDocument()
  })
})

describe('RoundCard', () => {
  const round = (overrides: Pick<RoundCardData, 'roundNumber' | 'status'>): RoundCardData => ({
    kind: 'round',
    id: 'round-1',
    speaking: [],
    reports: [{ agentName: 'cfo', report: report({ round_number: 2 }) }],
    ...overrides,
  })

  it('is open while running and closes when the round finishes', () => {
    const { rerender } = render(
      <RoundCard round={round({ roundNumber: 2, status: 'running' })} />,
    )
    expect(screen.getByRole('button', { name: /Round 2\/10 — Response/ })).toHaveAttribute('aria-expanded', 'true')
    expect(screen.getByText('Budget view')).toBeInTheDocument()

    rerender(<RoundCard round={round({ roundNumber: 2, status: 'done' })} />)
    expect(screen.queryByText('Budget view')).not.toBeInTheDocument()
  })

  it('stays the way the user left it', () => {
    const { rerender } = render(
      <RoundCard round={round({ roundNumber: 7, status: 'done' })} />,
    )
    const header = screen.getByRole('button', { name: /Round 7\/10 — Deliberation/ })
    fireEvent.click(header)
    expect(screen.getByText('Budget view')).toBeInTheDocument()

    fireEvent.click(header)
    rerender(<RoundCard round={round({ roundNumber: 7, status: 'running' })} />)
    expect(screen.queryByText('Budget view')).not.toBeInTheDocument()
  })
})
