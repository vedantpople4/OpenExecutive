// @vitest-environment jsdom
import { expect, it } from 'vitest'
import { fireEvent, renderHook } from '@testing-library/react'
import { useFollowScroll } from './useFollowScroll'

it('stops only when the reader scrolls up, and resumes at the end', () => {
  const el = document.createElement('div')
  let height = 1000
  Object.defineProperties(el, { scrollHeight: { get: () => height }, clientHeight: { value: 500 } })
  const { result } = renderHook(() => useFollowScroll({ current: el }, true))
  const scrollTo = (top: number) => {
    el.scrollTop = top
    fireEvent.scroll(el)
    return result.current.current
  }

  expect(scrollTo(500)).toBe(true)
  height = 3000 // content races ahead of a smooth scroll still on its way down
  expect(scrollTo(700)).toBe(true)
  expect(scrollTo(600)).toBe(false)
  expect(scrollTo(900)).toBe(false)
  expect(scrollTo(2450)).toBe(true)
})
