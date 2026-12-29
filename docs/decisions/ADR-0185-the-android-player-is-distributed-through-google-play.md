# ADR-0185: The Android Player Is Distributed Through Google Play

Status: accepted; point 4 superseded for pull request and branch builds by [ADR-0186](ADR-0186-android-pull-request-builds-run-on-flowers.md)

Date: 2026-12-05

Implementation:
- **Accepted 2026-12-05**, as written.
- **The app is free**, decided 2026-12-05. Play does not let a free app become paid later, which
  suits it.
- **Organization account created 2026-12-05**, owned by the business's Workspace account, under the
  developer name "See-Through Lab". Learned creating it:
  - **An organization account needs a Google payments profile even for a free app.** Play uses it
    to verify the organization: the legal name, the address and the D-U-N-S number. The business's
    existing Workspace profile was reused, and the D-U-N-S number was added to it.
  - **"Verify your identity" asks for an organization document first**: an IRS letter confirming
    the EIN, a state certificate of registration, or similar, matching the name and address that
    D&B holds. D&B's address had been updated in November 2026, but no government record had yet.
    The document waits on an IRS address change, a matter of weeks. Developer verification
    therefore gates the first upload, not the code.
  - **Not known yet: whether the 12-tester closed test applies.** Play Console shows nothing about
    it until verification is complete.
- **Public on Google Play**, seen 2026-12-29 (0.3.0). The site, FAQ, README and claims ledger link it.

Extends [ADR-0183](ADR-0183-the-android-player-starts-first-and-now.md) and
[ADR-0184](ADR-0184-the-android-player-is-kotlin-and-compose-in-its-own-repository.md)

Follows ADR-0183 and ADR-0184, which must be accepted first. Decides signing and distribution, as
[ADR-0135](ADR-0135-familiar-server-is-a-separate-app.md) did for Familiar Server on the Mac.

## Context

ADR-0184 puts the Android player in `familiar-android`, in Kotlin. This ADR decides how it reaches
a phone and what signs it. What there is to fit, read on 2026-12-05:

**How the Apple apps ship.** Through the App Store and TestFlight, under the same business's
developer account. Making the apps available in the EU needed that business verified as a trader
under the Digital Services Act, which was done in November 2026 (familiar#321). Familiar Server
for Mac ships outside the store as a notarized download that updates itself through Sparkle
(ADR-0135). So the project already runs one store channel and one direct-download channel, and
knows the cost of each.

**What Google Play requires, from Google's help pages and public reporting, not tried:**

- **New personal developer accounts must run a closed test** with at least 12 testers opted in for
  14 days before they can publish (Play Console help, for personal accounts created after
  2023-11-13). Organization accounts are reported to be exempt, and organization accounts need a
  D-U-N-S number. The business already has one: Apple's organization enrolment required it.
- **New apps are uploaded as App Bundles and signed through Play App Signing.** Google keeps the key
  that signs what users install. The developer keeps an upload key, which can be reset if lost.
- **Play's internal testing track** reaches up to 100 testers with no review wait. It is the nearest
  thing to TestFlight.

**Android developer verification is changing direct downloads.** Google is requiring every app on
certified Android devices to be registered by a verified developer, whatever the channel. That
started on 2026-09-30 in Brazil, Indonesia, Singapore and Thailand, and is to be global in 2027.
Unregistered apps keep an "advanced" install flow and ADB, which is for power users. So a direct
download is not an alternative to registering with Google. It needs the same verified identity,
with the work of a store channel and none of its reach.

**Where the self-hosting audience is.** People who run a NAS include some who avoid Google Play:
de-Googled phones and F-Droid users. There is no data on how many would want Familiar. F-Droid's
main repository builds apps from public source, and `familiar-android` is private (ADR-0184).

**CI.** This repository's Linux jobs run on GitHub-hosted `ubuntu-24.04` unless the
`CI_LINUX_RUNNER` variable says otherwise (`.github/workflows/`). The Apple jobs run on a
self-hosted Mac. An Android build needs neither a Mac nor the NAS.

## Decision

1. **The Android player ships through Google Play only**, under an **organization** developer
   account for the same business that publishes the Apple apps, with the same trader details for
   the EU.

2. **Play App Signing signs what users install.** The repository holds only the upload key. It is
   stored as a GitHub Actions secret on `familiar-android`, with a copy kept offline by Jeff, never
   in the repository. Losing it costs a reset through Play Console, not the app.

3. **The application ID is `com.seethroughlab.familiar`**, the reverse of the domain the project
   publishes from (`familiar.seethroughlab.com`). It is permanent once published. It does not
   reuse the Apple bundle ID `com.familiar.player`, which is in a domain the project does not
   control.

4. **Releases are built and uploaded by CI on a GitHub-hosted Linux runner**, dispatched from
   `main`, as `familiar-apple`'s TestFlight releases are dispatched from `main`. Never on the NAS,
   which also serves music.

5. **The tracks follow the Apple pattern:** internal testing plays TestFlight's part for every
   build, a closed track is the beta, and production is the release.

## Alternatives Considered

- **Play and a direct APK from GitHub Releases, from the first release.** It reaches people
  without Google Play. Rejected for the first release. Developer verification means registering
  with Google either way. A second channel needs its own signing key, because a phone cannot
  update a Play-signed install from a differently signed APK, or the reverse. That means a second
  update path, and users can't move between the two. **Revisit** when someone asks for it, as a
  separate ADR.
- **F-Droid.** It reaches exactly the de-Googled audience. Rejected: its main repository builds
  from public source, and ADR-0184 makes `familiar-android` private. A third-party F-Droid
  repository is the direct APK above with another index.
- **A personal developer account.** It needs no business details. Rejected: a new one must pass
  the 12-tester, 14-day closed test before publishing. The business is already verified for the
  App Store, and the listing should name the same publisher as the Apple apps.
- **Signing with our own key instead of Play App Signing.** No Google custody of the key. Rejected:
  Play requires Play App Signing for new apps, and a lost self-held key would end the app's updates.
- **Building on the NAS runner.** Free minutes. Rejected: the NAS serves music, and heavy CI there
  has competed with streaming before. A GitHub-hosted runner costs minutes on a private repository,
  and an Android release build is a few of them.

## Consequences

- **Positive:** one store, one signing story, and the same publisher as the Apple apps.
- **Positive:** Play's automatic updates and review come for free, as they do on the App
  Store.
- **Tradeoff:** people without Google Play can't install Familiar for Android until the
  direct-download ADR exists. The FAQ should say so plainly.
- **Tradeoff:** Google holds the signing key.
- **Follow-up:** create the organization account and confirm the closed-test exemption on it before
  depending on it. The exemption is reported by third parties, not on the Play Console help page
  read here. Record what was found in this ADR's Implementation block.
- **Follow-up:** Play's Data safety form and privacy policy link, from `site/privacy.html`, which
  covers the server. It needs a section on what the Android app itself sends, as the Apple apps'
  privacy labels do.
- **Follow-up:** register the application ID under Android developer verification as part of the
  account setup, and record whether Play enrolment covered it.
- **Follow-up:** the site, FAQ and claims ledger get a Google Play link only when there is a
  production release. Until then, ADR-0183 point 5's "in progress" stands.
