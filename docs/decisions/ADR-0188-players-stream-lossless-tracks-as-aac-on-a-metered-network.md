# ADR-0188: Players Stream Lossless Tracks as AAC on a Metered Network

Status: accepted

Date: 2026-12-06

Implementation:
- **Point 5, server, 2026-12-06 (familiar#497).** `report-playback-error` clears every cached
  encode of the track (`TRANSCODE_TARGETS` in `routes/tracks/streaming.py`). The test for a
  damaged `.aac.m4a` failed on the old code. Deployed to the NAS the same day.
- **Points 1 to 3, Android, before this record (familiar-android#4).** Checked on a phone: with the
  home Wi-Fi marked metered, a track from a FLAC album played through the AAC decoder, and the
  next one played through the FLAC decoder once the Wi-Fi was unmetered. Point 4 does not arise
  on Android, which has no play cache yet.
- **Not yet:** the Apple player (points 1 to 4).

Extends [ADR-0118](ADR-0118-a-phone-downloads-lossless-tracks-as-aac.md)

Proposed with [ADR-0189](ADR-0189-an-aac-encode-starts-before-the-player-asks-for-it.md), which makes
this one fast. Either can be built first.

## Context

ADR-0118 gave `GET /tracks/{id}/stream` a `?format=aac` parameter. A lossless source is encoded to
256 kbps AAC in MP4, once, and cached in `data/transcode_cache/{id}.aac.m4a`. A lossy source is sent
unchanged. It decided the parameter for **downloads** only (point 7). In its Consequences it named
streaming at AAC on cellular as "the obvious next use", left for "a separate decision, when someone
asks for it". It gave two reasons for holding back:

- streaming at AAC changes what is *heard*, not only what is stored;
- the play cache would then hold two formats of one track.

**That decision has now been asked for, and one client has already been built ahead of it.**
familiar-android#4 (2026-12-06) streams with `?format=aac` when Android reports the active network
as metered. It has a device setting, "Smaller streams on mobile data", which is on by default.
It was checked on a Galaxy A12 against the NAS:

- with the home Wi-Fi marked metered, a track from a FLAC album played through the phone's AAC
  decoder;
- with the Wi-Fi back to normal, the next track on the same album played through its FLAC decoder.

ADR-0184 point 5 says the Android app follows the rules the Apple apps follow. Here there was no
rule to follow, so this record writes it down.

What the Apple apps do today, read 2026-12-06 on `familiar-apple` main:

- **Downloads** use `DownloadFormat` (`Sources/FamiliarKit/DownloadFormat.swift`), set in Settings
  as "Smaller files" or "Original quality". The default is AAC on the phone and the original on
  the Mac.
- **The player always streams the original.** Nothing under `Sources/` or `App/` checks
  `NWPath.isExpensive` or `isConstrained` before playback. The only other `?format=aac` request
  is `RecapStore.swift:138`.

On the server, one detail matters once players stream AAC.
`POST /tracks/{id}/report-playback-error` (`backend/app/api/routes/tracks/streaming.py:255`)
clears a damaged encode so that a retry may work. It removes only `{id}.flac` (line 278). A
damaged `{id}.aac.m4a` is never cleared: the player is told `skip`, and every later request is
served the same damaged file.

## Decision

1. **A player streams with `?format=aac` when the network costs money.** That means a metered
   network on Android (`ConnectivityManager.isActiveNetworkMetered`). On Apple platforms it means
   an expensive or constrained path (`NWPath.isExpensive || NWPath.isConstrained`). Otherwise the
   player asks for the original. The server decides nothing new. A lossless source becomes AAC
   and a lossy one is sent unchanged, exactly as for downloads (ADR-0118 point 2).

2. **The choice is made once per track, when the track is first opened, and kept while it plays.**
   A stream is read in range requests, and a later range from a different file would be garbage
   mid-track. So moving from Wi-Fi to cellular changes the next track, never the one playing.
   Android's `StreamChoice` (`core/.../StreamChoice.kt`) is the reference. The Apple port carries
   its tests (ADR-0184 point 5, in reverse).

3. **It is a device setting, on by default on phones and off by default on Macs.** These are the
   defaults `DownloadFormat` already has, for the reason ADR-0118 point 6 gives: data is scarce on
   a phone and not on a Mac. A Mac on a phone's hotspot is the one case the Mac default gets wrong,
   and the setting is there for it. It sits beside "Smaller files" for downloads, not merged with
   it: one is about what a device keeps, the other about what a network carries.

4. **A play cache keys its entries by the URL requested, format included.** An AAC stream and the
   original are two entries, never one track overwritten by the other. ADR-0118 point 8 still
   holds: a cached stream is promoted to a download only if its format matches the download
   setting. That answers ADR-0118's second reason for waiting.

5. **`report-playback-error` clears every cached encode of the track**, `{id}.aac.m4a` as well as
   `{id}.flac`. It answers `retry` if it removed either.

## Alternatives Considered

- **The server always sends one compact format** ("transcode everything to AAC"). Every client
  would see a single format, and sizes would be predictable. Rejected because:
  - it encodes lossy files a second time, which loses quality and saves little;
  - it takes the original away from the Mac and from network speakers (WiiM), which play FLAC
    today;
  - it puts an encode on the NAS behind every play by every client.

  It was weighed and rejected in conversation on 2026-12-06 before this record was drafted.
- **The server decides by the address it was reached at**, for example AAC for anything arriving
  over Tailscale. That would mean one rule for every client and no client code. Rejected: the
  server cannot see what the network costs. A phone on Tailscale may be on home Wi-Fi, and a
  phone on the LAN may be on a hotspot. ADR-0029 also keeps device preferences off the server.
- **Lower the quality for streaming (128 or 192 kbps).** That saves more data. Rejected for now:
  it would need a second cached encode per track, and ADR-0118 point 3 chose 256 kbps so that the
  cached file serves downloads and streams alike.
- **Switch format mid-track when the network changes.** That would follow the network exactly.
  Rejected: range requests against two different files break playback (point 2), and a track is
  a few minutes long.
- **Leave it to each app, unrecorded.** That is what happened on Android. Rejected: it is the
  "separate decision" ADR-0118 asked for, and two apps deciding separately would drift.

## Consequences

- **Positive:** a phone on cellular uses about a quarter of the data for a lossless library: 9 MB
  instead of roughly 35 MB for a four-minute track (ADR-0118's measured ratio).
- **Positive:** the same cached encode serves downloads and streams, so a track downloaded small
  has already been streamed small, and the other way round.
- **Tradeoff:** the first play of a lossless track on cellular waits for its encode. ADR-0118
  measured 12.4 s for a 4:32 FLAC on the NAS. On the Android test, the track was still buffering
  7 s after the tap. ADR-0189 is the decision about that wait.
- **Tradeoff:** `data/transcode_cache` grows with what is streamed on cellular, not only with what
  is downloaded, and nothing evicts it (ADR-0118 Consequences). A size cap becomes likelier to be
  needed, but this record does not add one.
- **Tradeoff:** what is heard on cellular is AAC, not the original. The setting is the way out for
  anyone who would rather spend the data.
- **Follow-up:** the Apple player half: `NWPath` cost, the per-track choice with ported tests, the
  setting, and the play-cache key.
- **Follow-up:** point 5 on the server, with a test that a damaged `.aac.m4a` is cleared and
  answered `retry`.
