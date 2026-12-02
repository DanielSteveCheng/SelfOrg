# Hosted sync (Postgres): design for later

Status: **design only, not started** (2026-11-29). For now, SelfOrg syncs through any folder-sync service the
user picks on first start (OneDrive, Dropbox, Google Drive, iCloud Drive, Syncthing) or doesn't sync at all.
This document is for the day we want "sign in and your vault follows you" without a third-party sync app.

## Goals and non-goals

Goals:
- Someone without OneDrive/Dropbox can use SelfOrg on two computers (and later the phone) by signing in.
- **We can't read their data.** The server stores only encrypted data (end-to-end encryption).
- Works offline. The vault on each computer stays plain Markdown/JSON files, exactly as today; the
  server is just another place copies go.
- Folder sync keeps working for everyone who prefers it. Hosted sync is opt-in.

Non-goals:
- Server-side features that need to read content (search, Claude on the server, sharing with
  classmates). They conflict with end-to-end encryption; revisit separately.
- Real-time co-editing.

## Why not a shared database as the vault

The app's rule "plain files, never a shared database" stays. A Postgres database that *is* the vault would
mean:
- no offline use;
- no Obsidian;
- no "your data is just files";
- a rewrite of every store (`TaskStore`, `CalendarStore`, notes, study files).

Instead, Postgres holds **encrypted copies of files plus version metadata**, and a sync engine on each
computer mirrors the local vault to it.

## Architecture

```
  Computer A                                   Server                            Computer B
  vault/ (plain files)                         HTTPS API (TLS 1.2+)              vault/ (plain files)
     │                                            │                                 │
  core/cloud_sync.py ── encrypt ──► PUT /files/<id>  ─► Postgres (ciphertext,   ◄── GET /changes?since=…
     ▲  watches files, keeps a          version, hash, device)                      │ decrypt, write with
     │  local index (~/.selforg)                  │                                 │ files.atomic_write
```

- **Server:** a small HTTPS API in front of Postgres. Managed Postgres (Supabase, Neon, or RDS) or
  self-hosted. The API is the only thing that talks to the database; clients never get database
  credentials.
- **Client:** a new `core/cloud_sync.py`, run from `api/background.py` like the calendar sync. It:
  - watches the vault and keeps an index of what it last synced, per computer, in `~/.selforg/cloud_index.json`;
  - uploads changed files, already encrypted;
  - downloads other devices' changes and writes them with `files.atomic_write`;
  - when two devices edited the same file, keeps both versions as a conflict copy, the way folder sync does today.
- **Reserved names** (`.trash`, `_tasks`…) sync like any other file. Per-computer files (`~/.selforg/`) never sync.

### Tables (Postgres)

```sql
create table accounts (id uuid primary key, created timestamptz not null default now());
create table devices  (id uuid primary key, account uuid not null references accounts on delete cascade,
                       name text not null, token_hash bytea not null, last_seen timestamptz,
                       revoked boolean not null default false);
create table files    (account uuid not null references accounts on delete cascade,
                       id bytea not null,              -- HMAC of the path with a client-side key: the server never sees names
                       version bigint not null,        -- increases on every change (optimistic locking, 409 on mismatch)
                       ciphertext bytea not null,      -- the encrypted file (or a pointer to object storage if large)
                       size integer not null,
                       deleted boolean not null default false,
                       device uuid references devices,
                       changed timestamptz not null default now(),
                       primary key (account, id));
create index on files (account, changed);              -- GET /changes?since=
```

Large files (recordings, PDFs) go to object storage (S3/R2), encrypted the same way, with the row
holding the object key.

## Security

**Accounts and sign-in**
- Sign in with Google / Microsoft / Apple through OAuth 2.0 + PKCE in the system browser, never an
  embedded webview. The app opens a loopback redirect on 127.0.0.1, the way desktop apps do.
- No passwords stored by us.
- Each computer gets its own **device token**:
  - long, random, stored in the OS keychain (`core/keychain.py`);
  - only a hash is kept on the server;
  - revocable from any other device ("Signed-in computers" in Settings).
- The phone plan's limited device tokens (`docs/mobile-plan.md`) use the same table.

**Isolation between users: row-level security**
- Every table has `account`.
- RLS is enabled and forced:
  `alter table files enable row level security; alter table files force row level security;`
  with the policy `using (account = current_setting('app.account')::uuid)`.
- The API sets `app.account` per request, from the device token, inside a transaction (`set local`).
- The API connects as a role that isn't the table owner and has no `BYPASSRLS`. A bug in a query can
  then still only see that account's rows.
- Tests: one account must never read, list or overwrite another's rows (pytest against a real Postgres in CI).

**In transit**
- HTTPS only, TLS 1.2+, HSTS.
- The client accepts only the configured host (pinned in config, not from data).
- Requests carry the device token in a header, never in the URL (logs).

**At rest: end-to-end encryption**
- On sign-up, the client makes a random **vault key** (32 bytes).
- Files are encrypted on the computer with XChaCha20-Poly1305 (libsodium / PyNaCl), with a random
  nonce per version.
- The file id is an HMAC of the path, so names and folders aren't visible either.
- The vault key never leaves devices in the clear. It's wrapped (encrypted) with a key derived
  (Argon2id) from a **recovery phrase** shown once at sign-up, and stored on the server only in that
  wrapped form.
- A new computer:
  - signs in;
  - downloads the wrapped key;
  - asks for the recovery phrase, or approval from an already signed-in device (a short code, the
    key sent encrypted to the new device's public key);
  - keeps the unwrapped key in the OS keychain.
- **Losing every device and the recovery phrase means the data is gone.** Say so plainly at sign-up;
  this is what makes "we can't read it" true.
- What the server still sees: account email, number and sizes of files, change times, IP addresses.
  List these in PRIVACY.md.

**Operations**
- Backups:
  - managed Postgres point-in-time recovery, plus object-storage versioning;
  - backups hold only ciphertext;
  - "never permanently delete user data" maps to `deleted` rows kept 30 days, then purged.
- Rate limits per device, size caps per file and per account.
- Audit log of sign-ins and device changes, visible to the user.
- Secrets (database URL, OAuth client secrets) in the host's secret manager, never in the repo.

## Changes to SelfOrg's own rules

- **"Every network call is a GET."** Hosted sync needs `PUT`/`DELETE` to one host. Make it the single,
  named exception:
  - `net.py` gains `send(method, url, body)` that refuses any host but the configured sync host;
  - `tests/test_security.py` asserts nothing else uses it.
- **File grants, keychain, logs:** unchanged. Device tokens and the vault key go in the keychain; the
  log filter also masks the `Authorization` header.
- **Claude stays local.** Content is decrypted only on the user's computer; `claude -p` runs there as today.

## Privacy and liability

Running a server changes what SelfOrg is: today it's software on your computer; hosted sync makes it a
**service that stores other people's (encrypted) data.** Before launch:
- **Privacy policy and terms:**
  - what's stored, where (region), for how long;
  - who the processors are (database host, object storage, OAuth providers);
  - account deletion, which deletes everything within 30 days.
- **Student data:**
  - US students: FERPA applies to schools, not to apps students choose themselves, but schools may ask.
  - Under-13 users: COPPA means no accounts without consent, so set a minimum age of 13.
  - EU users: GDPR, which covers the data processing agreement with the host, export, deletion and
    breach notification within 72 hours.
- **Breach impact:**
  - with end-to-end encryption, a database leak exposes emails and metadata, not notes;
  - keep it that way, so no server feature should ever need plaintext.
- **Costs and abuse:**
  - storage and egress cost money per user;
  - decide on a free tier and quotas up front;
  - abuse means encrypted storage of anything, so handle it with quotas and ToS (content can't be scanned).
- **Responsibility:**
  - uptime and data loss become our problem;
  - publish a status page;
  - offer **export** (the vault is plain files on every device anyway).

## Phases

1. **Prototype:**
   - single region, Supabase Postgres + storage;
   - OAuth with Google;
   - E2E encryption;
   - tasks and notes only;
   - behind a setting.
2. **All vault files:**
   - recordings via object storage;
   - conflict copies;
   - the device list and revoke.
3. **Phone:** the mobile app talks to the same API (instead of, or as well as, the Tailscale-to-PC plan).
4. **Public:** privacy policy, terms, quotas, status page, support address.

## Open questions

- Hosted by us, or a "bring your own server" option (the same API in a Docker image)? BYO avoids
  most liability.
- Is Syncthing (already documented, free, no server) enough for most users? Measure before building this.
- Key recovery: is the recovery phrase plus device approval enough, or do users expect "forgot
  password" (impossible with true end-to-end encryption)?
