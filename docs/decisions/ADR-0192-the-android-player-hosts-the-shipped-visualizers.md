# ADR-0192: The Android Player Hosts the Shipped Visualizers

Status: accepted

Date: 2026-12-11

Implementation:
- **Accepted 2026-12-11**, as written.
- **Point 3 shipped with the ADR:** `backend/app/main.py` lists the origin, and
  `backend/tests/test_visualizer_page_cors.py` checks it and nothing near it.
- **Built in familiar-android #46** (`feat/visualizers`). Points 1, 2 and 4 to 6 were checked on the
  emulator by instrumented tests, which aren't in CI: frames arrive when their audio is heard, a seek
  starts again at the new position, and the page loads both documents and takes a frame.
- **On a phone, 2026-12-12:** Beat Tiles draws in Now Playing on a Galaxy A12 (WebGL in the
  system WebView), and Jeff confirmed the visualizers and the meter work there. The phone turned up
  one defect the emulator hadn't: the meter pushed the play button below the screen. #46 fixes it in
  `c5a92a1`, where the cover, visualizer or lyrics take the room the controls leave. The frame rate
  on the A12 is not measured yet.

Extends [ADR-0087](ADR-0087-a-visualizer-is-a-document-not-a-component.md),
[ADR-0161](ADR-0161-familiar-ships-two-visualizer-documents.md) and
[ADR-0164](ADR-0164-the-embedded-visualizer-page-is-a-paired-client.md), for
[ADR-0184](ADR-0184-the-android-player-is-kotlin-and-compose-in-its-own-repository.md)'s Android
player

## Context

The iPhone's full player can show Beat Tiles or Reactive Terrain behind the controls, and a spectrum
meter above the scrubber. The Android player has neither. `familiar-android`'s `docs/PARITY.md`
lists "Visualizers and spectrum meter" under Tier 3 as "probably an ADR", and it is the first of the
four Tier 3 rows still open.

What the iPhone does, in `familiar-apple`:

- **The page.** `App/Shared/VisualizerBundle.html` is the host document (about 365 KB, built from
  this repo's `packages/web/src/visualizer.tsx`). `App/Shared/Visualizers.bundle/` holds the two
  documents ADR-0161 ships, vendored by `scripts/build-visualizers.sh`. Both are committed, so
  neither repo has to build the other.
- **The origin.** `EmbeddedVisualizerView.swift` loads the page over a custom scheme,
  `familiar-visualizer://bundle/index.html`, because a `file://` or `loadHTMLString` page has an
  opaque origin and no `localStorage`. The server URL, profile, chosen visualizer and Match to the
  Music travel as query parameters, and the token in the fragment (ADR-0164 point 1). The page asks
  for `plugins/index.json` and each plugin's files by relative URL
  (`packages/frontend/src/services/visualizerCatalog.ts`).
- **The server's side.** `backend/app/main.py` lists `familiar-visualizer://bundle` among the CORS
  origins (ADR-0164 point 2). Without it, every API call from the page failed at preflight while
  cover art still loaded, so the page drew with no features, no ranking and no lyrics.
- **The audio.** `AudioAnalysisTap` taps the engine's mixer. `NativeAudioAnalysisProcessor`
  (`NativeAudioEngine.swift`) runs a 1024-point FFT over every complete window, keeps the loudest
  value per bin and the spectral flux per window. `VisualizerFrame` is the wire format: base64
  `frequency` and `timeDomain` bytes, a `flux` envelope, `fluxInterval`, a measured `cadenceHz`,
  `playing`, `position` and the track. Frames are evaluated as `window.__familiarAnalysis?.(…)`,
  and `FrameCoalescer` keeps at most one in flight, newest wins.

What the Android player has today: one `ExoPlayer` built in `PlaybackService.kt` (media3 1.11.1),
a second, tail player for crossfades (`Crossfader.kt`), and a WebView only in Discover
(`DiscoverViews.kt`), which loads the server's own page. Nothing on Android reads the audio the
player decodes. The manifest does not request `RECORD_AUDIO`.

Android's `WebView` cannot register a custom scheme as an origin the way `WKURLSchemeHandler` can.
A page served from a custom scheme through `shouldInterceptRequest` gets an opaque origin, which is
the problem the iPhone's scheme exists to avoid.

## Decision

1. **Android hosts the same page and the same two documents.** A script in `familiar-android`,
   modelled on `build-visualizers.sh`, builds them from this repo and commits them to the app's
   assets. The page, the event contract (ADR-0087 point 2) and the private `__familiarAnalysis`
   sink are unchanged. `VisualizerFrame`'s JSON and `FrameCoalescer`'s newest-wins rule are ported,
   with their tests, to `:core`.

2. **The page is served by `WebViewAssetLoader` at `https://appassets.androidplatform.net/visualizer/`.**
   That is a real https origin, so `localStorage` works and the page's relative `plugins/` URLs
   resolve as they do on the iPhone. The handler serves the host document, the plugin index and
   files inside the two plugin folders, with the containment check of ADR-0087 point 6 and
   `Access-Control-Allow-Origin: *` on plugin files, for the same reason the iPhone's handler sends
   it: a sandboxed plugin has an opaque origin.

3. **The server adds `https://appassets.androidplatform.net` to its CORS origins**, beside
   `familiar-visualizer://bundle`. That origin is the same on every Android device, and only the
   page's own fetches use it: the token stays in the fragment and a plugin cannot read it (ADR-0164
   point 2). Against a server without it, the page still draws, as the iPhone did before ADR-0164:
   covers and audio, without features, ranking or lyrics.

4. **The audio comes from inside ExoPlayer, after decoding.** An `AudioProcessor` added to the
   session player's `DefaultAudioSink` (through `DefaultRenderersFactory.buildAudioSink`) passes PCM
   through unchanged and hands a mono copy to a port of `NativeAudioAnalysisProcessor`: the same
   1024-point FFT, the same byte scale, the same flux envelope. The processor runs only while a
   visualizer or the meter is on screen.

5. **Frames are timed to what is heard, not what is decoded.** The sink decodes ahead of the
   speaker by the length of its buffer. Each frame is stamped with the media time of
   its last window and released when the player's position reaches it. A seek or flush drops what
   is waiting.

6. **The spectrum meter is native**, drawn in Compose from the same frames, as the iPhone's
   `Spectrum.swift` is in SwiftUI: log-spaced bars that glide, and sink to the floor when frames
   stop.

7. **The picker matches ADR-0161 point 2:** Album Cover first and the default, then Beat Tiles,
   Reactive Terrain and Match to the Music. The choice is kept per server and profile.

8. **No drop-in folder on Android yet.** ADR-0034's user directory relies on a folder the listener
   can reach from Finder or Files. Android has no counterpart the app can offer simply, so the
   handler serves the two shipped documents and an index of only those.

## Alternatives Considered

- **`android.media.audiofx.Visualizer` on the player's audio session.** The platform's own
  waveform and FFT, with no change to the player. Rejected: it requires `RECORD_AUDIO`, so a music
  player would ask for the microphone. Its capture is at most 1024 samples at a rate the device
  chooses, so the flux envelope the page depends on (`VisualizerFrame.flux`) cannot be computed from
  it.
- **Serve the page under the server's own origin**, by intercepting a reserved path on the server's
  URL in `shouldInterceptRequest`. No server change, and every API call is same-origin. Rejected:
  app code would appear at a server URL, share that origin's storage with the server's own pages,
  and depend on intercepting cleartext requests to a real host. A wrong path would load the server's
  response in the page's place.
- **Load the page from the server, as Discover does.** Rejected for the reason
  `EmbeddedVisualizerView.swift` records for removing it from the iPhone: the page draws from what
  the app sends, so hosting it remotely adds a route and version skew and buys nothing.
- **A native visualizer in Compose or OpenGL.** Rejected: ADR-0087 makes a visualizer a document so
  that one implementation serves every client. A second implementation of Beat Tiles would drift.

## Consequences

- **Positive:** Android gets the two visualizers and the meter with no new visualizer code; the
  documents and the page stay single-sourced in this repo.
- **Positive:** no new permission.
- **Tradeoff:** a server change (point 3), and an Android listener on an older server sees the
  degraded page until the server is updated.
- **Tradeoff:** the analysis follows the session player only. During a crossfade the incoming
  track is not analysed until it becomes the session player's. While a speaker plays (ADR-0056),
  the phone plays silence, so the visualizer is quiet.
- **Tradeoff:** about 5 MB more in the Android app for the two documents and their assets.
- **Follow-up:** a drop-in folder for Android, if anyone asks for one; and measuring the frame rate
  on a device, as ADR-0161's Implementation block did for the iPhone.
