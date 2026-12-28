import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import * as api from './endpoints.real'

// Fixed here so a developer's .env.local cannot change what these tests see.
vi.mock('./client', async (importOriginal) => ({
  ...(await importOriginal<typeof import('./client')>()),
  API_BASE_URL: 'http://api.test',
}))

const fetchMock = vi.fn<typeof fetch>()

beforeEach(() => {
  fetchMock.mockReset()
  fetchMock.mockImplementation(async () => Response.json({ ok: true }))
  vi.stubGlobal('fetch', fetchMock)
})

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('request routing', () => {
  it.each<[string, () => Promise<unknown>, string, string]>([
    ['getAgents', () => api.getAgents(), 'GET', '/agents'],
    ['getTeamStructure', () => api.getTeamStructure(), 'GET', '/teams'],
    ['getDecisionHistory', () => api.getDecisionHistory(), 'GET', '/decisions'],
    [
      'getDecisionHistory with filters',
      () => api.getDecisionHistory({ q: 'a&b', cursor: 'c1', limit: 0 }),
      'GET',
      '/decisions?q=a%26b&cursor=c1&limit=0',
    ],
    ['getDecisionDetail', () => api.getDecisionDetail('a/b'), 'GET', '/decisions/a%2Fb'],
    ['getCompare', () => api.getCompare('o', 'n'), 'GET', '/compare?old=o&new=n'],
    ['getRegisterDashboard', () => api.getRegisterDashboard(), 'GET', '/dashboard'],
    ['stopDecision', () => api.stopDecision('r1'), 'POST', '/decisions/r1/stop'],
  ])('%s', async (_name, call, method, path) => {
    await expect(call()).resolves.toEqual({ ok: true })

    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe(`http://api.test${path}`)
    expect(init?.method ?? 'GET').toBe(method)
    expect(init?.credentials).toBe('include')
  })

  it('unwraps the prompt from the agent prompt response', async () => {
    fetchMock.mockResolvedValue(Response.json({ prompt: 'You are the CEO' }))
    await expect(api.getAgentSystemPrompt('ceo')).resolves.toBe('You are the CEO')
    expect(fetchMock.mock.calls[0][0]).toBe('http://api.test/agents/ceo/prompt')
  })

  it('submits the prompt as a JSON body', async () => {
    const request = { prompt: 'Hire?', agents: ['ceo' as const], teamModeEnabled: true }
    await api.submitPrompt(request)

    const init = fetchMock.mock.calls[0][1]
    expect(init?.method).toBe('POST')
    expect(init?.headers).toEqual({ 'Content-Type': 'application/json' })
    expect(JSON.parse(init?.body as string)).toEqual(request)
  })

  it('rejects with the status so a 401 can be recognised', async () => {
    fetchMock.mockResolvedValue(new Response(null, { status: 401, statusText: 'Unauthorized' }))
    await expect(api.getAgents()).rejects.toMatchObject({
      name: 'ApiError',
      status: 401,
      message: 'GET /agents failed: 401 Unauthorized',
    })
  })
})

describe('a refused submit', () => {
  const request = { prompt: 'q', agents: [], teamModeEnabled: false }

  it('gives the reason that the server wrote', async () => {
    fetchMock.mockResolvedValue(Response.json({ detail: 'Try again later.' }, { status: 429 }))
    await expect(api.submitPrompt(request)).rejects.toMatchObject({
      status: 429,
      message: 'Try again later.',
    })
  })

  it('does not show a list of field errors as the reason', async () => {
    fetchMock.mockResolvedValue(Response.json({ detail: [{ msg: 'x' }] }, { status: 422 }))
    await expect(api.submitPrompt(request)).rejects.toMatchObject({
      status: 422,
      message: expect.stringContaining('POST /decisions failed: 422'),
    })
  })
})

describe('deleteDecision', () => {
  it('accepts an empty 204', async () => {
    fetchMock.mockResolvedValue(new Response(null, { status: 204 }))
    await expect(api.deleteDecision('r1')).resolves.toBeUndefined()
    expect(fetchMock).toHaveBeenCalledWith('http://api.test/decisions/r1', {
      method: 'DELETE',
      credentials: 'include',
    })
  })

  it("rejects with the server's reason", async () => {
    fetchMock.mockResolvedValue(Response.json({ detail: 'Still running' }, { status: 409 }))
    await expect(api.deleteDecision('r1')).rejects.toMatchObject({ status: 409, message: 'Still running' })
  })

  it('falls back to a generic message when the error body is not JSON', async () => {
    fetchMock.mockResolvedValue(new Response('<html>', { status: 502 }))
    await expect(api.deleteDecision('r1')).rejects.toMatchObject({
      status: 502,
      message: 'Could not delete this decision (502)',
    })
  })
})

it('opens an authenticated event stream and forwards listeners and close', () => {
  const source = { addEventListener: vi.fn(), close: vi.fn() }
  const EventSourceMock = vi.fn(function () {
    return source
  })
  vi.stubGlobal('EventSource', EventSourceMock)
  const listener = vi.fn()

  const handle = api.openDeliberationStream('r 1')
  handle.addEventListener('message', listener)
  handle.close()

  expect(EventSourceMock).toHaveBeenCalledWith('http://api.test/decisions/r%201/events', {
    withCredentials: true,
  })
  expect(source.addEventListener).toHaveBeenCalledWith('message', listener)
  expect(source.close).toHaveBeenCalledTimes(1)
})
