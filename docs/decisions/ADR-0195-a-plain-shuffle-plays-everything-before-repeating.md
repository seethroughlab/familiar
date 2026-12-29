# ADR-0195: A Plain Shuffle Plays Everything Before Repeating

Status: accepted

Date: 2026-12-12

Implementation:
- **Accepted 2026-12-12**, the day it was proposed.
- **Server built 2026-12-12** (familiar#510): `shuffle_passes` (migration `20261212_shuffle_passes`,
  model `ShufflePass`), `app/services/shuffle_rotation.py`, `rotation` on `GET /tracks/ids`
  (`routes/tracks/listing.py`), capability `shuffle.rotation`; contract re-locked at v1. Seven
  tests in `TestTrackIdsRotation`, among them a pass covering every track when each session plays
  only one, a skip counting and an error not, and a finished pass restarting.
- **Found while building:** the first draft started a profile's first pass at its first draw, so
  the history already in the log counted for nothing and Jeff's 347 never-played favourites would
  have had no priority on day one. Two tests caught it; point 3 now starts the first pass before
  any play.
- **Deployed to the NAS 2026-12-12** as main overlaid on the beta22 image (not a release); checked
  live with `rotation_order` against Jeff's profile: 1,751 favourites, each once, the 248 with no play
  in the log first. The came-up query took 17.5 ms over 27,287 tracks.
- **Apple client built 2026-12-12** (familiar-apple#281): `LibraryDraw.rotation` in
  `ShufflePreset.swift`, `offersShuffleRotation` in `ServerCapabilities.swift`, and Shuffle All,
  widening, the scoped redraw, the shuffle toggle, Favorites and CarPlay's Favorites tab asking for
  `rotation`. In TestFlight 1.8 (82). CarPlay is compiled, not yet driven.
- **Shipped beside it** (familiar-apple#280): resume lands on the track last played rather than the
  queue's first, and a tapped row with shuffle on keeps the rows above it (`QueueShuffle.starting`).
  Both made a fair shuffle look like this one; see ADR-0027's Implementation block.
- **Android client built 2026-12-12** (familiar-android#51): `ShuffleRotation` in `core`, the
  library and Favorites shuffles asking for `rotation`, and Android Auto's Favorites rows and
  open-ended "play Familiar" too. It already resumed and tapped correctly.
- **Released in v0.2.0-beta26** (2026-12-12); the NAS runs that image since the same day, no
  longer the overlay.
- **Side effect found 2026-12-29:** the rotation is installed as a weighted order is, so turning a
  plain library or Favorites shuffle off no longer went back to the list's order. [ADR-0196](ADR-0196-shuffle-off-returns-to-the-lists-own-order.md)
  decides that it does.
- **Not yet:** re-measuring the never-played favourites from the play log after a few weeks of
  listening, and trying CarPlay and Android Auto in a car.

Extends [ADR-0027](ADR-0027-shuffle-and-repeat-are-listener-modes.md),
[ADR-0035](ADR-0035-weighted-shuffle-is-a-preset-the-server-applies.md),
[ADR-0120](ADR-0120-a-weighted-shuffle-applies-to-the-queue-that-is-playing.md)

## Context

A listener who shuffles their favourites for months expects to have heard every one of them. The
play log says they have not. Of the 1,723 tracks Jeff had favourited before 2026-08-01 (the date
`play_events` became trustworthy), **347 (20%) have not come up once since**, in 2,986 plays from
the `library` and `other` contexts, about 1.7 plays per track. The spread matches independent
random draws almost exactly: a Poisson with that mean predicts about 305 tracks never drawn, 529
once and 457 twice, against 347, 548 and 430 observed. Neither the alphabet nor the month a track
was favourited makes a difference; every decile of A–Z has between 27 and 39 unplayed tracks. The
shuffle is fair. It just has no memory.

Every shuffled queue is a fresh permutation drawn on the device (`QueueShuffle` in FamiliarKit and
in `familiar-android`'s `core`), or by `ORDER BY random()` on `GET /api/v1/tracks/ids?shuffle=true`.
A session covers 20 to 45 tracks before the listener taps something else, and the next tap draws a
new permutation over the whole set. Across sessions, that is sampling with replacement: at this
volume about a fifth of the collection is always left out, while other tracks come up five or more
times.

Two client defects made it worse, and are fixed separately (familiar-apple#280): a relaunch
resumed on the track the queue was *built* on rather than the last one played, replaying the same
opening stretch every launch; and tapping a row with shuffle on left every row above the tap behind
the cursor. With both fixed, a long-lived queue does play through. But a listener does not keep one
queue for months, and listens on more than one device. Jeff moves between the Mac and the iPhone,
and Android is coming (ADR-0183). Each device's queue is its own (ADR-0028), so no queue on any one
device sees the whole history.

**The history does exist, on the server, for every device.** `play_events` records each play with
its outcome, from every client, indexed on `(profile_id, track_id)`. "Has this track come up since
the listener last went through the collection?" is a question only the server can answer for all
devices at once.

Premises checked while writing this:

- **The server's `playback_sessions` row is not stale by mistake.** It was last written
  2026-08-15 with shuffle off; ADR-0028 made the Apple session local in both directions, so the
  server row no longer tracks the apps. It is not a place to keep shuffle state.
- **The weighted presets are not this.** `rediscover` favours tracks not heard for a while
  (`recency_dir=-1` in `app/services/taste_weighting.py`), but it is a weighted random draw: it
  makes an overlooked track *more likely*, never *certain*, and it also weights play count up. It is
  a taste, chosen on purpose. This ADR is about what shuffle means when no preset is chosen.

## Decision

1. **A plain shuffle over a scope the server can name plays every track in it before any track
   repeats, across devices and sessions.** The scopes are those of ADR-0120: `library` and
   `favorites`. An album, a playlist or a filtered list is short enough that one queue covers it,
   and keeps the client's own shuffle.

2. **A track has "come up" when a `play_events` row exists for it under this profile, in any
   context, with any outcome but `errored`.** A skip counts: the track was offered and declined,
   and offering it again in the same pass is the repeat the listener is complaining about. A track
   heard from an album page counts too; the listener has heard it. `errored` does not, as in
   ADR-0004 point 6: a playback failure says nothing about the listener.

3. **A pass is recorded per profile and scope, as a start time.** A new table,
   `shuffle_passes(profile_id, scope, started_at)`, holds one row per profile and scope. A track
   is *due* when it has not come up since `started_at`. When a draw finds nothing due, the pass is
   over: `started_at` moves to now and everything is due again. A track favourited mid-pass has not
   come up since the pass began, so it is due at once. A profile's first pass begins before its first play,
   so the history already in the log counts: a listener who has heard 80% of their favourites
   starts on the other 20%.

4. **`GET /api/v1/tracks/ids` takes `rotation=true`, alongside `shuffle=true`.** It returns the due
   tracks in a random order, then the rest in a random order. `start_with` still puts the tapped
   track first (ADR-0027 point 3), so tapping a row in Favorites honours the pick and plays the
   rest of the pass after it. A preset (`shuffle_preset`) takes precedence when both are given: a
   weighted draw is a taste the listener chose (ADR-0035 point 2), and this is only the default.

5. **The server names it: capability `shuffle.rotation`** (ADR-0168). A client that sees it asks
   for `rotation=true` wherever it would have shuffled a `library` or `favorites` queue itself:
   "Shuffle everything", tapping a favourite with shuffle on, and turning shuffle on over a scoped
   queue. On an older server, or away from the server (ADR-0137), the client shuffles locally as
   it does today. Plays made away from the server are reported when it returns, so they still
   count towards the pass.

6. **Nothing is stored on the device.** The pass is server state derived from the play log the
   clients already send, so the Mac, the iPhone and Android share one pass without syncing
   anything new, and reinstalling an app does not restart it.

7. **Execution order:** server (`shuffle_passes` migration, `rotation` on `/tracks/ids`, the
   capability, tests including "a pass covers every track before any repeats" and "a skip counts,
   an error does not") → contract re-lock (additive, v1) → deploy to the NAS → familiar-apple
   (FamiliarKit: ask for rotation when the capability is present; tests at the `LibraryDraw` seam)
   → familiar-android, which ports `LibraryQueue` the same way.

## Alternatives Considered

- **A deck kept on each device.** Each client remembers which tracks its own shuffle has played
  and draws from the rest. Rejected: the listener's pass would be split across devices that
  each think the others' plays never happened, it would restart on reinstall, and the rule would
  be written three times (Swift, Kotlin and the server's own `ORDER BY random()`) and drift.
- **Always weight a plain shuffle by recency.** Use `taste_weighting`'s recency axis on every
  plain shuffle. Rejected: weighting raises the odds of an overlooked track but never guarantees
  it, so the tail of never-heard tracks shrinks but does not go away. It is also already
  available to anyone who wants it, as the `rediscover` preset.
- **Order strictly by when each track last came up.** Least-recently-heard first, no randomness.
  Rejected: after one full pass, the next pass replays the previous one in the same order,
  which is a playlist rather than a shuffle.
- **"Not heard in the last N days".** A fixed window instead of a pass. Rejected: the right N
  depends on the size of the scope and how much the listener plays (about 80 days for 1,700
  favourites at Jeff's rate of 22 favourite plays a day, over two years for the 26,000-track library), and any fixed N is wrong for
  someone.
- **Keep the pass in `playback_sessions`.** Rejected: ADR-0028 took the Apple clients off that row,
  and the row is per profile, not per scope.

## Consequences

- **Positive:** the listener hears every favourite before any repeats, whichever device they use.
  Success is measurable from the play log: after one pass, no favourite in scope is missing.
- **Positive:** additive under ADR-0113 and gated on a capability, so no shipped client changes
  behaviour until it is updated, and an updated client on an older server behaves as today.
- **Tradeoff:** a new table and a per-draw query grouping `play_events` by track for the profile.
  For the 26,000-track library this needs measuring before the client ships; the
  `(profile_id, track_id)` index exists for this shape of lookup.
- **Tradeoff:** a skip counts as coming up, so a track skipped once by accident waits for the next
  pass. Point 2 chooses this on purpose; it is the cheaper mistake.
- **Follow-up:** a way to see and restart the pass ("312 favourites left this time round") is not
  decided here.
- **Follow-up:** whether playlists over a few hundred tracks should get a scope (ADR-0120 point 6
  left that open too).
