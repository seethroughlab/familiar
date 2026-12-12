# ADR-0193: The Android Player Builds the Effects as an Audio Processor

Status: accepted

Date: 2026-12-11

Implementation:
- **Accepted 2026-12-11**, as written.
- **Built in familiar-android #47** (`feat/effects`, stacked on #46). The DSP is in `:core`, with 14
  JVM tests: the filter shapes in dB, the compressor's gain reduction, the echo's timing, the
  reverb's tail, bit-exact output when off, and nothing past full scale. On the emulator, in a
  real ExoPlayer, a 150 Hz low-pass removed a 1 kHz tone as the visualizer tap heard it, and the
  bypass left the tone alone. Every effect on processed 10 s of stereo in 0.16 s, on the Mac's CPU.
- **On a phone, 2026-12-12:** a track played through Large hall reverb on a Galaxy A12, with
  crossfade on. Jeff confirmed by ear that the effects work. The cost on the A12 (the follow-up in
  Consequences) is not measured yet.

Extends [ADR-0015](ADR-0015-audio-effects-are-exposed-not-rebuilt.md) and
[ADR-0025](ADR-0025-the-phone-gets-a-settings-destination.md), for
[ADR-0184](ADR-0184-the-android-player-is-kotlin-and-compose-in-its-own-repository.md)'s Android
player

## Context

The iPhone and the Mac offer six effects and a master bypass under Settings → Effects:
a three-band EQ, reverb, delay, saturation, a compressor and a high- and low-pass filter.
`familiar-android`'s `docs/PARITY.md` lists them under Tier 3 as "EQ and effects".

ADR-0015 point 2 says the Apple apps add no DSP: every effect is a node `NativeAudioEngine` already
had. In `familiar-apple`:

- **The settings.** `Sources/FamiliarKit/AudioEffectSettings.swift` holds every parameter, its range
  and its default, decodes leniently, and clamps. Everything is off by default.
- **The chain.** `NativeAudioEngine.connectChain()` runs EQ → compressor → saturation → filter →
  delay → reverb pre-delay → reverb.
- **The nodes.** The EQ is an `AVAudioUnitEQ` with a low shelf, a one-octave parametric band and a
  high shelf. The filter is a second `AVAudioUnitEQ` with a high-pass and a low-pass band. The delay
  is `AVAudioUnitDelay`. The reverb is `AVAudioUnitReverb` with five factory presets (small room,
  medium room, large hall 2, plate, cathedral). The compressor is Apple's dynamics processor, whose
  ratio is mapped to its head-room as 20 ÷ ratio dB. Saturation is the app's own
  `WaveshaperAudioUnit`: a lookup table, `tanh` for warm and two hand-written curves for tape and
  hard, with a wet/dry mix and `1/√drive` compensation.

None of those nodes exist on Android. The Android player is one `ExoPlayer` with a `DefaultAudioSink`
(`PlaybackService.kt`), plus a second, tail player for crossfades (`Crossfader.kt`). After
familiar-android #46, the session player's sink carries one `AudioProcessor`, the visualizers'
analysis tap (ADR-0192 point 4).

ADR-0015 point 2 cannot hold on Android: there is no engine with effects to expose. This ADR is that
reconsideration.

## Decision

1. **Android offers the same six effects and master bypass, with the iPhone's parameters, ranges
   and defaults.** The settings are a port of `AudioEffectSettings`, clamped and decoded the same
   way, kept per device (ADR-0015 points 5 and 6) under Settings → Effects. Everything starts off.

2. **The effects are one Media3 `AudioProcessor` written in Kotlin.** It sits in the `DefaultAudioSink`
   ahead of the analysis tap, so the visualizers see what is heard. The DSP is plain Kotlin in
   `:core`, so its tests run on the JVM. The chain keeps the iPhone's order: EQ, compressor,
   saturation, filter, delay, reverb.

3. **Each effect is built to the iPhone's description, not copied from Apple's units:**
   - **EQ and filter:** biquads from the RBJ audio-EQ cookbook. A low shelf, a one-octave peaking
     band and a high shelf, then a high-pass and a low-pass with the stored Q.
   - **Saturation:** the iPhone's three waveshaper curves, mix and compensation, ported exactly.
   - **Delay:** a feedback delay line per channel, up to two seconds.
   - **Compressor:** feed-forward, with threshold, ratio, attack, release and make-up gain taken
     literally. It does not reproduce Apple's head-room mapping.
   - **Reverb:** a Freeverb-style network (eight combs and four all-passes per channel) after a
     pre-delay, with the five presets tuned by room size and damping. It will not sound like
     Apple's presets.

4. **The crossfade's tail player gets the same chain**, so a fade does not drop the effects from
   the outgoing track. Only the session player has the analysis tap.

5. **Changes apply at the next buffer** and are heard after the sink's buffer, a fraction of a
   second, rather than at once as on the iPhone.

6. **When the bypass is on or every effect is off, the processor copies its input unchanged.** It
   stays configured, because Media3 only asks whether a processor is active when it reconfigures.

## Alternatives Considered

- **`android.media.audiofx`: `DynamicsProcessing` for the EQ and compressor, plus
  `EnvironmentalReverb`.** No DSP of our own. Rejected: it has no delay, no saturation and no
  separate filter, so four of the six would still be ours. `DynamicsProcessing`'s EQ is cut-off
  bands rather than shelves and a peak, and an auxiliary reverb goes through the output mix, which
  many devices do not support. What a listener hears would depend on the phone.
- **Native DSP through the NDK.** Faster per sample. Rejected for now: it adds a C++ toolchain and
  JNI for six inexpensive effects. If the Kotlin chain is measured to cost too much on a low-end
  phone, this is the next step, and it would need its own ADR.
- **Copy ADR-0015 point 2 and wait for a platform engine.** Rejected: there is none to wait for,
  and the parity row is the listener's request.

## Consequences

- **Positive:** effects match the iPhone's controls, ranges and wording, and the DSP is tested on
  the JVM.
- **Positive:** the visualizers and meter reflect the effects, as they do on the iPhone, where the
  tap is after the chain.
- **Tradeoff:** reverb and compression will not sound the same as on the iPhone, though the
  controls are the same.
- **Tradeoff:** effects do not apply while a speaker plays (ADR-0056): the phone plays silence then.
- **Follow-up:** measure the chain's cost on the Galaxy A12 with every effect on.
