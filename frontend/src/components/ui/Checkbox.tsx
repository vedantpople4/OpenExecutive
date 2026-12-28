import type { InputHTMLAttributes } from 'react'
import './Checkbox.css'

type CheckboxProps = Omit<InputHTMLAttributes<HTMLInputElement>, 'type'>

/** Drop-in replacement for `<input type="checkbox">` styled to the app's palette instead of
 * the browser default. Still a real checkbox: keyboard, focus, and label-click all work
 * unchanged, only the visible box is custom (native input, visually hidden, sized to its sibling
 * via `.sr-only`-style absolute positioning). */
export function Checkbox(props: CheckboxProps) {
  return (
    <span className="checkbox">
      <input type="checkbox" {...props} />
      <span className="checkbox__box" aria-hidden="true">
        <svg width="12" height="10" viewBox="0 0 10 8" fill="none">
          <path
            d="M1 4l2.5 2.5L9 1"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      </span>
    </span>
  )
}
