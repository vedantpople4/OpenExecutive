// @vitest-environment jsdom
import { describe, expect, it } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import type { AgentReport } from '../../../api/types'
import { AgentReportCard } from './AgentReportCard'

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
    expect(screen.getByText('Placeholder: the model did not answer')).toBeInTheDocument()
    expect(screen.queryByText('80%')).not.toBeInTheDocument()
    expect(screen.queryByText('Alignment')).not.toBeInTheDocument()
    expect(screen.getByText('Financial Analyst')).toBeInTheDocument()
    expect(screen.getByText('Reports to CFO')).toBeInTheDocument()
  })

  it.each([
    [0, '0%'],
    [1, '100%'],
    [null, 'No score'],
    // An old decision can have a missing score, a percent or a value that is out of range.
    [undefined, 'No score'],
    [85, 'No score'],
    [-0.2, 'No score'],
  ])('shows an alignment score of %s as %s', (score, shown) => {
    const saved = { ...report(), alignment_score: score } as AgentReport
    const { container } = render(<AgentReportCard entry={{ agentName: 'cfo', report: saved }} />)
    expect(container.querySelector('.alignment-meter')).toHaveTextContent(`Alignment${shown}`)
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
