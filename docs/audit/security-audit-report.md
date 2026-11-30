# Security audit: what was done (report)

Date: 2026-11-29. Covers every item in [security-audit.md](security-audit.md): the three High items (done
during the codebase audit, rechecked here), the six Medium and seven Low items, and the privacy table.
Also covers the storage work you asked for alongside M2: choosing the vault folder on first start, and a
design for hosted sync. Nothing is committed.

## Evidence: the checks, run fresh at the end

| Check | Command | Result |
|---|---|---|
| Python tests | `.venv/Scripts/python -m pytest -q` | **210 passed** (19.8 s; 200 at the end of the codebase audit) |
| Python lint | `ruff check selforg tests skills scripts selforg_fakes` | **All checks passed** |
| No lint-silencing comments | `python scripts/check_no_lint_disable.py` | **No lint-silencing comments.** |
| Desktop types and lint | `npm run typecheck`, `eslint . --max-warnings 0` (in `npm test`) | exit 0; 0 errors, 0 warnings |
| Desktop UI tests | `npm test` | **31 passed** (1.8 min; 25 before). 6 of them are in the new `security.spec.ts` |
| npm advisories | `npm audit` | **found 0 vulnerabilities** |
| Electron | `npx electron --version` | **v45.5.0** |
| Hash-pinned install | `pip install --require-hashes -r requirements/app.lock --dry-run` | exit 0 (455 hashes in the lock) |
| Keychain backend | `keyring.get_keyring()` | `WinVaultKeyring` (Windows Credential Manager) |
| Real keychain untouched by tests | pytest uses an in-memory keychain (conftest); UI tests use a file in their temp home (`keychain.use_file()`) | checked: no SelfOrg entries were added by test runs |

Size of the change: `git diff --shortstat HEAD` gives 31 files changed, +597 / −105, plus 8 new files
(`PRIVACY.md`, `SetupView.tsx`, `security.spec.ts`, `hosted-sync-design.md`, `api/logs.py`,
`core/keychain.py`, `test_keychain.py`, `test_security.py`). These figures include the High fixes from
the codebase-audit session that touch the same files.

## Item by item

### High (done earlier; rechecked)
| # | Item | Status | Evidence |
|---|---|---|---|
| H1 | Study pages could take over the API | **Done** | Study pages get a signed address (`/study/page?path=…&sig=…`, HMAC with a per-run secret); only that route skips the token. KaTeX is pinned with SRI. UI test `H1: study pages never carry the API token`: the page URL has no `t=`, and it opens (200) without any token. |
| H2 | "Open file" could run programs | **Done** | `open-path` in `main.cjs` opens only documents, media and folders; anything else is shown in its folder. UI test `H2` stubs `shell` and checks a `.bat` is only *shown* while a `.pdf` is opened. |
| H3 | Electron 33 out of support | **Done** | Electron 45.5.0; `npm audit` clean. |

### Medium
| # | Item | Status | Evidence |
|---|---|---|---|
| M1 | Secrets in plain text | **Done** | New `core/keychain.py` (`get` / `put` via `keyring`; `~/.selforg/secrets.json` only where no keychain exists). The Canvas token (`canvas-token`) and the OpenAlex key (`openalex-key`) live there. Old plain-text copies move on first read, and the file is rewritten without them. `tests/test_keychain.py` (3 tests: migration, OpenAlex key, no-keychain fallback). |
| M2 | Secret calendar addresses sync with the vault | **Done** (keychain, per computer: your choice) | `core/calendar_sync.py`: each address is in the keychain as `calendar-url:<id>`, and `feeds.json` always saves `url: ""`. Old addresses move to the keychain on first read. The API never returns the address: `GET /calendar/feeds` has `needs_url` instead, and a new `PUT /calendar/feeds/{id}/url` sets it. The Feeds dialog shows **address needed on this computer** with **Paste address…** (`a`). Tests: `test_calendar_addresses_stay_out_of_the_vault` (not in the file, migration, another computer needs it, sync refuses without it); `test_feeds` (not in any response, set-url, bad link, unknown id); UI test `M2` (migration, paste, sync, then a scan of every file under `_calendar/` for the addresses: none). |
| M3 | Feed viewer allows downloads | **Done** | `session.fromPartition("feed").on("will-download", e => e.preventDefault())`. Webview navigations and redirects are limited to http(s) (`will-navigate` / `will-redirect`). UI test `M3` checks the listener is installed. |
| M4 | Installer and updates unsigned | **Skipped** (your choice) | Code signing costs money and needs the installer first. Still open in `docs/packaging-plan.md`, along with GitHub 2FA and a releases-only `GH_TOKEN`. |
| M5 | Dependencies not pinned | **Done** (earlier) | `requirements/app.lock` and `dev.lock` (pip-tools, `--require-hashes`); `package-lock.json`. `npm audit` is clean. `pip-audit` isn't installed yet: add it to the release script with the installer. |
| M6 | Prompt injection into Claude | **Done** | Tools-off is now a written rule in CLAUDE.md. `tests/test_security.py::test_M6_…` runs `claude.ask` with an injection in stdin and checks: `--tools ""`, no permission or allowed-tools flags, and an empty temp folder (no CLAUDE.md to read). README: Feed summaries come from the article's own text and can be wrong. |

### Low
| # | Item | Status | Evidence |
|---|---|---|---|
| L1 | Token in URLs and logs | **Done** | New `api/logs.py` masks `?t=` / `&t=` and `&sig=` in uvicorn's logs (installed in `__main__`). Study pages no longer carry the token at all (H1). `test_L1_tokens_never_reach_the_logs`. |
| L2 | Absolute-path routes | **Done** | File grants. Main approves the paths its pickers return and files dropped on the window, using a second secret (`SELFORG_GRANT_SECRET`) that the page never has. `ctx.granted(path)` guards these routes: calendar `.ics` import, syllabus, Fidelity CSV, Learn materials, export folder, and the new first-start vault folder. `test_L2_…` covers: refused without a grant; the page's token can't make a grant; a wrong secret can't either; the right one can; export to the engine's own default folder is allowed. UI test `L2` does the same from inside the real page (403, 403). |
| L3 | 3D map script without integrity | **Done** (earlier) | `graph3d.html`: `3d-force-graph@1.74.0` with `integrity="sha384-…"`. |
| L4 | CORS allows `Origin: null` | **Deferred to packaging** | The built page loads from `file://`, which sends `Origin: null`, so removing it now would break the app. It goes away when packaging switches to an `app://` scheme (noted in `docs/packaging-plan.md`). Harmless meanwhile: every route still needs the token. |
| L5 | Skill install deletes folders | **Done** (earlier) | `selforg --install-skills` sends an existing folder to the Recycle Bin first (`send2trash`). |
| L6 | Feed PDF downloads go to any address | **Done** | `net.get(url, public_only=True)` resolves the host and refuses anything that isn't a global address. Feed `pdf_text` uses it. `test_L6_…` checks 127.0.0.1, localhost, 192.168.x, 10.x and 169.254.169.254 are refused. |
| L7 | `--fake-network` ships in the product | **Done** | The fakes live in `selforg_fakes/` (not in the installed package). `--fake-network` in a copy without them exits with a clear message instead of failing. |

### Privacy table
**Done.** New [PRIVACY.md](../../PRIVACY.md), linked from the README. It lists every service, what it
receives and when; what stays on the computer; where secrets live (now including calendar addresses); and
that a synced vault is under the sync service's own terms.

## Storage (asked alongside M2)

You wanted SelfOrg usable without OneDrive, and you asked about a Postgres database. You chose "Both":
folder sync improvements now, and a written design for hosted Postgres later.

**Now: choose the vault folder on first start.**
- **First start on a new computer:**
  - a new `config.toml` has `vault = ""` (`config.vault_chosen`);
  - the engine creates nothing and runs no background work until a folder is chosen;
  - the app shows **Where should SelfOrg keep your notes?** (`SetupView.tsx`).
- **The choices it lists:** the sync folders it finds (OneDrive, Dropbox, Google Drive, iCloud Drive,
  Syncthing's `Sync`) plus Documents ("not synced"). A vault that's already there is marked **existing
  vault**. **Choose another folder…** (`o`) opens the folder picker, and the result is file-granted.
  Keys: arrows, Enter; or double-click.
- **After choosing:** `POST /setup/vault` writes the path, then `restartEngine()` makes main start a new
  engine on it and reload the page.
- **Existing installs are unaffected:** their config already names a vault. `--vault` / `SELFORG_VAULT`
  count as chosen.
- **Tests:**
  - `test_first_start_asks_where_the_vault_goes`: nothing created before choosing; the suggestions; the
    choice is saved; it only works once.
  - `test_first_start_folder_must_be_picked`: an unpicked folder gets 403.
  - UI test `storage: a new computer asks…`: the screen, `o`, the restart onto the picked folder, and
    the path in config.toml.
- **README:** the first start, a second computer, and a new "On several computers" section with
  **Syncthing** (free, no account, computer to computer). OneDrive-only wording was removed. Sync
  conflict copies are explained for every service.

**Later: [docs/hosted-sync-design.md](../hosted-sync-design.md)** (design only, no code):
- **Shape:** Postgres holds *encrypted copies* of vault files, and the vault itself stays plain files on
  each computer.
- **Accounts:** OAuth + PKCE in the system browser, and revocable per-device tokens kept in the keychain.
- **Isolation and transport:** forced row-level security per account, and TLS only.
- **Encryption:** end to end, with XChaCha20-Poly1305, HMAC'd file names, and a vault key wrapped by a
  recovery phrase.
- **Use:** works offline.
- **App rules:** the single, named exception to "GET only".
- **Obligations:** privacy and liability (FERPA, COPPA, GDPR, breach scope, costs, export) and phases.
- **Its main open question:** whether Syncthing already covers most people.

## Things for you to know

- **Your real calendar addresses move on the next start.**
  - Your vault's `_calendar/feeds.json` still has the secret Google link in plain text (it's been in
    OneDrive all along). The first time the new version runs, it moves the link into this computer's
    Credential Manager and blanks it in the file.
  - **On your laptop**, the calendar will then show **address needed on this computer**: click
    **Paste address…** once.
  - Optional: since that link has sat in OneDrive, you could reset it in Google Calendar (Settings →
    your calendar → **Reset** the secret address). Then paste the new one on each computer.
- **Engine restart.** Main can now restart the engine (`restart-engine`). Only the first-start screen
  uses it. Grants don't carry over to the new engine, which is intended.
- **`security-audit.md` can now be published:** CLAUDE.md said to keep it private until the High items
  were fixed, and they are. Whether to publish it is your call. This report describes fixes, not
  exploits.
- **Still open, outside this audit:**
  - M4 signing (skipped);
  - L4 (at packaging);
  - `pip-audit` in the release script;
  - two-way calendar sync with OAuth (the natural next step for calendars, as discussed).
