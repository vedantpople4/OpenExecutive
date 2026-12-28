# OpenExec landing page

Static marketing site: `index.html` + `app.html` + `404.html` + `styles.css`, no build
step, no dependencies, no framework. It lives in this repo but deploys as its
**own** Vercel project, separate from `frontend/` (the actual Vite/React app)
and `backend/`. Nothing here imports from or builds against either.

## Local preview

```
cd landing
python3 -m http.server 8934
```

Open http://localhost:8934. Every CTA links to `/app.html` directly (not the
extensionless `/app`), specifically so this zero-setup server works without
any caveats. No clean-URL rewriting needed locally.

For the most production-accurate preview (real `vercel.json` header/redirect
behavior, `/app.html` canonicalizing to `/app` the way `cleanUrls` does in
prod), use `npx vercel dev` instead. Not required for day-to-day editing.

## Deploy to Vercel, first time (dashboard)

1. https://vercel.com/new → import this GitHub repo.
2. When it asks for **Root Directory**, set it to `landing`. This is the one
   setting that matters: it's what scopes the deploy to this folder instead
   of the whole monorepo.
3. **Framework Preset**: "Other". There's no build command. Vercel serves
   the static files as-is.
4. Deploy.

After the first import, every push to the project's production branch (set
in the Vercel project's Git settings, defaults to this repo's default
branch) redeploys automatically. Pushes to any other branch get their own
preview URL, which is useful for reviewing copy/design changes before they
go live.

## Deploy to Vercel, CLI alternative

```
npx vercel           # first run: links this folder to a Vercel project, deploys a preview
npx vercel --prod    # promotes the current state to production
```

Run these from inside `landing/`, not the repo root. The CLI treats
whatever directory you run it in as the project root.

## Before this goes live

- **`/app` is a placeholder page, not the real app.** Every CTA on the page
  (header, hero, closing section) links to `/app`, which resolves
  to `app.html`, a static "the live app is coming soon" page, not a redirect.
  Once the real app has a URL, either swap the three `/app` links for the
  real address, or turn `/app` back into a `redirects` rule in `vercel.json`
  pointing at it. That keeps it a one-line change instead of three again.
- **There's no pricing section.** There was no real pricing to put there, and
  a made-up number is worse than none. Add one when there's a real offer.

## If the address changes

Link previews and search engines need full URLs. Change
`https://open-executive.vercel.app` in `index.html`, `robots.txt` and
`sitemap.xml`.

## Files

| File | What it is |
|---|---|
| `index.html` | Full page markup: hero with a sample decision, how it works, the board, a sample deliberation, closing CTA |
| `app.html` | The "coming soon" page the CTAs open |
| `404.html` | The page for an unknown address. Its file paths start with `/`, because Vercel shows it at any depth |
| `styles.css` | All styling, for all pages |
| `favicon.svg` | The browser tab icon |
| `og-image.png` | The 1200x630 link preview image. It repeats the hero text, so replace it if that text changes |
| `fonts/` | Literata and Atkinson Hyperlegible Next, the app's fonts, with their licences |
| `robots.txt`, `sitemap.xml` | For search engines. The sitemap leaves out `app.html`, which is `noindex` |
| `vercel.json` | Redirects, baseline security headers, and a one-year cache for `fonts/`. If a font changes, give the file a new name |

## Keeping it the same as the app

The colours at the top of `styles.css` are copies of the app's, under the same
names: `:root` from `frontend/src/index.css`, the dark header and footer from
`frontend/src/features/sidebar/Sidebar.css`. This folder deploys alone, so it
cannot import them. `tests/test_landing_theme.py` fails when a copy differs, or
when a rule uses a colour that is not one of them. Change the app first, then
copy the value here.

The sample decision and reports are the app's sample data, from
`frontend/src/api/mock/decisions.ts`.
