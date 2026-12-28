import { useEffect, useId, type FormEvent, type KeyboardEvent, type RefObject } from 'react'
import { useRunStore } from '../../stores/useRunStore'
import './PromptInput.css'

interface PromptInputProps {
  value: string
  onChange: (value: string) => void
  textareaRef: RefObject<HTMLTextAreaElement | null>
  /** True once a run is actually streaming and can be aborted: shows Stop instead of Ask. */
  isStreaming: boolean
  isSubmitting: boolean
  /** Names who will take part, for when the board itself is not on screen. */
  showParticipants: boolean
  onSubmit: (prompt: string) => void
  onStop: () => void
}

const MAX_TEXTAREA_HEIGHT = 200
/** The server refuses more (backend/app/models/decisions.py). Not a maxLength attribute, which
 * would cut pasted text without telling anyone. */
const MAX_PROMPT_LENGTH = 10_000
const listFormat = new Intl.ListFormat('en', { type: 'conjunction' })

/** Grows the textarea to fit its content, up to a cap, then lets it scroll.
 *
 * Height has to be reset to 'auto' before reading scrollHeight -- otherwise the
 * previous (taller) inline height is still applied and scrollHeight can never
 * report a smaller value, so the box grows but never shrinks back. */
function useAutoGrow(ref: RefObject<HTMLTextAreaElement | null>, value: string) {
  useEffect(() => {
    const el = ref.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${Math.min(el.scrollHeight, MAX_TEXTAREA_HEIGHT)}px`
    el.style.overflowY = el.scrollHeight > MAX_TEXTAREA_HEIGHT ? 'auto' : 'hidden'
  }, [ref, value])
}

export function PromptInput({
  value,
  onChange,
  textareaRef,
  isStreaming,
  isSubmitting,
  showParticipants,
  onSubmit,
  onStop,
}: PromptInputProps) {
  const id = useId()
  const selectedAgents = useRunStore((s) => s.selectedAgents)
  const teamModeEnabled = useRunStore((s) => s.teamModeEnabled)
  const excess = value.trim().length - MAX_PROMPT_LENGTH
  const isTooLong = excess > 0
  useAutoGrow(textareaRef, value)

  function submit() {
    if (isStreaming || isSubmitting || selectedAgents.length === 0 || isTooLong) return
    const trimmed = value.trim()
    if (!trimmed) {
      textareaRef.current?.focus()
      return
    }
    onSubmit(trimmed)
    onChange('')
  }

  function handleSubmit(event: FormEvent) {
    event.preventDefault()
    submit()
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    // isComposing: Enter also confirms a word in Japanese, Chinese and Korean input.
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault()
      submit()
    }
  }

  return (
    <form className="prompt-input" onSubmit={handleSubmit}>
      <label className="prompt-input__label" htmlFor={`${id}-question`}>
        {isStreaming ? 'Your next question' : 'Your question'}
      </label>
      <div className="prompt-input__box">
        {/* Never disabled: disabling it on submit throws keyboard focus back to the top of the
            page, and a run takes long enough to draft the next question. */}
        <textarea
          id={`${id}-question`}
          ref={textareaRef}
          className="prompt-input__textarea"
          aria-describedby={`${id}-hint`}
          aria-invalid={isTooLong || undefined}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          onKeyDown={handleKeyDown}
          rows={1}
        />
        {/* One button in one place, so it does not move out from under the cursor mid-run. */}
        {isStreaming ? (
          <button type="button" className="button prompt-input__stop" onClick={onStop}>
            Stop the deliberation
          </button>
        ) : (
          <button
            type="submit"
            className="button button--action"
            disabled={isSubmitting || selectedAgents.length === 0 || isTooLong}
          >
            {isSubmitting ? 'Sending…' : 'Ask the board'}
          </button>
        )}
      </div>
      <p id={`${id}-hint`} className="prompt-input__hint">
        {selectedAgents.length === 0 ? (
          <span className="prompt-input__problem">Choose at least one executive to take part.</span>
        ) : isTooLong ? (
          <span className="prompt-input__problem" role="alert">
            Your question is too long. Remove {excess.toLocaleString('en')}{' '}
            {excess === 1 ? 'character' : 'characters'}.
          </span>
        ) : isStreaming ? (
          'You can send this once the board has finished.'
        ) : (
          <>
            {showParticipants &&
              `Going to the ${listFormat.format(selectedAgents.map((a) => a.toUpperCase()))}${
                teamModeEnabled ? ' and their specialists' : ''
              }. `}
            Press Enter to send, or Shift and Enter for a new line.
          </>
        )}
      </p>
    </form>
  )
}
