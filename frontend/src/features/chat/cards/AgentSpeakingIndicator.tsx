import { useRunStore } from '../../../stores/useRunStore'
import type { SpeakingEntry } from '../chat.types'
import { speakerName } from '../stages'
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
      <p className="agent-speaking__label">
        {speakerName(entry.agentName)} is {isWriting ? 'writing' : 'thinking'}
      </p>
      {output && (
        // Focusable so the arrow keys can scroll back through it.
        <div
          className="agent-speaking__output"
          tabIndex={0}
          role="group"
          aria-label={`What ${speakerName(entry.agentName)} is writing`}
        >
          <p>{isWriting ? readableOutput(output.text) : output.text}</p>
        </div>
      )}
    </div>
  )
}
