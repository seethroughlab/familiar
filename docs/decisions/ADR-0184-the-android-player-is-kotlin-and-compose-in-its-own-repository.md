# ADR-0184: The Android Player Is Kotlin and Compose, in Its Own Repository

Status: accepted

Date: 2026-12-05

Implementation:
- **Accepted 2026-12-05**, as written.
- **The Swift-on-Android spike ran 2026-12-05 (Consequences, first follow-up). The rejection stands.**
  FamiliarKit from `familiar-apple` `main` (`537c03d`) was copied and built with the Swift 6.4.3
  SDK for Android and NDK r30, for `aarch64-unknown-linux-android28`. Nothing in `familiar-apple`
  changed.
  - **What compiled:** 99 of 134 files, 12,717 of 29,847 lines (43%). The changes were conditional
    imports in 33 files, OpenCombine for Combine, swift-crypto for CryptoKit, and a 48-line shim
    file: `Logger`, `String(localized:bundle:)`, `ListFormatter` and a `Float` `pow`. What compiled
    is the decision code, for example `CrossfadeDecision`, `QueueAdvance`, `QueueShuffle`,
    `PlaybackReconnectPolicy`, `RadioPolicy`, `KeptSet`, `DownloadStore`, `LibraryCache`,
    `PairingLink`, `ListeningEventQueue` and `SmartRule`.
  - **Excluded as platform code:** 11 files, 7,795 lines. These are the audio engine, the
    background-`URLSession` `DownloadManager`, the ambient synth, the analysis tap, the artwork
    store, recap rendering and video, the music map and `SameMachine`.
  - **Excluded because they depend on platform code:** 24 files, 9,335 lines. The largest is
    `FamiliarPlayer` (2,402 lines), which constructs `NativeAudioEngine` directly, with no protocol
    between them. The others are the playback-session store, casting and radio, which hang off the
    player; the whole Ambient Mode chain, which reaches `AmbientSynthEngine`; and `AlbumAdder`,
    which uses Darwin's `renamex_np`. Some value types are defined inside platform files
    (`DownloadRequest` in `DownloadManager.swift`, the FFT size in `NativeAudioEngine.swift`), so
    they fall out with them.
  - **Not tried:** running anything on a device, the test suite, or a JNI bridge to Kotlin. ZipArchive
    reads CP437 names only on Darwin.
  - **Why it does not reverse point 1:** the code that compiled is the small pure rules, which point
    5 ports with their tests. The stateful code that would most reward one shared copy (the player,
    its session and Ambient Mode) compiles only after a refactor of `familiar-apple`: an engine
    protocol under `FamiliarPlayer`, and value types moved out of platform files. That is the
    "changes how `familiar-apple` is developed" cost this ADR named. The finding that FamiliarKit's
    rules are already free of Apple imports makes point 5's ports mechanical. Revisit if that
    refactor happens for its own sake.
- **`familiar-android` created 2026-12-05, with a skeleton** (familiar-android#1): `:core` (plain
  Kotlin, point 4) and `:app` (Compose). The first ported rule is `PlaybackReconnectPolicy`, with
  its three tests, citing `PlaybackReconnectPolicy.swift` (point 5).
- **The first release's scope, decided 2026-12-05** (Consequences, last follow-up): connect to a
  server, browse the library, and stream with background playback and the system media controls
  (lock screen, notification, Bluetooth). Then, as later slices and roughly in this order:
  downloads, kept sync, crossfade, Android Auto and Ambient Mode.
- **The shared surface file, 2026-12-05** (point 3, the second follow-up):
  `backend/openapi-surface.yaml` (familiar#494). `lint_openapi.py` reads it, instead of a copy
  compared with familiar-apple's config only when both repositories were side by side, and fails on
  a tag or operationId the schema lacks. familiar-apple's `scripts/vendor-schema.sh` checks its
  generator filter against the file, in CI as well.
- **The first release's scope was built 2026-12-06** (familiar-android #2 to #5) and checked on a
  Galaxy A12 (Android 12) against the NAS.
  - **Connect** (#2): the generated client, a setup flow with ported rules (`PairingLink`, with
    ADR-0187's `alt` addresses), a Bonjour browser, and scanning the pairing code in the app.
  - **Browse** (#3): artists, albums, an artist's albums and an album's tracks, with covers.
    Names containing `/` (79 artists and 61 albums on the NAS) cannot be addressed by the path
    endpoints, so these fall back to the query-parameter ones.
  - **Play** (#4): a Media3 `MediaSessionService` with audio focus, becoming-noisy, the
    notification and lock-screen controls, and media buttons. The covers and streams send the
    token only to the server's origin (ADR-0176 point 4), through a network interceptor that is
    checked again on each redirect.
  - **Listening reports** (#4, ADR-0004): played and skipped events, queued on disk. Ported:
    `ListeningEventQueue` and `PlaybackReport`, with their tests.
  - **Resume** (#4): a two-file session store ported from `PlaybackSessionStore`, and
    `onPlaybackResumption`.
  - **Smaller streams on a metered network** (#4 and #5): built before
    [ADR-0188](ADR-0188-players-stream-lossless-tracks-as-aac-on-a-metered-network.md) recorded
    the decision, which its Context notes. Preparing the next two tracks follows
    [ADR-0189](ADR-0189-an-aac-encode-starts-before-the-player-asks-for-it.md). On the phone, a
    prepared track started in under a second, against about 6 s for one encoded on demand.
  - **Three traps from CI on flowers (Windows, ADR-0186), found merging #2:**
    - `* text=auto` checked the vendored schema out as CRLF, so `vendor-schema.sh --check`'s
      byte comparison failed. The files are now pinned to `eol=lf`.
    - The reused workspace kept CRLF copies even after that, so the comparison now ignores
      carriage returns.
    - The OpenAPI generator parsed `C:\...` as a URI with scheme `C`, so the build now passes it
      as a `file:` URI.
  - **Not yet:** an app icon, the upload key in the `release` environment, and Play developer
    verification. Downloads, kept sync, crossfade, Android Auto and Ambient Mode are the later
    slices named above.
- **Downloads, kept sync and the away state were built 2026-12-07** (familiar-android #10 to #12),
  and checked on the Galaxy A12.
  - **Downloads** (#10): WorkManager transfers, three at a time on Wi-Fi, which resume after the
    process is killed. A downloaded track plays from its file, decided as each track loads. Files
    live in the pair's folder (ADR-0150).
  - **Favourites, playlists and kept sync** (#11, ADR-0137 points 2 and 3): `KeptSet` and
    `StorageBudget` ported with their tests. A rule keeps favourites or a playlist within 8 GB, a
    kept track moves into Downloads by rename when the listener asks for it, and nothing is
    released on partial knowledge. The sync runs on foreground, on a rule or favourite change, and
    every six hours on Wi-Fi.
  - **Away from the server** (#12): [ADR-0190](ADR-0190-the-android-player-keeps-the-pages-it-was-served.md),
    decided while building it, because Android has no Songs list to serve ADR-0011's cache.
    familiar-android#13 (merged 2026-12-07) adds the queue playing on from the phone and the held albums' pages.
  - Crossfade, Android Auto and Ambient Mode remain.

Extends [ADR-0183](ADR-0183-the-android-player-starts-first-and-now.md) point 4,
[ADR-0001](ADR-0001-native-apple-clients-supersede-capacitor.md) and
[ADR-0007](ADR-0007-clients-are-generated-from-openapi.md)

Follows ADR-0183, which must be accepted first. Signing and distribution follow this one.

## Context

ADR-0183 starts an Android player and leaves the toolkit and the repository to this ADR. What the
choice has to fit, read on 2026-12-05:

**What the Apple client is made of** (`familiar-apple`, Swift lines by module):

| Module | Files | Lines | What it is |
|---|---|---|---|
| `Sources/FamiliarKit` | 115 | 27,140 | logic: player, downloads, kept sync, library cache, listening queue, crossfade, Ambient Mode, pairing |
| `App/Shared` | 95 | 23,138 | SwiftUI screens, CarPlay, platform glue |
| `Sources/FamiliarAppCore` | 15 | 2,780 | app-level state shared by the targets |
| `Sources/FamiliarAPI` | 2 | 194 | hand-written code around the generated client |
| `Tests` | 167 | 29,554 | |

All 115 FamiliarKit files import `Foundation`. Only a few import an Apple media or UI framework:
`AVFoundation` (5 files, including `NativeAudioEngine.swift`, `AudioSession.swift` and
`AmbientSynthEngine.swift`), `UIKit` (1), `AppKit` (1). So most of FamiliarKit is plain Swift
logic. That makes sharing it look possible. But the parts that cost the most to build are tied to
the platform: the audio engine, background downloads (ADR-0009), the audio session, CarPlay and the
Keychain.

**The contract has one consumer today, and the lint knows it.** `backend/scripts/lint_openapi.py`
reads the generated surface from the Swift client's `openapi-generator-config.yaml` ("the source of
truth"). ADR-0007 point 1 expected a second language ("C# later … if Windows happens") but not a
second consumer of the same surface.

**What was true of the cross-platform options on 2026-12-05.** These are from public reporting,
not from building anything:

- **Swift for Android:** an official Swift SDK for Android first shipped with Swift 6.3 in March
  2026. Reports differ on how mature it is: Swift's platform support lists Android as
  deployment-only, and it is not described anywhere as a 1.0. UI is not part of it. A Swift core
  would sit under a Kotlin UI, across a JNI bridge.
- **Skip** translates a SwiftUI app to Kotlin and Jetpack Compose (its "Lite" mode), or compiles
  Swift natively on Android (its "Fuse" mode). Its own documentation recommends the translated mode
  for UI, because SwiftUI in native mode is incomplete.
- **Kotlin with Jetpack Compose and Media3** is the platform's own path. Media3's
  `MediaLibraryService` is what Android Auto and the system media controls browse, which matters
  because CarPlay is a feature the Apple app has. Compose Multiplatform runs the same Compose code on
  desktop, Windows included, which is relevant to ADR-0147's Windows player.

**Not measured:** how much of FamiliarKit would survive a port unchanged. That would need a spike,
and this ADR is written without one. Its first follow-up is a spike for the option it rejects
narrowly (below).

## Decision

1. **The Android player is written in Kotlin, with Jetpack Compose for its UI and Media3 for
   playback.** Media3's `MediaLibraryService` carries background playback, the system media
   controls and Android Auto from the start, rather than added later as CarPlay was.

2. **It lives in its own repository, `familiar-android`**, private like `familiar-apple`. This
   repository stays the server and the web admin (ADR-0001), and the server gets no Android code
   (ADR-0183 point 3).

3. **Its API client is generated from the same vendored `openapi.json`**, by a Kotlin generator
   chosen in its first slice, over **the same operations the Swift client generates**. The surface
   then has two consumers. So before the Android client's first schema bump, the surface
   definition moves out of `familiar-apple`'s `openapi-generator-config.yaml` into a file in this
   repository that `lint_openapi.py` and both clients read.

4. **The logic is written in a Kotlin module with no Android imports**, as FamiliarKit has almost
   no Apple ones. Platform code (Media3, downloads, storage, the token store) sits behind
   interfaces in a separate module. This keeps the logic testable on a plain JVM, and it leaves a
   Windows player (ADR-0147) the option of reusing it through Compose Multiplatform. That option is
   kept open here, not decided.

5. **Each rule ported from FamiliarKit cites the file it came from**, and its tests are ported with
   it. Two copies of one rule drift. Naming the source makes the drift findable, and porting the
   tests makes it testable.

## Alternatives Considered

- **Swift for Android, sharing FamiliarKit, with a Kotlin UI.** Its strongest argument is that one
  copy of the rules can't drift: kept sync, crossfade, the listening queue, reconnect policy. A
  rule copied into divergent subsets is a defect this project has already had once inside one
  codebase (`NativeAudioEngine`). Rejected for now, narrowly. The SDK had been out for nine months
  and is not described as 1.0. The bridge between a Swift core and a Kotlin UI and Media3 is new
  work with its own defects. Every FamiliarKit change would have to keep building for Android, which
  changes how `familiar-apple` is developed. And the parts that cost most (audio engine, downloads,
  session) can't be shared anyway. **Revisit** if a spike shows FamiliarKit building for Android
  with little change, or if the two Kotlin and Swift copies are seen to drift.
- **Skip, translating the SwiftUI app.** One UI codebase for both. Rejected: the Apple app would
  have to stay within the SwiftUI Skip can translate. App/Shared's 23,000 lines include CarPlay and
  AppKit, which have no translation. And both apps would depend on a translation tool that
  `familiar-apple` doesn't need today.
- **Flutter or React Native, for Android now and Windows later.** One codebase for both future
  players. Rejected: it brings a third language and toolkit that shares nothing with either
  repository. Background audio, Android Auto and downloads would go through community plugins over
  the same Media3 that point 1 uses directly. And nothing in `packages/frontend` is player code
  that React Native could reuse, since the web app does not play music (ADR-0058).
- **Kotlin Multiplatform, sharing a Kotlin core with the Apple apps.** It would share rules the other
  way round. Rejected: it rewrites 27,000 working, tested lines of FamiliarKit to start a client
  that does not exist yet.
- **In this repository, under `android/`.** One place for the server and every non-Apple client.
  Rejected: ADR-0001 put the clients in their own repositories, and the reasons hold. Client
  release cadence differs from the server's, and so do the CI runners and the signing secrets.
  Contributors here would also need an Android toolchain for `make check`.

## Consequences

- **Positive:** Android Auto and the system media controls come from the platform's own media
  library, on day one.
- **Positive:** the logic module (point 4) is testable without a device and keeps a path open to a
  Windows player.
- **Tradeoff:** two copies of the client rules, in two languages. Point 5 makes the drift findable,
  not impossible.
- **Tradeoff:** a third repository to keep in step with every contract change. Re-vendoring the
  schema happens twice.
- **Follow-up:** a time-boxed spike building FamiliarKit with the Swift SDK for Android, recorded in
  this ADR's Implementation block, whichever way it comes out. It is the evidence the narrow
  rejection above lacks.
- **Follow-up:** the shared surface file (point 3) and `lint_openapi.py` reading it, in this
  repository, before the Android client's first schema bump.
- **Follow-up:** signing and distribution (Play Store, direct download, or both), in its own ADR.
- **Follow-up:** the first release's scope, and the order of slices, in the Implementation block of
  this ADR or its own.
