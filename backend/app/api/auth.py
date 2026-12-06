"""Inbound authentication — the server token (ADR-0045 point 1).

Familiar had no inbound authentication at all. The whole surface was an `X-Profile-ID` header, and
`GET /api/v1/profiles` hands out every profile ID unauthenticated, so the header was never a secret
and never a claim. ADR-0045 point 3 keeps it as a *selector* — which profile a request acts as —
and puts the question of whether a request may act at all here.

**Why a middleware rather than a router dependency.** `/mcp` is served by `MCPDispatch`, which
answers before the router ever sees the request (`app/mcp/server.py`). A dependency on the API
router would leave the MCP endpoint — the one ADR-0043 exists to expose — as the only unprotected
door. The middleware is ordered inside CORS and outside `MCPDispatch` so that preflight still gets
CORS headers and `/mcp` still gets checked; see the wiring comment in `main.py`.

**Why not bcrypt.** ADR-0045 point 8 asks for bcrypt to be kept or dropped deliberately. Point 7
asked for the shelved Subsonic credentials to be read first, and reading them settles it: that table
stored `password_token` — *the plaintext* — beside the bcrypt hash, because the Subsonic protocol
verifies `md5(password + salt)` and therefore cannot use a one-way hash. The bcrypt hash guarded a
secret that was sitting in the next column. Beyond that, bcrypt is a *password* primitive: it is
deliberately slow so that guessing a human-chosen secret is expensive. This token is 256 bits from
`secrets.token_urlsafe`, where guessing is not the threat. `hmac.compare_digest` against the stored
value is the right tool, and `bcrypt` leaves `pyproject.toml`.

**The token is stored in the clear**, in `data/settings.json`, beside `anthropic_api_key` and the S3
credentials — ADR-0045 point 1 says "beside the outbound credentials" and this is what that means.
It also has to be readable: the operator must copy it into the web app, both Apple clients and any
MCP host, so a write-only hash would make the feature unusable. A hash would protect against an
attacker who can read `settings.json` — who already has every outbound API key in that same file.
"""

from __future__ import annotations

import hmac
import logging
import re
import secrets

from starlette.types import ASGIApp, Receive, Scope, Send

from app.api.exceptions import ErrorCode

logger = logging.getLogger(__name__)

TOKEN_HEADER = "X-Familiar-Token"

#: Paths that never require a token, matched against the path with any trailing slash removed.
#:
#: `/api/v1/auth/token` is the bootstrap hole: with no token configured, anything on the tailnet can
#: set one, and whoever sets it first wins. That is exactly today's posture — anything on the tailnet
#: can already delete every profile — so it widens nothing, and it is the only way to configure a
#: server that is not already configured. Once a token *is* set, rotating and revoking it require
#: holding the current one, which is enforced in the route rather than here.
PUBLIC_PATHS = frozenset(
    {
        "/health",
        "/api/v1/health",
        # The compatibility handshake runs before a profile or a token exists, so it cannot be
        # behind the gate (ADR-0113).
        "/api/v1/contract",
        "/docs",
        "/redoc",
        "/openapi.json",
        "/api/v1/auth/token",
    }
)

#: Prefixes the token gate applies to. Everything else — the built SPA, its assets, the embed
#: document — is served to a browser that has no way to set a header, and serving an application
#: shell is not the sensitive act. Its API calls land on `/api/` and are checked there.
PROTECTED_PREFIXES = ("/api/", "/mcp")


def generate_token() -> str:
    """Mint a new server token. 32 bytes, URL-safe, so it survives being pasted into a config."""
    return secrets.token_urlsafe(32)


def token_matches(presented: str | None, configured: str | None) -> bool:
    """Constant-time comparison of a presented token against the configured one.

    Returns False when either side is absent rather than treating "no token configured" as a pass —
    that decision belongs to the caller, which has to distinguish *unconfigured* (allow, ADR-0045
    ships in phases) from *wrong* (refuse).
    """
    if not presented or not configured:
        return False
    return hmac.compare_digest(presented, configured)


#: Media: outside the token gate (ADR-0045, "Media is exempt from the gate, decided 2026-08-09"),
#: but since ADR-0176 Phase 4 not open — see the end of this comment.
#:
#: **Recorded as decided for six weeks before it existed.** Until 2026-09-29 every `/api/` path was
#: gated, so configuring a token broke `<img>` artwork in the web admin, every stream a WiiM or
#: Sonos fetched for itself, and the Apple app's audio and artwork, none of which can present a
#: header. Found while building ADR-0134, whose point 3 relies on it.
#:
#: `GET`/`HEAD` only, and only these shapes: uploading or deleting artwork stays gated. Stream and
#: video URLs are keyed by a v4 UUID, so with the rest of the API closed they cannot be enumerated.
#: Album artwork is keyed by an `Album.id` UUID, or, for a track the resolver could not place, by
#: `compute_album_hash(artist, album)`, which anyone can compute. That was the exemption's one real
#: leak (ADR-0045, ADR-0134 point 3): an oracle over the collection. Since ADR-0176 Phase 1 a hash
#: key is served only with this server's MAC (`app/services/artwork_keys.py`), on the image route and
#: on `/artwork/status/{key}` (which the second pattern below also matches); a bare hash is a 404.
#: These shapes are not behind *the token*, but they are not open either: since ADR-0176 Phase 4 a
#: media read on a tokened server needs one of three credentials — the header, a media cookie or a
#: server-signed URL (`app/api/media_credentials.py`, `TokenAuthMiddleware._media_refused`).
MEDIA_ROUTES = tuple(
    re.compile(pattern)
    for pattern in (
        r"^/api/v1/tracks/[^/]+/stream$",
        r"^/api/v1/tracks/[^/]+/artwork$",
        r"^/api/v1/artwork/[^/]+/[^/]+$",
        r"^/api/v1/library/artists/[^/]+/image$",
        r"^/api/v1/videos/[^/]+/stream$",
        r"^/api/v1/videos/[^/]+/poster$",
        r"^/api/v1/profiles/[^/]+/avatar$",
    )
)
MEDIA_METHODS = frozenset({"GET", "HEAD"})


def path_requires_token(path: str, method: str = "GET") -> bool:
    """Whether a request is behind the token gate."""
    normalised = path.rstrip("/") or "/"
    if normalised in PUBLIC_PATHS:
        return False
    if method.upper() in MEDIA_METHODS and any(r.match(normalised) for r in MEDIA_ROUTES):
        return False
    return normalised == "/mcp" or normalised.startswith(PROTECTED_PREFIXES)


def extract_token(scope: Scope) -> str | None:
    """Read the token from the request, accepting a bearer header as well as the custom one.

    An MCP host that can set `Authorization: Bearer <token>` but not an arbitrary header is common
    enough that refusing it would cost more than accepting it. Both name the same single token.
    """
    header_name = TOKEN_HEADER.lower().encode()
    for raw_name, raw_value in scope.get("headers", []):
        if raw_name.lower() == header_name:
            return raw_value.decode("latin-1").strip() or None
    for raw_name, raw_value in scope.get("headers", []):
        if raw_name.lower() == b"authorization":
            value = raw_value.decode("latin-1").strip()
            if value.lower().startswith("bearer "):
                return value[7:].strip() or None
    return None


TOKEN_PATH = "/api/v1/auth/token"

#: What a remote caller is told by a tokenless server that serves only its own machine. It cannot be
#: told the token, since there is none; it is told how the owner makes one (ADR-0171 point 4).
LOCAL_ONLY_DETAIL = (
    "This server has no token, so it only answers requests from its own machine. On the server, run "
    "`python -m app.token --create` (in Docker: `docker exec familiar-api python -m app.token "
    "--create`) and sign in with the link it prints."
)

#: What a media read without a credential is told once ADR-0176 is enforced.
MEDIA_CREDENTIAL_DETAIL = (
    f"Media needs a credential: send the server token in the {TOKEN_HEADER} header, sign in to the "
    "web admin for its media cookie, or use a URL this server signed."
)

#: How long a client that was refused media goes before it is named in the log again.
MEDIA_REFUSAL_LOG_INTERVAL_S = 3600.0
_media_refusals_logged: dict[str, float] = {}


def _warn_media_refused(scope: Scope) -> None:
    """Say in the server log why a listener's app went silent (ADR-0176 Phase 4).

    An app from before 1.7 sends no credential on media. It shows the listener nothing useful, so
    the server log is where the person running the server can find out. Once per client an hour,
    since a player asks for audio and artwork many times a minute.
    """
    import time

    client = scope.get("client")
    host = client[0] if client else "unknown"
    now = time.monotonic()
    last = _media_refusals_logged.get(host)
    if last is not None and now - last < MEDIA_REFUSAL_LOG_INTERVAL_S:
        return
    if len(_media_refusals_logged) > 1024:
        _media_refusals_logged.clear()
    _media_refusals_logged[host] = now
    logger.warning(
        "Refused media to %s: it sent no credential. An iPhone or Mac app older than Familiar 1.7 "
        "does this; update the app. Media on a server with a token needs one (ADR-0176).",
        host,
    )


#: What `/mcp` answers on an open server with no Host allow-list (ADR-0171 point 7).
OPEN_MCP_DETAIL = (
    "MCP is off on a server with no token, because nothing else would stop a web page from reaching "
    "it through DNS rebinding. Create a token (Server → Access), or set MCP_ALLOWED_HOSTS."
)


def _claims_the_server(path: str, method: str) -> bool:
    """Setting or clearing the token: public by design (`PUBLIC_PATHS`), but not to just anyone."""
    return (path.rstrip("/") or "/") == TOKEN_PATH and method.upper() in {"POST", "DELETE"}


def _tokenless_refusal(scope: Scope, path: str) -> str | None:
    """Why a request is refused while no token is configured, or None to let it through."""
    from app import exposure

    if not exposure.tokenless_allows(scope):
        return LOCAL_ONLY_DETAIL
    if (path.rstrip("/") or "/") == "/mcp" and exposure.current() is exposure.Exposure.OPEN:
        from app.config import settings

        if not (settings.mcp_allowed_hosts or "").strip():
            return OPEN_MCP_DETAIL
    return None


class TokenAuthMiddleware:
    """Refuse unauthenticated requests to the API and to MCP.

    With a token configured, the token decides. **With none, `app.exposure` decides** (ADR-0171):
    a tokenless server serves only requests plainly from this machine, unless it is open by choice
    (`FAMILIAR_OPEN_SERVER`) or is an existing installation the launcher found without one. Until
    ADR-0171 the gate was simply off without a token, so a server started any way but
    `python -m app.serve` served anyone who could reach it.

    Claiming a tokenless server (`POST /api/v1/auth/token`) is under the same rule, or a remote
    caller could set the token on a server that only serves its own machine.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        # CORS preflight carries no custom headers by definition — the browser is *asking* which
        # headers it may send. Refusing it here would turn every cross-origin call into an opaque
        # CORS failure rather than an honest 401.
        if scope.get("method") == "OPTIONS":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        method = scope.get("method", "GET")
        claims = _claims_the_server(path, method)
        if await self._media_refused(scope, path, method, send):
            return
        if not claims and not path_requires_token(path, method):
            await self.app(scope, receive, send)
            return

        from app.services.app_settings import get_app_settings_service

        configured = get_app_settings_service().get().access_token
        if not configured:
            refusal = _tokenless_refusal(scope, path)
            if refusal is None:
                await self.app(scope, receive, send)
            else:
                await self._refuse(scope, send, detail=refusal)
            return

        if claims:
            # A configured token is checked by the route itself (`_authorised`).
            await self.app(scope, receive, send)
            return

        if token_matches(extract_token(scope), configured):
            # Where this holder of the token reached the server, for pairing links (ADR-0187).
            from app.services import pairing_addresses

            pairing_addresses.record(scope)
            await self.app(scope, receive, send)
            return

        await self._refuse(scope, send)

    @staticmethod
    async def _media_refused(scope: Scope, path: str, method: str, send: Send) -> bool:
        """ADR-0176: on a tokened server, a media read needs a header, cookie or signed URL.

        On since Phase 4 (`MEDIA_ENFORCED`). Switched off, this returns False before reading
        anything, and media is served to anyone, as it was before ADR-0176.
        """
        from app.api import media_credentials as media

        if not media.MEDIA_ENFORCED or not media.is_media_request(path, method):
            return False
        from app.services.app_settings import get_app_settings_service

        configured = get_app_settings_service().get().access_token
        if not configured or media.presented_credential(scope, configured) is not None:
            return False
        _warn_media_refused(scope)
        await TokenAuthMiddleware._refuse(scope, send, detail=MEDIA_CREDENTIAL_DETAIL)
        return True

    @staticmethod
    async def _refuse(scope: Scope, send: Send, detail: str | None = None) -> None:
        """Emit the project's error envelope by hand.

        A middleware cannot raise `HTTPException` and have `main.py`'s handlers normalise it — those
        run inside the router. Built here so a 401 looks like every other error to a generated
        client, `x-request-id` included when `RequestIDMiddleware` has already set one.
        """
        import json

        request_id = scope.get("state", {}).get("request_id") if scope.get("state") else None
        body = {
            "error": True,
            "status_code": 401,
            "message": "Authentication required",
            "detail": detail or f"Send the server token in the {TOKEN_HEADER} header.",
            "code": ErrorCode.SERVER_TOKEN_REQUIRED.value,
        }
        if request_id:
            body["request_id"] = request_id
        payload = json.dumps(body).encode()
        headers = [
            (b"content-type", b"application/json"),
            (b"content-length", str(len(payload)).encode()),
            # Names the scheme so an MCP host or generated client can react to the challenge
            # instead of guessing from the body.
            (b"www-authenticate", b'Bearer realm="Familiar"'),
        ]
        if request_id:
            headers.append((b"x-request-id", request_id.encode()))
        await send({"type": "http.response.start", "status": 401, "headers": headers})
        await send({"type": "http.response.body", "body": payload})
