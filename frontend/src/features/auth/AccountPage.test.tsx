// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, screen } from '@testing-library/react'
import { Route, Routes } from 'react-router-dom'
import { renderWithProviders } from '../../test/renderWithProviders'
import { RequireSignedIn } from '../../routes/authGates'
import { AccountPage } from './AccountPage'
import { LoginPage } from './LoginPage'
import { authSession, type AuthSession } from './authSession'

const signedIn: AuthSession = { kind: 'signedIn', email: 'vedant@example.com' }

function renderAccount(session: AuthSession) {
  authSession.store.setState(session, true)
  return renderWithProviders(
    <Routes>
      <Route element={<RequireSignedIn />}>
        <Route path="/account" element={<AccountPage />} />
      </Route>
      <Route path="/login" element={<LoginPage />} />
    </Routes>,
    ['/account'],
  )
}

function enterPasswords(first: string, second: string) {
  fireEvent.change(screen.getByLabelText('New password'), { target: { value: first } })
  fireEvent.change(screen.getByLabelText('New password again'), { target: { value: second } })
}

beforeEach(() => {
  vi.spyOn(authSession, 'updatePassword').mockResolvedValue()
  vi.spyOn(authSession, 'deleteAccount')
})

afterEach(() => {
  vi.restoreAllMocks()
  authSession.store.setState({ kind: 'disabled' }, true)
})

describe('AccountPage', () => {
  it('saves a new password and says so', async () => {
    renderAccount(signedIn)
    enterPasswords('correct horse', 'correct horse')
    fireEvent.click(screen.getByRole('button', { name: 'Save password' }))

    expect(await screen.findByText('Your new password is saved.')).toBeInTheDocument()
    expect(authSession.updatePassword).toHaveBeenCalledWith('correct horse')
  })

  it('does not save two different passwords', () => {
    renderAccount(signedIn)
    enterPasswords('correct horse', 'correct house')
    fireEvent.click(screen.getByRole('button', { name: 'Save password' }))

    expect(screen.getByRole('alert')).toHaveTextContent('The two passwords are different.')
    expect(authSession.updatePassword).not.toHaveBeenCalled()
  })

  it('asks before it deletes, with the focus on the safe choice', () => {
    renderAccount(signedIn)
    fireEvent.click(screen.getByRole('button', { name: /Delete my account/ }))

    const keep = screen.getByRole('button', { name: 'Keep my account' })
    expect(keep).toHaveFocus()
    fireEvent.click(keep)

    expect(screen.getByRole('button', { name: /Delete my account/ })).toHaveFocus()
    expect(authSession.deleteAccount).not.toHaveBeenCalled()
  })

  it('returns to sign-in with a confirmation after deletion', async () => {
    vi.mocked(authSession.deleteAccount).mockImplementation(async () => {
      authSession.store.setState({ kind: 'signedOut', reason: { code: 'accountDeleted' } }, true)
      return { ok: true }
    })
    renderAccount(signedIn)
    fireEvent.click(screen.getByRole('button', { name: /Delete my account/ }))
    fireEvent.click(screen.getByRole('button', { name: 'Delete everything permanently' }))

    expect(await screen.findByText('Your account and all its data are deleted.')).toBeInTheDocument()
  })

  it('stays, and shows why, when deletion fails', async () => {
    vi.mocked(authSession.deleteAccount).mockResolvedValue({ ok: false, message: 'Could not delete.' })
    renderAccount(signedIn)
    fireEvent.click(screen.getByRole('button', { name: /Delete my account/ }))
    fireEvent.click(screen.getByRole('button', { name: 'Delete everything permanently' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Could not delete.')
  })
})

describe('a session opened by a reset link', () => {
  it('shows only the new password form until one is saved', async () => {
    vi.mocked(authSession.updatePassword).mockImplementation(async () => {
      authSession.store.setState(signedIn, true)
    })
    renderAccount({ ...signedIn, recovery: true })
    expect(screen.getByRole('heading', { name: 'Choose a new password' })).toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'Your account' })).not.toBeInTheDocument()

    enterPasswords('correct horse', 'correct horse')
    fireEvent.click(screen.getByRole('button', { name: 'Save and continue' }))

    expect(await screen.findByRole('heading', { name: 'Your account' })).toBeInTheDocument()
  })
})
