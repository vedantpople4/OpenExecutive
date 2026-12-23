import { useEffect } from 'react'

/** Names the tab, and is what a screen reader announces first after a navigation. */
export function useDocumentTitle(title: string) {
  useEffect(() => {
    document.title = `${title} - OpenExec`
  }, [title])
}
