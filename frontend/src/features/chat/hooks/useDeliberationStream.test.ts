// @vitest-environment jsdom
import { describe, it, expect, afterEach, beforeEach, vi } from 'vitest'
import { act, renderHook, waitFor } from '@testing-library/react'
import { useDeliberationStream } from './useDeliberationStream'
import { useRunStore } from '../../../stores/useRunStore'
import { registerRun } from '../../../api/mock/runsRegistry'
import * as endpoints from '../../../api/endpoints'
import { ApiError } from '../../../api/client'
import { authSession } from '../../auth/authSession'

describe('useDeliberationStream', () => {
  beforeEach(() => {
    useRunStore.setState({
      selectedAgents: ['ceo', 'cfo', 'cto', 'cmo'],
      teamModeEnabled: false,
      activeRun: null,
    })
  })

  it('streams mock events into the store and marks the run complete', async () => {
    vi.useFakeTimers()
    try {
      const runId = 'test-run-complete'
      registerRun(runId, {
        prompt: 'test prompt',
        agents: ['ceo', 'cfo', 'cto', 'cmo'],
        teamModeEnabled: false,
      })

      const controller = new AbortController()
      useRunStore.getState().startRun(runId, controller)

      renderHook(() => useDeliberationStream(runId))

      await vi.advanceTimersByTimeAsync(60_000)

      const run = useRunStore.getState().activeRun
      expect(run?.status).toBe('complete')
      expect(run?.events.length).toBeGreaterThan(0)
      expect(run?.events.at(-1)?.type).toBe('synthesis_completed')
    } finally {
      vi.useRealTimers()
    }
  })

  it('stops streaming and freezes the transcript when aborted mid-run', async () => {
    vi.useFakeTimers()
    try {
      const runId = 'test-run-abort'
      registerRun(runId, {
        prompt: 'test prompt',
        agents: ['ceo', 'cfo', 'cto', 'cmo'],
        teamModeEnabled: false,
      })

      const controller = new AbortController()
      useRunStore.getState().startRun(runId, controller)

      renderHook(() => useDeliberationStream(runId))

      await vi.advanceTimersByTimeAsync(400)
      const countBeforeAbort = useRunStore.getState().activeRun?.events.length ?? 0
      expect(countBeforeAbort).toBeGreaterThan(0)

      controller.abort()
      await vi.advanceTimersByTimeAsync(60_000)

      const run = useRunStore.getState().activeRun
      expect(run?.status).toBe('stopped')
      expect(run?.events.length).toBe(countBeforeAbort)
    } finally {
      vi.useRealTimers()
    }
  })
})

describe('useDeliberationStream — server-side failure', () => {
  it('closes the stream on a transport error so it cannot reconnect in a loop', async () => {
    let fail: (() => void) | undefined
    const close = vi.fn()
    const endpoints = await import('../../../api/endpoints')
    const spy = vi.spyOn(endpoints, 'openDeliberationStream').mockReturnValue({
      addEventListener: (type: string, listener: unknown) => {
        if (type === 'error') fail = listener as () => void
      },
      close,
    } as unknown as ReturnType<typeof endpoints.openDeliberationStream>)

    try {
      useRunStore.getState().startRun('test-run-transport-error', new AbortController())
      renderHook(() => useDeliberationStream('test-run-transport-error'))

      expect(close).not.toHaveBeenCalled()

      act(() => fail!())

      expect(close).toHaveBeenCalled()
      expect(useRunStore.getState().activeRun?.status).toBe('error')
    } finally {
      spy.mockRestore()
    }
  })

  it('treats error_occurred as terminal so the run stops looking live', async () => {
    // The scripted mock timeline has no failure path, so drive a hand-rolled
    // handle directly rather than trying to make timeline.ts emit an error.
    let emit: ((event: { data: string }) => void) | undefined
    const close = vi.fn()
    const endpoints = await import('../../../api/endpoints')
    const spy = vi.spyOn(endpoints, 'openDeliberationStream').mockReturnValue({
      addEventListener: (type: string, listener: unknown) => {
        if (type === 'message') emit = listener as (event: { data: string }) => void
      },
      close,
    } as unknown as ReturnType<typeof endpoints.openDeliberationStream>)

    try {
      const runId = 'test-run-server-error'
      useRunStore.getState().startRun(runId, new AbortController())
      renderHook(() => useDeliberationStream(runId))

      expect(useRunStore.getState().activeRun?.status).toBe('streaming')

      act(() => {
        emit!({
          data: JSON.stringify({
            type: 'error_occurred',
            error_message: 'LLM provider unreachable',
            phase: 'analysis',
          }),
        })
      })

      expect(useRunStore.getState().activeRun?.status).toBe('error')
    } finally {
      spy.mockRestore()
    }
  })
})

describe('useDeliberationStream — how a stream ends', () => {
  function openFakeStream(runId: string) {
    const listeners: Record<string, (event: { data: string }) => void> = {}
    const close = vi.fn()
    vi.spyOn(endpoints, 'openDeliberationStream').mockReturnValue({
      addEventListener: (type: string, listener: unknown) => {
        listeners[type] = listener as (event: { data: string }) => void
      },
      close,
    } as unknown as ReturnType<typeof endpoints.openDeliberationStream>)
    useRunStore.getState().startRun(runId, new AbortController())
    renderHook(() => useDeliberationStream(runId))
    return { listeners, close }
  }

  beforeEach(() => {
    authSession.store.setState({ kind: 'signedIn', email: 'vedant@example.com' }, true)
  })

  afterEach(() => {
    vi.restoreAllMocks()
    authSession.store.setState({ kind: 'disabled' }, true)
  })

  it.each(['synthesis_completed', 'error_occurred'])('closes the stream on %s', (type) => {
    const { listeners, close } = openFakeStream('run-terminal')

    act(() => listeners.message({ data: JSON.stringify({ type, event_id: 'e1' }) }))

    expect(close).toHaveBeenCalled()
  })

  it('expires the session when the stream failed because it was rejected', async () => {
    vi.spyOn(endpoints, 'getDecisionDetail').mockRejectedValue(new ApiError('401', 401))
    const { listeners } = openFakeStream('run-expired')

    act(() => listeners.error({ data: '' }))

    await waitFor(() =>
      expect(authSession.store.getState()).toEqual({
        kind: 'signedOut',
        reason: { code: 'expired' },
      }),
    )
  })

  it('keeps the session when the stream failed for any other reason', async () => {
    const probe = vi
      .spyOn(endpoints, 'getDecisionDetail')
      .mockRejectedValue(new TypeError('Failed to fetch'))
    const { listeners } = openFakeStream('run-offline')

    await act(async () => listeners.error({ data: '' }))

    expect(probe).toHaveBeenCalledWith('run-offline')
    expect(authSession.store.getState().kind).toBe('signedIn')
  })
})
