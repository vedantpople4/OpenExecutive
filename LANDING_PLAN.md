# Landing page restyle: implementation plan

Goal: someone who goes from the landing page to the app should see one product. The app's green
and yellow theme is final, so the landing page moves to it and the app does not change.

Status: built and checked. Not committed or deployed (task 14).

## Scope

- `landing/index.html`, `landing/app.html` ("coming soon") and `landing/styles.css`, which both share.
- `landing/README.md`, and one new test, `tests/test_landing_theme.py`.
- Not in scope: `frontend/`, a real address for the app, a pricing section, deploying.

## Decisions

1. **Same colour names and values as the app.** Copied from `frontend/src/index.css`. The header and
   footer re-declare them for dark green, as `Sidebar.css` does, so text and focus rings adapt. Links there use the text
   colours and underline on hover: the app's `--accent-hover` is nearly invisible on dark green.
2. **A copy plus a test, not an import.** `landing/` deploys on its own and cannot reach `frontend/`.
   A pytest fails if the two differ. CI already runs `tests/`.
3. **Fonts served from `landing/fonts/`.** Literata for headlines and reading, Atkinson Hyperlegible
   Next for controls. No Google Fonts, so nothing is requested from another site.
4. **No JavaScript.** With a solid header, no fade-ins and no rotating "X is thinking",
   `script.js` has no job left.
5. **No phone menu.** Three links wrap under the logo. Today's menu cannot be opened by keyboard,
   and its hidden links still take focus.
6. **One sample decision throughout**, the hiring question in `frontend/src/api/mock/decisions.ts`,
   labelled "Sample decision". Nothing from `decisions/` or `board_report.md`, which may be real.
7. **One moving thing:** the highlighter sweeps across the decision once, and not at all under
   reduced motion.

## Copy changes

The rest of the wording stays.

| Now | Change to | Why |
|---|---|---|
| "Here's a real excerpt, not a mockup of the copy, the actual shape of a deliberation in progress." | "Every round streams as it happens. This is a sample, laid out as you would see it in the app." | It will be sample content |
| "Four rounds, no black box." | "Four steps, no black box." | The list shows four steps, not rounds |
| "See you soon" button on `app.html` | "Back to the home page" | Says where it goes |
| Small labels above headings ("AI boardroom", "The board"…) | Removed | Generic, and the headings already say it |

## Layout

```
┌ dark green header: OpenExec   Product  How it works  Live      [Start a deliberation] ┐
│ pale green                                                                            │
│  Watch your executive team            ┌ white sheet ───────────────────────┐          │
│  think it through, live.              │ Sample decision                    │          │
│  Submit a decision…                   │ Should we hire more engineers…?    │          │
│  [Start a deliberation] [See how]     │ ▓▓ highlighted decision ▓▓         │          │
│                                       │ Consensus          Dissent         │          │
│                                       └────────────────────────────────────┘          │
│ white   ┃ Submit your decision        (timeline line, four steps)                     │
│ white   CEO  Chief Executive     Why?          Strategy & the final call…             │
│ pale    report sheet: CFO ─ Alignment ▬▬▬▬ 82% ─ text, then a round 2 challenge       │
│ white   Bring a decision…                                  [Start a deliberation]     │
└ dark green footer ────────────────────────────────────────────────────────────────────┘
```

Content sits in the app's 62.5rem centred column: 2rem side margins, 1rem on phones.

## Tasks

Work in this order. Tasks 5 to 10 depend on 3 and 4.

- [x] **1. Commit the app alignment work on its own.** *Needs your yes.*
  - Files: the changed files in `frontend/src`.
  - Done when: `git status` lists only this plan.
- [x] **2. Take "before" screenshots.** Both pages at 320 and 1440 wide, served over HTTP.
  - Done when: four images are saved outside the repo.
- [x] **3. Colours, fonts and the sync test.**
  - Files: `landing/styles.css`, `landing/fonts/` (three latin `wght` woff2 files and their
    licences), both HTML heads, `tests/test_landing_theme.py`.
  - The test checks that every colour landing declares exists in the app with the same value: `:root`
    against `index.css`, header and footer against `Sidebar.css`. It fails if it finds no colours.
  - Done when: the test passes, and fails when one colour is changed on purpose.
- [x] **4. Shared base.** Column, 2.75rem-high buttons, focus rings, dark header and footer, wrapping
  links, a skip link and `<main>`. The header stays in view on wide screens only, because on a phone
  its two rows would cover the headings; `scroll-padding-top` matches its height.
  - Files: `landing/styles.css`, `landing/index.html`, `landing/app.html`.
  - Done when: every link in both headers is reachable by keyboard with a visible ring, at 320 too;
    links are at least 4.5:1 when hovered; each section link lands with its heading visible.
- [x] **5. Hero.** Text and a yellow "Start a deliberation" on the left, sample sheet on the right,
  stacked on phones.
  - Files: `landing/index.html`, `landing/styles.css`.
  - Done when: the button is on the first screen at 390×844, and the sheet's label, highlight and
    columns line up as they do in the app.
- [x] **6. How it works.** The four steps as an ordered list on the app's vertical line. No 01 to 04.
  - Files: `landing/index.html`, `landing/styles.css`.
  - Done when: step titles share one left edge at every width.
- [x] **7. The board.** Four ruled rows: name and role, italic question, what they weigh up. The
  questions are the app's: Why? How much? How to build it? Who to win? No checkboxes, since nothing
  here can be selected.
  - Files: `landing/index.html`, `landing/styles.css`.
  - Done when: name and question share a baseline, and rows stack cleanly at 320.
- [x] **8. Live section.** A report sheet with the CFO's report and one-line alignment bar, then the
  CTO disagreeing about the timebox in round 2.
  - Files: `landing/index.html`, `landing/styles.css`.
  - Done when: all text matches `decisions.ts`, and the bar's length matches its number.
- [x] **9. Closing call to action and footer.**
  - Files: `landing/index.html`, `landing/styles.css`.
  - Done when: both use the shared column and buttons.
- [x] **10. `app.html`.** Same header, footer and type, with its message on a white sheet. The
  rotating "CFO is thinking" pill goes.
  - Files: `landing/app.html`.
  - Done when: it has no styles of its own beyond the shared stylesheet, and "Back to site" works.
- [x] **11. Remove what is left over.** `script.js`, unused CSS, old blue and dark values (the
  `rgba()` ones too), small-capitals labels, pulsing circles, glowing borders, fade-ins.
  Then extend the test to fail on any hex, `rgb()` or `hsl()` value outside the two colour blocks.
  - Files: `landing/script.js`, `landing/styles.css`, both HTML files, `tests/test_landing_theme.py`.
  - Done when: the extended test passes; `landing/script.js` is gone; searching the HTML and CSS for
    `Geist`, `googleapis`, `uppercase`, `<script` and `script.js` finds nothing; and every CSS class
    is used in the HTML.
- [x] **12. Update `landing/README.md`.** It still says "dark-only" and lists `script.js`. Say where
  the colours come from and which test guards them.
  - Done when: its file table matches the folder.
- [x] **13. Check everything**, using the list below, then show it on localhost beside the app.
  - Done when: every item below passes.
- [ ] **14. Commit the landing page on its own.** *Only when you ask.*
  - Done when: the commit holds only `landing/`, the test and this plan.

## Checks for task 13

- Both pages at 320, 768, 1024, 1440 and 1920: shared left edges, nothing cut off, axe clean.
- Keyboard only, reduced motion, and 200% zoom.
- The fonts load, and the network log shows no other site.
- Every link works, including the section links and `/app.html`.
- Side by side with the app on port 5201: same greens, yellow, fonts, buttons and alignment bar.
- `pytest tests/ --ignore=tests/test_cli.py -q` and `ruff check openexec/ src/ tests/ backend/`,
  as CI runs them.

## Good to know

- **Pushing publishes.** Per `landing/README.md`, Vercel redeploys the live site from its production
  branch (`main` by default) and gives other branches a preview address. Pushing needs its own yes.
- **"Start a deliberation" still opens "coming soon"** until the app has a real address.
- **To undo:** revert the one landing commit. Nothing in the app depends on it.

## Where each promised point is covered

| Promised | Tasks |
|---|---|
| 1. The app's colours | 3, 4, 11 |
| 2. The app's fonts | 3 |
| 3. What makes the app recognisable | 5, 6, 7, 8 |
| 4. Remove generic touches | 11 |
| 5. Accessibility | 4, 5, 13 |
| 6. Keep the two in step | 3, 12 |
| `app.html` too | 4, 10 |
