# ADR-0194: The Android Player Is Localized Like the Apple Clients

Status: accepted

Date: 2026-12-12

Implementation:
- **Accepted 2026-12-12**, as written.

Extends [ADR-0165](ADR-0165-the-apple-clients-are-localized-and-the-server-stays-english.md), for
[ADR-0184](ADR-0184-the-android-player-is-kotlin-and-compose-in-its-own-repository.md)'s Android
player

## Context

ADR-0165 localizes the Apple clients and keeps the server English. It names the Apple clients only.
`familiar-android`'s `docs/PARITY.md` lists localization as the last open Tier 3 row: "Compose
strings are hard-coded English; the iPhone also ships only English (ADR-0165)".

Where the iPhone stands (`familiar-apple`'s `PLAN-localization.md`, 2026-12-12): steps 2, 3 and 5
are done, which means String Catalogs, the strings Xcode cannot extract, plurals and screenshots per
locale. CI guards the catalogs. Step 1 (the listing) waits on a language, and step 4 (server error
codes) has not started. `knownRegions` is still `Base, en`: the iPhone ships English only, with
everything ready for a second language.

Where Android stands, counted in `familiar-android` on 2026-12-12:

- **`:app`:** 49 Kotlin files with about 890 string literals containing a letter. Many are not
  shown to anyone (keys, routes, log tags). The ones on screen include 159 `Text("…")` calls, 28
  literal `contentDescription`s and 146 templates with interpolated values. `res/values/strings.xml`
  holds one string, `app_name`. Six places build English plurals by hand (`if (n == 1) "1 track"`).
- **`:core`:** plain Kotlin with no Android resources (ADR-0184 point 2), and about 30 of its files
  build text a listener sees:
  - connection errors (`ServerErrorMessage`) and contract warnings (`ContractCompatibility`);
  - Home's subtitles (`Home.kt`) and the shuffle descriptions (`ShufflePreset`);
  - track menu entries (`TrackMenuOptions`);
  - Recap's slide text (`Recap.kt`), which `RecapRenderer` draws into the video.
- **No test reads source as text.** ADR-0165 point 2 kept English literals as keys partly because 18
  Swift test files match literals in source. Android has no such tests. `:core`'s 48 test files do
  assert English strings from its functions, ported with the iPhone's test cases.

Two things differ from the iPhone. Android string resources are looked up by identifier
(`R.string.end_session`), not by their English text, so ADR-0165 point 2's literal keys aren't
available. And the module that builds much of the text, `:core`, can't see resources at all.

## Decision

1. **The Android player is localized under ADR-0165's rules.** Points 3 to 7 apply unchanged: the
   server stays English and the client maps `ErrorCode`s, embedded Discover and the visualizer pages
   stay English, grammar is the platform's, a language ships only after native review, and saved
   names the server generated stay as written. The Play listing is translated with the app.
2. **Strings live in Android resources, under descriptive identifiers.** `res/values/strings.xml` is
   English and the fallback. Identifiers name the place and the meaning, such as
   `home_start_shuffle` or `player_play_from`, because Android resources have no literal keys.
   Counts use `<plurals>`, and values use positional arguments (`%1$s`). Numbers, dates and
   durations use the platform's formatters.
3. **`:core` decides what to say; `:app` says it.** A `:core` function that builds text today
   returns a value naming the message and its parts instead: an enum or sealed type with its numbers
   and names. `:app` maps each one to a string resource. `:core` stays free of Android, and its tests
   assert those values rather than English sentences. Recap's slides become values like the rest,
   and `RecapRenderer` draws the resolved text.
4. **A language ships on Android when it ships on the iPhone, from the same review.** One reviewer
   per language, one set of terms across both apps. Android never ships a language the iPhone
   doesn't have, and the reverse holds once Android has the plumbing. The Android catalog is drafted
   from the iPhone's reviewed one, so a term means the same thing on both.
5. **The guards are in CI.**
   - Android lint's `MissingTranslation` stays an error, so a language with a missing string fails
     the build.
   - A check in `familiar-android` fails on a string literal passed to `Text`, to a
     `contentDescription`, or to a label or title argument in `app/src/main/kotlin/…/ui`. Compose has
     no lint check for hard-coded text.
6. **The platform's language settings are used.** `generateLocaleConfig` lists the shipped
   languages, so Android 13 and later offer Familiar under per-app language settings. Debug builds
   enable the pseudo-locales (`en-XA`, `ar-XB`) so that truncation and right-to-left layout can be
   seen before any translation exists.

The order of work:
1. Resources and identifiers for `:app`'s on-screen strings, with the hand-built plurals.
2. `:core`'s text as values.
3. The guard from point 5.
4. Pseudo-locale checks on the A12.
5. The first language, when the iPhone's is reviewed.

Server error codes are ADR-0165 step 4, which both clients share. Android maps them when they exist.

## Alternatives Considered

**English literals as keys, through a lookup of our own.** For example a `t("End session")` helper
backed by a map per language, which would mirror ADR-0165 point 2 exactly. Rejected. It gives up what
Android does with its own resources: per-app language settings, lint's `MissingTranslation`,
pseudo-locales, and every translation tool's support for `strings.xml`. The reason the iPhone kept
literals, tests that read source as text, doesn't exist on Android.

**Leave `:core`'s text in English and translate it in `:app` by matching the English.** For example a
map from "No connection. Check Wi-Fi or mobile data." to a resource. Rejected because it ties every
translation to the exact English wording, so a reworded `:core` string silently falls back to English.
It's the fragility opaque keys are meant to remove, without their benefits.

**Give `:core` a strings interface that `:app` implements.** For example
`interface CoreStrings { fun noConnection(): String }`, with an English implementation for the
JVM tests. Workable, and closer to how `:core`'s functions return strings today. Rejected because it
keeps English sentences as `:core`'s test currency and adds an interface that grows with every message.
A value describing the message is what ADR-0165 point 3 already asks of the server, applied one layer
in.

**Wait until the iPhone ships a language.** The plumbing has no visible effect until then. Rejected
because the work is mostly mechanical and grows with every Android feature added meanwhile. Point 4
already keeps Android from shipping a language early. Done now, the first language costs Android only
translation, as it will the iPhone.

## Consequences

- **Positive:** when the first language is reviewed, both apps ship it together, and each further
  language costs translation and review only.
- **Positive:** point 3 moves the choice of what to say into `:core`, where it is tested, and the
  wording into `:app`, where it can be translated. The six hand-built English plurals are fixed on the
  way.
- **Tradeoff:** every user-facing string needs an identifier and a resource entry, and point 5's check
  fails a PR that skips it. That is the intended cost.
- **Tradeoff:** `:core`'s tests that assert English sentences are rewritten to assert values, a large
  mechanical change across ported tests.
- **Follow-up:** ADR-0165 step 4, the server's `ErrorCode`s for the errors listeners meet, serves
  both clients. Until then Android, like the iPhone, shows such errors in English.
- **Follow-up:** the Play listing's translated text and screenshots per locale, by hand in the Play
  Console, when the first language ships.
