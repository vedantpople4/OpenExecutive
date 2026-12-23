import { useNavigate } from 'react-router-dom'
import { HistorySection } from './HistorySection'
import { useRunStore } from '../../stores/useRunStore'
import { SignOutButton } from '../auth/SignOutButton'
import './Sidebar.css'

interface SidebarProps {
  collapsed?: boolean
  onToggleCollapse?: () => void
  /** Set when the sidebar is a drawer, which closes instead of collapsing. */
  onClose?: () => void
}

/** Two chevrons pointing at the edge the panel moves toward. */
function CollapseIcon({ collapsed }: { collapsed: boolean }) {
  return (
    <svg
      width="16"
      height="16"
      viewBox="0 0 16 16"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      {collapsed ? (
        <>
          <path d="M6 3l4 5-4 5" />
          <path d="M2 3v10" />
        </>
      ) : (
        <>
          <path d="M10 3L6 8l4 5" />
          <path d="M14 3v10" />
        </>
      )}
    </svg>
  )
}

function PlusIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 16 16" stroke="currentColor" strokeWidth="2" aria-hidden="true">
      <path d="M8 2v12M2 8h12" />
    </svg>
  )
}

export function Sidebar({ collapsed = false, onToggleCollapse, onClose }: SidebarProps) {
  const navigate = useNavigate()
  const resetActiveRun = useRunStore((s) => s.resetActiveRun)

  function handleNewDecision() {
    resetActiveRun()
    navigate('/')
  }

  return (
    <aside className={`sidebar${collapsed ? ' sidebar--collapsed' : ''}`} aria-label="Your decisions">
      <div className="sidebar__top">
        {!collapsed && <span className="sidebar__wordmark">OpenExec</span>}
        {onToggleCollapse && (
          <button
            type="button"
            className="sidebar__collapse"
            onClick={onToggleCollapse}
            aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            aria-expanded={!collapsed}
            title={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          >
            <CollapseIcon collapsed={collapsed} />
          </button>
        )}
        {onClose && (
          <button type="button" className="button" onClick={onClose}>
            Close
          </button>
        )}
      </div>

      <button
        type="button"
        className="button button--action sidebar__new"
        onClick={handleNewDecision}
        aria-label={collapsed ? 'New decision' : undefined}
        title={collapsed ? 'New decision' : undefined}
      >
        {collapsed ? <PlusIcon /> : 'New decision'}
      </button>

      {/* Unmounted rather than hidden with CSS: HistorySection drives a paged query, and
          keeping it mounted behind display:none would go on fetching pages nobody can see. */}
      {!collapsed && <HistorySection />}

      <SignOutButton collapsed={collapsed} />
    </aside>
  )
}
