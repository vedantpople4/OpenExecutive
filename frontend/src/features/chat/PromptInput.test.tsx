// @vitest-environment jsdom
import { createRef } from 'react'
import { fireEvent, render, screen } from '@testing-library/react'
import { beforeEach, expect, it, vi } from 'vitest'
import { useRunStore } from '../../stores/useRunStore'
import { PromptInput } from './PromptInput'

const onSubmit = vi.fn()

beforeEach(() => {
  onSubmit.mockReset()
  useRunStore.setState({ selectedAgents: ['ceo'], teamModeEnabled: false })
})

function renderWith(value: string) {
  render(
    <PromptInput
      value={value}
      onChange={() => {}}
      textareaRef={createRef()}
      isStreaming={false}
      isSubmitting={false}
      showParticipants={false}
      onSubmit={onSubmit}
      onStop={() => {}}
    />,
  )
  fireEvent.keyDown(screen.getByRole('textbox'), { key: 'Enter' })
}

it('sends a question of the longest permitted length', () => {
  renderWith('a'.repeat(10_000))
  expect(onSubmit).toHaveBeenCalledOnce()
})

it('keeps a question that is too long, and says how much to remove', () => {
  renderWith('a'.repeat(10_002))

  expect(onSubmit).not.toHaveBeenCalled()
  expect(screen.getByRole('button', { name: 'Ask the board' })).toBeDisabled()
  expect(screen.getByRole('alert')).toHaveTextContent('Remove 2 characters.')
  expect(screen.getByRole('textbox')).toBeInvalid()
})
