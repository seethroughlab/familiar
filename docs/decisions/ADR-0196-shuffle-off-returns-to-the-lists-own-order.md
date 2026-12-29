# ADR-0196: Shuffle Off Returns to the List's Own Order

Status: accepted

Date: 2026-12-29

Implementation:
- **Accepted 2026-12-29**, the day it was proposed, as written.
- **Android library and search queues built before this record** (familiar-android#55, merged
  2026-12-29 for 0.3.1): `LibraryQueue.following` and `redrawn` in `core`, `LibraryQueueStore` for
  the list across a relaunch, `PlayerViewModel.refill` for the switch. Checked on a Galaxy A12
  against the server's log: shuffle off went on to the next two tracks of the album playing, and
  shuffle on after a relaunch drew from the whole library.
- **Android Favorites** (familiar-android#57, merged 2026-12-29 for 0.3.1): the server's shuffled order
  is queued with each track's place in the Favorites list, so shuffle off goes on from there. Checked
  on a Galaxy A12: shuffle off went on to the next favourite in the list, and an album played with
  shuffle on stayed on the album, in order.
- **iPhone and Mac** (familiar-apple#285, merged 2026-12-29, for the version after 1.8):
  `FamiliarPlayer.logicalOrderIsDrawn` says when the order held is the server's draw, and
  `ServerListOrderSource` answers for the list's own. Favorites keep the order their screen handed
  over and ask nothing. Their fallback is `/favorites`, because `/tracks/ids?favorites=true` lists
  favourites in library order. Checked on an iPhone 13 Pro: shuffle off in Favorites, in the
  library, and in the library after a relaunch each went on to the next track in the list.
- **Not yet checked on a device:** the Mac app, CarPlay, searches, and shuffle off away from the
  server.

Extends [ADR-0027](ADR-0027-shuffle-and-repeat-are-listener-modes.md),
[ADR-0035](ADR-0035-weighted-shuffle-is-a-preset-the-server-applies.md),
[ADR-0120](ADR-0120-a-weighted-shuffle-applies-to-the-queue-that-is-playing.md),
[ADR-0195](ADR-0195-a-plain-shuffle-plays-everything-before-repeating.md)

This replaces ADR-0035 point 3 and the sentence on turning shuffle *off* in ADR-0120
point 4. The rest of both stands.

## Context

A listener testing shuffle on Android on 2026-12-28 tapped a song, turned shuffle off, and
reported that it "didn't seem to go to the next track". The queue was the server's order, and
turning shuffle off had kept it. The button went dark and the music stayed shuffled.

**That is what the decisions say should happen.** ADR-0035 point 3 has `logicalQueue` hold the
weighted order as given, so shuffle off "straightens out to the order the server returned, which is
an order that really existed". ADR-0120 point 4 keeps that when shuffle is turned on over a playing
queue. Neither lists returning to library order among its alternatives.

**ADR-0195 widened it without saying so.** Point 3 was written for the four presets, which a
listener chooses on purpose. Before ADR-0195, "Shuffle everything" with no preset was handed library
order and permuted on the device (`playShuffled`), so shuffle off went back to library order. Since
familiar-apple#281 (2026-12-12), a server offering `shuffle.rotation` orders that shuffle too, and
the client installs it through `playWeighted` or `widenQueue(to:weighted:)`, which make the server's
order the logical one. A plain library or Favorites shuffle therefore no longer has an "off".
ADR-0195 does not mention this. It is in 1.8, submitted to App Review on 2026-12-28.

Albums and playlists are not affected: the device shuffles those itself, and shuffle off
straightens them out as ADR-0027 intends.

What others do, checked 2026-12-29 and only as good as the sources: Android's Media3 keeps the
original playlist order under its shuffle and returns to it. A reply on Spotify's forum says a
playlist continues in order from the last song heard, and listeners there report it as a fault when
it does not. Apple's page on shuffle does not say. Nothing reliable was found for Plexamp or
YouTube Music.

## Decision

1. **Turning shuffle off continues from the current track in the order of the list the queue came
   from.** For the library, that is library order; for a search in Tracks, the results' order; for
   Favorites, the Favorites list's order; for an album or playlist, its own. The current track keeps
   playing. It is the same whether the device, a preset or the rotation ordered the shuffle.

2. **A server-drawn order is a play order, never the logical one.** It is still installed as it
   arrives and never permuted on the device (ADR-0035 point 2). What changes is only what shuffle
   off goes back to.

3. **A queue remembers which list it came from**, including the search, and keeps that across a
   relaunch. If the device does not hold the list's order, it asks the server when shuffle goes off.
   The button changes at once and the queue follows when the answer arrives.

4. **With no answer, the queue stays as it is** and playback carries on.

5. **A queue the listener has added to is not replaced from the list.** Shuffle then reorders only
   what is queued, so nothing they added is lost.

6. **Turning shuffle on again is a new draw.** The earlier shuffled order is not kept. With no
   preset, the rotation already puts what has not come up first (ADR-0195), so little is lost.

7. **Execution order:** Android library and search queues (built, see Consequences) → Android
   Favorites → `familiar-apple`, in the version after 1.8, for the library, search and Favorites,
   with tests in `FamiliarKit` that turn shuffle off after a preset, a rotation and a relaunch.

## Alternatives Considered

- **Keep the server's order, as now.** It needs no request, works away from the server, and turning
  shuffle off by accident costs nothing. Rejected: the control goes dark and nothing audible
  changes, which is the "appears to work and does nothing" defect ADR-0035 point 2 exists to prevent.
- **Keep it for presets, and return to list order only for a plain shuffle.** This would undo just
  what ADR-0195 changed. Rejected: one button would do two things depending on a preset chosen in a
  menu, perhaps weeks earlier. Off should mean the same thing every time.
- **Put the queued tracks in list order, without fetching the list.** Enough on the iPhone and Mac,
  whose queue is the whole library. Rejected as the rule: Android queues 1,000 tracks, and in a
  library of 27,000 the next one in order is usually from another album.
- **Remember the shuffled order, so turning shuffle back on resumes it.** Kinder to an accidental
  tap. Rejected for now: it is a second saved order to keep in step with every change to the queue,
  for a mistake nobody has reported.

## Consequences

- **Positive.** Shuffle off does what the button says on every list and every client.
- **Positive.** A listener who hears something they like in a shuffle can turn it off and hear what
  comes after it.
- **Tradeoff.** Turning shuffle off by accident loses that shuffle's order.
- **Tradeoff.** Over a library queue, shuffle off may need a request to the server, so what plays
  next can take a moment to change, and does not change away from the server.
- **Tradeoff.** Until the version after 1.8, the iPhone and Mac behave differently from Android.
- **Follow-up.** Android's library and search queues already do this, in familiar-android#55, merged
  2026-12-29 for 0.3.1. That was built before this record was written, and departed from ADR-0035
  point 3 when it was. Android Favorites still keep the server's order.
