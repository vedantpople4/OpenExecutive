import { AnimatePresence, motion } from 'motion/react'
import { HistoryItem } from './HistoryItem'
import type { DecisionSummary } from '../../api/types'
import './HistoryGroup.css'

interface HistoryGroupProps {
  label: string
  items: DecisionSummary[]
  activeRunId?: string
}

export function HistoryGroup({ label, items, activeRunId }: HistoryGroupProps) {
  return (
    <div className="history-group">
      {label && <h3 className="history-group__label">{label}</h3>}
      <div className="history-group__items">
        {/* initial={false}: the sidebar stays mounted across route navigation (it lives in
            AppShell, outside the Outlet), so this only ever remounts on a real page load --
            without it, every navigation between decisions would replay the whole list's
            entrance. layout so a deleted row's neighbors close the gap smoothly instead of
            jumping, matching MessageList's transform/opacity-only convention below. */}
        <AnimatePresence initial={false}>
          {items.map((item) => (
            <motion.div
              key={item.runId}
              layout
              initial={{ opacity: 0, y: -6 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0 }}
              transition={{ duration: 0.18, ease: 'easeOut' }}
            >
              <HistoryItem decision={item} isActive={item.runId === activeRunId} />
            </motion.div>
          ))}
        </AnimatePresence>
      </div>
    </div>
  )
}
