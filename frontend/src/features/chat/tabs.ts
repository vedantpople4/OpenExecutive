import type { ChatTab } from './hooks/useChatTab'

/** Shared between the tabs and the panel they control, which live in different components. */
export const TAB_PANEL_ID = 'decision-panel'
export const tabId = (tab: ChatTab) => `decision-tab-${tab}`
