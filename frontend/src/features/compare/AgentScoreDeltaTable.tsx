import { RoleBadge } from '../../components/RoleBadge'
import type { AgentScoreDelta } from '../../api/types'
import './AgentScoreDeltaTable.css'

interface AgentScoreDeltaTableProps {
  scores: AgentScoreDelta[]
}

function formatScore(score: number | null, noAnswer?: boolean): string {
  if (noAnswer) return 'No answer'
  return score === null ? 'None' : `${Math.round(score * 100)}%`
}

export function AgentScoreDeltaTable({ scores }: AgentScoreDeltaTableProps) {
  if (scores.length === 0) return <p className="agent-score-delta-table__empty">No alignment scores to compare.</p>

  return (
    <table className="agent-score-delta-table">
      <thead>
        <tr>
          <th>Agent</th>
          <th>Older</th>
          <th>Newer</th>
          <th>Delta</th>
        </tr>
      </thead>
      <tbody>
        {scores.map((score) => (
          <tr key={score.agent}>
            <td>
              <RoleBadge name={score.agent} />
            </td>
            <td>{formatScore(score.old, score.old_no_answer)}</td>
            <td>{formatScore(score.new, score.new_no_answer)}</td>
            <td
              className={
                score.delta === null
                  ? ''
                  : score.delta > 0
                    ? 'agent-score-delta-table__positive'
                    : score.delta < 0
                      ? 'agent-score-delta-table__negative'
                      : ''
              }
            >
              {score.delta === null ? 'None' : `${score.delta > 0 ? '+' : ''}${Math.round(score.delta * 100)}%`}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}
