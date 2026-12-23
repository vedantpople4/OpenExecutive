import type { ReactNode } from 'react'
import type { BoardDecision } from '../../../api/types'
import { toTextList } from '../boardDecision'
import './BoardDecisionCard.css'

interface ParsedActionItem {
  action: string
  owner?: string
  timeframe?: string
}

/** Parses "[Action] | Owner: X | Timeframe: Y" into fields; falls back to the raw string. */
function parseActionItemString(raw: string): ParsedActionItem {
  const match = raw.match(/^\[(.+?)\]\s*(?:\|\s*Owner:\s*(.+?))?\s*(?:\|\s*Timeframe:\s*(.+))?$/)
  if (!match) return { action: raw }
  const [, action, owner, timeframe] = match
  return { action, owner, timeframe }
}

function List({ items }: { items: string[] }) {
  if (items.length === 0) return <p className="board-decision-card__empty">None recorded.</p>
  return (
    <ul>
      {items.map((item, i) => (
        <li key={i}>{item}</li>
      ))}
    </ul>
  )
}

interface BoardDecisionCardProps {
  boardDecision: BoardDecision
  /** Just decided, so the highlighter is drawn across it rather than already there. */
  isNew?: boolean
  children?: ReactNode
}

export function BoardDecisionCard({ boardDecision, isNew = false, children }: BoardDecisionCardProps) {
  const actionItems = toTextList(boardDecision.final_priority_actions).map(parseActionItemString)
  const contingencies = toTextList(boardDecision.contingencies)

  return (
    <section className="board-decision-card">
      <div className="board-decision-card__header">
        <h2>Board decision</h2>
        {boardDecision.status && <span className="board-decision-card__status">{boardDecision.status}</span>}
      </div>

      {boardDecision.summary && (
        <p className="board-decision-card__summary">
          <mark className={isNew ? 'is-new' : undefined}>{boardDecision.summary}</mark>
        </p>
      )}

      <div className="board-decision-card__grid">
        <section>
          <h3>Consensus</h3>
          <List items={toTextList(boardDecision.consensus_points)} />
        </section>
        <section>
          <h3>Dissent</h3>
          <List
            items={[
              ...toTextList(boardDecision.dissent_points),
              ...toTextList(boardDecision.dissenting_opinions),
            ]}
          />
        </section>
      </div>

      <section>
        <h3>Priority actions</h3>
        {actionItems.length === 0 ? (
          <p className="board-decision-card__empty">None recorded.</p>
        ) : (
          <table className="board-decision-card__actions">
            <thead>
              <tr>
                <th scope="col">Action</th>
                <th scope="col">Owner</th>
                <th scope="col">Timeframe</th>
              </tr>
            </thead>
            <tbody>
              {actionItems.map((item, i) => (
                <tr key={i}>
                  <td>{item.action}</td>
                  <td>{item.owner ?? 'Not set'}</td>
                  <td>{item.timeframe ?? 'Not set'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>

      {contingencies.length > 0 && (
        <section>
          <h3>Contingencies</h3>
          <List items={contingencies} />
        </section>
      )}

      {children}
    </section>
  )
}
