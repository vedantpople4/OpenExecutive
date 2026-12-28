import { useId, useState } from 'react'
import { Checkbox } from '../../components/ui/Checkbox'
import { formatAgentName } from '../../lib/formatAgentName'
import { useRunStore } from '../../stores/useRunStore'
import type { CXOName } from '../../api/types'
import { AgentPromptPreview } from './AgentPromptPreview'
import { useAgentsMetadata } from './hooks/useAgentsMetadata'
import { useTeamStructure } from './hooks/useTeamStructure'
import './BoardTable.css'

const SEATS: CXOName[] = ['ceo', 'cfo', 'cto', 'cmo']

/** Who takes part in the next run. Each seat leads with the question that executive asks, since
 * that is what you are deciding to include or leave out. */
export function BoardTable() {
  const id = useId()
  const [openBrief, setOpenBrief] = useState<CXOName | null>(null)
  const selectedAgents = useRunStore((s) => s.selectedAgents)
  const toggleAgent = useRunStore((s) => s.toggleAgent)
  const teamModeEnabled = useRunStore((s) => s.teamModeEnabled)
  const toggleTeamMode = useRunStore((s) => s.toggleTeamMode)
  const { data: agents, isError: agentsError } = useAgentsMetadata()
  const { data: teams, isError: teamsError } = useTeamStructure()

  return (
    <fieldset className="board-table">
      <legend>Who's at the table</legend>

      <ul className="board-table__seats">
        {SEATS.map((name) => {
          const agent = agents?.find((a) => a.name === name)
          const seated = selectedAgents.includes(name)
          const briefOpen = openBrief === name
          return (
            <li key={name} className={`seat${seated ? '' : ' seat--empty'}`}>
              <label className="seat__label">
                <span id={`${id}-${name}-focus`} className="seat__question">
                  {agent?.focus ?? name.toUpperCase()}
                </span>
                <span className="seat__person">
                  {/* Named by the person, described by their question: read in visual order the
                      name would be "Why? CEO Chief Executive Officer". */}
                  <Checkbox
                    checked={seated}
                    onChange={() => toggleAgent(name)}
                    aria-labelledby={`${id}-${name}-role`}
                    aria-describedby={`${id}-${name}-focus`}
                  />
                  <span id={`${id}-${name}-role`}>
                    <strong>{name.toUpperCase()}</strong>
                    {agent && <span className="seat__role">{agent.role}</span>}
                  </span>
                </span>
              </label>
              <button
                type="button"
                className="seat__brief-toggle"
                aria-expanded={briefOpen}
                aria-controls={briefOpen ? `${id}-brief` : undefined}
                onClick={() => setOpenBrief(briefOpen ? null : name)}
              >
                {briefOpen ? 'Hide' : 'Read'} {name.toUpperCase()} brief
              </button>
              {teamModeEnabled && seated && teams && teams[name].length > 0 && (
                <ul className="seat__team" aria-label={`${name.toUpperCase()} specialists`}>
                  {teams[name].map((specialist) => (
                    <li key={specialist.name}>{formatAgentName(specialist.name)}</li>
                  ))}
                </ul>
              )}
              {briefOpen && (
                <div id={`${id}-brief`} className="seat__brief">
                  <AgentPromptPreview agentName={name} />
                </div>
              )}
            </li>
          )
        })}
      </ul>

      {(agentsError || teamsError) && (
        <p className="board-table__note" role="alert">
          Couldn't load details about the executives. You can still choose who takes part.
        </p>
      )}
      <p className="board-table__note board-table__note--warning" role="status">
        {selectedAgents.length > 0 &&
          !selectedAgents.includes('ceo') &&
          'Without the CEO, nobody pulls the discussion into a final decision.'}
      </p>

      <label className="board-table__teams">
        <Checkbox
          checked={teamModeEnabled}
          disabled={selectedAgents.length === 0}
          onChange={toggleTeamMode}
          aria-describedby={`${id}-teams`}
        />
        <span>
          Bring in specialist teams
          <span id={`${id}-teams`} className="board-table__hint">
            Each executive hears from their own specialists first. This takes longer.
          </span>
        </span>
      </label>
    </fieldset>
  )
}
