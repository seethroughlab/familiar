# ADR-0189: An AAC Encode Starts Before the Player Asks for It

Status: accepted

Date: 2026-12-06

Implementation:
- **Points 1, 2, 4 and 5, server, 2026-12-06 (familiar#497).** `POST /tracks/stream/prepare` and
  capability `stream.prepare`. `_ensure_encoded` is the cache-or-encode step shared with
  `/stream`, and a semaphore of one keeps background encodes to one of the four encoder slots.
  Tests are in `tests/test_stream_prepare.py`. Deployed to the NAS the same day.
- **Point 3, Android, 2026-12-06 (familiar-android#5).** `PrepareAhead` in `:core` and
  `StreamPreparer` in `:api`. Checked on the phone with the Wi-Fi marked metered:
  - track 3 of a FLAC album, encoded on demand, took about 6 s to start;
  - track 4, prepared while 3 played, took under 1 s.

  The NAS encoded each track in 2 to 6 s, not the 12.4 s in Context.
- **Not yet:** the Apple player (point 3).

Extends [ADR-0118](ADR-0118-a-phone-downloads-lossless-tracks-as-aac.md)

Proposed with [ADR-0188](ADR-0188-players-stream-lossless-tracks-as-aac-on-a-metered-network.md),
whose first-play wait this removes for every track but the first. Either can be built first.

## Context

`GET /tracks/{id}/stream?format=aac` serves nothing until the encode is complete.
`_get_or_transcode` (`backend/app/api/routes/tracks/streaming.py:192`) runs ffmpeg into
`data/transcode_cache` and only then calls `stream_file` on the result. That is deliberate.
ADR-0118 point 3 encodes with `+faststart`, which writes the `moov` atom at the front once the
whole file is known. A file with `moov` at the front opens without a read to the end, has a
`Content-Length`, and answers range requests, which is what seeking and `AVAudioFile` need.

For a download the wait goes unnoticed. For a player it is the gap between pressing play and
hearing anything:

- ADR-0118 measured 12.4 s for a 4:32 FLAC on the NAS, on one core
  (`backend/app/api/concurrency.py`, the comment above `MAX_CONCURRENT_ENCODES`).
- On 2026-12-06 the Android app (familiar-android#4), on a network marked metered, was still
  buffering a FLAC album's track 7 s after the tap.

**After the first request the cache answers at once.** The wait belongs to the first play of each
lossless track, which on cellular is most plays of anything not heard on cellular before.

**A player knows what comes next. The server does not.** The playback session, queue included,
belongs to the device (ADR-0028).

`MAX_CONCURRENT_ENCODES = 4` (`concurrency.py:240`) bounds ffmpeg runs, and waits rather than
refuses. The per-`(track, target)` lock in `_get_or_transcode` makes a second request for a
track being encoded wait for that encode rather than start another.

## Decision

1. **A new endpoint asks the server to have encodes ready:
   `POST /tracks/stream/prepare`, body `{"track_ids": [...], "format": "aac"}`, at most four ids.**
   It answers `202` straight away. For each id whose source is lossless (`is_lossless_source`,
   ADR-0118 point 2) and has no fresh cache entry, it starts the same `_get_or_transcode` encode in
   the background. Ids that are lossy, already cached or unknown are skipped without an error. The
   response lists which ids were started, for tests and logs, and clients need not read it.

2. **Preparing never delays a listener who is waiting.** Background encodes run one at a time
   across the server, inside the existing bound of four. On-demand requests keep the other three.
   A request for a track already being prepared waits on that encode through the existing
   per-track lock, so the work is never done twice and the wait is shorter than starting again.

3. **A player that has chosen AAC for the queue prepares the next two tracks** each time a track
   starts, and again when the queue changes. Two tracks cover the next track and a skip past it,
   and one at a time on the server keeps that cheap. The first track of a session still waits,
   because there was nothing to prepare it from.

4. **The streamed bytes do not change.** A prepared encode is the same cached file an on-demand
   request would have made. Downloads, `Content-Length`, ranges and `Cache-Control` behave as they
   do today.

5. **Contract v1 holds** (ADR-0113). This is a new endpoint, a new capability
   (`stream.prepare`, ADR-0168), and nothing else changes. A server without it answers `404`,
   and a player then just doesn't prepare.

## Alternatives Considered

- **Serve the encode while it is being written.** The first track would start in about a second
  too. Rejected for now:
  - A file with `+faststart` cannot be sent before it is finished, because its `moov` comes last
    in the writing and first in the file.
  - A fragmented MP4 or ADTS stream could be sent as it is made. But it would have no
    `Content-Length` and no range support until done, so seeking breaks during the encode.
  - It would be a second, differently laid-out file beside the cached one, or the cached file
    would change shape for downloads too, and `AVAudioFile` opening it offline is not proven.
  - Worth reopening if the first-track wait turns out to matter more than the rest.
- **The player prefetches with an ordinary range request** (`Range: bytes=0-1` on the next
  track). No new endpoint. Rejected:
  - the request holds a file-response slot (ADR-0112) and a connection for the whole encode,
    12 s or more;
  - the client has to know which tracks are lossless to avoid fetching lossy ones for nothing;
  - a client timeout cancels nothing on the server but looks like a failure on the phone.
- **Encode every lossless track, or every favourite, ahead of time.** No first-play wait at all.
  Rejected for the reason ADR-0118 gave: it spends disk on the whole library (a quarter of its
  lossless size) before anyone asks, and it ties up cores for hours. Preparing two tracks ahead
  costs only what will very likely be played.
- **The server guesses the next track from the album.** No client change.
  Rejected: the queue is the device's (ADR-0028); shuffle, a skip or a playlist defeats the
  guess, and a wrong guess spends a core on something nobody plays.
- **A faster encoder.** `libfdk_aac` is not in the image (`services/flac_remux.py`, the comment on
  `AAC`), and the built-in `aac` encoder does not use several cores for one stream. That would cut
  the wait, not remove it.

## Consequences

- **Positive:** on cellular, every track after the first in a session starts as fast as a cached
  file, which is as fast as the original.
- **Positive:** downloads gain too. A player that prepared a track has already encoded it for a
  later "Smaller files" download.
- **Tradeoff:** a skipped or abandoned queue leaves up to two encodes nobody heard. They cost a
  core for about 12 s each and stay in a cache that nothing evicts (ADR-0118 Consequences).
- **Tradeoff:** one background encode at a time means a burst of queue changes prepares slowly.
  That is preferred to taking cores from listeners and analysis.
- **Tradeoff:** the first track of a session still waits.
- **Follow-up:** the server endpoint, capability and tests:
  - lossy and cached ids are skipped;
  - a prepare and an on-demand request for one track produce one encode;
  - background encodes never take more than one of the four slots.
- **Follow-up:** the players: Android (familiar-android) and, with ADR-0188, the Apple apps.
- **Follow-up:** report background encodes beside the encoder counters ADR-0118 asked for in
  `/health`.
