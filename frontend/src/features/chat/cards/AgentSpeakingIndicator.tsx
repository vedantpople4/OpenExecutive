import { RoleBadge } from '../../../components/RoleBadge'
import { useRunStore } from '../../../stores/useRunStore'
import type { SpeakingEntry } from '../chat.types'
import { readableOutput } from '../readableOutput'
import './AgentSpeakingIndicator.css'

interface AgentSpeakingIndicatorProps {
  entry: SpeakingEntry
}

/**
 * Placeholder for an agent mid-response, showing what its model is writing. Gets *replaced* by
 * an AgentReportCard at the same list position once the matching report event arrives.
 *
 * Reads the live output from the store itself, so several updates a second re-render this row
 * and not the transcript around it.
 */
export function AgentSpeakingIndicator({ entry }: AgentSpeakingIndicatorProps) {
  const output = useRunStore((s) =>
    s.liveOutput?.agent_name === entry.agentName ? s.liveOutput : null,
  )
  const isWriting = output?.stage === 'writing'

  return (
    <div className="agent-speaking">
      <div className="agent-speaking__header">
        <RoleBadge name={entry.agentName} />
        {/* No dots: the beam travelling round the border (AgentSpeakingIndicator.css) is the
            activity signal now, and two of them competing read as noise. */}
        <span className="agent-speaking__label">
          {entry.agentName.toUpperCase()} is {isWriting ? 'writing' : 'thinking'}
        </span>
      </div>
      {output && (
        <div className="agent-speaking__output">
          <p>{isWriting ? readableOutput(output.text) : output.text}</p>
        </div>
      )}
    </div>
  )
}
