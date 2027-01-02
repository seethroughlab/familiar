# Changelog

All notable changes to Familiar will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.2.0-beta30] - 2027-01-01

The server is the same as beta29, which was published for Docker only. This release brings it to
Familiar Server, the Mac app. No migration beyond beta29's, and the API contract stays at v1.

### Fixed

- **Familiar Server can be packaged again.** Its disk image was signed by the certificate's name, which
  macOS refuses when two keychains hold a certificate by that name. It is now signed by the
  certificate itself.

## [0.2.0-beta29] - 2027-01-01

One addition: the server can keep a song of the day, which the iPhone app uses from 1.9. One migration
(`20270101_daily_songs` adds one table); the API contract stays at v1, and every app build keeps working.

### Added

- **Song of the day, the server half** (ADR-0197, #528). Each profile can pick one song a day, with a note
  of up to 280 characters, and the server keeps the calendar and the streak. `GET /api/v1/daily-songs`
  and `PUT`/`DELETE /api/v1/daily-songs/{date}`, and capability `daily_songs.picks`. A day stays when its
  track leaves the library, and picks are part of backups. The iPhone app uses it from 1.9, which is not
  out yet; until then nothing changes in the apps.

## [0.2.0-beta28] - 2026-12-28

One fix, for libraries that hold more than one copy of a file. One migration (`20261228_file_hashes`
adds one table); the API contract stays at v1. The first sync after updating reads each copy in full
once; later syncs are faster than before.

### Fixed

- **Identical copies of a file no longer move its track on every sync** (#517). A track with two or more
  identical files was pointed at each copy in turn, every sync, and ended on whichever the scan
  reached last. Each time it was set active, so a track skipped in review came back if a copy of it
  existed; both files were read in full; and apps fetched the track again as changed. A track now
  stays at its path while that file is in the library, and moves only when the file is gone. Copies
  are counted as duplicate files, and read in full once rather than on every sync.
- A file that moves keeps its track's review status: a skipped or pending track is no longer made
  active by the move.

## [0.2.0-beta27] - 2026-12-28

One fix, for a server that slowly stops answering. No migration, and the API contract stays at v1.

### Fixed

- **A silent MusicBrainz connection no longer uses up the database's connections** (#516). The
  MusicBrainz library sets no timeout and allows one request at a time, so one connection that went
  quiet blocked every later lookup until a restart. Each background artist-photo lookup waited behind
  it holding a database connection, and paging through the artist list starts one per page. In time
  Discover and the MCP tools failed with "too many clients already" or "Internal server error". Each
  MusicBrainz request now gives up after 20 seconds of silence, the photo lookup holds no connection
  while it waits, and an artist already being looked up is not queued again. If your server shows
  this, restarting it clears it until you update.
- The discovery health recorder closes its database connections after each use.

## [0.2.0-beta26] - 2026-12-12

One migration (`20261212_shuffle_passes` adds one table); the API contract stays at v1, and every
app build keeps working. A plain shuffle now plays everything before it repeats anything, on every
device the listener uses; pairing links carry every address a server is reached at; and a lossless
track can be encoded for a metered network before the player asks for it.

### Added

- **A plain shuffle plays everything before repeating** (ADR-0195). `GET /api/v1/tracks/ids?shuffle=true&rotation=true`
  (with `favorites=true` for Favorites, and `start_with` for a tapped track) puts first what has
  not come up since this profile's current pass began, on any device: played, skipped or rejected
  all count, an error does not. When everything has come up, a new pass starts. The first pass
  starts before any play, so the history already in the log counts from the first shuffle. A
  weighted shuffle preset still wins. Capability `shuffle.rotation`; one new table,
  `shuffle_passes`. The iPhone and Mac apps use it from 1.8 (82), CarPlay included, and the
  Android app and Android Auto from their next build. Before this, every shuffled queue was a fresh
  draw, so across sessions about a fifth of a large Favorites never came up.
- **A pairing link carries every address the server is reached at** (ADR-0187). The link adds
  `alt=` addresses after the one the page was opened at: the device stream address (which
  `docker/start.sh` sets from the host's LAN address), this machine's LAN addresses outside a
  container, addresses recently used with the token, and any the owner adds under Pair a Device.
  The apps try each until one answers as this server before sending the token. `PairingInfo.alternates`,
  and `POST`/`DELETE /api/v1/auth/pairing/addresses`.
- **AAC encodes prepared ahead of playback** (ADR-0189). `POST /api/v1/tracks/stream/prepare`
  takes up to four track ids and starts encoding the lossless, uncached ones in the background, one
  at a time across the server, so the next tracks on a metered network start without waiting.
  Capability `stream.prepare`.
- **The Android app's visualizers** can load the visualizer page (ADR-0192): its origin,
  `https://appassets.androidplatform.net`, joins the CORS list.

### Fixed

- **Track search matches word by word** (#503). `GET /api/v1/tracks?search=`, `/tracks/ids` and
  `/tracks/{id}/index` matched the whole search as one substring of one field, so "bloom beach
  house", a title and an artist together, found nothing. Each word now has to appear in the title,
  artist or album, and without an explicit `sort_by` the results are ranked: an exact title first,
  then titles that start with or contain the search, then everything else. `%` and `_` are literal.
- **A damaged AAC encode is cleared when a player reports it** (ADR-0188 point 5).
  `report-playback-error` removed only the FLAC encode, so a broken `.aac.m4a` was answered "skip"
  and kept being served. Both are cleared now, and the player is told to retry.

### Changed

- The list of operations the native clients generate now lives in this repository,
  `backend/openapi-surface.yaml` (ADR-0184 point 3), and `lint_openapi.py` checks it.

## [0.2.0-beta25] - 2026-11-14

Two migrations (`20261114_profile_discovery_state` and `20261114_similar_releases` add two tables
and an index); the API contract stays at v1. Music and artwork now need sign-in on a server that
has it, so **update the iPhone and Mac apps to 1.7 or later before upgrading**. Also: Familiar
reminds you to get new music, including releases by artists like the ones you play (the apps show
it from 1.8), and a server says when a newer release of itself exists.

**This server now checks GitHub for a newer Familiar release once a day** (ADR-0178), so the web
admin, and the iPhone and Mac apps from their next release, can say when one exists. It was
possible before but off unless turned on. An upgraded server turns it on once, and says so in its
log; to turn it off, go to Server → Health → Release channel → Disabled. `docs/CONFIGURATION.md`
says what is sent.

**Music and artwork now need a credential on a server with a token** (ADR-0176 Phase 4). The apps
send one from 1.7 on, the web admin uses a cookie, and speakers get a link that expires. An iPhone
or Mac still on Familiar 1.5.1 or earlier stops playing from a server with a token after this
upgrade, so update the apps first. The server log names each device it refuses, once an hour,
with that reason. A server with no token is unaffected.

### Changed

- Media on a tokened server is refused without the token header, the media cookie or a
  server-signed URL. It is served `Cache-Control: private`, so a shared cache cannot serve one
  listener's library to another.

### Fixed

- **One badly tagged file no longer fails a whole library sync** ([#6](https://github.com/seethroughlab/familiar/issues/6)).
  A NUL byte in a tag (`"Richie Havens\x00"`, as some taggers write) made Postgres reject the
  statement and abort the transaction, so every track after it failed too. Tags are now read
  without NUL characters (one inside a value separates values, which are kept apart with "; "), and
  the artist and album lookups run in a savepoint so a failure there no longer poisons the rest of
  the sync.

### Added

- **What's new, per listener** (ADR-0179). `GET /api/v1/library/discover/whats-new` lists the
  releases discovery has found, newest first, each marked new or seen, with why it is listed
  ("You've played Tycho 42 times"), and `POST …/whats-new/seen` records how far this profile has
  looked, only ever forward. Opening Discover marks it, and the profile's other devices are told.
  The first read counts everything already found as seen, so nothing old is announced. Also the
  MCP tool `get_whats_new`, and the capability `discover.whats_new`. One new table,
  `profile_discovery_state`.

- **New releases by artists similar to the ones you play** (ADR-0180). The ListenBrainz feed
  the server already reads every three hours is matched again against each listener's similar
  artists (Last.fm, from their most-played artists), and a match shows up in what's new as "Similar
  to Tycho, which you play". Only releases from the last two weeks count. A new background job
  fills in similar artists for what you play, at most 25 Last.fm calls every six hours, and is off
  when discovery is off. One new table, `profile_release_reasons`.

- **A weekly digest, sent by one device** (ADR-0182). `POST /api/v1/library/discover/whats-new/digest-claim`
  hands a profile's weekly new-release digest to the first device that asks and to no other, and
  only when something was found since the listener last looked and since the last digest. The
  iPhone and Mac apps post it as a notification from 1.8. Capability
  `discover.whats_new_digest`.

## [0.2.0-beta24] - 2026-11-10

One migration (`20261109_embed_failure_reason` adds two columns to `track_analysis` and backfills
them from stored failures); the API contract stays at v1. Safer defaults, honest analysis status,
and a fix for Familiar Server leaving a process behind. Every app build keeps working.

**Before you upgrade, if your server has no token.** An existing library that has never had one
keeps serving everyone, as before, but warns at every start, and its MCP endpoint is now off unless
`MCP_ALLOWED_HOSTS` is set. A new server that other machines can reach makes itself a token at first
start and prints a sign-in link. A server whose token was removed, or one started with plain
`uvicorn`, now answers only its own machine. A reverse proxy on the same host does not count as that
machine. `python -m app.token --create` makes a token from a shell on the server. The table is in
`docs/INSTALLATION.md`, under "The server token".

### Fixed

- **A browser without the server's token is asked to sign in.** It used to see "Failed to load
  profiles" beside "Add Profile", which read as a server with no profiles. The profile picker now
  explains that the server needs its token and takes it there, then shows your profiles.
- **The web admin's forms are announced by name** (found by the release checklist's keyboard and
  screen-reader pass). Server → Access's token field had only a placeholder, gone once filled; the
  Create Profile colours were eight unnamed buttons with no selected state, and its name field's
  label was tied to nothing; Library → Sync's "Sync Now" was announced as "Sync library".
- **Stopping the server no longer leaves a library-scan process behind** holding a database
  connection. The scan pool's worker outlives each sync, and an idle pool worker never notices its
  parent has gone; nothing stopped that pool at shutdown, so a SIGTERM (how Familiar Server stops
  and restarts the server) or a crash orphaned it. Every pool worker now exits within a second of
  losing its parent, and shutdown stops the scan pool. Docker was unaffected: stopping a container
  ends every process in it.
- **Track Edit's Analysis tab no longer shows "NaN%"** for a detected feature the server left out
  (found moving tracks to generated types, ADR-0173).
- **Adding a track to a one-track playlist no longer ties it with the first** (found extracting
  ADR-0173's operations): the next position was computed as `max(position) or -1`, which read a
  last position of 0 as an empty playlist. A track id repeated in one request is now added once.
- **A sync with nothing new finishes instead of spinning until the churn guard** (ADR-0172). Every
  periodic sync on the NAS spent about four minutes ending in `queue_churn_limit_exceeded`: the loop
  counted tracks that are not `active` as pending, but never queued them. One definition in
  `app/services/analysis_lifecycle.py` now drives the queues and the loop's counts.
- **A file that cannot be decoded stops being retried every day.** Embedding failures carry a
  reason code and an attempt count; `undecodable` and `file_missing` are final until the file
  changes, and other failures stop after three attempts.

- **`docker exec familiar-api python -m app.token --create` no longer breaks the server's
  settings.** `docker exec` runs as root, so the rewrite left `settings.json` root-owned and
  unreadable to the server, which then ran on defaults, without its token. An atomic rewrite now
  keeps the file's owner and mode, and a new file takes its directory's owner.

### Changed

- **Analysis failures are grouped, with what to do** (ADR-0174). Each failure has a stable `kind`;
  `/health/workers` gains `failure_groups` (summary, count, tracks affected, last occurrence, next
  action), and Analysis → Status shows those, with the raw messages behind "Details" and a copy
  button. Messages are redacted before they are stored or sent: passwords in connection strings,
  server tokens and API keys become `***`.
- **`/new-releases/status` and `/new-releases/check*` declare their responses** (ADR-0173), and
  `purchase_links` is typed as `{name, url}` per store. The JSON is the same except that the status
  response's `progress` no longer echoes the internal `profile_id`, which no client read. The
  contract stays at v1.
- **Playlist and favourite use cases live in `app/operations/`** (ADR-0173). The REST routes and the
  LLM/MCP tools are adapters over them; the boundary lint has no known exceptions left.
- **One analysis status model** (ADR-0172). `/health/system`, `/health/workers`, `/library/stats`
  and `/library/analysis/status` used to define "pending" four different ways and disagreed on the
  same library. All four now read one query, which splits each phase into complete, queued,
  retrying, failed and waiting; `pending` is queued plus retrying everywhere.
  `/health/workers.phase_queues` gains those states, and `analysis_progress` is now a typed object.
  Additive: the contract stays at v1.

### Security

- **Media can now carry a credential** (ADR-0176 Phases 2–3). Streams and artwork accept the server
  token in the header, a media cookie the web admin gets at sign-in, or a URL this server signed for
  a speaker; rotating the token revokes all three. Nothing is required yet, so every app build keeps
  playing. A signed URL's signature never reaches the logs. The visualizer page now hands plugins
  artwork as a `data:` URL.
- **Album artwork can no longer be found by a key anyone can compute** (ADR-0176 Phase 1). A track
  whose album the resolver could not place filed its artwork under a hash of artist and album, and
  the artwork and artwork-status routes, which need no token, answered for it: a way to ask whether
  a library has a guessed album. Such keys now carry this server's MAC and a bare hash is a 404. The
  web app is unaffected; it uses the keys the server gives it.
- **A server with no token no longer serves everyone by default** (ADR-0171). One policy,
  `app/exposure.py`, is read by every launcher and by the token gate. A tokenless server answers only
  its own machine (loopback peer and `Host`, nothing forwarded), unless it was opened on purpose
  (`FAMILIAR_OPEN_SERVER`) or is an existing library the launcher found without a token, which keeps
  serving everyone and warns, as before. A bare `uvicorn --host 0.0.0.0` used to skip the decision
  and serve anyone. A tokenless server can no longer be claimed remotely, and `/mcp` is off on an open
  tokenless server unless `MCP_ALLOWED_HOSTS` is set. `python -m app.token --create` makes a token
  from a shell on the server. `DELETE /api/v1/auth/token` from another machine is refused (409) where
  it would lock the caller out. Token operations, recovery and rollback are in
  `docs/INSTALLATION.md` under "The server token".
- **A removed token no longer reopens a server at its next start** (ADR-0171, found by the upgrade
  drill). Only a library that never had a token is grandfathered as open; `settings.json` now
  records `had_access_token`.

### Added

- **`GET /api/v1/library/analysis/failures`**: tracks whose analysis failed, with the phase, a
  reason code, attempts and whether it is final. Analysis → Status shows them, and splits each
  phase into the five states.

- **The server names what it can do** (ADR-0168). `GET /api/v1/contract` gains `capabilities`, a
  list of feature names (`lyrics.status`, `visualizer.paired_page`, `albums.move_to_album`,
  `media.credentials`), so a newer app can say "this needs a newer server" by name instead of
  quietly doing less. Additive: the contract stays at v1.
- **A playlist made through MCP appears in a running app straight away** (ADR-0177). After a
  playlist-writing tool succeeds, the server tells every app attached to that profile
  (`{"type": "playlists_changed"}` on the ADR-0044 channel), so the app no longer needs relaunching
  to show it. Apps that don't listen for it are unaffected.

## [0.2.0-beta23] - 2026-11-08

No migrations; the API contract stays at v1 (one optional field added). This is the server half
of the Apple apps' 1.7 (lyrics, two visualizers), plus album and cover fixes every client sees.

### Lyrics

- **More lyrics are found, and every answer says what kind it is** (ADR-0163). `GET
  /tracks/{id}/lyrics` gains an optional `status`: `found`, `plain_only`, `instrumental`,
  `not_found` or `unavailable`. `unavailable` means LRCLIB could not be asked (a 429, a 5xx, a
  timeout) and says nothing about the track. Before, every failure read as "no lyrics". On a fixed
  sample of 400 tracks from a 27,366-track library, synced lyrics went from 26% to 33%, and 53
  instrumentals are now named as such instead of read as misses.
  - **Your own lyrics come first:** lyrics you edited, a `.lrc` file beside the track, synced
    (`SYLT`) or plain lyrics in the file's tags, then LRCLIB. All are read, never written. The
    scanner had always dropped embedded lyrics.
  - **Matching:** at most four LRCLIB calls per track. Search results must agree on title, artist
    and length, never just the first result. A match at the wrong length keeps the words and drops
    the timing.
  - **The LRC parser** reads three-digit fractions (`.345` had been read as 3.45 s), several time
    tags on one line, `[offset:]`, a BOM and CRLF line endings.
  - **Caching:** found, plain and instrumental answers are stored on the track and asked again
    after a retag. A miss is remembered for about two weeks, and `unavailable` never is. Storing an
    answer does not move `updated_at`, so it does not re-sync the track to every phone.
- **A lyrics request answers within 8 seconds.** A slow lookup carries on in the background and
  stores its answer for the next request, and simultaneous requests for one track share one
  lookup. The first 1.7 TestFlight build said "Your server didn't answer" for a track whose lookup
  took 17.5 s, longer than the app waits.
- **Familiar is a registered LRCLIB application.** Every request is paced, honours `Retry-After`,
  and names Familiar in `User-Agent` and `Lrclib-App-Id`. LRCLIB's authorization document is linked
  from `familiar-apple`'s App Review notes.

### Albums and covers

- **Albums that were wrongly split or fused are put right, through Proposed Changes** (ADR-0166,
  ADR-0167). Any title shared by more than one artist across the library had been labelled "Various
  Artists". That fused different artists' albums of the same name (Portishead's *Third* and Soft
  Machine's *Third* became one album) and split real albums whose tracks had a release id. Now a
  compilation is one folder with no majority artist, or several folders whose disc and track numbers
  never collide. The label is only ever written into a blank album artist.
  - A new proposed change, `move_to_album`, merges a split album or splits a fused one. It carries
    the album artist, aliases and cover, and undoing it brings the original albums back with their
    original ids. Merges are suggested after every sync. Splits are suggested only by
    `POST /proposed-changes/scan`, since a wrong split breaks a real compilation.
  - Applying a proposed change of a type the server can't carry out is now refused. It used to be
    marked applied and do nothing.
- **A track with no embedded cover finds one** from its own album's other files, from a cover image
  in its folder, or, in the background, from the Cover Art Archive or Last.fm. Only the web app's
  album cards had ever asked for the online lookup. Only files on the same album lend a cover, and a
  track with no album tag borrows none, so a single in a shared folder no longer shows a
  neighbour's cover.

### Visualizers

- **The Apple app's visualizer page can reach its server** (ADR-0164). `familiar-visualizer://bundle`
  is an allowed origin, and the page reads the pairing token. Before, track features, the ranking
  behind Match to the Music and lyrics were all refused, and only artwork, which is exempt, worked.
  Plugins now receive the track's lyrics, as `VISUALIZER_API.md` had always promised, and lyric
  lines carry `startTime`/`endTime` as the docs describe. The default visualizer is Beat Tiles.
- **Two first-party visualizers: Beat Tiles and Reactive Terrain** (ADR-0161). The Lyrics and Lyric
  Storm packages are deleted, since lyrics are a native mode in the app (ADR-0160), and the site's
  gallery drops them along with Spectrum.
- **Beat Tiles looks finished on a phone.** The whole grid fits a tall screen instead of being cut
  off at the sides. An album with no cover gets its own colour, and its tiles mix worn CC0
  materials (plaster, gold, painted and plated metal, rust, steel) that reflect a studio light. Only
  tiles that pop glow: covers no longer bloom on every loud passage. The glow was set by eye on an
  iPhone. Material credits are in `packages/visualizers/beat-tiles/public/CREDITS.md`.
- **Audio-reactive motion glides** at the screen's rate instead of stepping at the 10 frames a
  second a native host sends. The debug panel no longer calls 30 fps healthy.

### Removed

- The visualizer helpers and picker that nothing imported once the web player was gone (GPU
  particles, beat sync, lyric timing, artwork palette).

## [0.2.0-beta22] - 2026-11-02

One migration (it deletes a health row); the API contract stays at v1.

### Removed

- **The community cache is gone** (ADR-0159). Familiar no longer looks tracks up in the Clapback
  commons at `clapback.seethroughlab.com` or contributes to it, because the commons is closing
  (clapback's ADR-0023). Every track is analysed locally, as a cache miss always was. The four
  `community_cache_*` settings, the Analysis → Configuration toggles for them, the recording
  backfill's claim phase and its health row are removed. A `settings.json` that still holds the
  old keys loads as before, and the next save drops them. AcoustID recording naming stays, under
  its own switch. Tracks filled from the cache keep their `features_source` as history.

## [0.2.0-beta21] - 2026-10-31

No migrations; the API contract stays at v1 (one endpoint added).

### Listening

- **A year in review: `GET /api/v1/recap/{year}?tz=`** (ADR-0156). A profile's year, summarised
  from its play events: minutes and plays, top five tracks and artists, the top album, the hours
  and month it listened most, tracks heard for the first time and favourites added. "Your sound"
  places the year's median energy, valence, danceability and tempo within the listener's own
  library as percentiles, because the analysis scores most of any library as energetic and
  positive, so the raw medians mean little. The window is the year in the listener's time zone,
  starting no earlier than 2026-08-01, when play events became trustworthy, and the response says
  where it starts. A year with fewer than 50 completed plays answers `insufficient`. The Apple
  apps turn it into a shareable video each December and January (ADR-0157); an older server
  simply hides that row.

## [0.2.0-beta20] - 2026-10-27

No migrations; the API contract stays at v1.

### Library

- **Hidden folders and files are no longer scanned** (ADR-0155 point 5). Library sync and the
  folder watcher skip anything whose name begins with `.`. The Mac app's Bandcamp importer (1.5.1)
  copies an album into a hidden folder before moving it into place, and a scan during the copy
  could pick up a half-copied album. `.Trashes`, `.Spotlight-V100` and macOS `._` files stop being
  walked too. A library root that is itself hidden is still watched.

### MCP

- **`search_library` finds a query whose words span fields.** "Inferno Boards of Canada" (an album
  and an artist) found nothing, because the whole query had to appear in one field. A multi-word
  query now also matches when every word appears in some field.

## [0.2.0-beta19] - 2026-10-25

No migrations; the API contract stays at v1.

### Removed

- **Familiar no longer acquires music** (ADR-0154). The four Soulseek tools, the slskd settings and
  their Server → Providers card, the two-minute poll and `GET /soulseek/status` are gone. When a
  recommendation names something you lack, it ends at Bandcamp. A `settings.json` that still holds
  the slskd address loads as before; the next save drops it.
- **The Inbox is gone too.** `docker-compose.inbox.yml` and `SOULSEEK_INBOX_PATH` are removed, and a
  folder named `Inbox` is an ordinary library folder. New files reach Pending Review by the usual
  rule. **If you start the server with `-f docker-compose.inbox.yml`, remove it** (and from
  `COMPOSE_FILE` in your `.env`), or Compose will fail on the missing file.

### Pairing

- **A server in Docker is no longer named after its container id.** A container with no `hostname:`
  reported the first twelve hex digits of its id as its name, so the phone said "Needs
  8720566297e5" while away, and learned a new name each time the container was recreated. It is now
  "Familiar" unless `server_name` is set. Phones pick up the new name on their next contract check.

## [0.2.0-beta18] - 2026-10-04

No migrations; the API contract stays at v1.

### Analysis

- **A track the community cache already knows is no longer analysed again** (ADR-0144). Its cached
  features are stored as they are, without decoding the file — about 28 of a cache hit's 35
  seconds on Familiar Server, and 760 MB of the worker's memory. One hit in fifty is still
  analysed locally to check the cache, and any disagreement is recorded.
- **The cache's section analysis is kept.** It was fetched and then discarded and recomputed.

## [0.2.0-beta17] - 2026-10-04

No migrations; the API contract stays at v1.

### Pairing

- **A NAS reached over Tailscale can be paired by QR code.** The pairing code now says `https` when
  the admin page was opened over https, as a NAS behind `tailscale serve` is (`https://…:8443`).
  Before, every phone connected with plain http, which that port does not speak. Codes from
  Familiar Server on your Wi-Fi are unchanged. Needs the Mac or iPhone app's next build.

### Artists

- An artist page opened while its photos were being fetched could start a second fetch of the
  same photos. Harmless, but each one was a MusicBrainz lookup at one a second.

### Demo server

- **The demo has artists again.** Its tracks were never linked to artists after the artist model
  changed in April, so the Artists list was empty and every artist page a 404. It also has a
  Videos list, which answered every request with an error.

## [0.2.0-beta16] - 2026-10-03

**One migration** (`20261003_artist_images`), run at start; the API contract stays at v1 (additions only).

### Artists

- **An artist has a gallery of photos** (ADR-0149): every Wikidata portrait and the photographs in
  the artist's Wikimedia Commons category, and fanart.tv's when `FANARTTV_API_KEY` is set — ranked,
  up to 24, each with its photographer, licence and source page. Fetched in the background only:
  when an artist is opened, and by an hourly sweep of sixty artists that pauses on battery. The
  Mac and iPhone apps show them from their next release.
- **Hide a photo, or make one the artist's picture**; a hidden photo stays hidden, and a chosen
  picture is never replaced by a later lookup — which, before this, a lookup already in flight
  could do.
- A fanart.tv card under Server › Providers.

### Website

- One nav and footer on every page; the FAQ and privacy page rewritten for the two apps (the
  privacy page now lists every service the server contacts, and when); the visualizer page renders
  its paragraphs and ADR links properly; Windows labelled as Docker, with a Windows app planned
  (ADR-0147).

## [0.2.0-beta15] - 2026-10-03

No migrations; the API contract stays at v1.

### Music videos

- **Searching for a video answers in about two seconds**, not ten or more. Each of the five results
  was fully extracted, formats and all, to show a title, a channel and a length; past ten seconds
  the Apple app had already given up, so a video that existed could not be downloaded. Measured on
  the NAS: 9.2 s before, 2.1 s after.

## [0.2.0-beta14] - 2026-10-03

No migrations; the API contract stays at v1 (two additive fields on the backup status).

### Familiar Server

- **A stable download link.** `releases/latest/download/Familiar-Server.dmg` now always serves the
  current build: the `.dmg` is also attached under that name, and a release is marked latest only
  once it is (ADR-0148).

### Analysis

- **The community cache answers every call a worker makes**, not only the first. The rest failed
  with "Event loop is closed": every cache hit's section-analysis lookup, and, on a server that
  contributes, the contribution after a lookup.

### Backups

- **"Back up now" works with scheduled backups off**, and refuses with what to set when credentials
  are missing, instead of answering "started" and doing nothing.
- **The card names the last successful backup** (it said "Last backup unknown" over a month of
  successes) and shows the newest run's error when that run failed.
- **The Overview says when backups stop:** switched off is a warning, a monthly schedule can be
  overdue, a failure shows its error, and the last success is kept with no expiry, so a month off no
  longer silences every rule.
- `docs/CONFIGURATION.md` gives the minimal IAM policy instead of "S3 full access";
  `make restart-nas` restarts the NAS with all three compose files.

### Website

- **Install is three steps**: where your server runs, installing it, where you listen (ADR-0143).
  The Mac path is Familiar Server, every path ends signed in, and the App Store links live in the
  last step.
- **"Listening away from home" says what sign-in covers** — the library, not the music — rather than
  that there is no login (ADR-0145).
- The FAQ agrees with the install section, and decisions were taken to lead the site with the Mac and
  to plan Windows and Android (ADR-0146, ADR-0147).

## [0.2.0-beta13] - 2026-10-02

No migrations; the API contract stays at v1.

### Familiar Server

- **Starts on a large network share.** Startup's check for audio in the library searched the whole
  library once per audio format until one matched. On a NAS share over SMB (8,808 folders) that
  outlasted Familiar Server's three-minute limit, and the app restarted the server forever:
  `v0.2.0-beta12` never came up there. The check is now one pass, stops at the first audio file or
  after three seconds, and does not warn when it cannot tell. On that share: under a second.

### Analysis

- A worker's log lines carry the time and process id, so a track's minutes can be measured from
  the log. `[MEMORY]` reports megabytes on macOS; it reported each worker at about 1.2 TB.

## [0.2.0-beta12] - 2026-10-02

No migrations; the API contract stays at v1.

### Library

- **One file that cannot be opened no longer stops the sync.** On a NAS share mounted over SMB on
  macOS, a file can be listed and yet refuse to open (seen with a decomposed `é` in its name).
  That one file ended the sync before analysis, so a first import of 19,124 tracks analysed none.
  It is now skipped, logged as `SKIP (unreadable: …)` and counted, and a track already held for it
  is not marked missing.

## [0.2.0-beta11] - 2026-10-02

The first release a Familiar Server can update to on its own: a Mac running `v0.2.0-beta10`
should offer it without a download. No server changes; no migrations; the API contract stays at v1.

### Familiar Server

- **Has an icon**: the player's waveform with its colours swapped, so the two sit together in
  Applications and are told apart at a glance. It had the blank default.

## [0.2.0-beta10] - 2026-10-01

**The Linux server and Familiar Server now behave the same way where you notice it**: both start
with sign-in on, and both find new music without waiting for a sync. No migrations; the API
contract stays at v1 (two additions).

### Sign-in (ADR-0141)

- **A new server starts with a token.** The first time a server with no token and no tracks starts,
  it makes one and prints a sign-in link to its log. On Docker:
  `docker logs familiar-api 2>&1 | grep '#token='`. `python -m app.token` prints it again.
- **An existing server with no token keeps working**, and says so: a warning in its log at every
  start, and "This server is open to anyone who can reach it" on the Overview, linking to
  Server › Access, where one button creates a token.
- `FAMILIAR_OPEN_SERVER=1` runs without a token on purpose and silences the warning. The public
  demo sets it.
- Both images start through `python -m app.serve`, the way Familiar Server does, so a start-up rule
  can no longer apply to only one form of the server.

### Library (ADR-0142)

- **The server watches its music folder** and scans a folder once nothing in it has changed for
  three minutes (`FAMILIAR_WATCH_QUIET_SECONDS`). Before, new music on Linux appeared at the next
  sync, up to two hours later. A scan of one folder never marks anything else missing; that stays
  the full sync's job.
- `Inbox/` is left to the Soulseek poll, which already starts a sync when a download settles.
- If the watch cannot start (Linux's inotify limit, for one), the Overview says new music waits for
  the next sync, and why. A network share that sends no change events is not detected; new music
  there still arrives at the next sync.
- Familiar Server's own folder watch is gone; the server does it now on both platforms.

## [0.2.0-beta9] - 2026-10-01

**Familiar Server works.** In `v0.2.0-beta8` it installed, but could not start its database: macOS
refuses to let a sandboxed app register an unsandboxed helper, and Postgres cannot run sandboxed.
No migrations; the API contract stays at v1.

### Familiar Server

- **Not App-Sandboxed** (ADR-0140, superseding ADR-0136 points 2–4). The promise the sandbox kept,
  that nothing which reads your music can write it, is kept instead by a macOS sandbox profile
  around the server that denies writing the music folder and nothing else. It binds every process
  the server starts, analysis workers and ffmpeg included. Without it the server does not start.
- **Updates itself** with Sparkle (ADR-0135 point 3), from a signed feed. This is the first release
  that carries it, so the next one is the first that arrives on its own.
- **Says where the player is**: "Get Familiar for Mac…" and "Get Familiar for iPhone…" from the
  first run, and "Open in Familiar" only when a player is installed to open it.
- Its data lives in `~/Library/Application Support/Familiar Server`.
- Quitting it however you quit it (logout and restart included) stops the server. Only its menu's
  Quit did, and anything else left the server running and the next launch unable to start.
- Picking a network share asks macOS's permission beside the folder picker, not later, behind the
  server's start.
- The web admin no longer answered 500 inside the sandbox; with no sandbox, the cause is gone too.
- **If you installed beta8 on a Mac,** macOS remembers it as sandboxed and refuses the new build's
  database. Running `sfltool resetbtm` and restarting clears it; it resets every app's background
  items, which then ask again.

### Library

- **Approving a pending track analyses it now**, not at the next sync, which could be two hours away.

### Infrastructure

- CI's Linux jobs run on GitHub-hosted runners, not the NAS, after two jobs at once exhausted its
  memory and froze it for an hour.

## [0.2.0-beta8] - 2026-09-30

Everything since `v0.2.0-beta7`: the server stops needing Docker. **One migration**
(`20260929_kv_store`, applied at startup); the API contract stays at v1, so every existing client
keeps working.

### The server is its own app (ADR-0131–0138)

- **Familiar Server, a Mac menu-bar app** (`desktop/macos/`), runs the whole server — Postgres,
  Python, analysis, ffmpeg — from one download, as a notarized `.dmg` attached to this release
  (ADR-0135, ADR-0136). It starts at login, keeps its music folder read-only under the App
  Sandbox, and yields to its owner: on battery, in Low Power Mode or when the Mac is hot, analysis
  pauses and resumes (ADR-0138). Docker on a NAS remains first-class; the player carries no server.
- **The server runs without Docker** (ADR-0132): `python -m app.serve` migrates and serves, state
  lives under `FAMILIAR_DATA_DIR`, and the CLAP encoders are release assets pinned by hash — this
  release is the first to carry them.
- **Redis is optional** (ADR-0133): without `REDIS_URL` the server keeps its key/value state in
  Postgres.
- **Clients pair with a server** (ADR-0134): a server identity, `_familiar._tcp` over Bonjour, and
  `familiar://pair` links carrying the token. Media routes are exempt from the token (ADR-0045's
  exemption, decided in August and built now), so artwork and streams work with one set.
- **Zero-touch is enforced**: a server refuses to start on a writable music library unless
  `FAMILIAR_ALLOW_WRITABLE_LIBRARY` says the library is a disposable copy.

### A first library arrives ready

- **A library's first import is active on arrival**, not entirely in Pending Review, where
  analysis skipped it and there was no screen to approve it. Review is kept for what arrives later
  — the Soulseek inbox and duplicates. Existing libraries count as imported and are unchanged.

### Fingerprints

- **Every fingerprint is taken the way the Docker image takes it**: libchromaprint, decoding with
  ffmpeg. Measured over 21 library files, a Mac decoding with CoreAudio agreed with the image on
  11 and `fpcalc` on 10; this path agrees on 20. The community cache keys on the fingerprint, so
  the difference was a split corpus. Identification now fingerprints the same way analysis does.
  ADR-0119's statement that Familiar ran `fpcalc` is corrected: it never did.
- The image names `libchromaprint1` rather than inheriting it from ffmpeg.

### Developers

- `make test-db` says in one sentence that nothing is listening, and how to start something.

## [0.2.0-beta7] - 2026-09-20

Everything since `v0.2.0-beta6`. The first half of it, 2026-09-04 to 2026-09-14, was
**reconstructed on 2026-09-14 from the commits**, as the entry below it was — this file had last
moved at alpha2, and eight tags went by without touching it. The rest was written as it landed.
No migrations; the API contract stays at v1, so every existing client keeps working.

### The admin UI is organised around what an operator is doing

- **Four destinations — Overview, Library, Analysis, Server** — replace Library / Tools / Server
  (ADR-0126). The first draft kept the old headings; auditing all fifteen panels by what each
  reads and writes found a provider spread across four panels in three groups, the analysis
  pipeline split four ways, and two links to screens that do not exist. Now a provider is one
  card (Server → Providers), the pipeline is one destination, and the Overview says what needs
  attention — backlog read from the worker queues, a scan or analysis in progress, a provider
  with no key — with a link that goes where it says. Bookmarked `/tools/*` addresses redirect.
- **The web client is generated from the schema** (ADR-0129), the way the Apple client has been
  since ADR-0007: `packages/api-client` from `backend/openapi.json`, checked in CI, migrated one
  feature at a time behind adapters in `src/api/`. Its first payoff was a bug: the "profile no
  longer exists" handling had never fired, because it matched prose in the wrong field. **Errors
  a client acts on now carry a stable `code`** (`SERVER_TOKEN_REQUIRED`, `INVALID_PROFILE`,
  `SCAN_IN_PROGRESS`, `ANALYSIS_IN_PROGRESS`; `docs/ERROR-CONTRACTS.md`), and clients switch on
  that, never on the sentence.

### The library learns which recordings it holds

- **Every fingerprinted track is named against AcoustID** in the background (ADR-0115): a ten-minute
  job resolves up to 150 unnamed tracks a tick from the stored fingerprint — no file is opened — and
  writes a MusicBrainz recording id only where a four-tier rule names exactly one. Measured before
  building: 86–91% of a sample resolved; 8.5 hours in on the reference library, 7,625 of 23,853
  checked and 89.8% named. Off with `recording_backfill_enabled`. Each lookup has a timeout, each
  phase a deadline, and the lookups run on a thread of their own after a burst of MusicBrainz 503s
  starved them of the default pool.
- **The community cache keys on the fingerprint, not the column** (ADR-0114), and **claims the
  recordings this library already names** (ADR-0102's cheap half), paced under the corpus's
  30-writes-a-minute limit after the first run silently lost 45 of its first 500. The re-key ran on
  2026-09-11: 26,431 considered, 14,192 contributed, 0 errors.
- A contribution declares which pipeline computed it, the library was recomputed under that
  declaration (`EMBEDDING_VERSION` 8), and a cached vector is accepted only from the pipeline this
  installation runs — a vector from another one is well-formed and useless, and was being accepted
  silently. The default cache URL points at a host that resolves.

- **The corpus is asked by recording before it is asked by hash** (ADR-0119). clapback measured
  that `fpcalc` and pyacoustid agree on 24 of 56 FLACs, so a miss by hash never meant the corpus
  lacked the recording. With ~90% of tracks now naming one, a re-analysis asks
  `/v1/recordings/{mbid}` first and falls back to the hash only on a definite no; the source is
  written as `community_cache:recording` or `:hash` so the next run reports the split.

### Added

- **A weighted shuffle applies to the queue that is playing** (ADR-0120). A preset had only ever
  acted on a draw from the whole library — a button most listeners never press — while the
  everyday queue is Favourites. `GET /tracks/ids?favorites=true` scopes every path (weighted,
  random, sorted, `start_with`) to the profile's favourites; without a profile it is a 400, not a
  whole-library answer that looks like the feature working.
- **A phone can download a lossless track as AAC.** `GET /tracks/{id}/stream?format=aac` encodes a
  FLAC, ALAC, WAV or AIFF source once to 256 kbps AAC — a quarter of the size — and caches it; an
  MP3 or AAC source is served exactly as it is, never re-encoded. Playback is unchanged, and the
  parameter is optional, so no existing client is affected (ADR-0118). Encodes run under their own
  bound, `TRANSCODE_CONCURRENCY`, separate from the file-response ceiling.
- **Familiar can acquire what its discovery tools recommend, through a Soulseek client the
  operator already runs** (ADR-0116, ADR-0117). Four MCP tools over slskd's HTTP API — search,
  download, transfers, find-what-is-missing — withheld from `tools/list` until `soulseek_url` is
  set. A completed download is bind-mounted read-only inside the library, found by the ordinary
  scanner and put in pending review; Familiar never moves a file.
- **The server keeps a ceiling of its own on concurrent file responses** (ADR-0112): twelve audio
  responses, four of them background sync, sixteen covers — because a phone syncing 1,589
  favourites took the disk and the thread pool on 2026-09-07 with `/stream` answering in 180 to
  424 seconds. A client that marks its traffic as sync is told to come back in 30 seconds rather
  than queued into a timeout it cannot tell from a crash.
- **The API declares a contract version** (ADR-0113), and a client too old for the server is told
  so instead of "Couldn't reach the server". CI refuses a schema change nobody has looked at, and
  refuses to raise the client floor without naming the build that satisfies it.
- **Music videos keep their poster frame**, served per video, and the 114 downloaded before that
  got theirs backfilled from YouTube's id-derived URL. **A batch matcher** (`make match-videos`)
  runs the Mac's one-at-a-time match over a profile's favourites and plays, with every choosing
  rule written down and a log in place of the sheet; still-image "videos" are detected after
  download by frame sampling.

### Fixed

- `DELETE /library/missing/batch` had never been reachable — a route declared after
  `/missing/{track_id}` matched `batch` as a track id. A playlist can hold a whole album.
- Ambient's pool is composed rather than retrieved (ADR-0108): from a rock seed it had returned
  150 rock candidates and called that a session. Ambient-adjacency is measured against the
  library rather than guessed.
- A backfill no longer re-sends what the corpus already holds when the lookup merely failed to
  answer — a repeat POST manufactures a second "installation" agreeing with itself.
- A sandboxed visualizer can read cover art; `beat-tiles` had been drawing white cubes.
- The website names both apps and uses Apple's badges; the README describes the client split the
  code made a month earlier.
- An ambient session no longer wanders into an audiobook: the seed path had gated speech since it
  was written and the continuation path never did, so from the second track on speech was one
  weight of seven.
- `/health/file-responses` reports the stream, artwork and encoder ceilings' counters (ADR-0112's
  follow-up) — the limiters had been enforcing numbers nobody could read.
- `familiar-demo.fly.dev` had served the previous build on every push for a day, and the website
  had not deployed since 09-04: `deploy/fly/Dockerfile` did not copy the new `api-client` package
  (a check now keeps both Dockerfiles honest), and `cloudflare/pages-action` no longer exists
  (`wrangler-action` replaces it). Both verified against what is actually served.

### For people working on it

- **`uv run pytest` can no longer empty a real database** (ADR-0128). It had `DELETE`d every row
  from eighteen tables in whatever `DATABASE_URL` named, and CI's disposable database was itself
  called `familiar`, so the name proved nothing. Tests take `TEST_DATABASE_URL` only, the name
  must end `_test`, and a bare run refuses. `make test` creates and migrates it;
  `make test-services` gives a machine without the compose stack a throwaway Postgres and Redis.
- **The backend is assembled, not imported** (ADR-0130, first domain): `create_app(settings,
  services)`, a `Services` container, and `build_services` as the only place allowed to reach a
  singleton. Soulseek went first; a test builds two apps with two gateways and patches nothing.
  `scripts/lint_boundaries.py` keeps operations HTTP-free.
- **First-party visualizers share an authoring SDK** (ADR-0125): the bridge, the shared effects
  and the event fixtures in `packages/visualizer-sdk`, where four packages had carried six
  byte-identical files each. A Playwright contract test drives every shipped document with the
  same events.
- **`docs/START-HERE.md` is the front door** (ADR-0127): a map, one request traced through the
  current code, five golden paths, and `make doctor` / `make check`. CI fails if a current-state
  doc names a path, make target or pnpm script that does not exist, and `docs/ADR-INDEX.md` is
  generated from the records.
- The Apple client's own restructuring — a package boundary for the application objects, one
  composition root, generated types stopping at repositories (ADR-0122–0124) — is recorded here
  and shipped in `familiar-apple`.

## [0.2.0-beta6] - 2026-09-04

**Eight tags in three days** — `alpha3` and `alpha4` on 2026-09-02, `beta1` through `beta6` on the
3rd and 4th — each cut to get a fix onto the demo or the NAS, none of them with an entry here. One
entry for the lot, reconstructed on 2026-09-14. The line is called beta from `beta1` because that
is what the tags say; nothing about the software changed its mind on the 3rd.

### CLAP leaves the process, and the GPU actually works

- **The embedder is `clapback-embed`**, an external package, installed from PyPI (ADR-0105). torch
  and transformers leave Familiar entirely — 593 MB of packages and a 1.1 GB checkpoint cache that
  had made a recursive `chown` take nine minutes of a seventeen-minute CI build. The ONNX encoders
  ship in the image rather than in the data volume, which a long-lived volume never picks up.
- **The GPU is an opt-in override**, and the reservation is fatal without one — on a machine with
  no NVIDIA driver the previous version refused to start at all. Measured, the GPU costs each
  analysis worker a CUDA context on top of its decode buffer: a 57-minute mix decodes to 2 GB, and
  three workers exhausted a 12 GB container, so the default is two.
- **Whole tracks are embedded by chunked mean** (ADR-0104) instead of the middle ten seconds — two
  rips of one recording with a 1.2 s lead-in difference had measured as far apart as different
  songs. The re-analysis cost was recorded from the machine that ran it: 31.6 s a track, ~230 hours
  for the library, six times the estimate.
- A missing file no longer stalls a 26,000-track re-analysis; one had, four times over eighteen
  hours. The sync's churn guard no longer force-exits any phase that runs longer than two minutes.
  The release smoke test checks the embedder that ships, not the torch that does not.

### Added

- **Ambient mode is a reachable surface again** (ADR-0106, ADR-0107). It was never decided
  against; it went as collateral three times — the Capacitor deletion took its synth, the web
  player's removal its UI, ADR-0077 its routes. The three routes are back for the native apps.
- **Discovery runs every twenty minutes** instead of nightly, **ListenBrainz is a source**
  (Last.fm has had no release API since 2016), owning an artist is enough to be discovered —
  2,614 of 3,453 owned artists had been structurally unreachable — and **discovery can be turned
  off**, visibly (ADR-0099). Source health is state the job acts on, so a source that fails every
  night no longer looks identical to one that works.
- **Rediscovery**: the library you own ranked against what you actually play (ADR-0101). 23,683 of
  26,434 tracks had never been played.
- **The visualizer contract is published**, with a gallery that leads with what ships
  (ADR-0103, superseding ADR-0063). Rendered from `docs/VISUALIZER_API.md` rather than restated.
- **The S3 backup restores.** It was 1,420 lines with no test of any kind; run against real S3 and
  a real Postgres, the restore was appending rather than replacing, a backup that never ran
  reported that it had, and the demo's backups had failed on every run over a DSN option libpq
  does not accept.
- The community cache gains a recording key (ADR-0102, accepted); the Mac app is the MCP stdio
  bridge (ADR-0098); an OpenMediaVault install panel; the admin app has one component tree and its
  colours come from tokens (ADR-0081, ADR-0082).

### Fixed

- **Discovery had crashed every night for nineteen nights on one row** — `MultipleResultsFound`,
  not the rate limit ADR-0099 had blamed — and the new-releases cache had been frozen since
  2026-08-25. `get_new_releases` reads that cache now instead of walking MusicBrainz live on the
  tool-call path, which had hung a host for 240 seconds.
- Similar-tracks and discover no longer offer files that are gone.
- `deploy-dev` verifies the container holds the code it sent; `docker cp` merges, and had left a
  two-day-old `analysis.py` in place.

## [0.2.0-alpha2] - 2026-08-30

Three weeks on from the 0.2 line's first release. That one's headline — Familiar no longer calls a
language model at all — is unchanged. What has landed since is the surfaces that make the analysis
usable, a large amount of deleting, and one feature that had shipped without ever working.

### Music videos, which had never worked

They were merged in August and were inert. Search returned nothing on every query, because the
video service pinned a yt-dlp player client that YouTube answers with storyboard images only, and
three separate code paths turned that failure into an empty list — so a broken search looked
exactly like a library with no matches. "Match Music Video…" appeared in one of seven track menus,
while the player's disabled Watch button told you to use the menu. All of it is fixed: a video now
plays behind the track it belongs to on the Mac, and a failed search says so instead of returning
nothing.

### Added

- **Offline library browsing** on the Mac and iPhone — albums, artists and playlists are cached, so
  browsing works with the server unreachable.
- **Suggested tracks** for Favourites and any playlist: music you already own that fits, each row
  explaining itself with a real pair — "Because you like Fiona Apple — Criminal" — rather than a
  generated label.
- **The artists list toggles between the circle grid and a sortable table**, with track and album
  counts, total time, play count, last played, date added and year range. Sorting is server-side,
  so it sorts the whole library rather than the page you happen to be looking at.
- **Windows is a supported platform**, installed and verified end to end for the first time.
- **Playlists have their own Mac sidebar section**, each one listed, with create, rename and delete
  — none of which the app could do before.
- An MCP host can **navigate the interface and photograph it**, so an assistant can check its own
  work.

### Changed

- **The API has been reorganised.** Tags mean one thing, paths follow function rather than history,
  and endpoints nothing called were deleted. Existing clients keep working: the five `/queue/*`
  paths that moved are aliased, every alias lives in one module (`app/api/routes/compat.py`), none
  of them appears in `openapi.json`, and each answers with `Deprecation: true` and a `Sunset` date
  so anything still calling an old path shows up in logs.
- **The web app is an administration tool.** Three destinations — library, tools, server — with
  listening done in the Mac and iPhone apps.
- Albums are a first-class entity, and **edits you make in Familiar survive the file changing**.
- The phone's tabs are Home, Search and Library.

### Removed

The Capacitor app, the PWA, the web player with its offline stack and listening sessions, and the
server's visualizer hosting — visualizers are now documents in a folder you drop them into.

### Fixed

- The artist endpoints resolved artwork on the request path, costing about four seconds a page.
  That work moved to the background path that already existed.
- Discover's track lists could not start playback at all.
- `updated_since` rejected the timestamp format real clients send.
- "Albums you might want" is precomputed rather than recomputed on every request.

## [0.2.0-alpha1] - 2026-08-10

First release of the 0.2 line, and the biggest change since the project started: **Familiar no
longer calls a language model at all.** The built-in chat is gone from every surface, replaced by an
MCP server that lets Claude Desktop, Claude Code or any other MCP host drive your library with its
own model. The features that mattered most — "make me a playlist based on this album" — no longer go
through a sentence at all; they are generated from the audio analysis directly.

Also in this release: radio, offline ranking, a server-owned queue, event-sourced listening history,
drop-in visualizers, listening sessions, and native macOS and iOS clients that have grown from
listening surfaces into management ones.

### Added

- **MCP server — 36 tools** (`/mcp`) covering search, playlists, favourites, listening history and
  radio. Point an MCP host at Familiar and it can browse your library, build playlists and control
  playback. **The host brings the model; Familiar needs no API key for any of it.**
- **Seeded playlist generation** — `POST /playlists/generate` builds a playlist from a structured
  seed (a track, an album, an artist, a set of artists) using the library's own embeddings and
  features. The "Make a playlist" menu items now call it directly. Playlists are scored as a *set*
  rather than as a sequence of transitions, which is what makes them different from radio.
- **Radio** — endless listening that learns from what you skip and finish, with ambient and radio
  weighting profiles, taste weighting and negative terms. Suggestions arrive in play order, shuffle
  included.
- **Radio works offline** — precomputed ranking manifests mean a plane or a basement still gets
  suggestions, without shipping the ranking engine to every client.
- **Server-owned playback queue** — the queue lives on the server, so it survives a reload and can be
  adopted by another device.
- **Listening history is event-sourced** — every play, skip and completion is recorded with when it
  happened, which is what feeds radio and scrobbling.
- **Scrobbling moved to the server**, so it happens whether or not a browser tab is open.
- **Listening sessions** — listen along with someone else, signalled through your own server rather
  than a third party.
- **Visualizers** — a full-screen visualizer page driven by live audio features, a documented
  contract, and drop-in plugins loaded from a `Visualizers/` directory. Includes **Lyric Storm**,
  which renders the words as a moving field.
- **Weighted shuffle** — shuffle that favours what you actually listen to.
- **Home** — a screen that starts music rather than making you go find some.
- **Native Mac and iPhone apps** — smart playlists, pending review, proposed changes, mixtapes,
  sortable track tables with a column chooser, a music map of 500 artists, embedded Discover, and a
  Settings destination on the phone.
- **Server token** — optional shared-secret auth for the API. **Off unless you configure one**;
  media endpoints stay exempt so speakers and guests keep working.
- **An always-on demo server**, and a website that leads with how to install.

### Changed

- **Chat is replaced by MCP.** The chat box, its history, the provider layer, the Anthropic and
  OpenAI SDKs and the AI settings screen are all gone. Nothing in Familiar calls a model any more —
  an MCP host brings its own, and its key is configured there rather than here.
- **Playlists come from analysis, not from a sentence.** A button whose meaning was already
  unambiguous no longer composes English to ask a model what it meant.
- **Deployment targets** — macOS 14 and iOS 17, for table column customisation and navigation.
- The default branch is now `main`.

### Removed

- **The Spotify favorites import**, which had been unreachable from the app: the modal existed but
  nothing ever opened it. Spotify is still used for artist photos.
- **Chat history** — from the API, from backup and export, and from browser storage. Old backups
  containing it still restore; the field is ignored.

### Fixed

- **Streaming no longer holds a database connection** for the life of a download, which is what
  turned 834 downloads into 83-byte error bodies.
- **Offline caching covers the whole library**, not just the first page of it.
- **Playback reports a play when the track is done with**, not at the halfway mark.
- **The prefetcher no longer starves the track that is playing**, or evicts one an audio element is
  still reading.
- **Auto-download toggles do what they say** — they said "new tracks" and meant all of them.
- **"New releases" no longer leads with release dates that cannot be true.**
- **Network outputs no longer clip track tails** — crossfade is suppressed where the device owns the
  transition.
- **A missing API route returns 404**, rather than the single-page app answering 200 for anything.
- **Embedded Discover** — its track lists render, its play button actually plays, and it no longer
  offers a chat that is not there.
- **The music map's scroll-to-zoom works**, and a small drag no longer eats click-to-focus.
- **The scanner moves `updated_at`** when an upsert takes its conflict branch.

## [0.1.0-alpha9] - 2026-06-11

Ninth alpha — **network audio outputs grow up**: the devices you cast to survive restarts, the volume slider controls them, and casting works out of the box on a LAN without manual config. Plus open PWAs now refresh themselves after a deploy.

### Added

- **Volume slider controls the active network device** — when a WiiM/Sonos/UPnP device is the active "Play To" output, the player volume slider (and mute) now drives the device volume, debounced so a drag sends a single update once you settle.
- **Auto-detected LAN stream base** — `start.sh` detects this host's LAN IP and hands it to network devices, so casting works even when you open the app at localhost/127.0.0.1. Override with `DEVICE_STREAM_BASE_URL` for Tailscale/public access or multi-NIC hosts.

### Fixed

- **Network outputs persist across restarts** — registered "Play To" devices (WiiM/UPnP/DLNA/AirPlay/Chromecast) were held only in memory and vanished on every backend restart or reboot. They're now saved to disk and reloaded on boot, so a device added once stays available.
- **PWA refreshes itself after a deploy** — an open or docked PWA could keep running a stale cached bundle after an update; it now reloads automatically when the new service worker takes control.

## [0.1.0-alpha8] - 2026-06-07

Eighth alpha — **network audio output** arrives: stream from Familiar to a WiiM (and other UPnP/DLNA/AirPlay 2 receivers) over your LAN, with a native iOS AirPlay button in the player. Plus an **un-skip** path so files you skipped during import are no longer gone for good.

### Added

- **Network audio output (WiiM / UPnP / DLNA)** — the "Play To" picker now streams the current track to a network renderer and keeps it in sync with the player (play/pause/seek/next). Devices can be discovered on the LAN or added directly by address. Selecting a device silences the local speakers so you don't get double audio.
- **Native iOS AirPlay** — an AirPlay button in the player opens the system route picker, sending the app's audio to AirPlay 2 devices (a WiiM, HomePod, Apple TV, …) at the OS level.
- **Un-skip skipped imports** — Library → Pending Review has a new **Skipped** tab listing files you skipped during review, with per-track, per-folder, and bulk **Un-skip** to send them back to the review queue. Skipping is no longer permanent.
- **LAN stream base URL** — a runtime `DEVICE_STREAM_BASE_URL` setting so network devices can fetch the audio even when you open the app over Tailscale or a public domain (the device always gets a LAN-reachable URL, regardless of how you reached the app).

### Changed

- **"Merge duplicate artists" moved out of Settings** — it's now a dedicated full-page **Cleanup** browser in the Library sidebar (beside Changes and Review), instead of a tall panel crowding the Library settings section.

### Fixed

- **Network playback to strict renderers** — WiiM/LinkPlay devices now play correctly: the stream metadata advertises the track's real audio type instead of always claiming FLAC, and discovery/playback errors surface in logs instead of being silently swallowed.

### Infrastructure

- CI: release wait-for-CI timeout raised 30 → 60 min.

## [0.1.0-alpha7] - 2026-06-05

Seventh alpha — a major **visualizer overhaul** (a new audio-reactive vaporwave/outrun scene, richer 3D album-art tiles, and synced lyrics) plus a **library/feature cleanup** that consolidates the map browsers and status UI and adds background metadata auto-proposals.

### Added

- **Reactive Terrain visualizer** — a driving vaporwave/outrun scene that locks to the music. Hills rise **per-frequency-band across the landscape** (the spectrum mapped left→right, adaptively normalized so no region is ever inert) under a neon GL wireframe grid; a mood-based **sun/moon** with classic outrun horizontal bars and a soft light aura; **metallic "shards"** scattered across the side terrain that glow as they catch the sun; a **computer-vision detection HUD** that boxes the floating wireframe shapes; procedural **palm trees** whose individual fronds and trunk segments glow to different frequency bands; scrolling road chevrons; a **driving car** (CC0 model, neon edge highlights) with a grounded contact shadow; and a solid, height-shaded **"sound river"** waveform ribbon flowing down the road. Chromatic aberration, bloom, and fog throughout.
- **Beat Tiles visualizer** — the album cover as a grid of **3D box tiles** that pop outward in a wave **rippling from the center** on each onset. **Holographic + embossed foil** side faces (the cover drives a normal map under a fresnel iridescence), a **reflective floor** and soft blurred-cover **backdrop**, a drifting camera with an idle "breathing" wave, and flip-dot **tile flips** on strong beats. The artwork still reassembles and stays recognizable.
- **Scrolling Lyrics visualizer** — an Apple-Music-style **synced lyric column** (current line centered and bright, sung lines fading above, upcoming lines to read ahead) over an ambient **3D field of the song's own words** and a palette "aurora" wash. Synced lyrics are fetched from LRCLIB and **cached per track**.
- **Vibe Map** — a single consolidated library map, replacing the separate map browsers.
- **Background auto-proposals** — a backend service that proposes metadata changes in the background, surfaced in the Proposed Changes panel.
- **Real-time audio analysis** — onset/beat detection (spectral flux) shared across the visualizers so visuals track the actual audio.

### Changed

- **Status UI consolidated** — background-jobs, download, health, proposed-changes, and mixtape-render indicators merged into a single **Status menu**.
- **Full Player now-playing layout** — over a visualizer, the now-playing info uses the transport-bar layout (artwork left, title/artist right) instead of a thumbnail floating over the title.
- **Audio engine analysis tuning** — FFT size / smoothing adjusted so the spectrum reacts tightly to the music.

### Removed

- **Unused library browsers** — Music Map, Ego Music Map, Mood Grid, Spotify Browser, and UMAP Explorer (consolidated into Vibe Map).
- **Unused features** — S3 backup settings, playlist import/export sharing, and the keyboard-shortcuts help overlay.
- **Old visualizers** — Album Kaleidoscope, Cosmic Orb, Frequency Bars, Lyric Storm, and Rain Window (replaced by Reactive Terrain, Beat Tiles, and Scrolling Lyrics).

### Fixed

- **Synced-lyrics fetching** — lyrics no longer linger from the previous track or get overwritten by a late, out-of-order response when skipping quickly between tracks.

### Infrastructure

- New backend migration: a `synced_lyrics` JSONB cache on `tracks` (cached LRCLIB result per track).
- CI: site deploy migrated from GitHub Pages to **Cloudflare Pages**; GitHub Actions runners moved to **Node.js 24**.

## [0.1.0-alpha6] - 2026-05-26

Sixth alpha — adds network audio output routing so playback can be sent to Sonos, WiiM/UPnP, AirPlay, and Chromecast devices directly from the player bar or full player.

### Added

- **Network audio output routing** — new "Play To" selector in the player bar and full player lets you route audio to Sonos, WiiM/UPnP (generic DLNA/OpenHome), AirPlay, or Chromecast devices. "Scan for devices" discovers available outputs on the local network. Switching away from a network device stops it automatically; switching to one while a track is playing starts it immediately
- **UPnP/DLNA/OpenHome output** — covers WiiM streamers and other generic UPnP renderers via `async-upnp-client`; DIDL-Lite metadata (title, artist, album, artwork, duration) sent with each play command
- **AirPlay output** — native AirPlay 1/2 support via `pyatv`
- **Chromecast output** — cast to any Google Cast device via `pychromecast`

### Infrastructure

- iOS build number bumped to 11
- Deploy script SSH user changed from `root` to `jeff`

## [0.1.0-alpha5] - 2026-05-18

Fifth alpha — focused on reliability fixes across PWA playback, iOS audio, and first-run Docker setup for macOS, plus Opus format support and listening session simplification.

### Added

- **Opus audio format support** — `.opus` files are now recognized, scanned, and playable

### Changed

- **Listening sessions simplified** — 2D spatial room and FamiliarPicker avatar chooser removed; per-user reactions retained; session kick corrected
- **AI playlist naming** — creative naming dropped; playlists now use the user's original request as the name directly
- **iOS lock screen controls** — 15-second skip commands removed from the lock screen control set
- **Dynamic search placeholder** in the library browser now reflects the active tab (Artists, Albums, Tracks, etc.)

### Fixed

- **Continuous playback (PWA)** — a transient buffering stall near the end of a track could silently block queue advancement, leaving the player silent indefinitely; playback now always advances when a track ends regardless of prior buffering state
- **Stall recovery (PWA)** — on a slow connection the audio element can buffer and stall mid-track; the browser's `canplay` event fires when data is ready but does not guarantee auto-resume; the player now calls `play()` explicitly on recovery so the track resumes without user intervention
- **Continuous playback (PWA) regression guard** — added integration tests asserting that `engine.load()` and `engine.play()` are invoked after `ended`, that a `waiting` stall on the current track does not suppress queue advancement, and that stall-recovery via `canplay` is correctly gated on `isPlaying` state
- **macOS Docker setup: music library not mounting** — `MUSIC_LIBRARY_PATH=~/Music` in `.env` was not expanded by Docker Compose, causing the container's `/music` to be empty; `start.sh` now exports the expanded absolute path so Docker picks it up correctly
- **macOS Docker setup: blank `MUSIC_LIBRARY_PATH`** now shows a clear warning instead of falling through silently
- **iOS now-playing / lock-screen metadata** — `playing` event now emits on the first non-zero `timeUpdate` per track, fixing stale metadata on the lock screen and in CarPlay
- **iOS audio engine hardening** — audio interruptions (phone calls, Siri) handled correctly in `NativeAudioEngine`; temp files cleaned up via RAII wrapper; audio analysis tap race condition fixed
- **Full Player: music video layout** — incorrect clip offset, overlapping search view, and stray thumbnail element removed
- **Artist alias race condition** — `ON CONFLICT DO NOTHING` prevents a crash when registering artist aliases concurrently during library scan
- **AI artist playlists** — fixed playlist generation for artist-scoped queries

### Infrastructure

- **`update.sh`** — one-command update script: pulls the latest Docker image, refreshes all scripts from the master ZIP (preserving `.env`), and restarts Familiar
- **`Update Familiar.command`** — double-clickable macOS wrapper for `update.sh`; no Terminal needed for future updates
- `MACOS.md` and `INSTALLATION.md` updated to reference the new update scripts
- `start.sh` script version bumped to semver format to match the Docker image version, eliminating a spurious "scripts outdated" warning that fired on every run
- Beginner macOS install guide updated: drag-from-Finder tip promoted as primary method, "no tracks after scan" troubleshooting entry added, update instructions simplified to one step
- CI: pinned pnpm to v10, migrated `onlyBuiltDependencies` config to `pnpm-workspace.yaml`, bumped Node.js to 22

## [0.1.0-alpha4] - 2026-05-03

Fourth alpha — headline changes are CarPlay support, real-time listening sessions with a spatial 2D Room and beat-synced avatars, mixtape MP3 export with crossfades, and the canonical-artists model rolled out across the library and discovery surfaces.

### Added

- **CarPlay support** (iOS) — browse Favorites, Library (Recently Played, Artists, Albums), and Playlists from the car via native CarPlay templates. Tap any track to start playback; lock-screen now-playing metadata and favorite state stay in sync as the queue advances
- **Listening sessions** — host streams the audio you're playing over WebRTC to friends in real time. Open the Radio panel to create a session, share the code or link, and friends can join from any browser without being on your network. Participant list with kick, in-session chat, optional password, and live ICE/TURN diagnostics
- **2D Room for listening sessions** — avatars now occupy a spatial stage in the session panel: host on a DJ booth at the back (with crown + plinth glow), listeners and guests arranged as a crowd in front. Positions are deterministic from `user_id` so every client sees the same room without any extra wire traffic
- **Beat-synced avatar motion** — when something is playing, every avatar in the room bobs in unison to the host's track BPM (threaded through the 1Hz playback broadcast's `track_meta`). Falls back to a gentle 2.6s idle bob when paused or when no BPM is available; track changes pulse the room with a 1.2s glow
- **`VITE_SESSIONS_RELAY_URL`** build-time env var pointing at the public signaling relay (`familiar-sessions`); falls back to same-origin for local dev
- **`AudioEngine.getOutputStream()`** capability — Web Audio engine exposes a `MediaStream` from a lazy `MediaStreamAudioDestinationNode` off masterGain, used for WebRTC streaming
- **Hook test coverage** for the new session machinery — 20 vitest cases across `useListeningSession` (connect lifecycle, message dispatch, malformed-payload safety, leave/unmount cleanup) and `useWebRTCStreaming` (peer add/remove, guest renegotiation cleanup, host-disabled fallback)
- **CarPlayCoordinator vitest suite** — 8 cases covering startup snapshot sync, reconnect refresh, favorite/playlist track selection, cached-favorites fallback, and partial-builder-failure resilience

### Changed

- **CarPlay browse refresh is now partial-failure resilient** — coordinator uses `Promise.allSettled` with per-builder fallbacks, so a single failing backend call (e.g. flaky `playlistsApi.list`) no longer blanks every CarPlay tab. Coordinator also early-returns with a clear log when no API origin is configured, instead of silently hammering relative URLs
- **Diagnostic instrumentation** for the CarPlay data flow — `[CarPlay]` NSLog lines in the Swift bridge/scene/plugin and matching `log.info` lines in the JS coordinator make a single simulator boot enough to pinpoint which gate fails (scene attach, listener registration, profile/origin checks, builder failures, sync calls)

### Compatibility

- iOS host (listening sessions) is intentionally deferred — `CapacitorEngine` doesn't implement `getOutputStream()`. Listeners on iOS still join other people's sessions, and the panel surfaces a clear "host from a desktop browser" notice if you try to host on iOS
- CarPlay requires the iOS app installed via TestFlight and a CarPlay-compatible head unit (or the Xcode CarPlay simulator for development). The app must have at least one profile selected and a server URL configured before CarPlay tabs will populate

## [0.1.0-alpha3] - 2026-04-22

Third alpha — headline change is opt-in OpenAI-compatible LLM provider support alongside Anthropic, so installs can point at Groq, Together, OpenRouter, LocalAI, vLLM, llama.cpp, LM Studio, or Ollama's `/v1` endpoint. Also ships the public landing page at [familiar.seethroughlab.com](https://familiar.seethroughlab.com).

### Added

- **OpenAI-compatible LLM provider** — set `LLM_PROVIDER=openai` to route chat + playlist naming through any OpenAI-compatible server. Configurable `OPENAI_API_KEY`, `OPENAI_BASE_URL` (optional; defaults to api.openai.com), `OPENAI_CHAT_MODEL`, and `OPENAI_UTILITY_MODEL`
- **Provider abstraction** for chat + utility LLM calls — service layer is no longer tied to the Anthropic SDK; each provider owns its own conversation-and-tool loop and yields a normalized event stream
- **Tool-schema translation** — the 31 library tools are defined once and re-serialized to OpenAI function format at call time, with fallback for servers that reject `tool_choice="required"`
- **LLM provider selection UI** — radio toggle in Settings > AI, OpenAI status row in the API Keys panel, provider-aware copy in the chat warning banner
- **Diagnostics payload** now reports `llm_provider`, `has_openai_config`, and `active_provider_configured`
- **Public landing page** at familiar.seethroughlab.com — restyled to match the app's visual identity, expanded install guidance, sticky Install CTA, GitHub Pages workflow

### Changed

- Chat readiness (`/chat/status`) and route guards now check the *selected* provider rather than assuming Anthropic, so selecting OpenAI mode without OpenAI credentials correctly reports `configured=false`
- Exception sanitization recognizes both `anthropic.*Error` and `openai.*Error`, with auth-error copy that names the active provider

### Compatibility

- **Fully backward-compatible.** Default provider remains Anthropic; installs with only `ANTHROPIC_API_KEY` set see zero behavior change. No `settings.json` migration required — new fields default to null and fall back to env vars via existing precedence rules

## [0.1.0-alpha2] - 2026-04-17

Second alpha — focused on first-run UX, Spotify workflow improvements, LLM discovery tools, and reliability hardening across audio playback, scanner, and CI/release infrastructure.

### Added

- **Home entry screen and onboarding prompts** for first-time users
- **ARM64 native Docker support** — all dependencies including PyTorch now have arm64 wheels; release builds produce multi-arch manifest lists
- **CLAP smoke tests** — standalone script and CI job verifying PyTorch + CLAP work on both amd64 and arm64
- **New LLM tools** — new releases, discovery, and Spotify-unmatched track handling
- **Spotify endpoints** — `GET /spotify/unmatched` and `GET /spotify/stats`
- **Audio analysis diagnostics and metrics tracking** with iOS native analysis improvements
- **Beginner-friendly macOS installation guide** with start.sh/stop.sh scripts, platform detection, pre-flight checks, 8GB RAM warnings, and post-start health check
- **macOS Docker Compose override** switching journald logging to json-file (journald is Linux-only)
- **Sortable track lists on mobile**
- **Heavy pytest suite** (`FAMILIAR_HEAVY_TESTS=1`) for real CLAP inference
- **macOS Docker Compose integration CI job** booting the full stack

### Changed

- **Unified Anthropic model selection** in backend
- **Optimized Spotify sync** with artist pre-filtering and auto-favoriting
- **FrequencyBars visualizer** — refined colors and intensity
- **Release workflow fully moved to GitHub-hosted runners** with matrix-by-native-arch build (ubuntu-latest for amd64, ubuntu-24.04-arm for arm64), eliminating QEMU emulation
- **iOS CI tests** now run on the self-hosted macOS runner
- **CI hardened against transient network issues** — uv/pnpm caching, HTTP timeouts, fetch retries, persistent buildx cache, Dockerfile ENV for in-image package managers

### Fixed

- **0-byte audio files rejected in scanner** — no more stuck `skipped` tracks with NULL metadata
- **Transcoding hardened** — per-track locking, error recovery, safer defaults; playback retries once before skipping on transcode/load errors
- **Reduced audio clicking** by disconnecting idle effects from the audio graph
- **Scroll-to-current-track** works correctly with lastPlayed sort and weighted shuffle
- **Favorites listing** excludes non-active tracks
- **Docs cleanup** — outdated `/admin` references replaced with current setup instructions; beginner guide uses ZIP download instead of `git clone`; `MUSIC_LIBRARY_PATH` documented in `.env.example`

### Infrastructure

- CI and release workflows follow a clear split: self-hosted runners for everyday CI, GitHub-hosted runners for cutting releases
- Docker Build and E2E Tests in CI are advisory (`continue-on-error: true`) while the self-hosted NAS runner's upstream network is unreliable for long multi-stage builds

## [0.1.0-alpha1] - 2026-03-31

First alpha release of Familiar — an LLM-powered local music player that combines library management with AI-powered discovery.

### Added

#### Core
- **AI-powered music chat** using Claude API with tool use — natural language playlist creation and music discovery through conversation
- **Local music library scanning** with metadata extraction (MP3, FLAC, M4A, OGG, AIFF)
- **Multi-profile support** for household use (profile-based, no traditional auth)
- **PWA support** with offline playback, IndexedDB track caching, download queue, and playlist cache
- **Settings panel** for library management and configuration (API keys set via environment variables)
- **Version display** and **update checker** with configurable release channel (stable/beta/alpha/disabled)

#### Audio Analysis
- **Audio analysis** with librosa for BPM, key, energy, valence, and audio features
- **CLAP embeddings** for semantic music search (optional, `DISABLE_CLAP_EMBEDDINGS=true` to skip)
- **Per-phase analysis versioning** — independent version tracking for features (`FEATURES_VERSION 8`), embeddings (`EMBEDDING_VERSION 6`), and melodic (`MELODIC_VERSION 6`) phases; bumping one phase no longer forces re-running others
- **Audio analysis overhaul** — key detection (Krumhansl-Kessler), acousticness (weighted composite), instrumentalness (silero-vad ONNX), speechiness (VAD + RMS), expanded valence model, per-feature confidence scores, cross-validation against external features
- **48 CLAP-based mood/genre/instrumentation/energy tags** with GIN-indexed JSONB storage
- **Deep track analysis** — per-track musical analysis generating downloadable Markdown reports (harmonic, rhythmic, timbral, structural, melodic transcription via basic-pitch MIDI)
- **Melodic analysis** — density-based phrase detection, fixed-window register movement, interval histograms
- **Loudness measurement** — EBU R128 loudness (`loudness_lufs`, `track_peak`, `replaygain_track_gain`) with ReplayGain tag fallback
- **AcoustID result caching** in database to avoid repeated API calls
- **FLAC remux** for PTS-less files (auto-detects and losslessly re-muxes via ffmpeg)
- **AIFF playback** via on-the-fly ffmpeg transcoding to FLAC
- **Community analysis cache** — cache hits populate deep_scalars and analysis_detail, potentially skipping entire local analysis pipeline
- **Library scan in separate process** with 8-hour timeout and 5-minute stall detection

#### Library Browser
- **Sidebar navigation** — persistent sidebar (desktop) with collapsible icon-only mode; mobile bottom nav with slide-up "More" sheet
- **Library browser views** — Album Grid, Artist Grid (with artwork and Last.fm/Spotify/album art fallback), Mood Grid (configurable axes), Music Map (ego-centric layout), Track List (sortable columns)
- **Virtualized album and artist grids** — `@tanstack/react-virtual` row-based virtualization on desktop; mobile retains infinite scroll
- **Alphabet bar** — hover-reveal A-Z navigation for lists with 100+ items, touch-drag with haptic feedback on mobile, instant scroll-to-index via sparse page fetching
- **Multi-select & context menus** — shift-click/ctrl-click selection, selection toolbar for batch actions, right-click context menu on tracks everywhere (player bar, full player, artist detail, favorites, playlists, library browser)
- **Sidebar context menus** — right-click any sidebar item for contextual actions (play, shuffle, queue, download ZIP, edit, duplicate, delete, etc.)
- **Sortable columns** in all playlist views with tri-state sort cycle and persistent sort preferences via localStorage
- **Column resizing** in playlist track lists

#### Playlists & Smart Playlists
- **Smart playlists** with rule-based track filtering, mood tag rules, and external track support
- **Ephemeral playlists** — LLM-generated playlists appear in "Unsaved" section until explicitly saved or dismissed
- **Create Empty Playlist** button next to Playlists section header
- **Playlist Discovery Mode** — AI playlists can suggest tracks you don't own, with `identify_track`, `get_similar_tracks_external`, and enhanced `queue_tracks` tools
- **Weighted random shuffle** with preset-driven track selection
- **Now Playing indicator** — green highlight and animated equalizer icon on currently playing playlist

#### Audio Playback & Effects
- **Audio engine abstraction** with registration pattern — `WebAudioEngine` for web, `CapacitorEngine` for iOS
- **10 real-time audio effects** — 3-Band EQ, Compressor, Reverb (5 algorithmic presets), Delay (ping-pong stereo), Filters (HP/LP), Stereo Width, Saturation (warm/tape/hard), Chorus, Tremolo, Bitcrusher
- **20 audio presets** — Lo-Fi, Late Night, Club, Telephone, Underwater, 80s Gated, Warm Vinyl, Live Concert, Studio Polish, Bass Boost, Dreamy, Wide Stereo, Analog Warmth, Retro 8-Bit, Thick & Lush, Vintage Amp, Psychedelic, Synthwave, Broken Radio, Spoken Word; plus custom preset save/load
- **Volume normalization** — track/album/auto modes, target LUFS, preamp, clipping prevention
- **Unified queue system** — lazy queue materializes tracks; all queue operations work identically regardless of playback source
- **Shuffle All** for large libraries — server-side `ORDER BY random()` with just-in-time metadata fetching
- **Docked Queue Panel** on desktop with drag-to-reorder, click-to-jump, remove, clear all
- **Crossfade** and transition tracking to prevent double-advancing
- **iOS background playback** — hybrid audio mode switches between Web Audio (visualizer) and direct playback (background)

#### Visualizers
- **Visualizer API** for community-contributed visualizers with full access to track metadata, audio features, real-time audio data, and timed lyrics
- **Built-in visualizers**: FrequencyBars, AlbumKaleidoscope, LyricStorm, LyricPulse, CosmicOrb, ColorFlow, Non-Places, Rain Window (Three.js/GLSL), Music Video
- **Fullscreen mode** in Full Player with auto-hiding controls

#### Discovery & Metadata
- **Ego-centric Music Map** — select any artist to center; 200 most similar artists radiate outward; lasso selection to create playlists; Figma-style controls (drag, space+drag, scroll zoom up to 15x)
- **3D Explorer audio previews** — hover to hear crossfaded previews of representative tracks
- **Semantic search** — `semantic_search` LLM tool uses CLAP text embeddings for natural language queries
- **Proposed Changes system** — LLM suggests metadata fixes via review queue with approve/reject/apply; MusicBrainz and Cover Art Archive integration
- **Duplicate artist detection** — `find_duplicate_artists` and `merge_duplicate_artists` LLM tools
- **Proactive album art downloading** from Cover Art Archive, Last.fm, and Spotify
- **Generative album art** — deterministic artwork generated from audio analysis features for albums without cover art, with vinyl label overlay
- **New Releases detail page** — `/new-releases` with infinite scroll, search, show/hide dismissed/owned, sidebar entry with live count
- **Track metadata editing** — tabbed modal (Basic, Extended, Sort, Lyrics, Analysis) with write-back to audio file tags
- **Bulk metadata editing** — dedicated endpoint for multi-track edits with common value pre-population
- **Album/artist name normalization** — case-insensitive, diacritics, quotes, dashes, whitespace; feat./ft./featuring suffix stripping
- **Last.fm similar artists** with match scores
- **LLM tools** (30+) — library search, feature distribution, mood tags, Spotify playlist import, metadata correction, semantic search, and more

#### Integrations
- **Spotify integration** — favorites sync, playlist import, GDPR data import, external favorites for unmatched tracks
- **SpotifyCompat wrapper** — handles Nov 2024 and Feb 2026 Spotify API breaking changes with centralized rate limiting (1 req/sec, 429 retry, UI countdown)
- **Last.fm scrobbling** support
- **Subsonic API** at `/rest` for CarPlay and native music app support (play:Sub, Amperfy, Symfonium)
- **Music video downloads** from YouTube via yt-dlp with auto-update

#### Offline & Downloads
- **Offline-first architecture** — IndexedDB (Dexie) for track storage, playlist caching, download queue with persistence and resume
- **Auto-Download Toggle** — enable on any playlist, smart playlist, or favorites for automatic offline sync
- **Downloads view** with total count, storage size, multi-select bulk delete, clear all
- **Downloaded-only filter** in library, playlists, and smart playlists
- **Album download** button in album header

#### Data Management
- **Library Export/Import** for migration — export metadata, analysis, embeddings, fingerprints, user overrides; intelligent matching (file_hash, acoustid, ISRC, MusicBrainz, fuzzy); gzip compression (~100MB to ~15MB)
- **S3 backup** with file size tracking, moved to global admin
- **Play history tracking** — records after 30s AND (50% or 4min), same rules as Last.fm scrobbling
- **Import quality comparison** — duplicate detection compares format tier, bitrate, sample rate, bit depth with one-click replace/skip/import

#### UI & UX
- **Toast notification system** using Sonner with loading/promise toasts and retry logic
- **Background jobs indicator** — spinner in header with detailed progress, phase labels, queue counts
- **Proposed Changes indicator** — amber badge with pending count and quick preview
- **Remote frontend logging** — logs shipped to backend via IndexedDB batching for remote diagnosis
- **Debug Settings panel** — platform detection, audio engine state, live console viewer
- **Themed scrollbars** matching dark/light theme
- **Dynamic viewport height** (`100dvh` with `100vh` fallback) and safe-area padding
- **Favorite toggle** in context menu with heart icon status
- **Auto-scroll** to currently playing track
- **Store search links** dropdown on unmatched favorites and missing tracks
- **Purchase links** for external tracks (Bandcamp, Spotify, Last.fm)

#### Infrastructure
- **Backend**: Python FastAPI with async SQLAlchemy, PostgreSQL (pgvector), Redis
- **Frontend**: React + TypeScript + Vite + Tailwind + Zustand (pnpm workspace monorepo)
- **Docker deployment** with multi-service compose, CPU-only PyTorch
- **CI pipeline** — backend (migration lint, ruff, mypy, 3 test suites), frontend (ESLint, guardrails, unit tests, bundle budget), iOS (xcodebuild), Docker build, E2E (Playwright)
- **Release workflow** — git tag triggers Docker image build and GitHub release
- **iOS app** via Capacitor with native Swift — deploy-device and release-testflight scripts
- **Lower/trim functional indexes** on PostgreSQL for faster library queries
- **Task session factory** with proper pool tuning for background tasks
- **Batch track enrichment** endpoint and album prefetching in ArtistDetail

### Known Issues

- Audio analysis can be memory-intensive on systems with <8GB RAM
- Audio effects not available on iOS (require Web Audio routing which breaks background playback)

[0.1.0-alpha9]: https://github.com/seethroughlab/familiar/releases/tag/v0.1.0-alpha9
[0.1.0-alpha8]: https://github.com/seethroughlab/familiar/releases/tag/v0.1.0-alpha8
[0.1.0-alpha7]: https://github.com/seethroughlab/familiar/releases/tag/v0.1.0-alpha7
[0.1.0-alpha6]: https://github.com/seethroughlab/familiar/releases/tag/v0.1.0-alpha6
[0.1.0-alpha5]: https://github.com/seethroughlab/familiar/releases/tag/v0.1.0-alpha5
[0.1.0-alpha4]: https://github.com/seethroughlab/familiar/releases/tag/v0.1.0-alpha4
[0.1.0-alpha3]: https://github.com/seethroughlab/familiar/releases/tag/v0.1.0-alpha3
[0.1.0-alpha2]: https://github.com/seethroughlab/familiar/releases/tag/v0.1.0-alpha2
[0.1.0-alpha1]: https://github.com/seethroughlab/familiar/releases/tag/v0.1.0-alpha1
