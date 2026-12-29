// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, screen, within } from '@testing-library/react'
import { Route, Routes } from 'react-router-dom'
import { renderWithProviders } from '../../test/renderWithProviders'
import type { CompareResult } from '../../api/types'
import { ComparePage } from './ComparePage'

const { getCompare, getDecisionHistory } = vi.hoisted(() => ({
  getCompare: vi.fn(),
  getDecisionHistory: vi.fn(),
}))
vi.mock('../../api/endpoints', () => ({ getCompare, getDecisionHistory }))

const decision = (runId: string) => ({
  runId,
  timestamp: '2026-01-01T00:00:00.000Z',
  prompt: `Prompt ${runId}`,
  actionItemCount: 0,
  topRisks: [],
  agentAlignment: {},
})

const result: CompareResult = {
  old_prompt: 'Old question',
  new_prompt: 'New question',
  same_prompt: false,
  old_summary: 'Old verdict',
  new_summary: 'New verdict',
  consensus_added: ['Agree now'],
  consensus_removed: ['Agreed before'],
  dissent_added: [],
  dissent_removed: [],
  actions_added: ['Hire a lead'],
  actions_removed: [],
  risks_added: [],
  risks_removed: ['Churn'],
  agent_scores: [
    { agent: 'ceo', old: 0.5, new: 0.75, delta: 0.25 },
    { agent: 'cfo', old: 0.8, new: 0.6, delta: -0.2 },
    { agent: 'cto', old: 0.7, new: 0.7, delta: 0 },
    { agent: 'cmo', old: null, new: 0.9, delta: null },
  ],
}

function renderAt(path: string) {
  return renderWithProviders(
    <Routes>
      <Route path="/compare" element={<ComparePage />} />
      <Route path="/compare/:oldId/:newId" element={<ComparePage />} />
    </Routes>,
    [path],
  )
}

beforeEach(() => {
  getCompare.mockReset().mockResolvedValue(result)
  getDecisionHistory.mockReset().mockResolvedValue({ items: [decision('a'), decision('b')], nextCursor: null })
})

describe('ComparePage', () => {
  it('compares the two picked decisions, and only once both are picked', async () => {
    renderAt('/compare')
    const button = await screen.findByRole('button', { name: 'Compare' })
    expect(button).toBeDisabled()

    fireEvent.change(screen.getByLabelText('Older decision'), { target: { value: 'a' } })
    expect(button).toBeDisabled()
    fireEvent.change(screen.getByLabelText('Newer decision'), { target: { value: 'b' } })
    expect(getCompare).not.toHaveBeenCalled()
    fireEvent.click(button)

    expect(await screen.findByText('New verdict')).toBeInTheDocument()
    expect(getCompare).toHaveBeenCalledWith('a', 'b')
  })

  it('shows what was added, removed and unchanged', async () => {
    renderAt('/compare/a/b')
    expect(await screen.findByText('Old verdict')).toBeInTheDocument()
    expect(screen.getByText(/different prompts/)).toBeInTheDocument()

    const section = (title: string) => within(screen.getByRole('heading', { name: title }).parentElement!)
    expect(section('Consensus').getByText('+ Agree now')).toBeInTheDocument()
    expect(section('Consensus').getByText('− Agreed before')).toBeInTheDocument()
    expect(section('Dissent').getByText('No changes.')).toBeInTheDocument()
    expect(section('Action items').getByText('+ Hire a lead')).toBeInTheDocument()
    expect(section('Risks').getByText('− Churn')).toBeInTheDocument()
  })

  it('formats rising, falling, flat and missing scores', async () => {
    renderAt('/compare/a/b')
    await screen.findByRole('table')

    const cells = screen
      .getAllByRole('row')
      .slice(1)
      .map((row) => within(row).getAllByRole('cell').map((cell) => cell.textContent))
    expect(cells).toEqual([
      ['CEO', '50%', '75%', '+25%'],
      ['CFO', '80%', '60%', '-20%'],
      ['CTO', '70%', '70%', '0%'],
      ['CMO', 'None', '90%', 'None'],
    ])
  })

  it('says that an executive did not answer, and never shows a number for it', async () => {
    getCompare.mockResolvedValue({
      ...result,
      agent_scores: [
        { agent: 'ceo', old: null, new: 0.9, delta: null, old_no_answer: true, new_no_answer: false },
        { agent: 'cfo', old: null, new: null, delta: null, old_no_answer: true, new_no_answer: true },
      ],
    })
    renderAt('/compare/a/b')
    const rows = (await screen.findAllByRole('row')).slice(1)
    expect(rows.map((row) => within(row).getAllByRole('cell').map((cell) => cell.textContent))).toEqual([
      ['CEO', 'No answer', '90%', 'None'],
      ['CFO', 'No answer', 'No answer', 'None'],
    ])
  })

  it('has an empty state when no executive reported', async () => {
    getCompare.mockResolvedValue({ ...result, agent_scores: [] })
    renderAt('/compare/a/b')
    expect(await screen.findByText('No alignment scores to compare.')).toBeInTheDocument()
    expect(screen.queryByRole('table')).not.toBeInTheDocument()
  })

  it('omits the different-prompts note for a re-run', async () => {
    getCompare.mockResolvedValue({ ...result, same_prompt: true })
    renderAt('/compare/a/b')
    await screen.findByText('New verdict')
    expect(screen.queryByText(/different prompts/)).not.toBeInTheDocument()
  })

  it('reports a failed comparison', async () => {
    getCompare.mockRejectedValue(new Error('nope'))
    renderAt('/compare/a/b')
    expect(screen.getByText('Loading comparison...')).toBeInTheDocument()
    expect(await screen.findByText('Could not load this comparison.')).toBeInTheDocument()
  })

  it('needs at least two decisions', async () => {
    getDecisionHistory.mockResolvedValue({ items: [decision('a')], nextCursor: null })
    renderAt('/compare')
    expect(await screen.findByText('Need at least two decisions to compare.')).toBeInTheDocument()
  })
})
