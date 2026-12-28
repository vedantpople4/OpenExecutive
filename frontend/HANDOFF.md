# OpenExec Frontend — Handoff

**Scope:** the actual product UI (`frontend/`) — the React app a user runs a
deliberation in. Not the CLI (`openexec/`, see root `HANDOFF.md`) and not the
marketing site (`landing/`, a separate static Vercel deploy, see
`landing/README.md`). This is the "main portal."

**Last verified:** 2026-11-30 on branch `auth-completion`. `tsc -b --noEmit`,
`oxlint` and `vite build` clean, `vitest run` 128/128 across 20 files, backend
`pytest` 93/93. Sign-in, the route guard, session expiry and sign-out were
also driven in a real browser against a real backend (see "Auth" below).

---

## Stack

React 19 + TypeScript, Vite 8, React Router 7 (data router, lazy-loaded
routes), TanStack Query 5 (server state/caching), Zustand 5 (two small client
stores, `useRunStore` and the auth session in `features/auth/authSession.ts`), `motion` (Motion One's React bindings) for animation,
`react-markdown` for report bodies, Vitest + Testing Library for tests,
oxlint for linting. No CSS framework — hand-written CSS per component,
colocated (`Foo.tsx` + `Foo.css`).

## Architecture

**Routes** (`src/routes/router.tsx`): `/` and `/chat/:runId` → `ChatPage`
(eager). `/compare` and `/compare/:oldId/:newId` → `ComparePage`, `/dashboard`
→ `RegisterDashboardPage` — both lazy-loaded (`lazyRoutes.tsx`) since they're
off the critical path. Every app route renders inside `AppShell` (sidebar +
top bar + outlet), which persists sidebar-collapsed state to
`localStorage`, and `AppShell` itself sits inside the `RequireSignedIn`
gate. `/login` sits outside the shell inside `RequireSignedOut`. A route
`errorElement` (`RouteError`) replaces a page that throws while keeping the
sidebar.

**Auth** (`src/features/auth/`, `src/routes/authGates.tsx`). Supabase does
email and password sign-in; the frontend never uses Supabase's data client.
- `authSession.ts` is the one auth store, a module singleton started from
  `main.tsx` before React mounts. That is what keeps it to one
  `onAuthStateChange` subscription and one `POST /auth/session` per token,
  even under StrictMode. State is a union: `restoring`, `signedIn{email}`,
  `signedOut{reason}`, `disabled`. `disabled` means mock mode and is the
  only place mock mode is decided.
- The token is exchanged once for the backend's HttpOnly cookie, and again
  on every `TOKEN_REFRESHED`, which keeps the 8 hour cookie fresh while a
  tab is open.
- The two gates own every auth redirect. `RequireSignedIn` sends a
  signed-out visitor to `/login` with the full original location in router
  state, and `RequireSignedOut` sends them back after sign-in, query string
  included. Neither redirects while `restoring`, so a reload never flashes
  the login form.
- A 401 from any query or mutation calls `authSession.expire()` and never
  navigates. Navigating while the store still says `signedIn` makes the two
  gates bounce the visitor back and forth forever. A 403 does not expire the
  session: the backend's only 403 is the Origin check.
- Password reset: the link comes back to the bare origin, and Supabase's
  `PASSWORD_RECOVERY` event sets `recovery` on the `signedIn` state.
  `RequireSignedIn` then shows `PasswordRecoveryPage` in place of the app until
  a password is saved. An expired link becomes `signedOut{linkFailed}`.
- `/account` changes the password and deletes the account. `deleteAccount()`
  shares `revoke()`'s sequence, with `DELETE /account` in place of
  `DELETE /auth/session`.
- The cookie holds the Supabase session ID, and the API looks for that row in
  `auth.sessions` on every signed-in request. Supabase deletes the rows at
  sign-out (every device), at a password change (every device but this one) and
  with the account, so a copied cookie gets a 401 at once. An open event stream
  stops within 30 seconds, and `useDeliberationStream` then finds the 401.
- Sign-out (`SignOutButton` in the sidebar, both widths) calls `revoke()`:
  `DELETE /auth/session` first, staying signed in with a visible error if
  that fails, then Supabase sign-out with a local fallback. It waits for any
  in-flight token exchange and ignores auth events while it runs, so a
  racing refresh cannot mint a new cookie.

**Feature folders** (`src/features/`): `chat` (the deliberation view —
document, timeline, prompt input, tabs), `board` (choosing who
takes part, shown on the new-question page), `sidebar` (decision history with
search + pagination), `compare` (diff two decisions), `dashboard`
(register-wide stats and charts). Each owns its components, hooks, and tests;
nothing reaches across feature folders except through `src/api` and
`src/stores`.

**API layer** (`src/api/`) — the one thing worth understanding before
touching anything else:
- `endpoints.ts` is the only import point for every feature hook. It
  dispatches to `endpoints.mock.ts` or `endpoints.real.ts` based on
  `USE_MOCK_API` (`client.ts`), and both implementations export identical
  signatures — nothing upstream knows or cares which one is live.
- `USE_MOCK_API` is true when `VITE_API_BASE_URL` is unset, **or** when
  `MODE === 'test'` (forces mocks in Vitest even if a `.env.local` sets the
  var — jsdom has no real `fetch`/`EventSource`).
- Local dev currently has `frontend/.env.local` → `VITE_API_BASE_URL=http://localhost:8000`,
  i.e. **pointed at a real backend by default**, not mocks. Delete/comment
  that line to fall back to the in-memory mock layer (`src/api/mock/*`),
  which is realistic enough to develop the entire UI offline (see
  `mock/runsRegistry.ts`, `mock/mockEventSource.ts` for a fake SSE stream).
- `types.ts` mirrors the Python domain model 1:1 (`AgentReport` fields trace
  to `openexec/agents/interface.py`, event shapes to `openexec/events.py`) —
  if the backend's JSON shape changes, this is where it breaks first.
- Backend route coverage is complete: all 12 FastAPI routes
  (`backend/app/routers/*`) have a corresponding frontend call —
  agents/teams/prompts, decision CRUD + stop, the SSE event stream, compare,
  and the dashboard summary. `/health` is the only route with no frontend
  caller (infra-only, used by the Docker healthcheck).

**State:** `useRunStore` (Zustand) holds the one piece of state multiple
features need to agree on (a streaming SSE handle and the active run's live
event list) — see `useDeliberationStream.ts`. Everything else is React Query
(server data) or local component state. No global app-wide store beyond that.

## What's built

Reconstructed from `git log -- frontend/` (39 frontend-scoped commits since
the template was scaffolded):

- **Core deliberation flow**: submit a prompt, stream the board's rounds live
  over SSE, stop a running deliberation, retry one that failed, replay a
  finished/stopped/failed decision from history — all rendered as distinct
  card types (`AgentSpeakingIndicator`, `AgentReportCard`,
  `BoardDecisionCard`, `ErrorCard`) keyed by agent name
  so a stream reconnect can't duplicate or misplace a card.
- **The document** (`MessageList.tsx`): a run is written from top to bottom
  while the board works. Once they decide, the decision moves to the top and is
  marked with a highlighter.
- **Timeline** (`Timeline.tsx`, logic in `stages.ts`): in the margin beside the
  document, across the top below 72rem. Live, it shows who is thinking or
  writing, the elapsed time, and each stage filling as reports arrive.
  Deliberation length is an estimate (usually five rounds, up to ten), so it
  stops at 95% until the stage really ends. Afterwards it is the contents list
  and fills in as you read.
- **History sidebar**: server-side paginated + searched decision list, badges
  for failed/stopped runs, delete, branch indicator for continued decisions.
- **Compare**: pick two decisions, see consensus/dissent diffs, per-agent
  score deltas, action-item and risk diffs.
- **Dashboard**: register-wide stat tiles, an activity-by-month chart, an
  agent-alignment chart, top risks.
- **Board table** (`features/board/BoardTable.tsx`): choose executives, toggle specialist "team mode" per CXO, preview an
  agent's system prompt before running.
- **Accessibility**: a running deliberation is narrated to screen readers
  (`af5ee76`), including the decision itself; the skip link, focus moves after
  navigation, arrow-key tabs and visible labels are covered by tests; collapsible sections point their toggle at the panel they
  control (`0dd3d62`), `MotionConfig reducedMotion="user"` respects OS
  preference globally (one provider, not a per-component check).
- **Motion**: the timeline filling, a pen caret where text is being written, and
  the highlighter swept across a new decision. All stop under reduced motion.
- **Deployment artifacts** (`293aa04`): Dockerfile, nginx config, an Oracle
  Cloud ARM runbook (`deploy/README.md`) — nginx serves the built SPA and
  proxies `/api` to FastAPI, Cloudflare does DNS/TLS, Supabase is Postgres.
  This is the actual prod deploy target for this app — separate from the
  landing page's Vercel deploy.

## Design system

Light work surface, deep green sidebar. Tokens live in `src/index.css`; the
sidebar re-declares the same names for its dark surface (`Sidebar.css`), so
components need no dark rules of their own. Text pairs meet WCAG AA, and
`--control-border` meets 3:1 for input edges. `--action-color` (saffron) is
kept for the button that starts something and the mark on what is in progress.

The question and the report sit on a white sheet (`.paper`) over a pale green
desk. `--marker` is the highlighter, a lighter companion to the saffron.

Controls use Atkinson Hyperlegible Next, drawn for low-vision readers; the
document uses Literata, made for long reading. Both are self-hosted via
`@fontsource-variable` so the app needs no outbound network inside the nginx
container. Progress uses Base UI (`@base-ui/react`), the unstyled primitives
shadcn/ui now defaults to; shadcn itself needs Tailwind, which this app does
not use.

The landing page still has the older dark palette, so the two no longer match.

## Test & quality state

```
tsc -b --noEmit        # clean
vitest run              # 198 passed, 30 test files
oxlint                  # clean
```

Auth tests mount the same route shape `router.tsx` uses, with the gates
included. An earlier version mounted `LoginPage` without its gate and would
have stayed green with the gate broken. `src/App.test.tsx` renders the real
`<App/>` and guards the 401 loop.

No `TODO`/`FIXME`/`XXX` markers anywhere in `frontend/src`.

## Known gaps — candidates for the next round of frontend work

Flagging what I found missing while reading the code, not prioritizing it —
that's your call:

- **Pre-auth decisions are invisible.** Rows created before auth carry
  `user_id = '__unmigrated__'` and belong to no account until they are
  backfilled to a real user.
- **A sign-out that cannot reach Supabase ends only this browser.** Supabase
  keeps the sessions. A copied cookie then works until it is 8 hours old, and
  another signed-in device continues with no limit.
- **Some sessions end in Supabase but keep their row.** Examples are its session
  limits (time-box, inactivity, one session for each user) and a reused refresh
  token. The browser cannot refresh, but the cookie works until it is 8 hours
  old.
- **Compare and Dashboard have not been redesigned.** They pick up the new
  colours and type but keep their old layout and small text.
- **`render`/CLI-only features have no UI equivalent** — e.g. the CLI's
  `demo` step-by-step narration mode. Not necessarily needed in the app, but
  worth a conscious call rather than an oversight.

## How to run

```bash
cd frontend
npm install
npm run dev          # http://localhost:5173, mocks unless .env.local points at a real backend
VITE_API_BASE_URL= VITE_MOCK_DELAY_MS=600 npm run dev   # mock runs at a readable pace
npm run typecheck
npm test
npm run lint
npm run build         # tsc -b && vite build -> dist/
```

To develop against the real backend: `cd .. && docker compose -f docker-compose.yml -f docker-compose.local.yml up -d --build`
(needs `DATABASE_URL` set — see root `.env.example`), then leave
`frontend/.env.local` as-is (`VITE_API_BASE_URL=http://localhost:8000`).
