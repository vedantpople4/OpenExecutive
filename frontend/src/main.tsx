import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import { App } from './App.tsx'
import { authSession } from './features/auth/authSession.ts'

// Outside React, before createRoot, so StrictMode's double-invoked effects cannot double the
// subscription: see authSession.ts's module doc.
authSession.start()

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
