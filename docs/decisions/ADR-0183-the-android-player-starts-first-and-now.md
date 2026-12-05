# ADR-0183: The Android Player Starts First, and Now

Status: accepted

Date: 2026-12-05

Implementation:
- **Accepted 2026-12-05**, as written.

Supersedes point 2 of [ADR-0147](ADR-0147-windows-and-android-are-planned.md) for the Android
player only. Extends [ADR-0001](ADR-0001-native-apple-clients-supersede-capacitor.md) point 7 and
[ADR-0007](ADR-0007-clients-are-generated-from-openapi.md).

## Context

[ADR-0147](ADR-0147-windows-and-android-are-planned.md) plans three things: Familiar Server for
Windows, a Familiar player for Windows and a Familiar player for Android. Its point 2 keeps all three
waiting until the Mac ecosystem is done, as [ADR-0131](ADR-0131-the-server-is-its-own-app.md)
point 4 defines it: "ADRs 0132–0138 are shipped, and a coworker on a clean Mac has gone from download
to listening on their phone without help". It leaves the order among the three to the ADR that
starts the work. This is that ADR.

Where the condition stands, read on 2026-12-05:

- **ADRs 0132–0138 are built and merged.** Their Implementation blocks still list things never seen
  in real use. ADR-0137's slices 1 and 3–5 are "not yet run on a device". ADR-0134's in-app Bonjour
  discovery is "unproven on a device". ADR-0135's Sparkle update is "not yet seen end to end".
- **The clean-Mac walkthrough has never been recorded** in any ADR or document. On 2026-12-05,
  familiar#321's reporter, who had offered to help, was asked whether they have a Mac and an iPhone
  to try it on.

So waiting for the condition means waiting on a test with no date. The question is whether
Android needs to wait for it.

**What a Windows-first and an Android-first start would each unblock.** Today a server runs on a Mac
(Familiar Server) or anywhere Docker runs (a NAS, Linux, and Windows 11 since 2026-08-30,
`docs/SITE-CLAIMS.md`). Listening happens only on a Mac or an iPhone.

| Household | Has a server today | Can listen today | An Android player | Windows first |
|---|---|---|---|---|
| Mac and an Android phone | yes | on the Mac only | listens on the phone | nothing |
| NAS or Linux and an Android phone | yes, Docker | nowhere | listens on the phone | nothing |
| Windows PC and an Android phone | through Docker | nowhere | listens, server still Docker | a server, still no phone |
| Windows PC and an iPhone | through Docker | on the iPhone | nothing | an easier server |

The Android player unblocks people who already have a server and have nothing to listen on. Windows
first mostly makes setup easier for people who can already set up. Finishing the Windows-only
household takes two products, a server and a player. **No usage data says how many people are in
each row.** Familiar collects none, so this comparison rests on the table, not on measurements.

**What an Android client gets for free, checked on 2026-12-05:**

- **The contract.** `backend/openapi.json` has 236 paths and 267 operations. `familiar-apple`
  generates its client from that file with `swift-openapi-generator` (`Package.swift`, ADR-0007), and
  its `Sources/FamiliarAPI` is 194 lines of hand-written Swift around the generated code. A Kotlin
  client can be generated from the same file.
- **No Apple-only server code.** The server does not branch on which client is calling. The only
  Apple names in `backend/app` are AirPlay, which is an output the server casts to
  (`api/routes/outputs.py`), not a client.
- **Pairing is a link and a service type.** ADR-0134 pairs a client through a `familiar://` link
  from a QR code, and advertises `_familiar._tcp` over mDNS. Android can register the same scheme and
  browse the same service through its own service discovery.

**What it does not get:** any code from `familiar-apple`, which is about 54,000 lines of Swift across
`Sources/` and `App/`. Offline copies (ADR-0137), background downloads (ADR-0009), the native audio
engine, lyrics (ADR-0160), CarPlay and the Keychain token store are all Apple code. The Android
counterpart of each one is new work.

## Decision

1. **The Android player is the first of ADR-0147's three, and it starts now**, without waiting for
   ADR-0131 point 4's condition. This replaces ADR-0147 point 2 for the Android player only.

2. **Familiar Server for Windows and the Windows player still wait** for ADR-0131 point 4, as ADR-0147
   point 2 says. The clean-Mac walkthrough is still owed. An Android user with a Mac server goes
   through the server half of it too, so it stays worth doing.

3. **The server gets no Android-specific code.** The Android player is a client of the same contract
   (ADR-0113), generated from `backend/openapi.json` (ADR-0007), and uses the same pairing link and
   service type (ADR-0134). Anything the server needs to offer the Android player, it offers to every
   client, through capabilities (ADR-0168).

4. **Its packaging, toolkit, repository and distribution are decided by the ADRs that follow this
   one**, before any code, as [ADR-0135](ADR-0135-familiar-server-is-a-separate-app.md) decided them
   for the Mac. ADR-0147 expects the ADR that starts a platform to decide them. That would put several
   decisions in one ADR, so this ADR decides only to start.

5. **The public "after the Mac is finished" lines change for Android** once this ADR is accepted:
   `README.md:217`, `site/faq.html:57` and the claims ledger's row (`docs/SITE-CLAIMS.md:151`).
   Android becomes "in progress, no date". Windows keeps "after the Mac is finished". The answer
   cites this ADR.

## Alternatives Considered

- **Wait for ADR-0131 point 4, as ADR-0147 point 2 says.** It keeps the record as it is. Rejected:
  the walkthrough has no date and depends on a volunteer, and the Android player's main users, people
  with a NAS or a Mac server, are not blocked on anything the walkthrough checks.
- **Familiar Server for Windows first.** It is the smaller build: the backend already runs outside
  Docker (ADR-0132), and ADR-0131 point 4 named it as the first Windows step. Rejected for now: Docker
  on Windows already works, so it mostly eases setup for people who can already listen, and it adds
  no listeners on Android.
- **The Windows player first.** Rejected: a Windows-only household still needs a server, and a phone
  is how most people listen, which ADR-0147's own alternatives say.
- **A web player for Android instead of an app.** The least work. Rejected: the browser player and
  the PWA were retired (ADR-0058, ADR-0126), and this repo's guide forbids bringing them back
  without an ADR. Their known failure is the reason: audio stalled silently in a browser
  (familiar#4).
- **Decide the toolkit here too.** It would be one ADR instead of several. Rejected: whether it is
  Kotlin, a cross-platform toolkit, or a shared core with `familiar-apple` changes two repositories
  and deserves its own alternatives. Rule 1 of the ADR convention puts it in its own ADR.

## Consequences

- **Positive:** people with a NAS or a Mac server and an Android phone get something to listen on,
  without waiting on the clean-Mac test.
- **Positive:** the server stays one product for every client (point 3), so the second client tests
  how client-neutral the contract really is.
- **Tradeoff:** a second client codebase, with no shared code, to keep in step with every contract
  change. Today a schema change re-vendors one repository (`familiar-apple`'s
  `scripts/vendor-schema.sh`). After this, it re-vendors two.
- **Tradeoff:** Android starts while the Mac work is still unconfirmed, and both compete for the
  same time.
- **Follow-up:** proposed ADRs for the toolkit and repository, then signing and distribution (Play
  Store and/or direct download), before any code.
- **Follow-up:** the scope of the first Android release (pairing, browsing, playing and reporting
  listening, or more), in the toolkit ADR or its own.
- **Follow-up:** the README, FAQ and claims ledger change of point 5, in the same change that
  accepts this ADR.
- **Follow-up:** the clean-Mac walkthrough, recorded in ADR-0131's Implementation block when it
  happens. Windows starts only after it.
