// @vitest-environment jsdom
import { act } from 'react'
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { screen, fireEvent, waitFor } from '@testing-library/react'
import { Route, Routes, type InitialEntry } from 'react-router-dom'
import { renderWithProviders } from '../../test/renderWithProviders'
import { LoginPage } from './LoginPage'
import { RequireSignedOut } from '../../routes/authGates'
import { authSession } from './authSession'

/** RequireSignedOut wraps /login in router.tsx, and it is the gate, not LoginPage, that
 * navigates a signed-in visitor away. Mounting the page without it would leave these tests
 * green even if the gate stopped working. */
function renderLoginRoute(entry: InitialEntry = '/login') {
  return renderWithProviders(
    <Routes>
      <Route element={<RequireSignedOut />}>
        <Route path="/login" element={<LoginPage />} />
      </Route>
      <Route path="/" element={<p>chat page</p>} />
      <Route path="/dashboard" element={<p>dashboard page</p>} />
    </Routes>,
    [entry],
  )
}

describe('LoginPage', () => {
  beforeEach(() => {
    authSession.store.setState({ kind: 'signedOut', reason: { code: 'noSession' } }, true)
    vi.spyOn(authSession, 'signIn').mockResolvedValue()
    vi.spyOn(authSession, 'signUp').mockResolvedValue({ confirmEmail: false })
    vi.spyOn(authSession, 'signInWithOAuth').mockResolvedValue()
  })

  afterEach(() => {
    vi.restoreAllMocks()
  })

  function fillAndSubmit(email: string, password: string) {
    fireEvent.change(screen.getByLabelText('Email'), { target: { value: email } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: password } })
    fireEvent.click(screen.getByRole('button', { name: 'Sign in' }))
  }

  it('calls signIn with the entered credentials', async () => {
    renderLoginRoute()

    fillAndSubmit('vedant@example.com', 'hunter22')

    await waitFor(() =>
      expect(authSession.signIn).toHaveBeenCalledWith('vedant@example.com', 'hunter22'),
    )
  })

  it('sends a reset link without saying if the account exists', async () => {
    vi.spyOn(authSession, 'requestPasswordReset').mockResolvedValue()
    renderLoginRoute()
    fireEvent.click(screen.getByRole('button', { name: 'Forgot your password?' }))
    expect(screen.queryByLabelText('Password')).not.toBeInTheDocument()

    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'vedant@example.com' } })
    fireEvent.click(screen.getByRole('button', { name: 'Email me a reset link' }))

    expect(await screen.findByText(/If vedant@example.com has an account/)).toBeInTheDocument()
    expect(authSession.requestPasswordReset).toHaveBeenCalledWith('vedant@example.com')
  })

  it('switches to sign-up mode and calls signUp instead', async () => {
    renderLoginRoute()

    fireEvent.click(screen.getByText("Don't have an account? Sign up"))
    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'new@example.com' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'hunter22' } })
    fireEvent.click(screen.getByRole('button', { name: 'Create account' }))

    await waitFor(() =>
      expect(authSession.signUp).toHaveBeenCalledWith('new@example.com', 'hunter22'),
    )
    expect(authSession.signIn).not.toHaveBeenCalled()
  })

  it.each([
    ['asks a new visitor to confirm the address when no session follows', true],
    ['asks for nothing when sign-up signs the visitor in', false],
  ])('%s', async (_label, confirmEmail) => {
    vi.mocked(authSession.signUp).mockResolvedValue({ confirmEmail })
    renderLoginRoute()
    fireEvent.click(screen.getByText("Don't have an account? Sign up"))
    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'new@example.com' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'hunter22' } })
    fireEvent.click(screen.getByRole('button', { name: 'Create account' }))

    await waitFor(() => expect(screen.getByRole('button', { name: 'Create account' })).toBeEnabled())
    expect(authSession.signUp).toHaveBeenCalled()
    // Conditional, because Supabase answers the same way for an address that has an account.
    expect(screen.queryAllByText(/If new@example.com is new here, a confirmation link/)).toHaveLength(
      confirmEmail ? 1 : 0,
    )
  })

  it('surfaces a rejected sign-in instead of failing silently', async () => {
    vi.mocked(authSession.signIn).mockRejectedValue(new Error('Invalid login credentials'))
    renderLoginRoute()

    fillAndSubmit('vedant@example.com', 'wrong-password')

    expect(await screen.findByText('Invalid login credentials')).toBeInTheDocument()
  })

  it('goes where the visitor was headed once the session reports signedIn', async () => {
    renderLoginRoute({ pathname: '/login', state: { from: { pathname: '/dashboard' } } })
    fillAndSubmit('vedant@example.com', 'hunter22')
    await waitFor(() => expect(authSession.signIn).toHaveBeenCalled())

    act(() => {
      authSession.store.setState({ kind: 'signedIn', email: 'vedant@example.com' }, true)
    })

    expect(await screen.findByText('dashboard page')).toBeInTheDocument()
  })

  it('falls back to the app root when nothing recorded where the visitor came from', async () => {
    renderLoginRoute()

    act(() => {
      authSession.store.setState({ kind: 'signedIn', email: 'vedant@example.com' }, true)
    })

    expect(await screen.findByText('chat page')).toBeInTheDocument()
  })

  // The cookie exchange happens after signIn() resolves, so navigating on the resolved promise
  // would land on a protected route with no session.
  it('stays on the form while a resolved sign-in is still being exchanged', async () => {
    renderLoginRoute({ pathname: '/login', state: { from: { pathname: '/dashboard' } } })

    fillAndSubmit('vedant@example.com', 'hunter22')

    await waitFor(() => expect(authSession.signIn).toHaveBeenCalled())
    expect(screen.queryByText('dashboard page')).not.toBeInTheDocument()
    expect(screen.getByLabelText('Email')).toBeInTheDocument()
  })

  it('explains itself rather than offering a dead form in mock mode', () => {
    authSession.store.setState({ kind: 'disabled' }, true)

    renderLoginRoute()

    expect(screen.getByText(/mock data/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Sign in' })).toBeDisabled()
  })

  it('says the session expired and still lets the visitor sign in again', () => {
    authSession.store.setState({ kind: 'signedOut', reason: { code: 'expired' } }, true)

    renderLoginRoute()

    expect(screen.getByText('Your session expired. Sign in again.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Sign in' })).toBeEnabled()
  })

  it('shows why sign-in is impossible when Supabase is not configured', () => {
    authSession.store.setState(
      {
        kind: 'signedOut',
        reason: {
          code: 'notConfigured',
          message: 'VITE_SUPABASE_URL and VITE_SUPABASE_ANON_KEY must be set to sign in.',
        },
      },
      true,
    )

    renderLoginRoute()

    expect(screen.getByText(/must be set to sign in/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Sign in' })).toBeDisabled()
  })

  it('Continue with GitHub starts the github redirect flow', async () => {
    renderLoginRoute()

    fireEvent.click(screen.getByRole('button', { name: 'Continue with GitHub' }))

    await waitFor(() => expect(authSession.signInWithOAuth).toHaveBeenCalledWith('github'))
  })

  it('surfaces a failed provider sign-in and re-enables the buttons', async () => {
    vi.mocked(authSession.signInWithOAuth).mockRejectedValue(new Error('Provider is not enabled'))
    renderLoginRoute()

    fireEvent.click(screen.getByRole('button', { name: 'Continue with GitHub' }))

    expect(await screen.findByText('Provider is not enabled')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Continue with GitHub' })).toBeEnabled()
  })

  it('disables the provider buttons in mock mode', () => {
    authSession.store.setState({ kind: 'disabled' }, true)

    renderLoginRoute()

    expect(screen.getByRole('button', { name: 'Continue with GitHub' })).toBeDisabled()
  })
})
