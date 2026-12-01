import './RouteError.css'

/** errorElement for the router. Deliberately says nothing about the error itself: React Router's
 * default fallback printed the raw message and stack trace to whoever was looking. */
export function RouteError() {
  return (
    <div className="route-error" role="alert">
      <p>Something went wrong on this page.</p>
      <button type="button" onClick={() => window.location.reload()}>
        Reload
      </button>
    </div>
  )
}
