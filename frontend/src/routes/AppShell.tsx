import { useEffect, useRef, useState } from 'react'
import { Outlet, useLocation } from 'react-router-dom'
import { Sidebar } from '../features/sidebar/Sidebar'
import { useMediaQuery } from '../lib/useMediaQuery'
import { TopBar } from './TopBar'
import './AppShell.css'

const COLLAPSE_KEY = 'openexec.sidebarCollapsed'

/** Guarded because vite.config.ts runs vitest with `environment: 'node'`,
 * where there is no localStorage — an unguarded read throws at import time and
 * takes every test that touches the shell down with it. */
function readCollapsed(): boolean {
  try {
    return globalThis.localStorage?.getItem(COLLAPSE_KEY) === 'true'
  } catch {
    return false
  }
}

export function AppShell() {
  const [collapsed, setCollapsed] = useState(readCollapsed)

  useEffect(() => {
    try {
      globalThis.localStorage?.setItem(COLLAPSE_KEY, String(collapsed))
    } catch {
      // Private mode or a storage quota — the toggle still works for this
      // session, it just will not be remembered.
    }
  }, [collapsed])

  const isNarrow = useMediaQuery('(max-width: 56rem)')
  const drawerRef = useRef<HTMLDialogElement>(null)
  const mainRef = useRef<HTMLElement>(null)
  const { key: locationKey, pathname } = useLocation()

  // The key rather than the path: "New decision" from "/" is a navigation to the same path.
  useEffect(() => {
    drawerRef.current?.close?.()
  }, [locationKey])

  // Following a link in the sidebar or top bar puts keyboard and screen reader users at the
  // start of the new page. Focus already inside the page, such as the composer that has just
  // submitted, stays where it is.
  const previousPath = useRef(pathname)
  useEffect(() => {
    if (previousPath.current === pathname) return
    previousPath.current = pathname
    if (!mainRef.current?.contains(document.activeElement)) mainRef.current?.focus()
  }, [pathname])

  return (
    <div className={`app-shell${collapsed && !isNarrow ? ' app-shell--collapsed' : ''}`}>
      <a className="app-shell__skip" href="#main">
        Skip to main content
      </a>
      {isNarrow ? (
        // A native modal dialog, for its focus trap, Escape to close and focus return.
        <dialog
          ref={drawerRef}
          className="app-shell__drawer"
          aria-label="Decisions"
          onClick={(e) => {
            if (e.target === e.currentTarget) e.currentTarget.close()
          }}
        >
          <Sidebar onClose={() => drawerRef.current?.close()} />
        </dialog>
      ) : (
        <Sidebar collapsed={collapsed} onToggleCollapse={() => setCollapsed((c) => !c)} />
      )}
      <div className="app-shell__content">
        <TopBar
          menuButton={
            isNarrow && (
              <button type="button" className="button" onClick={() => drawerRef.current?.showModal()}>
                Decisions
              </button>
            )
          }
        />
        <main id="main" ref={mainRef} tabIndex={-1} className="app-shell__outlet">
          <Outlet />
        </main>
      </div>
    </div>
  )
}
