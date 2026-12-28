// @vitest-environment jsdom
import { useState } from 'react'
import { expect, it } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import type { ChatTab } from './hooks/useChatTab'
import { TabSwitcher } from './TabSwitcher'

function Harness() {
  const [tab, setTab] = useState<ChatTab>('transcript')
  return <TabSwitcher tab={tab} onChange={setTab} />
}

it('moves between tabs with the arrow keys and keeps one tab stop', () => {
  render(<Harness />)
  const [first, second] = screen.getAllByRole('tab')
  first.focus()
  fireEvent.keyDown(first, { key: 'ArrowRight' })
  expect(second).toHaveFocus()
  expect(second).toHaveAttribute('aria-selected', 'true')
  expect(first).toHaveAttribute('tabindex', '-1')
})
