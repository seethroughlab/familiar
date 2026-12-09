# ADR-0190: The Android Player Keeps the Pages It Was Served

Status: accepted — point 4 superseded by [ADR-0191](ADR-0191-the-android-player-caches-every-track.md)

Date: 2026-12-07

Implementation:
- **Accepted 2026-12-07**, as written.
- **Points 1 to 5 shipped in familiar-android#12, 2026-12-07.** Pages are saved by `PageStore`
  (`:core`) and `SavedPages` (`:api`) in the pair's `Pages/` folder. The lists are fetched whole by
  `LibraryLists`, ported from familiar-apple's `LibraryCacheRefresh.collectAll`, which finishes or
  throws. Reachability is `ServerReachability`, ported. Checked on a Galaxy A12 with Wi-Fi off: a
  cold start, the saved lists searched on the phone, saved artist, album and playlist pages, a
  downloaded track playing, and an unvisited album saying "Needs Familiar".
- **The first follow-up shipped in familiar-android#13, 2026-12-07:** after each kept sync,
  `HeldPages` saves the artist page, the album as the artist lists it, and the album under its
  album artist, for every downloaded or kept track. A saved page is fetched again only when
  `/library/fingerprint` moves. The same PR keeps the queue playing from the phone when the server
  goes away mid-listen (familiar-apple's `AwayPlayback.prune`). The second follow-up, favourites
  changed away, is not built: they say "Needs <server>" for now.

Extends [ADR-0011](ADR-0011-the-library-is-cached-whole-and-refreshed-by-delta.md) and
[ADR-0137](ADR-0137-the-phone-keeps-a-copy-of-its-library.md) point 4, for
[ADR-0184](ADR-0184-the-android-player-is-kotlin-and-compose-in-its-own-repository.md)'s Android
player

## Context

ADR-0137 point 4 says that away from its server the phone is in a defined state: browse from the
cache, play what is held, dim the rest. ADR-0011 is that cache on the iPhone, and what it caches
was chosen for the iPhone's screens:

- **Lists, not pages.** familiar-apple's `LibraryCacheCoordinator` caches every track, plus the
  album, artist and playlist lists. The lists fall back to it (`BrowseStores.swift`,
  `LibraryStore.swift`). The pages behind them do not: `DetailStore.swift` reads no cache, so an
  album or playlist opened away from the server fails. The iPhone gets away with it because its
  Songs list holds every cached track, and it can be searched.
- **The Android player has no Songs list.** Its library is Artists, Albums, Playlists and
  Favorites (familiar-android #3, #11). An artist leads to their albums, and an album to its tracks.
  With only the iPhone's cache, an Android listener away from home could see the names of their
  albums and open none of them. The kept tracks ADR-0137 points 2 and 3 put on the phone would
  have no way to reach them, apart from Favorites.
- **A page cannot be rebuilt from cached tracks without regrouping.** ADR-0011 point 3 forbids
  client-side grouping: albums have no id and are grouped by the server. The one server filter
  that looks like an album page, `GET /tracks?artist=&album=`, is a substring match
  (`backend/app/api/routes/tracks/listing.py`, lines 119 and 122: `ilike(f"%{album}%")`), so
  "Joy" also matches "Joyland". Android uses it only for names the path endpoints cannot carry
  (familiar-android #3), where the server still decides membership.

## Decision

1. **The Android player keeps each page as the server served it.** An artist's albums, an album's
   tracks, a playlist's tracks and the favourites are saved as received each time they load. Away
   from the server, a saved page is shown with when it was saved (ADR-0011 point 9). A page never
   opened says it needs the server, by the server's name ("Needs Studio NAS").
2. **The lists are cached whole, as ADR-0011 point 3 has them:** the artists and albums lists
   paged to the end, refreshed when `GET /library/fingerprint` changes. The playlists list is
   refreshed on every foreground, because playlist edits do not move the fingerprint. Away, the
   lists are searched on the phone by name.
3. **The rules' own pages are saved by the sync.** Kept sync (ADR-0137 point 3) already reads the
   favourites and each kept playlist, and it saves them as pages. What the phone keeps can then
   always be reached away from the server, whether or not the listener ever opened it.
4. **No track cache on Android, and nothing regrouped.** ADR-0011 point 1's whole-library track
   cache serves a Songs list Android does not have. The page cache stores the server's answers,
   so it holds no grouping of its own.
5. **Away, held tracks play and the rest are dimmed**, as ADR-0137 point 4 and familiar-apple's
   `AwayPlayback` have it. A list played away holds only what is on the phone. "Away" is a request
   to the server getting no answer; a server that answers with an error is not away.

## Alternatives Considered

- **Build album and artist pages on the phone from a whole-library track cache.** Every page would
  open away from the server, visited or not. Rejected: matching album and artist names on the
  phone is the grouping ADR-0011 point 3 forbids. It would have to agree with the server about
  compilations, track artists versus album artists, and untagged albums, and nothing would tell
  either side when they disagreed.
- **Do as the iPhone does: lists only.** It is the least to build, and the platforms would match.
  Rejected for Android: without a Songs list, a listener away from the server could not reach an
  album to play what is on the phone. The only ways in would be Downloads and Favorites.
- **Prefetch every album page when the library refreshes.** Every page would open away, with no
  grouping on the phone. Rejected: it is one request per album, thousands for the NAS library, on
  every change to the fingerprint. Saving pages as they are read, plus the sync's pages (point 3),
  covers the albums the listener actually uses.

## Consequences

- **Positive:** what the listener kept or downloaded is reachable away from the server, through the
  same pages they use at home, and every page shows the server's own grouping.
- **Tradeoff:** an album never opened at home cannot be opened away, even when its tracks are on
  the phone. Its tracks still play from Downloads, Favorites or a kept playlist.
- **Tradeoff:** the platforms differ: an Android page opens away where the iPhone's does not. If
  the iPhone wants the same, this decision can be adopted there, since `DetailStore` is the one
  place it would change.
- **Follow-up:** saving the album pages of held tracks during the sync, so an album downloaded
  from an artist's "Download all" opens away without being visited first.
- **Follow-up:** favourite changes made away queued for the server, as familiar-apple's
  `FavoritesOfflineStore` does (ADR-0137 point 4).
