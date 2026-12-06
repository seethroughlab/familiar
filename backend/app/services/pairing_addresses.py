"""Every address a phone might reach this server at, for the pairing link (ADR-0187).

A pairing link used to carry one address: the one the owner's browser happened to use. A phone that
could not reach that address could not pair, and behind Docker the server cannot even see its own
LAN address (the container's is not the NAS's). So the link now carries alternates, from three
places this module keeps:

- **reached at:** the `Host` of requests that carried the token, recorded by `TokenAuthMiddleware`.
  Inside Docker this is how the server learns `10.0.0.130:4400`. Requiring the token means a
  stranger on the network cannot put an address into a pairing link.
- **owner:** addresses added by hand in Server → Access.
- **lan:** this machine's own LAN addresses, which the route supplies only outside a container.

Each is a plain `scheme://host:port`, parsed as strictly as the clients parse a link (`normalise`).
"""

from __future__ import annotations

import ipaddress
import logging
import re
import threading
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal
from urllib.parse import urlsplit

from starlette.types import Scope

# Looked up through the module on each call, not bound here: a binding taken at import time keeps
# whatever the function was when this module was first imported, a test's stub included.
from app.services import app_settings

logger = logging.getLogger(__name__)

#: At most this many alternates in a link, and this many recorded addresses (ADR-0187 points 1, 2).
MAX_ADDRESSES = 8
#: A recorded address not used for this long is dropped.
KEEP_FOR = timedelta(days=30)
#: A recorded address is written again at most this often; requests arrive many times a second.
REFRESH_EVERY_S = 24 * 3600

Source = Literal["lan", "reached", "owner"]

_HOST_NAME = re.compile(r"^(?!-)[A-Za-z0-9-]{1,63}(?<!-)(\.(?!-)[A-Za-z0-9-]{1,63}(?<!-))*\.?$")
_written: dict[str, float] = {}
_lock = threading.Lock()


@dataclass(frozen=True)
class PairingAddress:
    url: str
    source: Source


def _is_loopback(host: str) -> bool:
    if host.lower() in {"localhost", "localhost."} or host.lower().endswith(".localhost"):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def normalise(value: str) -> str | None:
    """`scheme://host:port`, or None if `value` is anything else.

    The scheme is http or https; the host is a name or an IP literal; the port is explicit or the
    scheme's default. No user, path, query or fragment: a client builds its base URL from this.
    """
    try:
        parts = urlsplit(value.strip())
        port = parts.port
    except ValueError:
        return None
    scheme = parts.scheme.lower()
    host = parts.hostname or ""
    if scheme not in {"http", "https"} or not host:
        return None
    if parts.username or parts.password or parts.path not in {"", "/"} or parts.query or parts.fragment:
        return None
    try:
        ip = ipaddress.ip_address(host)
        authority = f"[{ip.compressed}]" if ip.version == 6 else ip.compressed
    except ValueError:
        if len(host) > 253 or not _HOST_NAME.match(host):
            return None
        authority = host.lower().rstrip(".")
    port = port or (443 if scheme == "https" else 80)
    return f"{scheme}://{authority}:{port}"


def _header(scope: Scope, name: bytes) -> str | None:
    for raw_name, raw_value in scope.get("headers", []):
        if raw_name.lower() == name:
            return raw_value.decode("latin-1").split(",")[0].strip() or None
    return None


def address_of(scope: Scope) -> str | None:
    """The address a request asked for, as `scheme://host:port`, or None if it says nothing useful.

    A proxy's `X-Forwarded-Host`/`X-Forwarded-Proto` win over `Host` and the connection's own scheme:
    behind `tailscale serve` the connection is plain http from the proxy, and the address the phone
    used is in the forwarded headers when the proxy sets them.
    """
    host = _header(scope, b"x-forwarded-host") or _header(scope, b"host")
    if not host:
        return None
    scheme = (_header(scope, b"x-forwarded-proto") or scope.get("scheme") or "http").lower()
    url = normalise(f"{scheme}://{host}")
    if url is None or _is_loopback(urlsplit(url).hostname or ""):
        return None
    return url


def record(scope: Scope) -> None:
    """Remember the address an authenticated request asked for. Never raises."""
    try:
        url = address_of(scope)
        if url is None:
            return
        now = time.monotonic()
        with _lock:
            last = _written.get(url)
            if last is not None and now - last < REFRESH_EVERY_S:
                return
            _written[url] = now
            _remember(url, datetime.now(UTC))
    except Exception:  # noqa: BLE001 - recording an address must never fail a request
        logger.warning("Could not record the address this server was reached at", exc_info=True)


def _remember(url: str, when: datetime) -> None:
    service = app_settings.get_app_settings_service()
    entries = [e for e in service.get().pairing_reached_at if e.get("url") != url]
    entries.insert(0, {"url": url, "last_seen": when.isoformat()})
    service.update(pairing_reached_at=_pruned(entries, when))


def _pruned(entries: list[dict[str, str]], now: datetime) -> list[dict[str, str]]:
    kept = []
    for entry in entries:
        try:
            seen = datetime.fromisoformat(entry["last_seen"])
        except (KeyError, ValueError):
            continue
        if now - seen <= KEEP_FOR:
            kept.append(entry)
    kept.sort(key=lambda e: e["last_seen"], reverse=True)
    return kept[:MAX_ADDRESSES]


def alternates(lan: list[str]) -> list[PairingAddress]:
    """The addresses a link may carry after the page's own, in ADR-0187 point 2's order.

    `lan` is already `scheme://host:port`, and empty inside a container: only the route knows that.
    """
    settings = app_settings.get_app_settings_service().get()
    reached = [e["url"] for e in _pruned(list(settings.pairing_reached_at), datetime.now(UTC))]
    found: list[PairingAddress] = []
    seen: set[str] = set()
    for source, urls in (("lan", lan), ("reached", reached), ("owner", settings.pairing_addresses)):
        for raw in urls:
            url = normalise(raw)
            if url and url not in seen:
                seen.add(url)
                found.append(PairingAddress(url=url, source=source))  # type: ignore[arg-type]
    return found


def add(value: str) -> str | None:
    """Add an address by hand. Returns it normalised, or None if it is not one."""
    url = normalise(value)
    if url is None:
        return None
    service = app_settings.get_app_settings_service()
    owned = [u for u in service.get().pairing_addresses if u != url]
    service.update(pairing_addresses=[*owned, url][-MAX_ADDRESSES:])
    return url


def remove(value: str) -> None:
    """Take an address out, wherever it came from. A recorded one returns if it is used again."""
    url = normalise(value) or value
    service = app_settings.get_app_settings_service()
    settings = service.get()
    service.update(
        pairing_addresses=[u for u in settings.pairing_addresses if u != url],
        pairing_reached_at=[e for e in settings.pairing_reached_at if e.get("url") != url],
    )
    with _lock:
        _written.pop(url, None)
