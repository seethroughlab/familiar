# ADR-0197: A Song of the Day Is One Pick per Profile and Date

Status: accepted

Date: 2027-01-01

Implementation:
- **Accepted 2027-01-01.**
- **The server half is built (points 1 to 7 and 12), 2027-01-01.** `backend/app/operations/daily_songs.py`,
  `backend/app/api/routes/daily_songs.py`, migration `20270101_daily_songs`, and
  `backend/tests/test_daily_songs.py`. Merged in #528. Four things building it settled:
  - **There are two times, not one.** `picked_at` is when the song was chosen, and `changed_at` is when
    anything last changed. Editing an old note must not move the pick, yet the later edit has to win.
  - **A note can be sent without a song**, which is how a day whose track is gone is still edited.
  - **A streak may end tomorrow.** Somebody who picks in Tokyo and lands in Los Angeles has a pick dated
    after the new "today", and it must not read as broken.
  - **Replacing a track moves its picks.** `_transfer_user_data` in `pending_review.py` already moved
    favourites and playlists to the better copy. Without the same for picks, the day would have kept its
    words and lost its song.
- **The iPhone half is built (points 8 to 11), 2027-01-01**, in `familiar-apple` #287, for 1.9. FamiliarKit
  holds the decisions: `CalendarDay`, `DailySong`, `DailySongBook` (the picks and the changes waiting to be
  sent), `DailySongStore` and `DailySongReminder`. `ServerDailySongSource` follows ADR-0124's shape. Three
  things building and using it settled:
  - **The note has to be asked for.** The first build only had a field on the day's screen, and nothing at
    all after a pick from a track's menu. The listener noticed at once. Every pick now opens "Why this
    one?", ready to type, with Skip as easy as Save. The field says that anyone who uses the server can
    read it, as the Consequences ask.
  - **A sync cannot belong to a screen.** Screens cancel their tasks when they change, and a cancelled
    request read as a server out of reach. The store runs each sync in a task of its own.
  - **The note prompt is presented from whatever is in front**, because a track's menu is also on the
    queue, which is a sheet, and a view cannot present over a sheet it is under.
- **Not seen yet:** a scheduled reminder firing by itself (a simulated one opens the picker), and the iPad.
- **Still to do:** the Mac and Android.

Extends [ADR-0182](ADR-0182-a-weekly-digest-notification-sent-by-one-device.md) (notifications are local)

## Context

The listener asked for a "Song of the Day": pick one song each day, get a video to post, with an
optional daily reminder at a chosen time, streaks and a calendar.
[ADR-0198](ADR-0198-the-song-of-the-day-video-has-four-layouts-drawn-from-the-song.md) decides the
video. This ADR decides what a day is, and where it is kept.

Two products fit the request. One is a posting tool, where the video is the point and the calendar
logs the videos made. The other is a diary, where the pick is the point and the video is something
you can do with it. They differ in one question: does a day count if the song was picked but never
posted? **The listener decided that it does** (2027-01-01). That also suits what Familiar can know:
the system share sheet does not reliably say whether anything was posted.

What exists today, checked against `familiar` `8dba1236` and `familiar-apple` `2689912`:

- **No table can hold a pick.** `ProfileFavorite` (`backend/app/db/models/profiles.py:81`) has one row
  per profile and track, so a song could be picked only once ever. `PlayEvent` (`profiles.py:140`)
  records what was heard, not what was chosen.
- **Both of those cascade when a track is deleted**, and tracks are deleted:
  `backend/app/api/routes/library_missing.py` removes missing ones. For a favourite that is right. For a
  diary it would silently remove a day from the past and break a streak.
- **The server does not know the listener's time zone.** The recap takes `tz` on each request
  (ADR-0156 point 3).
- **The phone is often away from the server**, and `ListeningEventQueue` in FamiliarKit already holds
  events with the time they happened until it is back.
- **Notifications are local.** Familiar has no push service by design
  (`App/Shared/WhatsNewDigestNotifier.swift`). Android has the equivalent in `DigestWorker.kt`.

## Decision

1. **A pick is one row per profile and calendar date**, in a new table `daily_songs` with primary key
   `(profile_id, date)`. It holds the track, an optional note of up to 280 characters, and
   `picked_at`. The same song may be picked on many dates.

2. **The date is the listener's, and it is a date, not a timestamp.** The client sends it. Travelling
   or changing time zone never moves a past pick to another day.

3. **A pick outlives its track.** The row keeps the title, artist and album as they were when picked,
   and `track_id` is `ON DELETE SET NULL`. A day whose track is gone still shows its words and still
   counts. It cannot be played or made into a video.

4. **Today and yesterday can be picked, and nothing older.** The date must be the local date of
   `picked_at`, or the day before it. The song can be changed inside the same window. The note can be
   edited, and a pick deleted, at any time. Judging by `picked_at` rather than by arrival lets a pick
   made offline arrive days later and still count.

5. **Picking is what counts. Nothing records whether a video was made or shared.** The streak is the
   run of consecutive picked dates ending today, or ending yesterday if today has no pick yet, so a
   streak is not shown as broken before the day is over. The month's count is shown beside it, so one
   missed day does not read as starting from nothing.

6. **The server computes the streak on request and stores none of it**, as ADR-0156 point 7 does for the
   recap. At one row a day there is nothing to cache.

7. **Two paths, under a tag of their own, `daily-songs`:**
   - `GET /api/v1/daily-songs?from=&to=&tz=` returns the picks in the range with the current streak,
     the longest streak, and the server's view of today in `tz`.
   - `PUT` and `DELETE /api/v1/daily-songs/{date}`. `PUT` is idempotent, so a retried offline pick is
     harmless. When two devices pick for one date, the later `picked_at` wins.

   The tag joins `backend/openapi-surface.yaml`, and `SERVER_CAPABILITIES` gains `daily_songs.picks`
   (ADR-0168), so an app on an older server can say what it needs.

8. **The clients queue picks made offline** and show them at once, with the shape of
   `ListeningEventQueue`.

9. **The reminder is a local notification, off until turned on, at a time the listener sets on that
   device.** It asks "What's your song today?" and opens the picker. The app schedules the next 14
   days as separate notifications and refreshes them whenever it runs. Picking cancels that day's.
   If the app is not opened for two weeks, the reminders stop.

10. **The calendar is a month of covers.** Tapping a day shows the song and the note, plays it, and
    offers the video. It has no destination until the capability is present.

11. **A pick is not a taste signal.** It does not add a favourite, write a play event or affect
    ranking. Playing the song from the calendar is an ordinary play.

12. **Picks are part of the profile export and import**
    (`backend/app/services/export_import/profile.py`), beside favourites.

**Execution order:** the server; then the iPhone with picking, calendar and reminder, which is
useful with no video; then ADR-0198; then the Mac and Android.

## Alternatives Considered

- **Count a day only when a video is made or shared.** Rejected by the listener. Posting daily is a lot
  to ask, and the share sheet cannot confirm a post, so the streak would measure a button press.
- **Keep picks on the device.** Rejected: a streak would be lost with the phone, and the Mac and the
  phone would show different calendars. ADR-0029 keeps listener *preferences* on the device; this is
  a record, and favourites and play history already live on the server.
- **A playlist named "Song of the Day".** Rejected: it has nowhere to keep a note or a date, and
  deleting a track removes its entry (`playlists.py:59`).
- **Cascade with the track, like favourites.** Rejected in point 3.
- **Allow any past date to be filled in.** Rejected: a streak that can be completed afterwards means
  nothing. One day's grace covers the evening somebody forgot.
- **Server push for reminders.** Rejected: it needs a push service and a credential for each platform,
  to deliver something the device can do alone.

## Consequences

- **Positive:** the feature is worth having on days nobody posts, and before any video exists.
- **Positive:** the calendar survives library clean-ups, a lost phone and travel.
- **Tradeoff:** the stored title and artist can differ from a later metadata correction. While the track
  exists clients show its current tags; the stored ones are only for when it is gone.
- **Tradeoff:** a pick made on one device cannot cancel a reminder already scheduled on another until
  that app next runs, so a second device may remind once too often.
- **Tradeoff:** the server trusts the client's `picked_at`, so a changed clock can fill an old day. It is
  the listener's own diary.
- **Tradeoff:** notes are personal writing, and a profile is a selector rather than a login (ADR-0045).
  Anyone who can use the server can choose that profile and read them. The note field should say so.
- **Follow-up:** an MCP tool to read and make picks, and a "your year in songs" card in the recap.
