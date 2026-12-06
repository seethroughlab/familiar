# ADR-0187: A Pairing Link Carries Every Address the Server Is Reached At

Status: accepted

Date: 2026-12-05

Implementation:
- **2026-12-05, all three repositories, on branches `docs/adr-0187-pairing-addresses` (familiar)
  and `feat/pairing-alternates` (familiar-apple), and in familiar-android#2.** Points 1–5 as
  written: `app/services/pairing_addresses.py` and the token middleware record, `PairingInfo`
  gains `alternates`, `POST`/`DELETE /auth/pairing/addresses`, the web admin writes `alt` and lists
  the addresses, and both apps' `PairingProbe` chooses before the token is sent.
- **Point 2.3's assumption held on the NAS.** Deployed there, the first request from the admin
  opened over Tailscale was recorded as `https://openmediavault.tail451e4c.ts.net:8443`:
  `tailscale serve` passes the address and scheme the browser used.
- **Recording alone did not give the NAS its LAN address.** Every device with the token reached
  it over Tailscale, so nothing ever asked for `10.0.0.130:4400`, and a phone on home Wi-Fi was
  handed a code with only the Tailscale name. **The address was already in the container:**
  `docker/start.sh` detects the host's LAN address and the published port for network speakers
  and passes them in as `DEVICE_STREAM_BASE_URL`, which on the NAS was `http://10.0.0.130:4400`.
  That address, or the web admin's setting of the same name, is now the first `lan` address
  (point 2.2), in a container too. An install started with `docker compose` directly, without
  `start.sh`, has it only if the owner set it, and otherwise relies on 2.3 and 2.4.
- **Proven on a phone 2026-12-06.** The Galaxy A12 (Android 12, on home Wi-Fi, without Tailscale)
  scanned a code from the admin opened over Tailscale. That code's `host` was the Tailscale name,
  which the phone cannot reach, and its first `alt` was `http://10.0.0.130:4400`. The phone paired
  at `http://10.0.0.130:4400`: the failure in Context, fixed without touching the browser.
  The Apple apps' half (familiar-apple#278) has not been tried on a device yet.

Extends [ADR-0134](ADR-0134-clients-pair-with-a-server.md) point 5

## Context

ADR-0134 point 5 made pairing one link, `familiar://pair?id=…&name=…&host=…&port=…&token=…`,
and its Implementation block added an optional `scheme=https`. The link carries **one** address.
The web admin chooses it (`packages/frontend/src/api/pairing.ts`, `pairingHost`): the host the
page was loaded from, or, when that host is loopback, the first of the server's own LAN
addresses. So the phone can pair only if it can reach the same address the owner's browser used.

**That failed on 2026-12-05, pairing the first Android phone with the NAS.** The phone was on home
Wi-Fi, without Tailscale. Chrome on the owner's Mac could not open `http://10.0.0.130:4400` at all:
`ERR_ADDRESS_UNREACHABLE`, for the router at `10.0.0.1` too, while `curl` from the same Mac reached
both. That is macOS's Local Network permission blocking Chrome. On this Mac it was in a state that
never prompted. The admin opened over Tailscale
(`https://openmediavault.tail451e4c.ts.net:8443`) would have shown a code that this phone could
not use. Asking each owner to repair a browser's permission in System Settings is not an
acceptable pairing step. More broadly, the address the owner's browser uses and the address a
phone can use are not always the same, and the link has room for only one.

**What the server knows about its own addresses, read 2026-12-05:**

- `GET /api/v1/auth/pairing` (`backend/app/api/routes/auth.py`) returns `addresses`, from
  `lan_addresses()` in `backend/app/services/server_identity.py`: this machine's non-loopback,
  non-link-local IPv4 addresses, private ranges first.
- **In Docker these are the container's addresses, on the container's port.**
  `docker/docker-compose.prod.yml` maps `${API_PORT:-4400}:8000` on the default bridge network. The
  container sees a 172.x address and port 8000. Neither is how anything reaches it. The NAS's
  real LAN address, `10.0.0.130:4400`, does not appear anywhere the server can read.
- On Familiar Server (ADR-0136), `lan_addresses()` is right: the server is the Mac.
- A Tailscale name is known only to whoever reached the server by it.

**What the clients do with a link, read 2026-12-05:**

- `PairingLink.swift` (`familiar-apple`) and its Kotlin port (`familiar-android`,
  `core/.../PairingLink.kt`) read the query into a map. **An unknown parameter is ignored, and a
  repeated one keeps its last value.** So a new parameter that older apps ignore is additive. A
  second `host` would not be: it would silently replace the first.
- **Both clients send the token on every request once paired**, the unauthenticated
  `GET /api/v1/contract` included (`ServerTokenMiddleware` in Swift, `IdentityHeaders` in Kotlin).
  Today that is safe because the one address came from the owner's own page. It is not safe for
  an address a phone merely tries.
- `GET /api/v1/contract` is ungated and reports `server_id` (ADR-0134 Implementation), so a phone
  can learn which server answers an address before it holds or sends anything.

Familiar Server's own link (`desktop/macos/Sources/FamiliarServerCore/Policies.swift`,
`PairingLinkBuilder`) is opened for the player on the same Mac, where one address is enough.

## Decision

1. **A pairing link may carry further addresses, as repeated `alt` parameters.** Each value is
   `scheme://host:port`: the scheme is `http` or `https`, the host is parsed as strictly as `host`
   is today, and nothing else is allowed (no user, path, query or fragment). There are at most
   eight. `host`, `port` and `scheme` stay the first choice and keep their meaning, so a link read
   by an app without this ADR pairs exactly as before.

2. **The web admin puts these in the link, in this order:**
   1. The address the page was loaded from, as today, in `host`/`port`/`scheme`. If that is
      loopback, the first address that follows takes its place.
   2. The server's own LAN addresses, when it is not in a container, with the port it listens on.
   3. **The addresses the server has been reached at by a request that carried the token.** The
      server records the `Host` it was asked for (and the scheme, from `X-Forwarded-Proto` when a
      proxy sets it) on authenticated requests for a host that is not loopback: at most eight, kept
      for 30 days,
      most recent first. Inside Docker this is how the server learns `10.0.0.130:4400`, which
      nothing else tells it. Requiring the token means a stranger on the network cannot add an
      address to a link.
   4. **Addresses the owner adds** under Server → Access, for a case none of the above covers.
      The panel lists every address the link will carry, and the owner can remove any of them.

   Duplicates are dropped. Server → Access shows the addresses, so the owner can see what the
   code holds.

3. **The phone checks who answers before it sends the token.** After the listener confirms, the
   phone calls `GET /api/v1/contract` **without the token** on every address in the link at once.
   It keeps the first address, in link order, that answers within a few seconds with the link's
   `server_id`. Only then does it store and send the token. An address that does not answer, or
   that answers with another `server_id`, is skipped. If none answers, the phone says so and
   names the addresses it tried.

4. **The confirmation does not change shape.** It still names the server and the first address
   ("Connect to *Familiar* at openmediavault.tail451e4c.ts.net?"), adding "or N other addresses"
   when there are any. A link is still untrusted input (ADR-0134 point 5), and it is confirmed
   before anything is tried.

5. **Contract v1 holds** (ADR-0113). `PairingInfo` gains a field, and the link a parameter. Both
   are additive. A server without this ADR never writes `alt`, and an app without it ignores it.

## Alternatives Considered

- **Repeat `host` instead of adding `alt`.** It reads naturally. Rejected: both shipped parsers
  keep the last value of a repeated parameter, so an older app would pair with the last
  candidate, untried, instead of the first.
- **Have the server build the whole link.** One place decides. Rejected for the reason ADR-0134
  gave: the server does not know the page's host, and behind Docker it does not know its own LAN
  address. Recording the addresses it has been reached at gives it part of the answer, and the
  page supplies the rest.
- **Run the container with host networking**, so `lan_addresses()` is the NAS's own. It would also
  let the server advertise over mDNS. Rejected here: it changes every Docker install's networking
  to fix a link, and it does nothing for a Tailscale name. Whether Docker installs should
  advertise is a separate decision.
- **Pair from the phone: it finds the server and shows a code the owner approves in the admin.**
  It needs no camera and no shared address. Not rejected, but not this decision: it needs the
  server to be discoverable, which a Docker install is not today, and an approval flow the server
  does not have. This ADR fixes the link that already ships.
- **Ask the owner to open the admin at an address the phone can use.** No change at all.
  Rejected: that is the step that failed here. It depends on a browser permission the owner may
  never have been asked about, and on the owner knowing which address the phone can use.
- **Keep sending the token to every candidate, as clients do to the one address today.**
  Simpler. Rejected: an address the phone only tries may not be the server. The token would then
  go to whoever answers there.

## Consequences

- **Positive:** a code shown on an admin page opened over Tailscale pairs a phone on home Wi-Fi,
  and the reverse. The owner's browser no longer has to reach the address the phone will use.
- **Positive:** the server learns the addresses it is actually reached at, even inside Docker.
  That is also what a phone would want as fallbacks later.
- **Tradeoff:** the QR code gets denser with each address. Eight short addresses keep it well
  inside what a phone scans from a screen. It is still checked on a real phone before release.
- **Tradeoff:** the server stores `Host` values it was asked for. They are addresses only,
  recorded only from authenticated requests, and removable by the owner.
- **Tradeoff:** three clients change together: the web admin, `familiar-apple`'s `PairingLink`
  and pairing flow, and `familiar-android`'s port. Each reads links without `alt` unchanged, so
  they can ship in any order.
- **Follow-up:** whether a paired phone keeps the other verified addresses as fallbacks, and
  switches between home and away on its own. The link now carries what that would need, but this
  ADR does not decide it (ADR-0134 point 8 leaves "away" open).
- **Follow-up:** confirm on a real `tailscale serve` that `Host` and `X-Forwarded-Proto` reach
  the app as point 2.3 assumes, and record what was found in this ADR's Implementation block.
