import type { BoardDecision } from '../../api/types'

export const NO_BOARD_DECISION_MESSAGE =
  'The board did not record a decision for this question. Read the discussion above.'

export function hasBoardDecision(decision: BoardDecision | null | undefined): boolean {
  return decision != null && Object.keys(decision).length > 0
}

/** Reports and decisions are written by an LLM, so a list can be missing, a lone string, or hold objects
 * whatever their types say. */
export function toTextList(value: unknown): string[] {
  if (value == null || value === '') return []
  const items: unknown[] = Array.isArray(value) ? value : [value]
  return items.map((item) => (typeof item === 'string' ? item : JSON.stringify(item)))
}
