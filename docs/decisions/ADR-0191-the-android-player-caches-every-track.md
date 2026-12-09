# ADR-0191: The Android Player Caches Every Track

Status: accepted

Date: 2026-12-08

Implementation:
- **Accepted 2026-12-08**, as written.
- **Points 1 to 4 built in familiar-android#32**, stacked on #31. The core is `Catalogue` (the
  merge, cursor, search and count check). `TrackCatalogue` (`:api`) fetches and saves, and
  `LibraryLists.refreshIfChanged` calls it after the lists.
- **Checked on the Galaxy A12 against the NAS, 2026-12-08.** The first whole fetch took 19.5 s, and
  a relaunch with the fingerprint unchanged fetched nothing. With Wi-Fi off, the Tracks tab showed
  the saved catalogue, and "king of limbs" found its 8 tracks under "Saved copy from Dec 8, 2026
  8:29 PM". Play, with none of them on the phone, queued nothing.
- **Not yet seen on a device: a real delta**, since the library did not change during the check.
  The merge is covered by `CatalogueTest`.

Extends [ADR-0011](ADR-0011-the-library-is-cached-whole-and-refreshed-by-delta.md); supersedes
point 4 of [ADR-0190](ADR-0190-the-android-player-keeps-the-pages-it-was-served.md)

## Context

ADR-0190 point 4 decided "no track cache on Android", because ADR-0011's whole-library track cache
"serves a Songs list Android does not have". **That premise stopped being true a day later.** The
Tracks tab (familiar-android `e457a5c`, "Tracks list, with Play and Shuffle everything",
2026-12-08) is that list: every track, paged, searched by the server, with Play and Shuffle
everything. Away from the server it says it needs the server, because there is nothing saved to
show. `docs/PARITY.md` (familiar-android) lists the gap as "Full offline catalogue".

Measured on the NAS library from the Galaxy A12 on 2026-12-08: the first whole fetch, at
`list_tracks`'s cap of `page_size=200` (`backend/app/api/routes/tracks/listing.py:309`), took
19.5 seconds in the background. A relaunch with the fingerprint unchanged fetches nothing.

**Found while porting:** familiar-apple's `LibraryCacheMerge.apply` keeps a track that one delta
adds and then marks inactive. Its append loop appends the row in hand when the id was removed from
the replacements, rather than skipping it. The Android merge skips it, and has a test for it. A
leftover row like that would also make the count check in point 3 fail, so the iPhone would then
fetch everything again rather than show a wrong list.

## Decision

1. **Android caches every track, as ADR-0011 points 1, 2 and 6–8 have it.** The generated
   `TrackResponse` rows are saved whole, in the server's order, in the pair's `Pages/` folder beside
   the lists ADR-0190 point 2 saves. The first fetch is whole. After that, only rows changed since the
   newest `updated_at` held are fetched (`updated_since`). A row that comes back non-active is a
   removal. The merge never re-sorts.
2. **One fingerprint request checks both.** The catalogue is refreshed at the same moment as the
   artists and albums lists, against the same `GET /library/fingerprint` answer, and keeps its own
   copy of it. A refresh cut short leaves the old catalogue and fingerprint in place, so it is tried
   again.
3. **A merge that disagrees with the server's count is thrown away and fetched whole.** This
   catches a removal the cursor missed (ADR-0011 point 7).
4. **Away, the Tracks tab is the saved catalogue,** searched by ADR-0011 point 8's predicate and
   labelled with when it was saved (point 9). Play and Shuffle queue what of it is on the phone. As in
   ADR-0190, artist and album pages are still the server's own pages: nothing is regrouped on the
   phone.

## Alternatives Considered

- **Keep ADR-0190 point 4 and leave the Tracks tab server-only.** It costs nothing. Rejected: away
  from the server the one list that holds every track would be the one list that cannot be opened,
  and a held track could be found only through the page it was downloaded from.
- **Cache a projection (id, title, artist, album, duration) rather than `TrackResponse`.** About
  half the size. Rejected for the reason ADR-0011 point 2 gives: a hand-picked projection drifts
  from what the server sends, and the merge needs `status` and `updated_at`, which the list rows do
  not carry.
- **Refresh in the background sync (ADR-0137) rather than on foreground.** It would keep the
  catalogue current while the app sleeps. Deferred, not rejected: the sync is about held tracks, and
  a 19-second fetch inside it is a cost worth deciding separately.

## Consequences

- **Positive:** away from the server, every track can be found and searched, and anything on the
  phone played, from the Tracks tab.
- **Tradeoff:** the phone keeps a whole-library file, about 500 bytes a track (ADR-0011's
  measurement), read into memory when the Tracks tab is used away.
- **Tradeoff:** the label says when the catalogue last changed, not when it was last checked: an
  unchanged fingerprint does not rewrite the file.
- **Follow-up:** fix familiar-apple's merge (Context), with the Android test's case.
