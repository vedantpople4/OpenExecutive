// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen } from '@testing-library/react'
import { Outlet } from 'react-router-dom'
import { App } from '../App'
import { authSession } from '../features/auth/authSession'
import { router } from './router'

vi.mock('./AppShell', () => ({
  AppShell: () => (
    <div>
      <nav>sidebar still here</nav>
      <Outlet />
    </div>
  ),
}))

vi.mock('../features/chat/ChatPage', () => ({
  ChatPage: () => {
    throw new Error('render exploded')
  },
}))

describe('a page that throws while rendering', () => {
  beforeEach(async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    authSession.store.setState({ kind: 'signedIn', email: 'vedant@example.com' }, true)
    await router.navigate('/chat/abc123')
  })

  it('shows an in-app error with a way out, and keeps the sidebar', async () => {
    render(<App />)

    expect(await screen.findByRole('alert')).toHaveTextContent('Something went wrong')
    expect(screen.getByRole('button', { name: 'Reload' })).toBeInTheDocument()
    expect(screen.getByText('sidebar still here')).toBeInTheDocument()
    expect(screen.queryByText(/Unexpected Application Error/)).not.toBeInTheDocument()
  })
})
