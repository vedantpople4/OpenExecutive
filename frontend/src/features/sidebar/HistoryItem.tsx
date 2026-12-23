import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { BranchIndicator } from './BranchIndicator'
import { RunStatusBadge } from './RunStatusBadge'
import { useDeleteDecision } from './hooks/useDeleteDecision'
import { formatRelativeTime } from '../../lib/formatRelativeTime'
import type { DecisionSummary } from '../../api/types'
import './HistoryItem.css'

interface HistoryItemProps {
  decision: DecisionSummary
  isActive: boolean
}

function truncate(text: string, max = 60): string {
  return text.length > max ? `${text.slice(0, max - 1)}…` : text
}

function TrashIcon() {
  return (
    <svg
      width="16"
      height="16"
      viewBox="0 0 16 16"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.4"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M2.5 4h11" />
      <path d="M6.5 4V2.5h3V4" />
      <path d="M4 4l.6 9a1 1 0 001 1h4.8a1 1 0 001-1L12 4" />
      <path d="M6.5 7v4M9.5 7v4" />
    </svg>
  )
}

export function HistoryItem({ decision, isActive }: HistoryItemProps) {
  const [confirming, setConfirming] = useState(false)
  const navigate = useNavigate()
  const { mutate, isPending, isError, error } = useDeleteDecision()

  const cancelRef = useRef<HTMLButtonElement>(null)
  const deleteRef = useRef<HTMLButtonElement>(null)
  const wasConfirming = useRef(false)

  // The button that was pressed unmounts on each swap, which would drop keyboard focus back to
  // the top of the page. Cancel rather than Delete gets it, so a second Enter is harmless.
  useEffect(() => {
    if (confirming) cancelRef.current?.focus()
    else if (wasConfirming.current) deleteRef.current?.focus()
    wasConfirming.current = confirming
  }, [confirming])

  function handleDelete() {
    mutate(decision.runId, {
      onSuccess: () => {
        setConfirming(false)
        // Leaving the user on a chat route for a run that no longer exists
        // would just render a 404 from the detail fetch.
        if (isActive) navigate('/')
      },
    })
  }

  // An inline confirm rather than window.confirm: a native dialog is untestable
  // under jsdom and blocks the whole tab for a destructive action that is one
  // click to reach.
  if (confirming) {
    return (
      <div
        className="history-item history-item--confirming"
        role="group"
        aria-label={`Delete decision: ${truncate(decision.prompt, 40)}`}
        onKeyDown={(e) => {
          if (e.key !== 'Escape' || isPending) return
          // Only this step, not the drawer the sidebar may be sitting in.
          e.preventDefault()
          e.stopPropagation()
          setConfirming(false)
        }}
      >
        <span className="history-item__prompt">{decision.prompt}</span>
        <div className="history-item__confirm">
          <span className="history-item__confirm-label" role={isError ? 'alert' : undefined}>
            {isError ? (error as Error).message : 'Delete permanently?'}
          </span>
          <button
            type="button"
            className="button history-item__confirm-yes"
            onClick={handleDelete}
            disabled={isPending}
          >
            {isPending ? 'Deleting…' : 'Delete'}
          </button>
          <button
            type="button"
            ref={cancelRef}
            className="button"
            onClick={() => setConfirming(false)}
            disabled={isPending}
          >
            Cancel
          </button>
        </div>
      </div>
    )
  }

  return (
    <div className={`history-item ${isActive ? 'history-item--active' : ''}`}>
      {/* The link is a child rather than the wrapper: a <button> nested inside
          an <a> is invalid HTML, and the anchor would swallow its clicks and
          navigate instead of deleting. */}
      <Link
        to={`/chat/${decision.runId}`}
        className="history-item__link"
        aria-current={isActive ? 'page' : undefined}
      >
        <span className="history-item__prompt">{decision.prompt}</span>
        <span className="history-item__meta">
          <time dateTime={decision.timestamp}>{formatRelativeTime(decision.timestamp)}</time>
          <RunStatusBadge status={decision.status} />
          {decision.hasChildren && <BranchIndicator />}
        </span>
      </Link>

      <button
        type="button"
        ref={deleteRef}
        className="history-item__delete"
        onClick={() => setConfirming(true)}
        aria-label={`Delete decision: ${truncate(decision.prompt, 40)}`}
        title="Delete decision"
      >
        <TrashIcon />
      </button>
    </div>
  )
}
