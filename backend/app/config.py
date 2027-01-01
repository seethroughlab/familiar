import os
from pathlib import Path

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# The directory holding `app/`: `/app` in the image, `backend/` in a checkout, and wherever a native
# distribution unpacks the backend (ADR-0132).
BACKEND_ROOT = Path(__file__).resolve().parent.parent


def get_app_version() -> str:
    """The release this server was built from, or "dev".

    Read from a `VERSION` file beside `app/`, written by whatever packaged the backend: the
    Dockerfile writes `/app/VERSION`, which is this path in the image, and a native distribution
    writes the same file (ADR-0132 point 3). Not `importlib.metadata`: the installed distribution is
    `familiar 0.1.0` in every checkout, and a development server reporting "0.1.0" would be told by
    the update checker that a release is waiting, where "dev" skips the check.
    """
    version_file = BACKEND_ROOT / "VERSION"
    if version_file.exists():
        return version_file.read_text().strip()
    return "dev"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Everything the server writes, anchored in one place (ADR-0132 point 2). FAMILIAR_DATA_DIR,
    # not DATA_DIR: the prefix keeps it from being picked up from an unrelated environment (and
    # `populate_by_name` must stay off, or pydantic-settings reads DATA_DIR as well). The
    # default is relative on purpose — `/app/data` in the image, where WORKDIR is `/app` and the
    # directory is the `app_data` volume — so no existing installation moves.
    data_dir: Path = Field(default=Path("data"), validation_alias=AliasChoices("FAMILIAR_DATA_DIR"))

    # Database
    database_url: str = "postgresql+asyncpg://familiar:familiar@localhost:5432/familiar"

    # Start even though the music library is writable (ADR-0136 point 5). Off by default: the
    # server refuses a writable library, because Familiar never writes to one and a read-only mount
    # makes that a guarantee rather than a promise. For libraries that are disposable copies,
    # such as the Fly demo's seeded /data/music.
    allow_writable_library: bool = Field(
        default=False, validation_alias=AliasChoices("FAMILIAR_ALLOW_WRITABLE_LIBRARY")
    )

    # Run without a token on purpose (ADR-0141 point 4): no token is minted at first start, and the
    # "open to anyone who can reach it" warning becomes one line saying the choice was made. The
    # public demo (ADR-0038) sets it, beside FAMILIAR_ALLOW_WRITABLE_LIBRARY.
    open_server: bool = Field(default=False, validation_alias=AliasChoices("FAMILIAR_OPEN_SERVER"))
    # Watch the library and scan folders that change (ADR-0142). Off only for the test suite, which
    # starts the app many times against fixture folders.
    watch_library: bool = Field(
        default=True, validation_alias=AliasChoices("FAMILIAR_WATCH_LIBRARY")
    )
    # Fetch artist photo galleries in the background (ADR-0149). Off only for the test suite, where an
    # artist page opened by one test would start a real fetch that outlives it, reaches the network,
    # and holds locks a migration test's DROP TABLE then deadlocks on.
    artist_gallery_fetch: bool = Field(
        default=True, validation_alias=AliasChoices("FAMILIAR_ARTIST_GALLERY_FETCH")
    )

    # Advertise this server on the local network as `_familiar._tcp` on this port (ADR-0134 point
    # 4). Unset, nothing is advertised: in Docker's default bridge network mDNS does not reach the
    # LAN and the container's port is not the host's, so advertising there would announce the wrong
    # address. `python -m app.serve` sets it when it binds beyond loopback.
    advertise_port: int | None = Field(
        default=None, validation_alias=AliasChoices("FAMILIAR_ADVERTISE_PORT")
    )

    # Redis, when there is one. Unset, the server keeps the same state in Postgres instead
    # (ADR-0133): every Docker install sets REDIS_URL, and a server outside Docker need not.
    redis_url: str | None = None

    # The library. /music inside the container; the host path is a docker-compose volume mount,
    # and MUSIC_LIBRARY_PATH is the one way to point at something else. This used to be a module
    # constant read from `os.environ` at import, moved here under ADR-0130 point 6 so that the
    # environment enters through this object. `scanner.py`'s SCANNER_THREADS is the other
    # import-time read; it moves with library sync, the domain the ADR schedules last.
    music_library_path: Path = Path("/music")

    @property
    def music_library_paths(self) -> list[Path]:
        """The library roots: MUSIC_LIBRARY_PATH, or /music inside the container."""
        return [self.music_library_path]

    # Data paths. Each defaults to a directory under `data_dir`; ART_PATH and the others still win
    # when set, which is how the image puts them on their own volumes under `/data`.
    art_path: Path = Field(default_factory=lambda data: data["data_dir"] / "art")
    videos_path: Path = Field(default_factory=lambda data: data["data_dir"] / "videos")
    profiles_path: Path = Field(default_factory=lambda data: data["data_dir"] / "profiles")
    mixtapes_path: Path = Field(default_factory=lambda data: data["data_dir"] / "mixtapes")

    # The rest of the server's state has no variable of its own and lives in `data_dir`.
    # `scripts/lint_data_paths.py` fails on a new bare `Path("data/…")` under `app/`, so these
    # properties are the only place such a path is spelled.

    @property
    def settings_file(self) -> Path:
        """The admin UI's settings, API keys and the server token (`AppSettingsService`)."""
        return self.data_dir / "settings.json"

    @property
    def outputs_file(self) -> Path:
        """Registered network outputs, persisted across restarts."""
        return self.data_dir / "outputs.json"

    @property
    def transcode_cache_dir(self) -> Path:
        """Remuxed and AAC-encoded streams (ADR-0118)."""
        return self.data_dir / "transcode_cache"

    @property
    def restore_safety_dir(self) -> Path:
        """The local database dump taken before an S3 restore."""
        return self.data_dir / "restore-safety"

    @property
    def analysis_data_dir(self) -> Path:
        """Per-track MIDI and melodic analysis output."""
        return self.data_dir / "analysis"

    @property
    def models_dir(self) -> Path:
        """Models fetched at runtime, such as silero-vad."""
        return self.data_dir / "models"

    # Analysis
    analysis_version: int = 1

    # ffmpeg encodes running at once, for `/stream?format=aac` (ADR-0118 point 5). A setting
    # rather than only a constant so the first real sync can be tuned without a deploy; the
    # reasoning behind the default is at `MAX_CONCURRENT_ENCODES` in `app/api/concurrency.py`.
    transcode_concurrency: int = 4

    # MCP (ADR-0043). Comma-separated hosts this server is reached by, e.g.
    # "localhost:4400,myserver:4400". Set it and DNS-rebinding protection is enabled for /mcp;
    # leave it empty and the protection is off, with a warning at startup. The SDK ships no default
    # allowlist, so enabling it without naming your host rejects every request with a 421.
    mcp_allowed_hosts: str = ""

    # API Keys (Phase 3+)
    frontend_url: str | None = None  # Base URL for OAuth callbacks (e.g., http://myserver:4400)
    lastfm_api_key: str | None = None
    lastfm_api_secret: str | None = None
    acoustid_api_key: str | None = None
    # fanart.tv, for artist photos (ADR-0149). FANARTTV_API_KEY; optional.
    fanarttv_api_key: str | None = None

    # Network audio outputs (Sonos / WiiM / AirPlay / Chromecast).
    # DEVICE_STREAM_BASE_URL: LAN-reachable base URL (e.g. http://192.168.1.50:4400) that network
    # devices use to fetch the audio stream. Needed when the browser reaches the app via a network
    # the device can't (e.g. Tailscale), since the frontend builds stream URLs from its own origin.
    device_stream_base_url: str | None = None

    # S3 Backup
    s3_backup_access_key_id: str | None = None
    s3_backup_secret_access_key: str | None = None
    s3_backup_bucket: str | None = None
    s3_backup_region: str = "us-east-1"
    s3_backup_prefix: str = ""

    # Development
    debug: bool = False  # Must be explicitly enabled for development
    log_level: str = "INFO"
    migration_preflight_enabled: bool = True
    migration_preflight_strict: bool = True
    executor_auto_recovery_enabled: bool = False
    executor_auto_recovery_backoff_seconds: int = 900
    executor_auto_recovery_max_attempts: int = 3

    # Analysis worker pool size (default 1 for memory safety; increase with CPU headroom)
    max_analysis_workers: int = 1

    # When True, the scanner runs a strict MusicBrainz artist lookup at scan
    # time for unknown tags so it can attach a canonical MBID immediately.
    # Off by default — MB is rate-limited at 1 RPS and would dominate scan
    # latency. The backfill CLI flips this on for its one-shot pass.
    scanner_mb_artist_lookup: bool = False

    @property
    def sync_database_url(self) -> str:
        """Synchronous database URL for Alembic or sync operations.

        Dropping `+asyncpg` is not enough: the query string may carry options
        only asyncpg understands, and psycopg2 rejects the whole DSN rather than
        ignoring them. The demo server's backups failed on every run with

            (psycopg2.ProgrammingError) invalid dsn:
            invalid connection option "ssl"

        because its URL ends `?ssl=require`. The NAS has no such parameter, so
        the nightly backups there were green throughout and said nothing about
        this path.

        `ssl` is translated rather than dropped — silently discarding it would
        turn a TLS connection into a plaintext one, which is worse than failing.
        """
        from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

        url = self.database_url.replace("+asyncpg", "")
        parts = urlsplit(url)
        if not parts.query:
            return url

        # asyncpg's `ssl` maps onto libpq's `sslmode`; the truthy spellings all
        # mean "require TLS".
        ssl_to_sslmode = {
            "true": "require",
            "1": "require",
            "require": "require",
            "yes": "require",
            "on": "require",
            "false": "disable",
            "0": "disable",
            "disable": "disable",
            "off": "disable",
            "prefer": "prefer",
            "allow": "allow",
            "verify-ca": "verify-ca",
            "verify-full": "verify-full",
        }
        # Options asyncpg accepts and libpq does not. Passing any of them makes
        # psycopg2 reject the entire DSN.
        asyncpg_only = {
            "server_settings",
            "command_timeout",
            "statement_cache_size",
            "prepared_statement_cache_size",
            "max_cached_statement_lifetime",
            "max_cacheable_statement_size",
        }

        kept: list[tuple[str, str]] = []
        for key, value in parse_qsl(parts.query, keep_blank_values=True):
            if key == "ssl":
                kept.append(("sslmode", ssl_to_sslmode.get(value.lower(), "require")))
            elif key in asyncpg_only:
                continue
            else:
                kept.append((key, value))

        return urlunsplit(parts._replace(query=urlencode(kept)))


# The API contract between this server and its clients (ADR-0113).
#
# `API_CONTRACT_VERSION` is bumped when a change alters what an already-shipped client can assume.
# Purely additive changes do not bump it — they re-lock `contract.lock.json` and nothing else.
#
# `MIN_CLIENT_CONTRACT` is the oldest client this server still serves. Raising it is the only
# action here that can break something in the field, so it has a rule of its own: never raise it
# until the client build satisfying it is installed everywhere that talks to this server. Merging a
# raise to main auto-deploys familiar-demo, which is the server App Review connects to.
#
# API contract history:
#   v1: Initial handshake — GET /api/v1/contract (ADR-0113)
API_CONTRACT_VERSION = 1
MIN_CLIENT_CONTRACT = 1

# What this server can do, by name (ADR-0168). Published by GET /api/v1/contract so a newer client can
# say "this needs a newer server" by name instead of quietly doing less. A name is a feature a client
# offers, not an endpoint. Add one in the same change as the feature; adding is additive (re-lock,
# no contract bump). Never remove one while a shipped client may ask for it: that is a breaking
# change and bumps API_CONTRACT_VERSION. `tests/test_contract_lock.py` pins every name ever published.
#
# Capability history:
#   0.2.0-beta23 (first published in the release after it; app 1.7 relies on all three):
#     lyrics.status          GET /tracks/{id}/lyrics reports `status` (ADR-0163)
#     visualizer.paired_page the app's visualizer page is an allowed, token-carrying client (ADR-0164)
#     albums.move_to_album   Proposed Changes can merge or split an album (ADR-0166)
#   ADR-0176 Phase 2:
#     media.credentials      media reads accept the token header, the web admin's media cookie and
#                            server-signed URLs (none required until Phase 4)
SERVER_CAPABILITIES: tuple[str, ...] = (
    "lyrics.status",
    "visualizer.paired_page",
    "albums.move_to_album",
    "media.credentials",
    "discover.whats_new",  # ADR-0179: GET/POST /library/discover/whats-new
    "discover.whats_new_digest",  # ADR-0182: POST /library/discover/whats-new/digest-claim
    "stream.prepare",  # ADR-0189: POST /tracks/stream/prepare
    "shuffle.rotation",  # ADR-0195: GET /tracks/ids?shuffle=true&rotation=true
    "daily_songs.picks",  # ADR-0197: GET /daily-songs, PUT/DELETE /daily-songs/{date}
)

# Per-phase analysis version constants
# Bump ONLY the phase that changed; other phases won't re-run
#
# Features history:
#   v1: Placeholder features only
#   v2: Real librosa features
#   v3: Fixed energy normalization (dB scale) and valence (key-aware chroma)
#   v4: Improved valence with multi-feature approach
#   v5: Re-extract (psutil fix enabled proper RAM detection)
#   v6: Added loudness measurement (EBU R128 / ReplayGain)
#   v7: Tightened section labeling thresholds, fixed key timeline overlaps
#   v8: KK key profiles with mode, MFCC acousticness, silero-vad instrumentalness/speechiness, valence harmonic tension
FEATURES_VERSION = 8

# Embedding history:
#   v2: First CLAP 512-dim embeddings
#   v5: Re-extract (psutil fix)
#   v6: Matched features version at loudness addition
#   v7: Whole track by chunked mean, L2-normalised, instead of the middle 10s (ADR-0104)
#   v8: Recompute under a declared pipeline. The vectors do not change — see below.
#
# This constant is the identity of the embedding *pipeline*, not of the checkpoint.
# ADR-0104 point 6: windowing, pooling, mel parameters, truncation and precision all
# belong to it, and any change moving vectors by more than ~1e-6 must bump it — the
# community cache keyed on this value until ADR-0159, and vectors from two pipelines are not
# comparable. `laion/clap-htsat-unfused:v1` staying fixed does not make them so.
#
# **v8 is the exception to that rule, and it is deliberate rather than an oversight.**
# Nothing about the pipeline changed: `clapback_embed.PIPELINE_VERSION` is unmoved,
# and a fresh computation reproduces a stored v7 vector to 5e-16 — measured over a
# random sample of the library on 2026-09-06, not assumed. The bump exists to make
# the re-analysis path recompute, which is phase 3 of clapback's `ADR-0006`: the
# corpus holds 25,596 of our v7 vectors with no record of what produced them, its
# phase 4 keys on the pipeline and drops rows that cannot say, and point 5 of that
# record recomputes rather than relabels. Relabelling would assert a provenance
# nobody verified; recomputing earns it, and this constant is the only lever we hold
# that makes the existing re-analysis path do the work.
#
# So the bump does not mean "the vectors moved". It means "the vectors are being
# produced again, this time saying who made them". A reader comparing v7 and v8 rows
# in the corpus and finding them identical is seeing the intended outcome.
EMBEDDING_VERSION = 8

# Melodic history:
#   v5: basic-pitch MIDI transcription + melodic feature extraction
#   v6: Density phrase fallback, fixed-window register movement, no-unison intervals
MELODIC_VERSION = 6

# Generative art history:
#   v1: Layered composition (gradient, geometry, flow field, texture)
#   v2: Added vinyl label overlay (arc text, initials)
#   v3: Heavy blur for color-wash background, label after post-process, dark backdrop
#   v4: Larger label radius for text padding, artist-only initials
#   v5: Keyed by Album.id rather than the tag hash (ADR-0052). Nothing about the drawing
#       changed — but the key *is* the random seed, so every generated cover comes out
#       different, and the features are now aggregated across the whole album instead of
#       only the tracks sharing one artist string. The bump exists so
#       /artwork/regenerate-stale repaints them; it only touches files carrying a
#       `.generated` marker, so real and hand-uploaded art is left alone.
GENERATIVE_ART_VERSION = 5

# Mood tags history:
#   v1: CLAP-based mood/genre/instrumentation/energy tags
MOOD_TAGS_VERSION = 1

# Where the kernel exposes this cgroup's CPU quota. Module-level so tests can point them
# at synthetic files instead of depending on the host they run on.
CGROUP_V2_CPU_MAX = Path("/sys/fs/cgroup/cpu.max")
CGROUP_V1_CPU_QUOTA = Path("/sys/fs/cgroup/cpu/cpu.cfs_quota_us")
CGROUP_V1_CPU_PERIOD = Path("/sys/fs/cgroup/cpu/cpu.cfs_period_us")


def _cgroup_cpu_quota() -> float | None:
    """This cgroup's CPU quota in cores, or None if unlimited or not in a cgroup."""
    try:
        # cgroup v2: "<quota> <period>", where quota may be the literal "max".
        if CGROUP_V2_CPU_MAX.exists():
            quota_s, _, period_s = CGROUP_V2_CPU_MAX.read_text().strip().partition(" ")
            if quota_s and quota_s != "max":
                period = float(period_s)
                if period > 0:
                    return float(quota_s) / period

        # cgroup v1: two files, with -1 meaning unlimited.
        if CGROUP_V1_CPU_QUOTA.exists() and CGROUP_V1_CPU_PERIOD.exists():
            quota = float(CGROUP_V1_CPU_QUOTA.read_text().strip())
            period = float(CGROUP_V1_CPU_PERIOD.read_text().strip())
            if quota > 0 and period > 0:
                return quota / period
    except (OSError, ValueError):
        # An unreadable or unexpected /sys must not take the process down; the host
        # count is a safe, if generous, answer.
        pass
    return None


def available_cpu_count() -> int:
    """CPUs this process can actually use, honouring the container's CPU quota.

    ``os.cpu_count()`` reports the *host's* CPUs and knows nothing about cgroups. On the
    NAS that is 8 against a 2.0-CPU container limit, so anything sized off it overshoots
    by 4x — see ``adaptive_queue_limit``, which was returning its 500 ceiling regardless
    of the real limit.

    Never returns less than 1, and never more than the host physically has.
    """
    host = os.cpu_count() or 2
    quota = _cgroup_cpu_quota()
    if quota is None:
        return max(1, host)
    return max(1, min(host, int(quota)))


def adaptive_queue_limit(base: int = 100) -> int:
    """Scale queue burst by usable CPU count, clamped to [50, 500]."""
    return max(50, min(available_cpu_count() * base, 500))


# Supported audio formats
AUDIO_EXTENSIONS = {".mp3", ".flac", ".m4a", ".aac", ".ogg", ".opus", ".wav", ".aiff", ".aif"}

# Global settings instance
settings = Settings()

#: The library path, for the six modules that name it as a constant. Derived from `settings`
#: rather than read from the environment, so there is one reading of MUSIC_LIBRARY_PATH.
MUSIC_LIBRARY_PATH = settings.music_library_path
