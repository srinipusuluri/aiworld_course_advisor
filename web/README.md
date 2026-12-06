# AIVU Course Advisor - web UI (Phase 5)

React 18+ / Vite / TypeScript (strict, no `any`) chat UI for the advisor API. No UI library; plain CSS. Markdown from the model is rendered with `marked` and sanitized with DOMPurify (http/https links only, `target=_blank rel="noopener noreferrer"`).

## Commands (from `ai-advisor/` via make, or `npm run ...` here)
| make | npm | what |
|---|---|---|
| `make web-dev` | `npm run dev` | dev server :5173; `/api/*` is proxied to `http://localhost:8000` (override with `VITE_PROXY_TARGET`) |
| `make web-build` | `npm run build && npm run build:widget` | static site in `dist/` plus `dist/widget.js` |
| `make web-test` | `typecheck`, `lint`, `test` (vitest), `test:e2e` (Playwright) | everything |
| - | `npm run mock` | mock API on :8787 implementing the contract (SSE, 429, 409, 413, 422, upload errors) |

`VITE_API_BASE` sets the API base at build time (default `/api`, i.e. same-origin reverse proxy, e.g. CloudFront behaviour `/api/*`). A `?api=https://...` query parameter overrides it at runtime (used by the widget).
If the API is on another origin, put the UI origin in the API's `ALLOWED_ORIGINS`.

## Layout
- `src/api/` `types.ts` (the contract, one file), `guards.ts` (runtime validation of `final`, graph, forget; throws `ContractError` with the field path), `sse.ts` (incremental parser), `client.ts` (fetch + ReadableStream; chat, upload, graph, forget), `errors.ts` (HTTP error bodies, Retry-After, friendly messages).
- `src/state/useAdvisor.ts` conversation state, abort/stop, cooldown after 429, forget-me, transcript per thread in localStorage (cleared by New chat / Forget me).
- `src/lib/` identity (localStorage UUIDs, consent, theme), markdown sanitizer, status labels and the 6 background chips.
- `src/components/` App, Composer, Message, Cards, PathPanel, GraphView (lazy chunk, plain SVG), ConfirmDialog (native `<dialog>`).
- `src/widget/widget.ts` embeddable launcher.
- `mock/server.mjs`, `e2e/` Playwright specs.

## Privacy behaviour
Anonymous `student_id`/`thread_id` (crypto.randomUUID) in localStorage. "New conversation" = new thread, same student. "Forget me" asks for confirmation, calls `DELETE /student/{id}`, and only on success clears local storage and starts a fresh identity. "Remember my profile" is off by default and sent as `consent_stored`. A privacy note is shown before paste/upload.

## Widget
```html
<script src="https://YOUR-HOST/widget.js" data-api-base="https://api.example.com"></script>
```
Optional attributes: `data-app-url` (default `index.html` next to `widget.js`), `data-label`, `data-position="left|right"`. A shadow-DOM launcher opens an iframe of the app (created on first open) so host-page CSS/JS cannot interfere. Deploy `dist/` as a whole.

## Tests
- `npm test`: 30 vitest tests (SSE parser incl. every split point and multibyte splits, payload guards, error handling, markdown sanitization, identity storage, widget).
- `npm run test:e2e`: builds the app against the mock API into `dist-e2e` and runs 18 Playwright tests in chromium (including axe-core WCAG A/AA checks with colour contrast in all 4 themes) (`npx playwright install chromium` once).
- `SHOTS=1 npx playwright test e2e/screenshots.spec.ts` regenerates `docs/*.png`; `REAL=1 npx playwright test e2e/real.spec.ts` is a manual smoke against `npm run dev` + the real API.

## Look and feel
Design tokens are copied from the AIVU portal: four themes (`light`, `dark`, `ocean`, `sunset`) switched with `data-theme` on `<html>`, persisted in localStorage key `aivu-theme`, default from `prefers-color-scheme`. The favicon/logo/avatar is `public/favicon.png`. Screenshots for every theme are in `docs/`.
