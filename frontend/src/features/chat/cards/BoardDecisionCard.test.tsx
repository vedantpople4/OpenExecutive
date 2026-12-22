// @vitest-environment jsdom
import { describe, expect, it } from 'vitest'
import { render, screen } from '@testing-library/react'
import type { BoardDecision } from '../../../api/types'
import { BoardDecisionCard } from './BoardDecisionCard'

describe('BoardDecisionCard', () => {
  it('renders a decision whose lists the model left out', () => {
    render(<BoardDecisionCard boardDecision={{ summary: 'Wait a quarter.' } as BoardDecision} />)

    expect(screen.getByText('Wait a quarter.')).toBeInTheDocument()
    expect(screen.getAllByText('None recorded.')).toHaveLength(3)
  })

  it('renders lists the model wrote as a string or as objects', () => {
    const decision = {
      consensus_points: 'Test first',
      final_priority_actions: [{ action: 'Run a pilot' }, '[Hire] | Owner: CTO | Timeframe: Q1'],
    } as unknown as BoardDecision
    render(<BoardDecisionCard boardDecision={decision} />)

    expect(screen.getByText('Test first')).toBeInTheDocument()
    expect(screen.getByText('{"action":"Run a pilot"}')).toBeInTheDocument()
    expect(screen.getByText('Hire')).toBeInTheDocument()
    expect(screen.getByText('CTO')).toBeInTheDocument()
  })
})
