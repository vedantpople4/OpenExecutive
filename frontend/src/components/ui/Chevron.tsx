import './Chevron.css'

/** Drawn rather than typed: a "▸" character is read aloud as part of the button's name. */
export function Chevron({ open }: { open: boolean }) {
  return (
    <svg
      className={`chevron${open ? ' chevron--open' : ''}`}
      width="12"
      height="12"
      viewBox="0 0 12 12"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      aria-hidden="true"
    >
      <path d="M4 1.5L8.5 6 4 10.5" />
    </svg>
  )
}
