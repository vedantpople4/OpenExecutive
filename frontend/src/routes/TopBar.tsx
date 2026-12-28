import type { ReactNode } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { useRunStore } from '../stores/useRunStore'
import './TopBar.css'

/** Lives in the shell so every page has the same way around. `menuButton` is the control that
 * opens the decision drawer on narrow screens. */
export function TopBar({ menuButton }: { menuButton?: ReactNode }) {
  const { pathname } = useLocation()
  const activeRunId = useRunStore((s) => s.activeRun?.runId)

  const links = [
    {
      label: 'Board',
      // Back to the run in progress, if there is one, rather than to a blank question.
      to: activeRunId ? `/chat/${activeRunId}` : '/',
      current: pathname === '/' || pathname.startsWith('/chat/'),
    },
    { label: 'Compare', to: '/compare', current: pathname.startsWith('/compare') },
    { label: 'Dashboard', to: '/dashboard', current: pathname.startsWith('/dashboard') },
  ]

  return (
    <header className="top-bar">
      {menuButton}
      <nav aria-label="Main">
        <ul className="top-bar__links">
          {links.map((link) => (
            <li key={link.label}>
              <Link to={link.to} data-label={link.label} aria-current={link.current ? 'page' : undefined}>
                {link.label}
              </Link>
            </li>
          ))}
        </ul>
      </nav>
    </header>
  )
}
