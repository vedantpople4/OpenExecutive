// @vitest-environment jsdom
import type { ReactNode } from 'react'
import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import { Link, MemoryRouter, Routes, Route } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { ChatPage } from './ChatPage'
import { HistorySection } from '../sidebar/HistorySection'
import { useRunStore } from '../../stores/useRunStore'
import { ApiError } from '../../api/client'
import { registerRun } from '../../api/mock/runsRegistry'
import { followUpDecisionDetail, mockDecisionDetails } from '../../api/mock/decisions'

const { getDecisionHistoryMock, stopDecisionMock, submitPromptMock } = vi.hoisted(() => ({
  getDecisionHistoryMock: vi.fn(),
  stopDecisionMock: vi.fn(),
  submitPromptMock: vi.fn(),
}))

vi.mock('../../api/endpoints', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../../api/endpoints')>()
  return {
    ...actual,
    getDecisionHistory: getDecisionHistoryMock,
    stopDecision: stopDecisionMock,
    submitPrompt: submitPromptMock,
  }
})

function renderChatPageAt(runId: string) {
  const queryClient = new QueryClient()
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[`/chat/${runId}`]}>
        <Routes>
          <Route path="/chat/:runId" element={<ChatPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('ChatPage handleStop', () => {
  beforeEach(() => {
    stopDecisionMock.mockReset()
    useRunStore.setState({
      selectedAgents: ['ceo', 'cfo', 'cto', 'cmo'],
      teamModeEnabled: false,
      activeRun: null,
    })
  })

  it('calls stopDecision with the active runId and marks the run stopped', async () => {
    stopDecisionMock.mockResolvedValue({ status: 'stopped' })
    const runId = 'test-run-stop-ok'
    registerRun(runId, { prompt: 'test prompt', agents: ['ceo', 'cfo', 'cto', 'cmo'], teamModeEnabled: false })
    useRunStore.getState().startRun(runId, new AbortController())

    renderChatPageAt(runId)

    fireEvent.click(await screen.findByRole('button', { name: 'Stop the deliberation' }))

    expect(stopDecisionMock).toHaveBeenCalledTimes(1)
    expect(stopDecisionMock).toHaveBeenCalledWith(runId)
    expect(useRunStore.getState().activeRun?.status).toBe('stopped')
  })

  it('still marks the run stopped locally even if the backend call fails', async () => {
    stopDecisionMock.mockRejectedValue(new Error('network error'))
    const runId = 'test-run-stop-fail'
    registerRun(runId, { prompt: 'test prompt', agents: ['ceo', 'cfo', 'cto', 'cmo'], teamModeEnabled: false })
    useRunStore.getState().startRun(runId, new AbortController())

    renderChatPageAt(runId)

    fireEvent.click(await screen.findByRole('button', { name: 'Stop the deliberation' }))

    expect(stopDecisionMock).toHaveBeenCalledTimes(1)
    expect(useRunStore.getState().activeRun?.status).toBe('stopped')
  })
})

describe('ChatPage, a follow-up', () => {
  const parentRunId = followUpDecisionDetail.parentRunId

  beforeEach(() => {
    submitPromptMock.mockReset()
    useRunStore.setState({ activeRun: null })
  })

  function openFollowUp(runId: string, status: 'running' | 'error') {
    mockDecisionDetails[runId] = { ...followUpDecisionDetail, runId, status, error_message: 'No answer' }
    registerRun(runId, { prompt: 'x', agents: ['ceo'], teamModeEnabled: false, parentRunId })
    renderChatPageAt(runId)
  }

  it('keeps the earlier decision when the user tries a failed one again', async () => {
    submitPromptMock.mockRejectedValueOnce(new Error('Failed to fetch'))
    submitPromptMock.mockResolvedValueOnce({ runId: 'run-again' })
    openFollowUp('follow-up-failed', 'error')

    fireEvent.click(await screen.findByRole('button', { name: 'Try again' }))
    await screen.findByText(/Couldn't start this deliberation/)
    fireEvent.click(screen.getAllByRole('button', { name: 'Try again' }).at(-1)!)

    await vi.waitFor(() => expect(submitPromptMock).toHaveBeenCalledTimes(2))
    for (const [request] of submitPromptMock.mock.calls) {
      expect(request).toMatchObject({ prompt: followUpDecisionDetail.prompt, parentRunId })
    }
  })

  it('does not mix up a failed submit with the failed follow-up that the user opens next', async () => {
    submitPromptMock.mockRejectedValue(new Error('Failed to fetch'))
    const runId = 'follow-up-opened-next'
    mockDecisionDetails[runId] = { ...followUpDecisionDetail, runId, status: 'error', error_message: 'No answer' }
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter initialEntries={['/']}>
          <Link to={`/chat/${runId}`}>history</Link>
          <Routes>
            <Route path="/" element={<ChatPage />} />
            <Route path="/chat/:runId" element={<ChatPage />} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    )
    fireEvent.change(screen.getByRole('textbox', { name: 'Your question' }), { target: { value: 'Unrelated?' } })
    fireEvent.click(screen.getByRole('button', { name: 'Ask the board' }))
    await screen.findByText(/Couldn't start this deliberation/)

    fireEvent.click(screen.getByRole('link', { name: 'history' }))
    await screen.findByText('No answer')
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))

    expect(submitPromptMock).toHaveBeenLastCalledWith(
      expect.objectContaining({ prompt: followUpDecisionDetail.prompt, parentRunId }),
    )
  })

  it('still shows the earlier decision after the page rejoins a run', async () => {
    openFollowUp('follow-up-running', 'running')

    await vi.waitFor(() => expect(useRunStore.getState().activeRun?.runId).toBe('follow-up-running'))
    expect(await screen.findByText(/^Follows/)).toBeInTheDocument()
  })
})

describe('ChatPage, a new question', () => {
  beforeEach(() => {
    submitPromptMock.mockReset()
    useRunStore.setState({
      selectedAgents: ['ceo', 'cfo', 'cto', 'cmo'],
      teamModeEnabled: false,
      activeRun: null,
    })
  })

  function renderNewDecisionPage(beside?: ReactNode) {
    const queryClient = new QueryClient()
    return render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={['/']}>
          {beside}
          <Routes>
            <Route path="/" element={<ChatPage />} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    )
  }

  async function submit(prompt: string) {
    fireEvent.change(await screen.findByRole('textbox', { name: 'Your question' }), {
      target: { value: prompt },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Ask the board' }))
  }

  it('surfaces the failure instead of leaving the prompt bubble hanging', async () => {
    submitPromptMock.mockRejectedValue(new Error('Failed to fetch'))
    renderNewDecisionPage()

    await submit('will not reach the server')

    expect(await screen.findByRole('alert')).toHaveTextContent(
      "Couldn't start this deliberation. Check your connection and try again.",
    )
  })

  it('shows why the server refused the question, and keeps the question', async () => {
    const reason = 'You have reached the limit of 20 deliberations in 24 hours. Try again later.'
    submitPromptMock.mockRejectedValue(new ApiError(reason, 429))
    renderNewDecisionPage()

    await submit('Should we expand?')

    expect(await screen.findByRole('alert')).toHaveTextContent(`Couldn't start this deliberation: ${reason}`)
    expect(screen.getByRole('heading', { name: 'Should we expand?' })).toBeInTheDocument()
  })

  it('keeps the question and its button when a new try does not help yet', async () => {
    const runId = 'run-needs-the-operator'
    const message = 'A new try will not help until the site operator corrects the problem.'
    mockDecisionDetails[runId] = { ...followUpDecisionDetail, runId, status: 'error', error_message: message }
    renderChatPageAt(runId)

    expect(await screen.findByRole('alert')).toHaveTextContent(message)
    expect(screen.getByRole('heading', { name: followUpDecisionDetail.prompt })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Try again' })).toBeEnabled()
  })

  it('lets the user retry, and clears the failure once the retry gets through', async () => {
    submitPromptMock.mockRejectedValueOnce(new Error('Failed to fetch'))
    renderNewDecisionPage()

    await submit('will not reach the server')
    await screen.findByRole('alert')

    submitPromptMock.mockResolvedValueOnce({ runId: 'run-after-retry' })
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))

    await vi.waitFor(() => expect(screen.queryByRole('alert')).not.toBeInTheDocument())
    expect(submitPromptMock).toHaveBeenCalledTimes(2)
  })

  it('puts the new run in the history list and marks it when it fails', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    try {
      const run = {
        runId: 'run-fails',
        timestamp: '2026-01-01T00:00:00.000Z',
        prompt: 'Should we expand?',
        actionItemCount: 0,
        topRisks: [],
        agentAlignment: {},
      }
      getDecisionHistoryMock
        .mockResolvedValueOnce({ items: [] })
        .mockResolvedValueOnce({ items: [{ ...run, status: 'running' }] })
        .mockResolvedValue({ items: [{ ...run, status: 'error' }] })
      submitPromptMock.mockResolvedValue({ runId: run.runId })
      renderNewDecisionPage(<HistorySection />)
      await screen.findByText(/No decisions yet/)

      await submit(run.prompt)

      expect(await screen.findByRole('link', { name: /Should we expand/ })).not.toHaveTextContent('Failed')
      await vi.advanceTimersByTimeAsync(5_000)
      expect(await screen.findByRole('link', { name: /Should we expand/ })).toHaveTextContent('Failed')

      // Every run in the list has a result now, so the list stops asking.
      const calls = getDecisionHistoryMock.mock.calls.length
      await vi.advanceTimersByTimeAsync(20_000)
      expect(getDecisionHistoryMock).toHaveBeenCalledTimes(calls)
    } finally {
      vi.useRealTimers()
    }
  })
})
