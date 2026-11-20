# Mobile (iPhone) plan

Status: planned 2026-11-20, not started. Replaces the "phone access" sketch in CLAUDE.md (2026-11-13).

## Decisions (from the user)
- **iPhone.** Use Safari / a home-screen web app (PWA). No App Store app.
- **Anywhere, through Tailscale** (free Personal plan; non-commercial use). Nothing is opened to the internet.
- **The PC is usually on**, so the PC stays the server: the phone talks to SelfOrg running on the PC.
- **First features: tasks and flashcards.**

## How it fits together
```
iPhone (Safari / home-screen app)
   │  https://<pc-name>.<tailnet>.ts.net   (WireGuard-encrypted, only your tailnet's devices)
   ▼
Tailscale on the PC  ── `tailscale serve` terminates HTTPS with an automatic *.ts.net certificate
   │  http://127.0.0.1:<phone port>        (Tailscale Serve only proxies to 127.0.0.1)
   ▼
SelfOrg API (same process as the desktop app's) ── serves the built React app + the API
   ▼
core/ → the vault (the PC stays the only writer, so the phone can't cause sync conflicts)
```
- **Nothing listens on the LAN or the internet.** The API keeps binding 127.0.0.1 only. When Phone access is on,
  it also listens on a fixed local port (default 8765, in state) that `tailscale serve` forwards to.
  Not `tailscale funnel` (that would be public).
- **Why Tailscale even at home:** iPhone Safari only allows the microphone, camera capture and home-screen install
  with service workers on HTTPS. Tailscale gives a real certificate with no self-signed-cert pain.
- **The same React app.** Below ~700 px wide (or `?mobile=1`) it renders a phone shell: bottom tab bar,
  one column, bigger touch targets, bottom sheets instead of centered dialogs. `window.selforg` is missing in
  Safari, so desktop-only actions (open on the PC, print, pick a local file) hide themselves; file inputs upload.

## Security
- **Off by default.** Settings → General → Phone access: turn on, then pair.
- **Pairing:** Settings shows a QR code with a one-time code (expires in 5 minutes). The phone opens the URL,
  posts the code, and gets a long-lived **device token** (stored hashed in `~/.selforg/devices.json`, per PC,
  never in the vault). Settings lists devices (name, last seen) with **Remove**.
- **Device tokens are limited.** They can't call: `/shutdown`, `PUT /config`, `/skills/install`, `open-path`-like
  routes, or anything that takes a path on the PC (`/stocks/import`, `/calendar/feeds/import`, Learn file paths).
  Those get upload variants where the phone needs them. The desktop token stays all-access.
- **Defense in depth:** Tailscale already limits who can connect (your devices, WireGuard). The token limits what
  a connected device can do, and the phone-port listener can check the `Tailscale-User-Login` header that Serve adds.
- Note: `*.ts.net` certificates appear in public Certificate Transparency logs, so the PC's Tailscale name is
  public (not its address or anything on it). Name the PC something neutral if that matters.

## One-time setup (README will walk through it)
1. Install Tailscale on the PC and the iPhone; sign in to the same free account.
2. Admin console → DNS: turn on MagicDNS and **HTTPS Certificates**.
3. SelfOrg Settings → Phone access → On. It shows the `tailscale serve --bg 8765` command (or runs it if the
   `tailscale` CLI is found, after asking) and the QR code.
4. On the iPhone (Tailscale connected), scan the QR → Safari opens SelfOrg → Share → **Add to Home Screen**.

## Phases
### 1. Phone access + Tasks + Flashcards
- API: phone listener (fixed port, same app), pairing endpoints, device tokens with the deny list, device list.
- Settings: Phone access section (on/off, port, setup steps, QR, devices).
- Phone shell: bottom tabs **Today · Study · More**.
- **Today:** tasks with checklists. Tap the box to tick, swipe right to finish, swipe left to delete (Undo),
  tap a task to open its checklist, long-press to drag. ＋ adds a task (same `!high due:fri` tokens).
  A day strip to move between days. The next 7 days of events and due dates as an agenda list under the tasks.
- **Flashcards:** pick a deck → full-screen review: tap to flip, four big rating buttons (Again / Hard / Good /
  Easy, with the next date), swipe for next. Writes SM-2 review state to the deck JSON like the desktop.
- Playwright tests at an iPhone viewport (`devices["iPhone 15"]`) against the plain web build.

### 2. More of the app
Notes (browse, search, read, edit with a formatting bar above the keyboard), quick capture (＋ note or photo
into `Inbox/`), Ask chat, Grades (view, add a score), Learn path ticking.

### 3. Polish
- Home-screen app: manifest, icon, service worker. Offline: the app shell and the last-loaded tasks / agenda /
  due cards. Ticks and reviews made offline queue up and replay with the version check (409 → reload and ask).
- Web push for reminders (iOS 16.4+ allows it for home-screen apps). The desktop notifications stay as they are.
- Recording lectures from the phone (mic works over HTTPS).

## Open questions (decide when building)
- Where the phone listener's port lives (state.json, default 8765) and whether SelfOrg runs `tailscale serve` itself.
- Whether quick-capture photos go into `Inbox/attachments/` or next to the note.
