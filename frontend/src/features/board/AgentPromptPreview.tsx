import { useAgentSystemPrompt } from './hooks/useAgentSystemPrompt'
import './AgentPromptPreview.css'

interface AgentPromptPreviewProps {
  agentName: string
}

export function AgentPromptPreview({ agentName }: AgentPromptPreviewProps) {
  const { data: prompt, isLoading, isError } = useAgentSystemPrompt(agentName)

  if (isError) {
    return (
      <p className="agent-prompt-preview" role="alert">
        Couldn't load this brief.
      </p>
    )
  }

  if (isLoading || !prompt) {
    return <p className="agent-prompt-preview">Loading brief…</p>
  }

  return <p className="agent-prompt-preview">{prompt.trim().replace(/\s*\n(?!\n)/g, ' ')}</p>
}
