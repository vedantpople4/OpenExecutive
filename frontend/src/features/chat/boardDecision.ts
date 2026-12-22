import type { BoardDecision } from '../../api/types'

export const NO_BOARD_DECISION_MESSAGE = 'No board decision was recorded for this run.'

export function hasBoardDecision(decision: BoardDecision | null | undefined): boolean {
  return decision != null && Object.keys(decision).length > 0
}

/** The decision is written by an LLM, so a list can be missing, a lone string, or hold objects
 * whatever the BoardDecision type says. */
export function toTextList(value: unknown): string[] {
  if (value == null || value === '') return []
  const items: unknown[] = Array.isArray(value) ? value : [value]
  return items.map((item) => (typeof item === 'string' ? item : JSON.stringify(item)))
}
