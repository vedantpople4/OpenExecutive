import { useEffect, useRef, type RefObject } from 'react'

/**
 * Whether the reader is following along at the end of a growing scroll area.
 *
 * Distance from the end alone cannot say: while a smooth scroll is catching up with new content
 * the view is legitimately far from it. So only moving up counts as leaving, and coming back to
 * the end counts as returning.
 */
export function useFollowScroll(
  containerRef: RefObject<HTMLElement | null>,
  isMounted: boolean,
  nearEndPx = 120,
): RefObject<boolean> {
  const isFollowing = useRef(true)

  useEffect(() => {
    const container = containerRef.current
    if (!container) return
    let lastTop = container.scrollTop
    function handleScroll() {
      if (!container) return
      const { scrollTop, scrollHeight, clientHeight } = container
      if (scrollHeight - scrollTop - clientHeight < nearEndPx) isFollowing.current = true
      else if (scrollTop < lastTop) isFollowing.current = false
      lastTop = scrollTop
    }
    container.addEventListener('scroll', handleScroll, { passive: true })
    return () => container.removeEventListener('scroll', handleScroll)
  }, [containerRef, isMounted, nearEndPx])

  return isFollowing
}
