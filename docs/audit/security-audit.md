# Security and privacy audit (before 1.0)

> **Status (2026-11-29): done**, except M4 (signing; skipped by choice) and L4 (at packaging). What was changed,
> with evidence: [security-audit-report.md](security-audit-report.md).

Date: 2026-11-28. Scope: the desktop app as others would get it from an installer: Electron (`desktop/electron`),
the React page, the local Python API (`selforg/api`), core network code, skills, and what's stored where.
Read-only review; **nothing has been changed**.

> Keep this file out of the public repository until the High findings are fixed: it describes how to exploit them.

## Bottom line

- **No backdoors or telemetry.** I listed every outside address the code can contact (below). Each one is a
  feature the user turns on or uses. Nothing phones home, there's no analytics, and nothing uploads the vault.
  The API listens on `127.0.0.1` only, behind a random per-launch token.
- **The design is mostly sound.** Electron's isolation settings are on, the API checks its token on every route,
  vault paths can't escape the vault, Markdown never renders raw HTML, notification text can't inject commands,
  Claude runs with tools turned off, and nothing is ever permanently deleted.
- **But three High issues** together turn "some malicious text got into the app" into "it can read and change
  your whole vault, or run a program". Fix those before 1.0.

## How the app could be attacked

Things that put **someone else's content** in front of the app:
- subscribed calendars, imported `.ics` files, Canvas items;
- Feed articles: the web pages and PDFs shown in the app;
- PDFs, slides and docs you add as materials;
- shared notes;
- Claude's output (which can be steered by any of the above: prompt injection).

Other attackers:
- programs or web pages on the same computer;
- the supply chain: CDNs, npm and PyPI, the future update channel;
- anyone who gets a copy of your synced vault.

## Findings

### High

**H1. Study pages can take over the API.**
- **Where:** `study/StudyView.tsx:218`, `skills/cheatsheet/template.html:15-17`, `api.ts: pageUrl`.
- **The problem:** the study preview frame loads pages from the local API with
  `sandbox="allow-scripts allow-same-origin"`, and their URL carries the API token (`?t=…`). Any script in that
  page can read `location.search`, take the token, and call every API route: read, overwrite or delete notes,
  read files through the import routes, and run Claude jobs.
- **How a script gets in:** the cheat-sheet template loads KaTeX **from cdn.jsdelivr.net with no integrity
  hash**, so a compromised or hijacked CDN file runs with that token. (Card and sheet text itself is escaped
  correctly; I checked `build_deck.py`, `build_cheatsheet.py` and the template's `textContent`.)
- **Fix:**
  1. Ship KaTeX and fonts with the app (this also makes cheat sheets work offline), or at least add
     `integrity="sha384-…"`.
  2. Don't put the main token in page URLs. Give pages a short-lived token that only reads that one file, or
     serve study pages from a second port that has no API access.
  3. Drop `allow-same-origin` if the pages don't need it.

**H2. "Open file" can run programs.**
- **Where:** `electron/main.cjs:167`, `open-path`.
- **The problem:** `shell.openPath(p)` accepts **any path** from the page. On Windows that *runs* `.exe`, `.bat`,
  `.cmd`, `.lnk`, `.url`, `.hta`, `.js` and similar files. With H1, or any future script injection in the app
  page, this becomes code execution.
- **Fix:**
  - Only allow paths inside the vault (or the file the user just exported).
  - Refuse executable and shortcut extensions.
  - Or use `shell.showItemInFolder` for anything else.

**H3. Electron 33 no longer gets security fixes.**
- **Where:** `desktop/package.json` (33.4.11 installed).
- **The problem:** Electron patches only its three newest major versions, and 33 is long out of that window. Its
  Chromium has known, fixed-upstream holes. The Feed's `<webview>` now loads **arbitrary web pages**, which is
  exactly the case where browser bugs matter.
- **Fix:** move to a supported Electron before 1.0, and make "update Electron" part of each release (the
  auto-updater will deliver it).

### Medium

**M1. Secrets are stored in plain text.**
- **Where:** `~/.selforg/canvas.json` (Canvas token), `~/.selforg/feed.json` (OpenAlex key).
- **The problem:** the Canvas token has the full power of your Canvas account. Any program running as you, or
  any backup of your user folder, can read it.
- **Fix:** store secrets with Electron `safeStorage` (Windows DPAPI) or `keyring`. That's easiest once the
  per-computer settings are in one module (audit P3).

**M2. Secret calendar addresses sync with the vault.**
- **Where:** `<vault>/_calendar/feeds.json`.
- **The problem:** a Google or Outlook "secret iCal address" is a password: anyone with it can read your calendar
  (yours also contains your email address). It's synced to OneDrive and copied wherever the vault goes, including
  a shared or published sample vault.
- **Fix:** keep URLs per computer (like the Canvas token), with only the name, colour and id in the vault. A
  second computer asks for the URL once.

**M3. The Feed viewer allows downloads.**
- **Where:** `electron/main.cjs` (`will-attach-webview` / `did-attach-webview`).
- **Already good:** no preload, no Node, sandboxed, http(s) only, permission requests denied, pop-ups go to the
  browser.
- **The problem:** a page can still start **file downloads** (there's no `will-download` handler) and navigate
  to other schemes after loading.
- **Fix:** add `session.fromPartition("feed").on("will-download", e => e.preventDefault())` (or ask first), and a
  `will-navigate` check on the webview's contents.

**M4. The installer and updates are unsigned.**
- **Where:** `docs/packaging-plan.md`.
- **The problem:** without code signing, users can't tell a real installer from a modified one. Updates are then
  only as trustworthy as the GitHub account and token that publish them. (electron-updater checks a SHA-512, but
  from the same place it downloads from.)
- **Fix:**
  - Sign the installer (Azure Trusted Signing or a certificate).
  - Turn on 2FA for the GitHub account.
  - Scope `GH_TOKEN` to the releases repo only.

**M5. Dependencies aren't pinned.**
- **Where:** `pyproject.toml` (`>=` only), `desktop/package.json` (`^`).
- **The problem:** builds pull whatever is newest, which is the classic supply-chain opening.
- **Fix:** lock both with hashes for release builds, and run `npm audit` / `pip-audit` in the release script.
  (`npm audit` is clean today.)

**M6. Prompt injection into Claude.**
- **Where:** everything that feeds outside text to `claude -p`: Feed pages and PDFs, calendar text, materials,
  transcripts.
- **Already good:** Claude runs with **tools off** (`--tools ""`) in an empty temp folder. The results are shown
  for you to accept: schedule prompts, Organize, notes, and study guides (the old guide goes to the Trash).
- **The risk:** a page can still *steer* the text, e.g. a misleading summary, or a fake "found: exam tomorrow"
  prompt.
- **Fix:**
  - Keep tools off for these calls, always (write it into CLAUDE.md as a rule).
  - Keep the "ask before acting" pattern.
  - Say in the README that summaries come from the article's own text and can be wrong.

### Low

- **L1. The token in URLs and logs.** `/audio?…&t=` and study pages carry the token in the query string. With
  `SELFORG_API_DEBUG=1`, uvicorn's access log prints it. Strip `t=` from logged URLs (and see H1).
- **L2. Absolute-path routes.**
  - Importing an `.ics`, syllabus or Fidelity CSV reads any file you point at, and Export writes to any folder.
    That's fine, because only the token holder can call them.
  - For defence in depth, let the main process own those file pickers and hand the API a one-time handle instead
    of a raw path.
- **L3. The 3D map** loads `3d-force-graph` from jsdelivr with no integrity hash (`selforg/web/graph3d.html`), on
  its own small server whose token is in the URL. Bundle it or add `integrity`.
- **L4. CORS allows `Origin: null`** (`api/app.py: ALLOWED_ORIGINS`). That's harmless while the token is
  required, but it isn't needed once the app is packaged (`app://`). Tighten it at packaging time.
- **L5. Skill install deletes folders.** `skills.install()` deletes `~/.claude/skills/<name>` before copying, so
  a user's own skill with the same name is lost. Move it aside instead.
- **L6. Feed PDF downloads go to any address.** Summarize downloads the PDF URL an outside API returned. It's
  GET-only and the result only goes to Claude, but it could point at a LAN or `127.0.0.1` address. Allow public
  http(s) hosts only.
- **L7. The `--fake-network` switch ships in the product.** It's harmless (fake data), but test code ships with
  the installer (audit P6).

## What leaves your computer (privacy)

Put this in the README / a PRIVACY.md for users:

| Service | Sent | When |
|---|---|---|
| Anthropic, through your own Claude Code (`claude -p`) | the notes, transcripts, materials, article text and questions you use a Claude feature on | only when you press a Claude button (or the daily Feed labels: titles and abstracts) |
| ipapi.co | your IP address (to guess your city) | weather, only if no location is set |
| Open-Meteo | your city or coordinates | weather |
| RainViewer, Esri (arcgisonline) | map tiles around your location | radar, when shown |
| Yahoo Finance | your watchlist tickers | stocks |
| Your school's Canvas | your Canvas token | Canvas sync (if set up) |
| Google / Outlook | your secret calendar URLs | calendar sync |
| arXiv, Semantic Scholar, OpenAlex, Google News | your Feed keywords and Explore searches | Feed (if on) |
| Publisher websites | a normal page visit (IP, cookies in an isolated session) | when you open Full text or Summarize a page |
| jsdelivr, Google Fonts | your IP address | opening a cheat sheet or the 3D map |

Speech-to-text runs **locally** (Whisper), and recordings never leave the computer.

## Already done well (keep these)

- Electron: `contextIsolation`, `sandbox`, `nodeIntegration: false`; a small preload bridge (a few named functions, no raw IPC); navigation
  and new windows go to the system browser; a strict CSP on the app page.
- A random 192-bit token per launch, checked with `secrets.compare_digest` on every route; the API listens on
  127.0.0.1 only.
- Vault paths resolve and must stay inside the vault; reserved `.`/`_` names are refused.
- Markdown renders with `html: false`, and the note-preview frame can't run scripts.
- Notifications pass text through an environment variable plus XML escaping, so there's no shell injection.
- Claude runs with tools off, in a temp folder, with no session saved.
- Every outside call is a GET; outside data is read-only in the app.
- Deletes go to `.trash`, then the Recycle Bin.
- The Canvas token and OpenAlex key never go in the vault or in API responses (tests check this).

## Fix order

1. **H1 + H2** (a day's work): bundle KaTeX, scope page tokens, restrict `open-path`.
2. **H3**: upgrade Electron, then rerun the UI tests.
3. **M1 + M2** together, once per-computer settings live in one module.
4. **M3, M5**, then **M4** when the installer is built.
5. Publish the privacy table.
