import type { AgentReport } from '../api/types'

/**
 * The alignment score that the agent gave, or null. An old decision can have an invented
 * score in a placeholder, or a value that is not between 0 and 1.
 */
export function realScore(report: AgentReport): number | null {
  const score = report.alignment_score
  return !report.is_fallback && typeof score === 'number' && score >= 0 && score <= 1 ? score : null
}
