# Privacy

SelfOrg runs on your computer. There's no SelfOrg account, no server, no analytics and no telemetry:
nothing reports back to anyone. Your notes, tasks and other data are plain files in your vault folder.

## What leaves your computer

Only these, and only for the features you use:

| Service | What it receives | When |
|---|---|---|
| Anthropic, through your own Claude Code (`claude -p`) | the notes, transcripts, materials, article text and questions you use a Claude feature on | when you press a Claude button; the Feed also sends article titles and abstracts once a day to tag them, if the Feed is on |
| ipapi.co | your IP address (to guess your city) | weather, only if you haven't set a location |
| Open-Meteo | your city or coordinates | weather |
| RainViewer, Esri | map tiles around your location | the radar, when it's shown |
| Yahoo Finance | your watchlist's ticker symbols | stocks |
| Your school's Canvas | your Canvas token | Canvas sync, if you set it up |
| Google / Outlook | your secret calendar addresses | calendar sync, if you subscribe to a calendar |
| arXiv, Semantic Scholar, OpenAlex, Google News | your Feed keywords and Explore searches | the Feed, if it's on |
| Publisher websites | an ordinary page visit (in a separate, isolated browsing session) | when you open Full text or Summarize a page in the Feed |
| jsdelivr (a code CDN) and Google Fonts | your IP address | opening a cheat sheet or the 3D map (the code it loads is pinned and checked) |

**Speech-to-text runs on your computer** (Whisper): recordings never leave it.

## What stays on this computer only

`~/.selforg/` holds this computer's settings, never synced:
- `config.toml`: your settings;
- `state.json`: window and view preferences;
- the Canvas address;
- the Feed's article cache.

**Passwords and keys** (the Canvas token, the OpenAlex key, your calendars' secret addresses) are in the operating system's keychain (Windows
Credential Manager), not in any file.

## Your vault

Your vault is a folder of plain files that you choose. If you put it in a synced folder (OneDrive, Dropbox,
Google Drive…), that service has a copy, under its own privacy terms. SelfOrg never uploads it itself.
