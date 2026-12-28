import type { KeyboardEvent } from 'react'
import type { ChatTab } from './hooks/useChatTab'
import { TAB_PANEL_ID, tabId } from './tabs'
import './TabSwitcher.css'

interface TabSwitcherProps {
  tab: ChatTab
  onChange: (tab: ChatTab) => void
}

const TABS: { id: ChatTab; label: string }[] = [
  { id: 'transcript', label: 'Full discussion' },
  { id: 'summary', label: 'Decision only' },
]

export function TabSwitcher({ tab, onChange }: TabSwitcherProps) {
  // The arrow keys move between tabs and Tab leaves the set, which is what a screen reader
  // tells people to expect from role="tablist". With two tabs, either arrow is "the other one".
  function handleKeyDown(event: KeyboardEvent) {
    if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return
    event.preventDefault()
    const other: ChatTab = tab === 'transcript' ? 'summary' : 'transcript'
    onChange(other)
    document.getElementById(tabId(other))?.focus()
  }

  return (
    <div className="tab-switcher" role="tablist" aria-label="Decision view" onKeyDown={handleKeyDown}>
      {TABS.map(({ id, label }) => (
        <button
          key={id}
          id={tabId(id)}
          type="button"
          role="tab"
          aria-selected={tab === id}
          aria-controls={TAB_PANEL_ID}
          tabIndex={tab === id ? 0 : -1}
          className="tab-switcher__tab"
          data-label={label}
          onClick={() => onChange(id)}
        >
          {label}
        </button>
      ))}
    </div>
  )
}
