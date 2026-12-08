# ADR-0186: Android Pull Request Builds Run on Flowers

Status: accepted

Date: 2026-12-05

Implementation:
- **Accepted 2026-12-05**, as written. Nothing is built yet: `familiar-android` does not exist.
- **The runner was registered 2026-12-05, to the organization, not the repository** (point 1),
  because `familiar-android` does not exist yet. It is `flowers`, labelled `self-hosted`, `X64`,
  `Windows` and `android`, a fresh v2.338.2 in `C:\actions-runner`, running as the Windows service
  `actions.runner.seethroughlab.flowers`. The broken March install was kept as
  `C:\actions-runner.old-2026-03`.
  - **It is in a runner group of its own, `personal`, that public repositories cannot use.** In the
    `Default` group any public repository's workflow naming `self-hosted` or `Windows` could send a
    fork's pull request to a personal desktop. `jeffbook` and `openmediavault` stay in `Default`,
    which `familiar`, a public repository, uses. Narrow `personal` to `familiar-android` once it
    exists.
  - **There is no "existing runner" beside it** (point 1). The service named in Context was
    removed the same day. It was not the business's: it served a client's repository,
    which is to move to that client's own machine.
- **Context was wrong about that runner.** It said `flowers` "has run CI for the business before"
  on the strength of it. The evidence that does hold: `flowers` ran this organization's `vivid`
  CI until 2026-03-05.
- **`familiar-android` was created 2026-12-05 and its first build ran on `flowers`**
  (familiar-android#1). The `personal` group now admits only that repository, `ANDROID_RUNNER` is
  set, and the `release` environment exists with deployments limited to `main`. GitHub's
  documentation puts environments in private repositories on paid plans, but the organization's
  Free plan created and enforced this one. The upload key is not in it yet.
  - **Build times** for tests, lint and a debug build, one job each:

    | Runner | Whole job | Gradle step |
    |---|---|---|
    | `flowers`, first run (JDK and SDK downloaded) | 2 min 19 s | |
    | `flowers`, warm | 35 s | 17 s |
    | `ubuntu-24.04`, hosted, cold Gradle cache | 3 min 56 s | 3 min 36 s |

    The hosted run was made by deleting `ANDROID_RUNNER` for one dispatch, which also showed the
    fallback in point 2 working.
  - **Two Windows traps, both fixed in the workflow** (point 4). The runner, as a service, finds
    `C:\Windows\System32\bash.exe` before Git's bash: that is WSL's launcher, which fails with no
    distribution installed. A first step adds Git's `bin` to `GITHUB_PATH`. A `.path` file in the
    runner's folder does not help; the Windows service ignores it. Second, `yes | sdkmanager`
    fails under `pipefail` when `yes` gets a broken pipe.
  - **The workflow installs its own JDK and SDK packages**, so `flowers` needs no setup beyond the
    runner. It accepts only the licence those packages need, the Android SDK License, not every
    licence `sdkmanager --licenses` offers.
- **The release build runs on a hosted runner, as point 3 says, from 2026-12-07** (familiar-android#17).
  - **The workflow:** "Release bundle" is started by hand, on `main` only, on `ubuntu-24.04`, in the
    `release` environment. That environment now holds the upload key as four secrets, set by Jeff.
    It tests, lints and runs `bundleRelease`. It then fails unless the bundle's certificate is the
    upload key Play has registered, and attaches the bundle and its R8 mapping to the run.
  - **Not yet automated:** uploading to Play is still done by hand. Point 3's upload waits for a Play
    Developer API service account. When it comes, it would go to the internal testing track only.
  - **Version code:** `versionCode` had been fixed at 1, so Play would have refused any later upload.
    It is now `git rev-list --count HEAD`, the same number for a Mac build and a CI build of one commit.
  - **First run:** 10 min 40 s, producing `familiar-0.1.0-18`, a 13 MB bundle. On the hosted runner,
    the SDK and Gradle are set up from nothing each time.

Supersedes point 4 of [ADR-0185](ADR-0185-the-android-player-is-distributed-through-google-play.md)
for pull request and branch builds only. Release builds stay as ADR-0185 decided them.

## Context

ADR-0185 point 4 puts every `familiar-android` build on a GitHub-hosted Linux runner, and rules out
the NAS. `familiar-android` will be private (ADR-0184), so its hosted minutes count against the
organization's allowance. This ADR asks whether a machine at home should run them instead. What was
read on 2026-12-05:

**The allowance and what uses it.** The organization is on GitHub Free, with 2,000 hosted minutes a
month for private repositories. The billing API gives the private repositories' usage as:
October, 1,981 minutes (antiphon 1,978, libnclc 3); November, none; December to date, 2. familiar's
5,000 or more minutes a month are free because it is public. familiar-apple runs on the self-hosted
Mac and uses none. Past the allowance, hosted Linux costs $0.006 a minute. A free organization
whose spending limit is still $0 has its jobs stopped instead of billed.

**What Android would add, estimated, not measured:** a Gradle build and unit tests at 5–10 minutes,
on perhaps 30 pushes a month, is 150–300 minutes. That alone fits easily. Next to a month like
antiphon's October it would go over, by about $1–6 of minutes, or by stopped jobs if the limit
stays at $0.

**The two home machines:**

- **`openmediavault`, the NAS**, is ruled out again for the reasons ADR-0185 gives, and the record
  backs it. In July 2026, CI builds saturated its library disks and a track took about 40 seconds
  to serve. On 2026-10-01, two jobs at once exhausted its memory and froze it until it was
  power-cycled. familiar's Linux CI moved off it for those reasons (familiar#364).
- **`flowers`** is a Windows 11 Pro desktop on the same home network: an Intel Core i9-12900KS,
  64 GB of memory, and 3.3 TB free. It had been up for 16 days. It already runs a GitHub Actions
  runner as a Windows service, `actions.runner.Potion-conflower-player.flowers-conflower`, so it
  has run CI for the business before. It has been offline for long stretches before: on
  2026-08-23 it had been down about 19 hours longer than the NAS.

**What a runner that is down does.** It never starts a check, so it never fails one. Jobs stay
"pending" with no error. In August 2026 this held four PRs while the NAS was down. familiar
answered with a repository variable naming the runner (`CI_RUNNER`, `CI_LINUX_RUNNER` in
`.github/workflows/ci.yml`), so jobs move back to hosted runners without a code change.

**The release job holds the upload key** (ADR-0185 point 2), as a GitHub Actions secret. A job on a
self-hosted runner can read the repository's secrets, and a home desktop is a less controlled place
for them than GitHub's ephemeral runners.

## Decision

1. **`familiar-android`'s pull request and branch builds run on a self-hosted runner on `flowers`**,
   a Windows service registered to that repository and labelled `android`. It is a second runner
   beside the existing one, not a change to it.

2. **The runner is named by a repository variable, as familiar's are.** Jobs use
   `runs-on: ${{ fromJSON(vars.ANDROID_RUNNER || '["ubuntu-24.04"]') }}`. Setting the variable to
   `["self-hosted", "Windows", "android"]` sends them to `flowers`. Deleting it sends them back to
   hosted runners when `flowers` is down. The default stays hosted, so a missing machine never
   leaves a PR pending until someone notices.

3. **Release builds, which upload to Play with the upload key, stay on GitHub-hosted runners**, as
   ADR-0185 point 4 says. The upload key is a secret in a GitHub environment that only the release
   workflow uses, so a job on `flowers` cannot read it.

4. **The build steps are written to run on both Windows and Linux**: the Gradle wrapper, invoked
   through `bash`, which Git for Windows provides on `flowers`. A step that only works on one of
   them breaks the fallback in point 2.

5. **Never the NAS.** No `familiar-android` job runs on `openmediavault`, whatever its labels.

## Alternatives Considered

- **Stay entirely on GitHub-hosted runners, as ADR-0185 decided.** The simplest choice, and it
  costs little: the estimate above puts the worst month at a few dollars. It is rejected only
  because a capable idle machine is at hand and the overflow would stop jobs, not bill for them,
  while the spending limit is $0. **This is the closest alternative.** If `flowers` is down more
  often than it is useful, deleting the variable in point 2 is this alternative.
- **The NAS.** Free and always on. Rejected for the reasons in Context, and by ADR-0185.
- **All builds on `flowers`, releases included.** One runner for everything. Rejected: the release
  job reads the upload key, and point 3 keeps it off a home desktop. Releases are rare, so the
  minutes saved are few.
- **A runner inside WSL2 on `flowers`, to match the hosted Ubuntu image.** The same environment on
  both. Rejected: `flowers` has no Linux distribution installed, only Docker Desktop's, and WSL does
  not start at boot by itself. A native Windows service does, as the existing runner shows. Gradle
  and the Android SDK are supported on Windows.
- **Raise the spending limit and pay for overflow.** A few dollars in a heavy month. Not rejected;
  it is compatible with this ADR and can be done at any time. It does not need an ADR.

## Consequences

- **Positive:** routine Android builds use none of the 2,000 minutes, so antiphon keeps the
  allowance.
- **Positive:** a fast machine, with Gradle's caches staying warm between builds.
- **Tradeoff:** when `flowers` is down, PR checks wait until someone deletes the variable. That is
  the August 2026 failure, made cheap to undo but not automatic.
- **Tradeoff:** two runners share `flowers`. Two jobs at once compete for it, though with 64 GB it
  is far from the NAS's 16 GB.
- **Tradeoff:** the build must work on Windows and Linux (point 4), which hosted-only would not
  require.
- **Follow-up:** register the runner when `familiar-android` is created. Set `ANDROID_RUNNER`, and
  put the upload key in a `release` environment. Record in this ADR's Implementation block how long
  a build takes on `flowers` and on a hosted runner.
- **Follow-up:** if `flowers` turns out to be down often, delete the variable and supersede this
  ADR with a return to hosted runners.
