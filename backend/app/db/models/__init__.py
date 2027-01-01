"""Database models package.

Re-exports all models and enums for backward compatibility.
All existing imports like `from app.db.models import Track` continue to work.
"""

from .albums import (
    Album,
    AlbumAlias,
)
from .artists import (
    Artist,
    ArtistAlias,
    ArtistCheckCache,
    ArtistImage,
    DiscoverySourceHealth,
    ExternalAlbumCache,
    ExternalArtistImageCache,
    ProfileReleaseReason,
)
from .base import (
    AlbumType,
    Base,
    ChangeScope,
    ChangeSource,
    ChangeStatus,
    TrackStatus,
)
from .frontend_log import FrontendLog
from .kv import KVEntry, KVListItem
from .metadata import ProposedChange
from .mixtapes import MixTape
from .playlists import Playlist, PlaylistTrack, SmartPlaylist
from .profiles import (
    DailySong,
    LastfmProfile,
    PlaybackSession,
    PlaybackSessionArchive,
    PlayEvent,
    Profile,
    ProfileDiscoveryState,
    ProfileFavorite,
    ProfilePlayHistory,
    ShufflePass,
)
from .tracks import ANALYSIS_FEATURE_COLUMNS, FileHash, Track, TrackAnalysis, TrackVideo

__all__ = [
    # Base
    "Base",
    # Enums
    "AlbumType",
    "ChangeScope",
    "ChangeSource",
    "ChangeStatus",
    "TrackStatus",
    # Models
    "Album",
    "AlbumAlias",
    "Artist",
    "ArtistAlias",
    "ArtistCheckCache",
    "DailySong",
    "DiscoverySourceHealth",
    "ExternalAlbumCache",
    "ArtistImage",
    "ExternalArtistImageCache",
    "FileHash",
    "FrontendLog",
    "KVEntry",
    "KVListItem",
    "LastfmProfile",
    "MixTape",
    "PlayEvent",
    "PlaybackSession",
    "PlaybackSessionArchive",
    "Playlist",
    "PlaylistTrack",
    "Profile",
    "ProfileFavorite",
    "ProfileDiscoveryState",
    "ProfilePlayHistory",
    "ProfileReleaseReason",
    "ProposedChange",
    "ShufflePass",
    "SmartPlaylist",
    "Track",
    "TrackAnalysis",
    "TrackVideo",
    "ANALYSIS_FEATURE_COLUMNS",
]
