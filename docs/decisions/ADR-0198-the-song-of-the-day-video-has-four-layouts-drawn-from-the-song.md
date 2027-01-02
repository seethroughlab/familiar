# ADR-0198: The Song of the Day Video Has Four Layouts Drawn From the Song

Status: accepted

Date: 2027-01-01

Implementation:
- **Accepted 2027-01-01.**
- **Built on the iPhone 2027-01-01** in `familiar-apple` #288, for 1.9, and tried by the listener on their
  phone. FamiliarKit has `CoverPalette` (point 3), `ClipMotion` (point 4), and `DailySongVideo` with its
  layouts and facts. The app has `DailySongVideoView`. `RecapVideoWriter` became `ShareVideoWriter` and takes
  any `VideoFrames` (point 11). The recap and this video share the audio fetch and the share button, so
  the Instagram fix exists once.
- **Point 3 was built first and held.** On 328 covers from the listener's library the lowest ratios were 6.0:1
  for ink on ground, 4.6:1 for ink on the soft tone and 3.2:1 for the accent. The ground may now settle
  at 5:1 before it is moved, and a test holds the minimums over a grid of colours. That came from a pure red
  cover, which turned pink when it was lightened for contrast: the ground now moves whichever way changes
  it least.
- **Point 4 separates real music.** A clip is decoded and measured in about 0.13 s on a Mac. Twelve songs gave
  13 to 36 shapes, from 1.1 to 5.1 onsets a second.
- **Point 10 was not enough.** "Day 23 on Familiar" means nothing to somebody who has never heard of Familiar,
  as the listener pointed out on seeing the first build. The date line now starts "Song of the Day", on every
  layout. Where there is no streak to give, it ends with "Familiar".
- **Added while building:** the preview can play the clip, which pauses the player, because choosing where
  a clip starts without hearing it is guesswork.
- **A full note is never cut on Words.** Text shrinks to fit, down to a size that holds 280 characters of
  ordinary prose, and only then ends in "…". Cover and Record have less room.
- **Still to do:** the Mac and Android, and the colour fixtures the two platforms should share.

Extends [ADR-0157](ADR-0157-the-recap-video-is-rendered-on-the-client.md) and
[ADR-0197](ADR-0197-a-song-of-the-day-is-one-pick-per-profile-and-date.md)

## Context

ADR-0197 gives a listener one song a day. This ADR decides what the video made from it contains. The
listener's question was: "just the album art? How can we make it more interesting but also make it
relevant and appealing to all kinds of musical tastes and styles."

Four layouts were mocked up on 2027-01-01 with four unlike songs from the library, as a grid of all
sixteen combinations, and **the listener approved all four**. The mockup used drawn stand-in sleeves,
hand-picked colours and stored analysis values. It did not test real covers, or motion made from audio.

ADR-0157 already built most of the machinery: a renderer that is a pure function of content and time,
an H.264 writer, the clip from the listener's own file, and sharing. Android has its own port
(`RecapRenderer.kt`, `RecapVideoWriter.kt`).

Checking the mockup's ideas against the code corrected four premises:

- **Note density is the wrong source for the motion.** It separated the four songs well (2.97 notes a beat
  against 0.42), and 26,666 tracks on the listener's own server have it. But it is one number for a
  whole song, so it cannot follow a 15-second clip. It also comes from the melodic phase
  (`backend/app/db/models/tracks.py:301-302`), so it is null on a server without `basic_pitch`, or
  one that has not reached that phase yet.
- **"In my library since 2014" cannot be said.** `Track.created_at` (`tracks.py:170`) is when the row was
  written, so it dates from the server's first scan, not from when the listener got the record.
- **"The only song I own in 7/8" cannot be said.** No time signature is stored.
- **`RecapVideoWriter.write` takes a `RecapStory`**, so the writer is not reusable as it stands.

## Decision

1. **The video is 15 seconds, 1080×1920, and made on the device** under ADR-0157 points 1 to 5:
   drawn with the platform's 2D graphics, previewed by the same function that exports, cut from
   the listener's own file, and shared through the system. Familiar posts nothing.

2. **There are four layouts:**
   - **Cover:** the sleeve fills the top, with the title, one line and a moving waveform below.
   - **Words:** the note is the headline, and the sleeve is small.
   - **Pulse:** the motion fills the frame behind the sleeve.
   - **Record:** the disc turns, half out of its sleeve, with the note beneath.

   It opens on Words when there is a note and on Cover when there is not. The listener swipes between
   them, and the choice is not remembered, because the note decides. Words is not offered without one.

3. **Colour comes from the cover, worked out on the device.** A pure function takes the cover's pixels and
   returns a ground, an ink, an accent and a soft tone. **Ink on ground is always at least 4.5:1**, and the
   accent at least 3:1. A cover that cannot give that, such as one nearly all black, grey or white, gets a
   neutral ground and the strongest colour it has, if any. **This is built first**, against a set of
   difficult real covers, because it is the part most likely to fail.

4. **Motion comes from the clip's own audio.** The device decodes the 15 seconds before drawing and
   derives loudness, low and high balance, and onsets for each frame. Sparse music gets few, wide, slow
   shapes, and dense music gets many thin ones. It works on any track, analysed or not. If the audio
   cannot be had, the video is silent and moves gently at a fixed pace.

5. **Genre, mood tags and energy scores never choose anything or appear.** Tags are often wrong, themes by
   genre are stereotypes, and the scores bunch together (ADR-0156 measured a library median of 0.83
   energy).

6. **Without a note, the line is a fact that is certainly true, or nothing.** The first set is the track's
   length and the record's round anniversaries (every fifth year, from `Track.year`). The listener can
   swap or remove it, because a tagged year may be a reissue's.

7. **The listener can choose where the clip starts.** The default is `RecapSoundtrack.clip`'s, about 30% in.

8. **The video must make sense without sound.** Platforms mute copyrighted music, so the title and artist
   are on every layout for its whole length. ADR-0157 point 5's notice is shared, and still shown once.

9. **Lyrics never appear, and neither does music video footage.** The LRCLIB arrangement covers use of its
   API, not the right to republish words, and the footage is somebody else's.

10. **Each layout carries the date and "Day N on Familiar".** N is the current streak for today's pick, and is left
    out for an older day and for a streak of one. Text stays clear of the top and bottom edges, where the
    apps put their own controls.

11. **The writer is generalised, not copied.** `RecapVideoWriter` takes anything that has a duration and
    draws a frame at a time. The recap and this video both supply that. Android does the same with its own.
    Its two hard-won rules stay in one place: feed whichever input is ready, and draw into an ordinary
    bitmap rather than the writer's pixel buffer.

## Alternatives Considered

- **Album art alone, with a slow zoom.** Rejected: it looks like every other "now playing" card, and says
  nothing about why this person chose this song.
- **A theme for each genre.** Rejected in point 5.
- **One layout.** Rejected: a daily post that always looks the same stops being looked at, and no single
  layout suits both a day with a note and a day without.
- **Use a visualizer as the picture.** Rejected for ADR-0157's reasons: they run in real time in a web view
  and cannot be stepped frame by frame.
- **Drive motion from the server's stored analysis.** Rejected: see Context. It would also make the video
  depend on a background phase that may not have run.
- **Work out colours on the server.** Rejected: the device already holds the cover to draw it, and a new
  column and analysis phase would be needed to save a few milliseconds.
- **Generate an image or a caption with AI.** Rejected: the server has no model provider (ADR-0048), and the
  listener's own sentence is the point.

## Consequences

- **Positive:** no server work, no load on the NAS, and it works on a track that has never been analysed.
- **Positive:** variety comes from the cover, the sound and the note, so no list of styles needs upkeep.
- **Tradeoff:** colour and motion are written twice, in Swift and Kotlin. Shared fixtures (cover in, colours
  out) should be tested on both, so they do not drift.
- **Tradeoff:** the first set of facts is small. That is the price of point 6.
- **Tradeoff:** the clip must be decoded before the preview can move, so a track that is not downloaded
  needs the server.
- **Follow-up:** a picture of the month's calendar to share, and a still image of any layout.
