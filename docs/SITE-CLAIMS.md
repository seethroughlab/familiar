# Site claims ledger

Every claim `site/` makes, what it was checked against, and when. ADR-0055 point 2 requires this;
it exists because the first audit was ad-hoc greps in a conversation and passed a false claim.

**How a claim is resolved.** In order, first source that answers wins:

1. **`docs/WEB-PARITY.md`** — the per-surface row (Web / Mac / iPhone). Default for anything a user
   does in a client.
2. **The browser-only tag list** in that file — an API tag outside `VENDORED_TAGS`
   (`backend/scripts/lint_openapi.py`) cannot be reached natively, whatever else is true.
3. **The "Retired, and deliberately not coming back" table** — anything there is a claim the site
   may never make again.
4. **Reachability** — route mounted in `main.py` → a wrapper in `api/` → a UI caller that is itself
   reachable. Existence at one layer proves nothing. `LIBRARY_ITEMS` and `BROWSER_ROUTES` in
   `packages/frontend/src/routes.ts` decide whether a web surface is reachable at all.
5. **Backend** — for server-only claims with no UI.

**Verdicts.** `true` · `false` · `misdescribed` (the capability exists, the sentence does not
describe it) · `browser-only` (real, but not on a surface the site promotes) · `unverifiable`
(outside this repository).

Last full sweep: **2026-08-15**, after the page was rebuilt around the install→listen journey.

## Why the previous audit missed things

Recorded so the method is not quietly reverted. The check that passed "Music videos — attach video
files to tracks" was `grep -rl "video"`, which returned `routes/videos.py` and `services/video.py`.
A filename is not a feature. Four other failures compounded it: `WEB-PARITY.md` was never opened;
the wrong surface was audited (the site promises native apps, and `videos` is browser-only by
construction); the topic was matched rather than the assertion; and nothing was written down, so
"broadly sound" was generalised from a handful of positives.

## Feature blocks — `index.html`

| Claim | Verdict | Evidence |
|---|---|---|
| Make a playlist from a track, album, artist or selection, scored from how it sounds | true | `POST /api/v1/playlists/generate`, `routes/playlists/generate.py:84`. Seed is closed to those four forms (ADR-0048 point 2) |
| …no prompt, no model, no API key | true | ADR-0048 point 1: no English sentence is constructed in any client |
| **Surface caveat — deliberately not on the page** | **web-only today** | `playlists_generate` is tagged `playlists`, so it IS in the generated Swift client — and **nothing calls it**. Web callers: `ArtistDetail.tsx:855`, `FullPlayer.tsx:514`, +2. Jeff's call to state the capability without naming a surface; the native work is the agreed next task. **Revisit this row first if that slips.** |
| Real apps: background audio, lock-screen, offline downloads, CarPlay, radio | true | `WEB-PARITY.md:45` offline downloads ✅ all three; `:47` CarPlay iPhone ✅; `:42` Radio ✅ all three (ADR-0040) |
| A map of the library laid out by how things sound | true | Native `MusicMapView.swift`, `MusicMapStore.swift`; `WEB-PARITY.md:35` Mac ✅ |
| MCP, 36 tools, searching the audio not the tags | true | 34 `MUSIC_TOOLS` + `list_players` + `now_playing`; `semantic_search` handler `llm/handlers/search.py:102` |
| The two prompt→filter examples | true | Both map to real feature columns in `ANALYSIS_FEATURE_COLUMNS` |
| Familiar holds no API key, calls no model | true | ADR-0048; ADR-0043 |
| Scans, resolves artists and albums, fetches artwork, analyses | true | ADR-0052 (canonical albums), artist resolver, `services/artwork.py` |
| Fixes stick — a re-scan will not undo them | true | ADR-0051, "edited metadata outranks file tags" |
| Files are never moved or rewritten | true | scanner reads only; writes go to `metadata_overrides`, not to files |
| The browser is for setup, not listening | true | ADR-0050 points 1–3 |

## Also included — `index.html`

| Claim | Verdict | Evidence |
|---|---|---|
| Discover — new releases from artists in your library | true | `WEB-PARITY.md:36` all three ✅; native renders `/embed` in a `WKWebView` |
| Smart playlists — rules over tags, features, history | true | `WEB-PARITY.md:33` Web ✅ Mac ✅ iPhone ❌ |
| Find similar | true | Native `DownloadControls.swift:168` "Play similar"; web `useTrackDiscovery.tsx` |
| Musical features — BPM, key, energy, danceability, acousticness | true | All in `ANALYSIS_FEATURE_COLUMNS`, `db/models/tracks.py` |
| ~~Community cache~~ | **removed 2026-11-02** | ADR-0159 removed the cache with the Clapback commons; `e2e/pages.spec.ts` checks no page mentions it |
| Web app for setup | true | ADR-0050 point 3 |

## Install and remote access — `index.html`

Added 2026-08-29 with ADR-0095 and ADR-0096; the install rows revised 2026-10-02 with ADR-0143. ADR-0095 point 8 draws the line these rows sit on:
**the platform support table is a claim; the instructions are not.** A procedure is checked by
running it, which this ledger does not model — what it carries is the assertion that Familiar
installs on a given platform.

| Claim | Verdict | Evidence |
|---|---|---|
| ~~Installs on macOS~~ (with Docker) | **moved off the page 2026-10-02** | ADR-0143 point 3: the Mac path is Familiar Server. Docker on a Mac is still true (`docker/start.sh:86` detects `Darwin`) and lives in `docs/INSTALLATION.md` and `docs/MACOS_BEGINNER.md` |
| Installs on a Mac with no Docker and no terminal (Familiar Server) | true | **Run 2026-10-02** on Jeff's Mac: `v0.2.0-beta10` from the `.dmg`, healthy on a 27k-file SMB library, then updated itself to beta11 and beta12. Every step on the panel is a menu item in `FamiliarServerApp.swift`. Apple Silicon and macOS 14: `lipo -archs` gives `arm64` only, `LSMinimumSystemVersion` is `14.0`. **Not yet run on any other Mac** |
| Every install path ends signed in | partly run | Mac: **Open Admin** opens the admin with `#token=` (`ServerController.openAdmin`), run 2026-10-02. Linux: `docker logs familiar-api 2>&1 \| grep '#token='` is run on the real image by CI's macOS Compose Integration step "A new server starts with a token" (ADR-0141). **Not run:** Synology's log path (taken from `INSTALLATION.md`'s "Container Manager → Container → familiar-api → Log"), OpenMediaVault's, and Windows' `Select-String` |
| Analysis takes days rather than hours on a large library, and pauses on a Mac on battery | true | 2026-10-02 on Familiar Server, one worker (ADR-0138 point 4): minutes per track. Pausing: `Background work paused: On battery` in `server.log`. Replaced "roughly 1 second per track … ~6 hours", which was measured nowhere |
| faq: hardware, analysis time, away from home, the iOS app, local features | **corrected 2026-10-02** | Brought into line with ADR-0143's install section: no "1 second per track"; "Listening away from home" links `#remote`, not `#install`; "Mood Grid" and "3D Explorer" removed (gone with the library browsers, ADR-0050/0057; only comments mention them in `packages/frontend/src`); the first-launch "asks for your server's address" sentence replaced, since a new server needs pairing (ADR-0134, ADR-0141). Guarded by `toggle.spec.ts` "the FAQ says what the install section says" |
| Opening the player from Familiar Server connects it ("Open in Familiar") | true by the code; **not yet run end to end** | `ServerController.openInFamiliar` opens a `familiar://pair` link for `127.0.0.1:4400` with the token (ADR-0134 point 5), or the App Store if no player answers; shown only when the server chosen is the Mac. **Pairing a player with a server on another machine is deliberately not on the page** until run end to end (ADR-0143 point 8) |
| Installs on Linux, and on OpenMediaVault | true | `docker-compose.prod.yml` needs only `./init-pgvector.sql` locally, and every other variable has a default — `MUSIC_LIBRARY_PATH` falls back to `/data/music`. OMV walkthrough at `INSTALLATION.md:72` |
| Installs on Synology via Container Manager | true | `INSTALLATION.md:241`, DSM 7.2+, with the compose file to paste and a supported-model list. **Not run by anyone here**; the claim rests on the guide, which is specific enough to be checkable |
| Installs on Windows | true | **Run end to end on Windows 11 Pro, 2026-08-30.** The panel's three commands verbatim: `compose-exit=0`, all three containers healthy, `/api/v1/health` and the UI both **HTTP 200**, and `docker exec familiar-api ls /music` listing the real contents of `C:\Users\jeff\Music`. The bind mount — the failure this platform was most likely to have — works |
| `./start.sh` builds the image locally | **false — corrected on the page** | It does not build. `start.sh:84` runs `docker compose -f docker-compose.prod.yml`, which pulls `ghcr.io/seethroughlab/familiar:latest`, and there is no `--build` anywhere in the script. The "Build from source" block now shows an explicit `compose build` and says what `start.sh` actually does |
| Windows needs `docker-compose.desktop.yml` | true | That file only swaps `journald` for `json-file`, and journald is Linux-only. Docker Desktop runs a Linux VM on macOS and Windows alike, so the override applies to both. It was `docker-compose.macos.yml` until 2026-08-29; the rename is why the Windows panel no longer has to explain itself |
| ~~Familiar has no login~~ | **removed 2026-10-03 (ADR-0145)** | False for every server set up since ADR-0141, which starts with a token. Replaced by the row below |
| Sign-in covers the library and the music; a speaker gets an expiring link; the server speaks plain HTTP; before 0.2.0-beta25 the music needs no sign-in, and before October 2026 there may be none | true from 0.2.0-beta25 (rewritten with that release; until then it read "the library, not the music") | `backend/app/api/auth.py`: `PROTECTED_PREFIXES` gates `/api/` and `/mcp`; `MEDIA_ROUTES` take a media credential instead, enforced by `_media_refused` with `MEDIA_ENFORCED` on (ADR-0176 Phase 4); `outputs.py`'s `_device_stream_url` signs a speaker's URL for its track plus a margin. No TLS in `app/serve.py`, `docker/Dockerfile` or `ServerLaunch.swift`. ADR-0141 point 3 keeps a tokenless older server serving. **Expiry (ADR-0145 point 6):** revisit if the server terminates TLS (media gating fired it once, with ADR-0176) |
| A reverse proxy alone does not make Familiar safe to publish | true | With HTTPS it keeps the token private in transit. A server with no token (ADR-0141 point 3), or one older than 0.2.0-beta25 (before ADR-0176 Phase 4), still serves media to anyone; a proxy that adds its own login gates everything, which the Apple players and speakers (WiiM, Sonos) cannot answer |
| Tailscale gives a private network, HTTPS and no router configuration | **unverifiable** | Tailscale's own documented behaviour, not checkable here. ADR-0096 point 5 is why the page says nothing about their pricing, plans or limits — `ADR-0055` point 2 was burned once already by claims about somebody else's product |

| Windows needs `docker-compose.desktop.yml` | true | **Measured, not inferred.** `docker run --rm --log-driver=journald hello-world` on Windows Docker Desktop fails with *"failed to initialize logging driver: journald"*, exit **125**; the same run with `--log-driver=json-file` prints "Hello from Docker!". Without the override the install fails |
| The first run downloads about 7&nbsp;GB | true | Measured on the Windows install: `ghcr.io/seethroughlab/familiar:latest` **6.09 GB**, `pgvector/pgvector:pg16` 621 MB, `redis:7-alpine` 58 MB. The page said "about 4 GB" until 2026-08-30, a figure taken from `MACOS_BEGINNER.md` rather than from a pull |
| `docs/WINDOWS.md`'s "Critical" issues block a Windows install | **false** | They do not, and two of them audit code that no longer exists: `BLOCKED_PATHS` appears nowhere in `backend/`, and there is no filesystem-browse endpoint. The document is dated 2026-01-14 and marked "Documented for future implementation". It is not linked from the site; see the ADR-0095 follow-up |

**Expiry (ADR-0145 point 6, replacing ADR-0096 point 6, which fired when ADR-0141 shipped the
token).** The sign-in and reverse-proxy rows depended on the media exemption and on the server
speaking plain HTTP. The exemption ended with ADR-0176 Phase 4, and both rows and the section were
rewritten for 0.2.0-beta25. They now depend on plain HTTP; if the server terminates TLS they are
revisited again — a scheduled edit, not a later discovery.

## Removed, with the reason

Kept so nothing is quietly restored later.

| Claim | Why it went |
|---|---|
| ~~Try the live demo~~ | **2026-08-15.** ADR-0038 built that instance because *"Apple App Store review requires a working backend server with test data"*. It is a compliance fixture; presenting it as a product tour implied you can try Familiar without your own server. Reverses `0039` point 8 — recorded in ADR-0055 point 10 |
| ~~faq: "First launch connects to a public demo backend"~~ | **2026-08-15, false** — as written. The app does not *connect*; it asks. **Evidence corrected 2026-08-16:** the removal was justified with "`familiar-demo` appears nowhere in the Swift", which was true when checked and stopped being true the same day — `familiar-apple` `e78a44b` now sets `@State private var address = "https://familiar-demo.fly.dev"` on **macOS only** (iOS still starts empty). That is a prefilled field for an App Store reviewer, not a connection and not a product tour, so the removal stands on ADR-0038's own reasoning rather than on the absence of the string. Recorded because a one-day-old citation going stale is the failure mode this ledger exists to catch |
| ~~Mood Grid~~ | **2026-08-14, false.** No component anywhere. `/library/mood-grid` survives only as an icon in `Sidebar.tsx:42`; absent from `LIBRARY_ITEMS` and `BROWSER_ROUTES`; nothing native |
| ~~3D Explorer~~ | **2026-08-14, false.** Same shape, `Sidebar.tsx:44` |
| ~~Music videos — "attach video files to tracks"~~ | **2026-08-14, misdescribed and browser-only.** Real feature is a visualizer that searches YouTube (`Visualizer/visualizers/index.ts:23`); `videos` is not in `VENDORED_TAGS` |
| ~~Listening sessions~~ | **2026-08-14, browser-only.** `WEB-PARITY.md:48` Web ✅ Mac ❌ iPhone ❌, web-only by decision since ADR-0037 was rejected |
| ~~Offline PWA~~ | **2026-08-13, positioning.** Still real (`vite-plugin-pwa`, `public/manifest.json`, `/sw.js`), but ADR-0050 makes the browser a management surface, so it is not promoted as a way to listen |

## Comparison table — `index.html`

Familiar's own column is checked. The competitor cells were filed as **unverifiable** on
2026-08-14, on the grounds that nothing in this repository settles what Plex does. That was a
mistake — true about the repository, and irrelevant, because these products publish documentation.
Checked against it on **2026-08-16**, and two cells were wrong **in Familiar's favour**:

| Cell | Was | Now | Source |
|---|---|---|---|
| Plex, audio feature analysis | "Basic" | "Sonic analysis (Plex Pass)" | Plex runs a neural network placing tracks in an N-dimensional space for sonic similarity, track radio and mixes. Calling that basic understated the nearest competitor on the axis Familiar claims as its own |
| Spotify, plays your own files | "—" | "Local Files — MP3 only, same Wi-Fi" | Local Files plays MP3/MP4/M4P and syncs to mobile over the same network. No FLAC and not remotely, which is the honest distinction — and the site's own FAQ already said so while the table contradicted it |
| Jellyfin, smart playlists | "—" | "Community plugin" | Not built in; several maintained plugins provide it |
| Row label "Semantic audio search" | — | "Search by describing the sound" | Plex's sonic similarity is track-to-track and real. What Familiar does differently is text-to-audio, so the row now says that rather than implying nobody analyses audio |

The table now carries the date it was checked and an invitation to correct it.

| Row | Familiar's cell | Verdict |
|---|---|---|
| Plays your existing MP3 / FLAC files | Yes | true |
| MCP server | Yes | true |
| Semantic audio search | Yes (CLAP) | true — via MCP; the row above establishes the mechanism |
| Audio feature analysis | BPM, key, energy, mood | true |
| ~~Community analysis cache~~ | Yes | **removed 2026-11-02**, ADR-0159 |
| Self-hosted / no cloud | Yes | true |
| Smart playlists | Rules-based | true |
| ~~Music video playback~~ | — | **removed**, browser-only |

**Re-check when a competitor ships something.** Plex Pass features and Spotify's Local Files both
move. The date on the table is the promise being made — it does not claim to be current, it claims
to have been true on a stated day, which is a promise that can actually be kept.

## `faq.html`

Rewritten 2026-10-03 for a Mac owner (ADR-0146), with the shared nav and footer.

| Claim | Verdict | Evidence |
|---|---|---|
| A Mac with Apple Silicon, macOS 14 or later, runs Familiar Server | true | `lipo -archs` gives `arm64`; `LSMinimumSystemVersion` 14.0 (row above, Install) |
| Two apps: the server keeps and analyses the library, the app plays it | true | ADR-0131, ADR-0135 |
| Familiar Server never keeps the Mac awake | true | ADR-0138 point 5; no power assertion in `desktop/macos/Sources` |
| Downloaded music plays without the server | true | offline downloads, Feature blocks row |
| Windows server and app are planned, with no dates | **intent** | ADR-0147 (accepted); the answer links it. If a platform is dropped, ADR-0147 is superseded and this goes |
| An Android app is on Google Play, for Android 10 or later | true | 2026-12-29: the listing answers publicly in the US, GB and DE with 0.3.0; `minSdk = 29` in `familiar-android`. Was "in progress" until then (ADR-0185) |
| No API key, and no AI assistant needed | true | ADR-0048 |
| What leaves the network: names to public metadata services; audio and history never | true | the privacy rows below. "A fingerprint hash to the cache" removed 2026-11-02 (ADR-0159) |
| ~~Analysis ≈1s/track, 20k library ≈6h~~ | **removed 2026-10-02** | Never measured; on Familiar Server a track took minutes. "Days rather than hours" replaced it (Install row) |
| ~~Nothing leaves the network without opt-in~~ | **false — corrected 2026-10-03** | MusicBrainz, Cover Art Archive, Wikipedia/Wikidata/Commons, Spotify oEmbed, LRCLIB, ListenBrainz and (until ADR-0159) cache lookups were on by default |
| ~~"Try the demo" → familiar-demo.fly.dev; "One `compose up`"~~ | **removed 2026-10-03** | The demo exists for App Store review (ADR-0038), and index.html had already removed its link; `compose up` was the Docker-only pitch |
| A reverse proxy does not make Familiar safe to publish | true | the Install and remote access row (ADR-0145) |
| iPhone app on the App Store | true | link resolves 200; native, not Capacitor |

## `privacy.html`

Rewritten 2026-10-03 for two apps. Every host below is in the backend's source (`grep -rhoE 'https://…' backend/app`).

| Claim | Verdict | Evidence |
|---|---|---|
| No Familiar account, no Familiar service between the apps and the server | true | ADR-0131 point 3; the apps hold only a server address and token (ADR-0134) |
| The token is kept by the server, and in the Keychain by paired Apple apps | true | `auth.py` (in `settings.json`); `familiar-apple` `KeychainServerTokenStore` (`Sources/FamiliarAppCore/ServerTokenStore.swift`, ADR-0134) |
| By default: MusicBrainz and Cover Art Archive | true | `services/metadata/musicbrainz.py`, `services/artwork_fetcher.py` |
| By default: Wikipedia, Wikidata, Wikimedia Commons, Spotify oEmbed for artist pictures | true | `services/artist_image.py` |
| By default: LRCLIB | true | `services/lyrics.py` |
| By default: ListenBrainz's public new-release list, which can be turned off | true | `services/discovery/listenbrainz.py`; `discovery_listenbrainz_enabled = True` |
| ~~By default: cache lookups send a fingerprint hash and the recording id when known~~ | **removed 2026-11-02** | ADR-0159 removed the cache; `e2e/pages.spec.ts` checks no page names it or its host |
| By default: GitHub for release checks, the analysis model, and Familiar Server's update feed | true | `services/update_checker.py`; ADR-0132 point 8; ADR-0135 point 3 |
| ~~Contributing to the cache is opt-in, under an installation id~~ | **removed 2026-11-02** | ADR-0159 |
| fanart.tv only with a key, sending an artist's MusicBrainz identifier | true | `services/artist_gallery.py` `fanart_candidates`, called only when `fanarttv_api_key` is set (ADR-0149) |
| Last.fm, AcoustID only when set up; YouTube only on a video search or download | true | key-gated in `app_settings`; `services/video.py` runs only from `/videos` routes |
| ~~`familiar-cache.fly.dev`; the demo server; "only when you opt in"~~ | **false — corrected 2026-10-03** | The host moved to `clapback.seethroughlab.com`; the demo is for App Store review; several services are on by default |
| Your own assistant, if you connect one | true | corrected 2026-08-13; previously claimed a chat feature that no longer exists |
| No analytics SDKs, no ad identifiers | true | no analytics dependency in `packages/web/package.json` |

## Open

- Analysis timing claim — needs a measured run.
- `privacy.html` third-party bullets — the field lists each integration sends are unverified.
