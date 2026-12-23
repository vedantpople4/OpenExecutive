import './ContinuationBanner.css'

interface ContinuationBannerProps {
  parentPrompt: string
  onCancel: () => void
}

/** Shown above PromptInput when the next submission will carry parentRunId — gives the user
 * visible context (and an escape hatch) for the branch they're about to create. */
export function ContinuationBanner({ parentPrompt, onCancel }: ContinuationBannerProps) {
  return (
    <div className="continuation-banner">
      <span>
        Building on <strong>{parentPrompt}</strong>
      </span>
      <button type="button" className="button" onClick={onCancel}>
        Start fresh instead
      </button>
    </div>
  )
}
