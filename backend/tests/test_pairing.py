"""A server has an identity, advertises it, and hands a pairing client what it needs (ADR-0134)."""

from __future__ import annotations

import socket
from types import SimpleNamespace

import pytest

import app.services.app_settings as app_settings_module
from app.api.auth import TOKEN_HEADER
from app.config import SERVER_CAPABILITIES
from app.services.app_settings import AppSettingsService
from app.services.server_identity import get_server_identity, lan_addresses


@pytest.fixture
def settings_file(tmp_path, monkeypatch):
    """A settings service of this test's own, installed where every caller looks it up."""
    service = AppSettingsService(settings_path=tmp_path / "settings.json")
    monkeypatch.setattr(app_settings_module, "_app_settings_service", service)
    return service


class TestIdentity:
    def test_an_id_is_minted_once_and_kept(self, settings_file):
        first = get_server_identity().server_id
        assert first
        assert get_server_identity().server_id == first
        # Persisted, so a restart keeps it: a paired phone remembers this, not an address.
        reloaded = AppSettingsService(settings_path=settings_file.settings_path)
        assert reloaded.get().server_id == first

    def test_the_name_defaults_to_the_host_without_its_mdns_suffix(
        self, settings_file, monkeypatch
    ):
        monkeypatch.setattr(socket, "gethostname", lambda: "Studio-MacBook.local")
        assert get_server_identity().server_name == "Studio-MacBook"

    def test_a_docker_container_id_is_not_a_name(self, settings_file, monkeypatch):
        # A container with no `hostname:` is called after its id, which the phone then showed as
        # "Needs 8720566297e5" and re-learned on every recreate.
        monkeypatch.setattr(socket, "gethostname", lambda: "8720566297e5")
        assert get_server_identity().server_name == "Familiar"

    def test_a_chosen_name_wins(self, settings_file):
        settings_file.update(server_name="Living Room")
        assert get_server_identity().server_name == "Living Room"


def test_lan_addresses_leave_out_what_a_phone_cannot_reach(monkeypatch):
    import psutil

    def addr(ip):
        return SimpleNamespace(family=socket.AF_INET, address=ip)

    monkeypatch.setattr(
        psutil,
        "net_if_addrs",
        lambda: {
            "lo0": [addr("127.0.0.1")],
            "en0": [
                addr("192.168.1.20"),
                SimpleNamespace(family=socket.AF_INET6, address="fe80::1"),
            ],
            "awdl": [addr("169.254.3.4")],
            "utun": [addr("100.101.102.103")],
        },
    )
    # Private LAN first; loopback and link-local never.
    assert lan_addresses() == ["192.168.1.20", "100.101.102.103"]


def test_the_advertisement_never_carries_the_token():
    from app.services.advertise import txt_record

    record = txt_record("id-1", "Studio")
    assert set(record) == {"id", "name", "contract"}


class TestContract:
    def test_the_handshake_says_which_server_this_is(self, client, settings_file):
        body = client.get("/api/v1/contract").json()
        assert body["server_id"] == get_server_identity().server_id
        assert body["server_name"]

    def test_the_handshake_says_what_this_server_can_do(self, client, settings_file):
        """ADR-0168: by name, from the constant, on every deploy channel."""
        body = client.get("/api/v1/contract").json()
        assert body["capabilities"] == list(SERVER_CAPABILITIES)


class TestPairingEndpoint:
    def test_a_server_without_a_token_has_nothing_to_pair_with(self, client, settings_file):
        response = client.get("/api/v1/auth/pairing")
        assert response.status_code == 409

    def test_it_requires_the_token(self, client, settings_file):
        settings_file.update(access_token="secret-token")
        assert client.get("/api/v1/auth/pairing").status_code == 401

    def test_it_returns_what_a_pairing_link_needs(self, client, settings_file, monkeypatch):
        settings_file.update(access_token="secret-token")
        monkeypatch.setattr("app.services.server_identity.lan_addresses", lambda: ["192.168.1.20"])
        body = client.get("/api/v1/auth/pairing", headers={TOKEN_HEADER: "secret-token"}).json()
        assert body["token"] == "secret-token"
        assert body["server_id"] == get_server_identity().server_id
        assert body["addresses"] == ["192.168.1.20"]
        assert body["header"] == TOKEN_HEADER


class TestPairingAddresses:
    """ADR-0187: a link carries every address the server is reached at."""

    def test_an_address_is_parsed_strictly(self):
        from app.services.pairing_addresses import normalise

        assert normalise("http://10.0.0.130:4400") == "http://10.0.0.130:4400"
        assert normalise("HTTPS://NAS.Tail451e4c.ts.net:8443/") == "https://nas.tail451e4c.ts.net:8443"
        assert normalise("https://nas.example") == "https://nas.example:443"
        assert normalise("http://[fe80::1]:4400") == "http://[fe80::1]:4400"
        for bad in (
            "ftp://nas:21",
            "javascript://x",
            "http://user:pw@nas:4400",
            "http://nas:4400/path",
            "http://nas:4400?x=1",
            "http://nas:99999",
            "http://-nas:4400",
            "nas:4400",
            "",
        ):
            assert normalise(bad) is None, bad

    def test_an_authenticated_request_records_the_address_it_asked_for(
        self, client, settings_file
    ):
        import app.services.pairing_addresses as pa

        pa._written.clear()
        settings_file.update(access_token="secret-token")
        client.get(
            "/api/v1/profiles",
            headers={TOKEN_HEADER: "secret-token", "host": "10.0.0.130:4400"},
        )
        urls = [e["url"] for e in settings_file.get().pairing_reached_at]
        assert urls == ["http://10.0.0.130:4400"]

    def test_a_request_without_the_token_records_nothing(self, client, settings_file):
        """Otherwise a stranger on the network could put an address into a pairing link."""
        import app.services.pairing_addresses as pa

        pa._written.clear()
        settings_file.update(access_token="secret-token")
        client.get("/api/v1/profiles", headers={"host": "evil.example:4400"})
        client.get("/api/v1/contract", headers={"host": "evil.example:4400"})
        assert settings_file.get().pairing_reached_at == []

    def test_a_proxy_s_forwarded_address_wins_and_loopback_is_never_recorded(self):
        from app.services.pairing_addresses import address_of

        behind_tailscale_serve = {
            "scheme": "http",
            "headers": [
                (b"host", b"localhost:4400"),
                (b"x-forwarded-host", b"nas.tail451e4c.ts.net:8443"),
                (b"x-forwarded-proto", b"https"),
            ],
        }
        assert address_of(behind_tailscale_serve) == "https://nas.tail451e4c.ts.net:8443"
        assert address_of({"scheme": "http", "headers": [(b"host", b"127.0.0.1:4400")]}) is None
        assert address_of({"scheme": "http", "headers": [(b"host", b"localhost:4400")]}) is None

    def test_old_recorded_addresses_are_dropped_and_the_list_is_capped(self, settings_file):
        from datetime import UTC, datetime, timedelta

        from app.services.pairing_addresses import MAX_ADDRESSES, _pruned

        now = datetime.now(UTC)
        entries = [
            {"url": f"http://10.0.0.{i}:4400", "last_seen": (now - timedelta(days=i)).isoformat()}
            for i in range(1, 12)
        ]
        entries.append({"url": "http://old:4400", "last_seen": (now - timedelta(days=31)).isoformat()})
        kept = _pruned(entries, now)
        assert len(kept) == MAX_ADDRESSES
        assert kept[0]["url"] == "http://10.0.0.1:4400"
        assert all(e["url"] != "http://old:4400" for e in kept)

    def test_the_pairing_payload_lists_alternates_in_order(self, client, settings_file, monkeypatch):
        monkeypatch.setattr("app.config.settings.device_stream_base_url", None)
        settings_file.update(
            access_token="secret-token",
            pairing_reached_at=[
                {"url": "http://10.0.0.130:4400", "last_seen": "2999-01-01T00:00:00+00:00"},
            ],
            pairing_addresses=["https://music.example:443", "http://10.0.0.130:4400"],
        )
        monkeypatch.setattr("app.services.server_identity.lan_addresses", lambda: ["192.168.1.20"])
        monkeypatch.setattr("app.api.routes.health.is_running_in_docker", lambda: False)
        monkeypatch.setattr("app.config.settings.advertise_port", 4400)
        # Asked for at localhost, which is never recorded: the test client's own `testserver`
        # would otherwise be one of the addresses this request reached.
        body = client.get(
            "/api/v1/auth/pairing", headers={TOKEN_HEADER: "secret-token", "host": "localhost"}
        ).json()
        assert body["alternates"] == [
            {"url": "http://192.168.1.20:4400", "source": "lan"},
            {"url": "http://10.0.0.130:4400", "source": "reached"},
            {"url": "https://music.example:443", "source": "owner"},
        ]

    def test_in_a_container_its_own_addresses_are_left_out(self, client, settings_file, monkeypatch):
        monkeypatch.setattr("app.config.settings.device_stream_base_url", None)
        settings_file.update(access_token="secret-token")
        monkeypatch.setattr("app.services.server_identity.lan_addresses", lambda: ["172.17.0.2"])
        monkeypatch.setattr("app.api.routes.health.is_running_in_docker", lambda: True)
        monkeypatch.setattr("app.config.settings.advertise_port", 4400)
        # Asked for at localhost, which is never recorded: the test client's own `testserver`
        # would otherwise be one of the addresses this request reached.
        body = client.get(
            "/api/v1/auth/pairing", headers={TOKEN_HEADER: "secret-token", "host": "localhost"}
        ).json()
        assert body["alternates"] == []

    def test_the_owner_adds_and_removes_addresses(self, client, settings_file):
        settings_file.update(access_token="secret-token")
        auth = {TOKEN_HEADER: "secret-token"}
        added = client.post(
            "/api/v1/auth/pairing/addresses", json={"url": "HTTP://NAS.local:4400"}, headers=auth
        )
        assert added.status_code == 200
        assert {"url": "http://nas.local:4400", "source": "owner"} in added.json()
        bad = client.post(
            "/api/v1/auth/pairing/addresses", json={"url": "nas.local/x"}, headers=auth
        )
        assert bad.status_code == 400
        removed = client.delete(
            "/api/v1/auth/pairing/addresses", params={"url": "http://nas.local:4400"}, headers=auth
        )
        assert all(a["url"] != "http://nas.local:4400" for a in removed.json())

    def test_changing_addresses_needs_the_token(self, client, settings_file):
        settings_file.update(access_token="secret-token")
        response = client.post("/api/v1/auth/pairing/addresses", json={"url": "http://x:1"})
        assert response.status_code == 401

    def test_the_stream_address_docker_passes_in_is_a_lan_address(
        self, client, settings_file, monkeypatch
    ):
        """In Docker, `start.sh` hands the host's address in as DEVICE_STREAM_BASE_URL."""
        settings_file.update(access_token="secret-token")
        monkeypatch.setattr("app.services.server_identity.lan_addresses", lambda: ["172.17.0.2"])
        monkeypatch.setattr("app.api.routes.health.is_running_in_docker", lambda: True)
        monkeypatch.setattr("app.config.settings.device_stream_base_url", "http://10.0.0.130:4400")
        body = client.get(
            "/api/v1/auth/pairing", headers={TOKEN_HEADER: "secret-token", "host": "localhost"}
        ).json()
        assert body["alternates"] == [{"url": "http://10.0.0.130:4400", "source": "lan"}]

