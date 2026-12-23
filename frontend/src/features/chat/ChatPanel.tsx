import { useRef, useState } from 'react'
import { BoardTable } from '../board/BoardTable'
import { MessageList } from './MessageList'
import { PromptInput } from './PromptInput'
import { ContinuationBanner } from './ContinuationBanner'
import { DecisionSummaryTab } from './DecisionSummaryTab'
import { EXAMPLE_PROMPTS } from './examplePrompts'
import { TAB_PANEL_ID, tabId } from './tabs'
import type { ChatTab } from './hooks/useChatTab'
import type { BoardDecisionCardData, TranscriptCard } from './chat.types'
import './ChatPanel.css'

interface ChatPanelProps {
  prompt: string | null
  cards: TranscriptCard[]
  isLoadingReplay?: boolean
  isErrorReplay?: boolean
  isStreaming: boolean
  isSubmitting: boolean
  /** A decision from history: there is nothing to type into, only somewhere to go next. */
  isPastDecision: boolean
  continuingFromPrompt?: string | null
  tab: ChatTab
  boardDecisionCard?: BoardDecisionCardData
  onSubmit: (prompt: string) => void
  onStop: () => void
  onNewDecision: () => void
  onContinueDecision: (sourceRunId: string, sourcePrompt: string) => void
  onCancelContinue: () => void
  onRetry?: () => void
}

/** Lays out the two states of the page: asking a question, and reading what the board made of
 * it. No fetching logic of its own. */
export function ChatPanel({
  prompt,
  cards,
  isLoadingReplay,
  isErrorReplay,
  isStreaming,
  isSubmitting,
  isPastDecision,
  continuingFromPrompt,
  tab,
  boardDecisionCard,
  onSubmit,
  onStop,
  onNewDecision,
  onContinueDecision,
  onCancelContinue,
  onRetry,
}: ChatPanelProps) {
  const [draft, setDraft] = useState('')
  const textareaRef = useRef<HTMLTextAreaElement>(null)
  const isAsking = !prompt && !isPastDecision
  const hasTabs = boardDecisionCard !== undefined

  function pickExample(example: string) {
    setDraft(example)
    textareaRef.current?.focus()
  }

  return (
    <div className={isAsking ? 'chat-panel chat-panel--asking paper' : 'chat-panel'}>
      {isAsking ? (
        <div className="chat-panel__intro">
          <h1>What should the board decide?</h1>
          <p>
            Each executive studies the question alone, then they argue it out over several rounds.
            You get a decision, who disagreed, and what to do next.
          </p>
        </div>
      ) : (
        <div
          className="chat-panel__reading"
          id={hasTabs ? TAB_PANEL_ID : undefined}
          role={hasTabs ? 'tabpanel' : undefined}
          aria-labelledby={hasTabs ? tabId(tab) : undefined}
        >
          {tab === 'summary' && boardDecisionCard ? (
            <DecisionSummaryTab card={boardDecisionCard} onContinueDecision={onContinueDecision} />
          ) : (
            <MessageList
              prompt={prompt}
              cards={cards}
              isLoadingReplay={isLoadingReplay}
              isErrorReplay={isErrorReplay}
              onContinueDecision={onContinueDecision}
              onRetry={onRetry}
              isStreaming={isStreaming}
              isPastDecision={isPastDecision}
            />
          )}
        </div>
      )}

      {continuingFromPrompt && (
        <ContinuationBanner parentPrompt={continuingFromPrompt} onCancel={onCancelContinue} />
      )}

      {/* At the same position in both states, so React keeps the textarea and with it the
          user's focus when a question is submitted. */}
      {isPastDecision ? (
        <div className="chat-panel__closed">
          <p>This is a past decision.</p>
          <button type="button" className="button" onClick={onNewDecision}>
            Ask a new question
          </button>
        </div>
      ) : (
        <PromptInput
          value={draft}
          onChange={setDraft}
          textareaRef={textareaRef}
          isStreaming={isStreaming}
          isSubmitting={isSubmitting}
          showParticipants={!isAsking}
          onSubmit={onSubmit}
          onStop={onStop}
        />
      )}

      {isAsking && (
        <>
          <BoardTable />
          <section className="chat-panel__examples" aria-labelledby="examples-heading">
            <h2 id="examples-heading">Questions to try</h2>
            <ul>
              {EXAMPLE_PROMPTS.map((example) => (
                <li key={example}>
                  <button type="button" onClick={() => pickExample(example)}>
                    {example}
                  </button>
                </li>
              ))}
            </ul>
          </section>
        </>
      )}
    </div>
  )
}
