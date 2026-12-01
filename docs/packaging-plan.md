# Packaging plan: a Windows installer with automatic updates

Status: planned 2026-11-20; **built 2026-12-01** (steps 1–4, 6–8 below), nothing published yet. Left: the
speech-to-text add-on installer (step 5), an app icon, and the first release. This is Phase 5 part 2 of
`docs/desktop-plan.md`.

**Decisions (2026-12-01):** releases are published on the main repo (`DanielSteveCheng/SelfOrg`, to be made
public), not a separate releases repo. The icon is yours to provide (`desktop/build/icon.png`, 256×256 or
larger; Electron's default until then). Python is 3.12.10 (3.12's last release with Windows binaries).

## Goal
Install SelfOrg from one `SelfOrg-Setup-x.y.z.exe`: no Git, no Python, no Node on the computer.
After that, it updates itself: it checks in the background, downloads a new version, and asks
"Restart to update". You publish a new version with one command. (Not a git-based check:
the user ruled that out. Updates come from published release files.)

## What's in the installer
```
SelfOrg/ (installed per user, %LOCALAPPDATA%\Programs\SelfOrg)
  SelfOrg.exe                  Electron
  resources/app.asar           electron/ + the built React app (dist/)
  resources/runtime/           a private Python: python.exe (embeddable 3.12) + site-packages
                               (selforg + fastapi, uvicorn, pillow, pypdf, python-pptx, python-docx,
                               icalendar, recurring-ical-events, tzdata, send2trash)
```
- **A private Python rather than PyInstaller** (the desktop plan first said PyInstaller). The embeddable
  Python runs `python -m selforg.api` exactly like development, with no hidden-import or freezing
  issues, and it has pip, which the speech-to-text add-on needs. `electron/main.cjs` already takes the
  Python path from one function: when `app.isPackaged`, use `resources/runtime/python.exe`.
- **Not included:** speech-to-text (the terminal app is gone: retired 2026-11-28). The NVIDIA libraries alone are about
  2 GB, which is too big for every install and update.
- Expected size: roughly 120–180 MB to install. Updates are smaller, because electron-updater
  downloads only the changed blocks.
- Unchanged: settings stay in `~/.selforg`, and the vault stays wherever the user chose on first
  start. Uninstalling never touches either.
- **As built:** `desktop/build/runtime/` (python.exe + `site-packages/`) and `desktop/build/engine/` (`selforg/`,
  `skills/`: the engine runs from source, found through the `python312._pth` file) ship as
  `resources/runtime` and `resources/engine`. The page loads from `app://selforg/` (not `file://`). Installer
  ≈147 MB (Electron ≈240 MB unpacked, the runtime 92 MB).

## Speech-to-text as an add-on
Settings → Notes → Recording: **Install speech-to-text**. It offers about 150 MB for CPU only, or
about 2.2 GB with NVIDIA GPU support. The bundled pip installs `faster-whisper` (and the `nvidia-*`
wheels) into `%LOCALAPPDATA%\SelfOrg\addons\`, which the engine adds to `sys.path`. App updates leave
it in place. `core/transcribe.available()` already detects whether it's there.

## Updates (electron-updater)
- **Where releases live:** the source repo is **private**, and electron-updater can only read a private
  repo's releases with a token inside the app (which would expose the source). So publish installers
  to a separate **public repo that holds only releases**, e.g. `SelfOrg-releases` (no code in it). It's free,
  and the app needs no token to check it.
  (Alternatives: make the main repo public, or host `latest.yml` and the installer anywhere static with
  the `generic` provider.)
- **In the app:**
  - Check 10 seconds after start-up and every 4 hours, and download in the background.
  - Then a toast: "SelfOrg x.y.z is ready" with **Restart now**; otherwise it installs on the next quit.
  - Settings → General gets an **About & updates** section: the version, **Check now**, what's new, and an
    "install updates automatically" switch.
  - Never during a recording: wait until it stops.
- **One copy at a time:** `app.requestSingleInstanceLock()`. A second launch focuses the open window,
  and the updater can't fight a running copy.

## Publishing a version
`npm run release` (in `desktop/`):
1. Bump the version in `desktop/package.json`; it's shown in Settings and used for the release.
2. `scripts/build-runtime.ps1`:
   - download the pinned embeddable Python, and check its checksum;
   - enable `site`, add pip;
   - `pip install --target runtime/site-packages` with the app's dependencies.
3. `vite build`.
4. `electron-builder --win nsis --publish always`, with `GH_TOKEN`, a token that can only write to the
   releases repo and stays on your PC only. It uploads the installer, `latest.yml` and the `.blockmap`
   to a new release.

Later, a GitHub Actions workflow can do the same on a `v*` tag.

## Code signing
- Not needed at first. An unsigned installer shows Windows SmartScreen's "Windows protected your PC"
  once (click **More info → Run anyway**), and updates still work.
- To remove the warning later: Azure Trusted Signing (about $10 a month) or a code-signing certificate.
  electron-builder signs during the build.

## Steps to build it
1. **Done.** ~~Split dependencies in `pyproject.toml`~~ **Done 2026-11-28:** the engine's dependencies are `[project]`,
   Textual is gone, and `requirements/app.lock` pins exact versions with hashes (install it into the runtime with
   `pip install --require-hashes --target …`). Electron is on 45.5.0 (supported).
2. **Done:** `scripts/build-runtime.ps1` (Python 3.12.10 embeddable, SHA-256 pinned; `npm run build:runtime`).
3. **Done:** `main.cjs`: the packaged paths, the single-instance lock, `app://`, and the updater (`update-*` IPC →
   `src/updates.ts` → a toast with **Restart now**, and Settings → General → About & updates).
4. **Done:** `electron-builder` config in `desktop/package.json` (`npm run dist`):
   - `appId` `com.selforg.app`, an icon;
   - NSIS per-user install, with Start menu and desktop shortcuts;
   - `extraResources: runtime/`;
   - `publish: { provider: github, owner, repo: "SelfOrg-releases" }`.
5. Settings: ~~About & updates~~ (done), and the speech-to-text add-on installer (**not started**; the
   runtime has no pip yet: add it then).
6. **Done (unpacked):** `npm run test:packaged` starts `release/win-unpacked` with no Python on PATH and checks
   `app://`, a task round trip and the version. Not yet: running the `.exe` installer itself in a throwaway
   Windows account or VM (it installs for the current user and adds shortcuts).
7. **Done:** README Install / Updating / Development.
8. **Done** (except M4): security items left for packaging (`docs/audit/security-audit-report.md`):
   - **L4:** serve the page from an `app://` scheme instead of `file://`, then drop `"null"` from
     `api/app.py: ALLOWED_ORIGINS`.
   - Run `npm audit` and `pip-audit -r requirements/app.lock` in the release script (fail the build on
     findings).
   - **M4** signing stays optional (see Code signing).

## Open questions
- The app icon (yours).
- electron-builder's own build tools have 6 moderate `npm audit` advisories (minimatch); npm's only fix
  downgrades electron-builder. They don't ship; the release gates on `npm audit --omit=dev`. Recheck on
  the next electron-builder release.
