// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { screen, within } from '@testing-library/react'
import { renderWithProviders } from '../../test/renderWithProviders'
import type { RegisterSummary } from '../../api/types'
import { RegisterDashboardPage } from './RegisterDashboardPage'

const { getRegisterDashboard } = vi.hoisted(() => ({ getRegisterDashboard: vi.fn() }))
vi.mock('../../api/endpoints', () => ({ getRegisterDashboard }))

const summary: RegisterSummary = {
  total_decisions: 12,
  distinct_prompts: 9,
  total_action_items: 31,
  high_priority_actions: 7,
  top_risks: [
    { text: 'Vendor lock-in', count: 4 },
    { text: 'Hiring delays', count: 1 },
  ],
  agent_alignment: { ceo: { mean: 0.825, samples: 6 } },
  per_month: [
    { month: '2026-01', count: 2 },
    { month: '2026-12', count: 8 },
  ],
  most_recent: '20261201_000000',
}

beforeEach(() => {
  getRegisterDashboard.mockReset().mockResolvedValue(summary)
})

describe('RegisterDashboardPage', () => {
  it('shows each total beside its label', async () => {
    renderWithProviders(<RegisterDashboardPage />)
    for (const [label, value] of [
      ['Total decisions', '12'],
      ['Distinct prompts', '9'],
      ['Action items', '31'],
      ['High priority actions', '7'],
    ]) {
      const tile = (await screen.findByText(label)).parentElement!
      expect(within(tile).getByText(value)).toBeInTheDocument()
    }
  })

  it('scales risk and activity bars against the largest value', async () => {
    const { container } = renderWithProviders(<RegisterDashboardPage />)
    expect(await screen.findByText('Vendor lock-in')).toBeInTheDocument()
    expect(screen.getByText('4×')).toBeInTheDocument()

    const sizes = (selector: string, side: 'width' | 'height') =>
      [...container.querySelectorAll<HTMLElement>(selector)].map((bar) => bar.style[side])
    expect(sizes('.top-risks-list__bar-fill', 'width')).toEqual(['100%', '25%'])
    expect(sizes('.activity-by-month-chart__bar', 'height')).toEqual(['25%', '100%'])
  })

  it('labels months without shifting them, and shows alignment', async () => {
    renderWithProviders(<RegisterDashboardPage />)
    expect(await screen.findByText('Jan')).toBeInTheDocument()
    expect(screen.getByText('Dec')).toBeInTheDocument()
    expect(screen.getByText('CEO')).toBeInTheDocument()
    expect(screen.getByText('83%')).toBeInTheDocument()
    expect(screen.getByText('6 samples')).toBeInTheDocument()
  })

  it('has an empty state for every panel', async () => {
    getRegisterDashboard.mockResolvedValue({ ...summary, top_risks: [], agent_alignment: {}, per_month: [] })
    renderWithProviders(<RegisterDashboardPage />)
    expect(await screen.findByText('No recurring risks yet.')).toBeInTheDocument()
    expect(screen.getByText('No alignment scores yet.')).toBeInTheDocument()
    expect(screen.getByText('No activity yet.')).toBeInTheDocument()
  })

  it('goes from loading to an error when the request fails', async () => {
    getRegisterDashboard.mockRejectedValue(new Error('nope'))
    renderWithProviders(<RegisterDashboardPage />)
    expect(screen.getByText('Loading dashboard...')).toBeInTheDocument()
    expect(await screen.findByText('Could not load the dashboard.')).toBeInTheDocument()
    expect(screen.queryByText('Loading dashboard...')).not.toBeInTheDocument()
  })
})
