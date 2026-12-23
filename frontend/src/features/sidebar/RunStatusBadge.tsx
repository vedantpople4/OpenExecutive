import type { RunOutcome } from '../../api/types'
import './RunStatusBadge.css'

interface RunStatusBadgeProps {
  status?: RunOutcome
}

/** Marks a run that ended badly, so failures are visible in the sidebar without
 * opening each decision. In words, not a coloured glyph. Silent for the ordinary cases — a badge on every row
 * would carry no information. */
export function RunStatusBadge({ status }: RunStatusBadgeProps) {
  if (status !== 'error' && status !== 'stopped') return null

  return (
    <span className={`history-item__badge run-status-badge--${status}`}>
      {status === 'error' ? 'Failed' : 'Stopped'}
    </span>
  )
}
