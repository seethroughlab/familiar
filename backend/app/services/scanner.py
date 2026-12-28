"""Library scanner service for discovering and tracking audio files."""

import asyncio
import hashlib
import logging
import os
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import AUDIO_EXTENSIONS, settings
from app.db.models import FileHash, Track, TrackAnalysis, TrackStatus
from app.services import metadata_overrides
from app.services.album_resolver import resolve_canonical_album
from app.services.artist_resolver import resolve_canonical_artist
from app.services.compilations import VARIOUS_ARTISTS


class LibraryValidationError(Exception):
    """Raised when library path validation fails."""

    pass


class EmptyLibraryError(LibraryValidationError):
    """Raised when library path is empty or has no audio files."""

    pass


@dataclass
class LibraryValidation:
    """Result of library path validation before scan."""

    path: Path
    exists: bool
    is_directory: bool
    is_readable: bool
    is_empty: bool
    file_count: int  # Quick count of immediate files (not recursive)
    dir_count: int  # Quick count of immediate subdirs
    error: str | None = None


def validate_library_path(library_path: Path) -> LibraryValidation:
    """Validate library path before scanning.

    Performs quick checks to catch misconfigured or unmounted volumes
    BEFORE attempting a full scan that could delete all tracks.

    Checks:
    1. Path exists
    2. Path is a directory
    3. Path is readable
    4. Path has content (files or subdirectories)
    5. For /Volumes/* paths on macOS, warns about potential unmount
    """
    if not library_path.exists():
        return LibraryValidation(
            path=library_path,
            exists=False,
            is_directory=False,
            is_readable=False,
            is_empty=True,
            file_count=0,
            dir_count=0,
            error=f"Path does not exist: {library_path}",
        )

    if not library_path.is_dir():
        return LibraryValidation(
            path=library_path,
            exists=True,
            is_directory=False,
            is_readable=False,
            is_empty=True,
            file_count=0,
            dir_count=0,
            error=f"Path is not a directory: {library_path}",
        )

    # Check readability
    try:
        contents = list(library_path.iterdir())
    except PermissionError:
        return LibraryValidation(
            path=library_path,
            exists=True,
            is_directory=True,
            is_readable=False,
            is_empty=True,
            file_count=0,
            dir_count=0,
            error=f"Permission denied: cannot read {library_path}",
        )

    file_count = sum(1 for c in contents if c.is_file())
    dir_count = sum(1 for c in contents if c.is_dir())
    is_empty = file_count == 0 and dir_count == 0

    # Check for unmounted volume on macOS
    error = None
    path_str = str(library_path)
    if path_str.startswith("/Volumes/") and is_empty:
        error = f"Volume appears unmounted or empty: {library_path}"

    return LibraryValidation(
        path=library_path,
        exists=True,
        is_directory=True,
        is_readable=True,
        is_empty=is_empty,
        file_count=file_count,
        dir_count=dir_count,
        error=error,
    )

logger = logging.getLogger(__name__)

# Thread pool for blocking file I/O operations
# Configurable via SCANNER_THREADS env var (default 4 for safety on NAS)
_scanner_threads = int(os.environ.get("SCANNER_THREADS", "4"))
_file_executor = ThreadPoolExecutor(max_workers=_scanner_threads, thread_name_prefix="scanner-io")


# Lowercase extensions for fast lookup
_AUDIO_EXT_LOWER = {ext.lower() for ext in AUDIO_EXTENSIONS}



def compute_file_hash(path: Path | str, chunk_size: int = 8192, file_size: int | None = None) -> str:
    """Compute SHA-256 hash of file for change detection.

    Uses first and last chunks plus file size for speed on large files.
    """
    path_obj = Path(path)
    if file_size is None:
        file_size = path_obj.stat().st_size
        
    hasher = hashlib.sha256()

    with open(path_obj, "rb") as f:
        # Hash first chunk
        hasher.update(f.read(chunk_size))

        # Hash last chunk if file is large enough
        if file_size > chunk_size * 2:
            f.seek(-chunk_size, 2)  # Seek to last chunk
            hasher.update(f.read(chunk_size))

        # Include file size in hash
        hasher.update(str(file_size).encode())

    return hasher.hexdigest()


def compute_full_hash(path: Path | str) -> str:
    """Compute SHA-256 hash of the entire file contents.

    Used to disambiguate files that have the same partial hash
    (identical first/last 8KB + size) but differ in the middle.
    """
    hasher = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(65536):
            hasher.update(chunk)
    return hasher.hexdigest()


def _discover_files_sync(library_path: Path, progress_callback=None) -> list[tuple[Path, os.stat_result]]:
    """Synchronous file discovery using os.scandir (runs in thread pool).

    Returns list of (Path, stat_result) tuples.
    Preserves stat info from directory listing to avoid extra syscalls.
    """
    files: list[tuple[Path, os.stat_result]] = []
    dirs_scanned = 0

    logger.info(f"Starting optimized directory scan of {library_path}")

    # Use a stack for iterative traversal to avoid recursion limits
    stack = [str(library_path)]

    while stack:
        current_dir = stack.pop()
        dirs_scanned += 1
        
        if dirs_scanned % 50 == 0:
             if progress_callback:
                progress_callback(dirs_scanned, len(files))

        try:
            with os.scandir(current_dir) as it:
                for entry in it:
                    if entry.is_symlink(): # Skip symlinks to avoid loops
                         continue
                    if entry.name.startswith("."):  # hidden: an import in progress, .Trashes, ._ files (ADR-0155 point 5)
                         continue
                         
                    if entry.is_dir():
                        stack.append(entry.path)
                    elif entry.is_file():
                        ext = os.path.splitext(entry.name)[1].lower()
                        if ext in _AUDIO_EXT_LOWER:
                            # entry.stat() is often cached from the directory entry
                            files.append((Path(entry.path), entry.stat()))
                            
        except PermissionError:
            logger.warning(f"Permission denied scanning directory: {current_dir}")
        except OSError as e:
            logger.warning(f"Error scanning directory {current_dir}: {e}")

    logger.info(f"Discovery complete: scanned {dirs_scanned} directories, found {len(files)} audio files")
    if progress_callback:
        progress_callback(dirs_scanned, len(files))
        
    # Sort by path for consistent ordering
    files.sort(key=lambda x: str(x[0]))
    return files


def _get_file_info_sync(
    file_path: Path, 
    stat_info: os.stat_result, 
    expected_mtime: float | None = None, 
    expected_size: int | None = None
) -> tuple[str | None, datetime, int]:
    """Get file hash, mtime, and size (runs in thread pool).
    
    Args:
        file_path: Path to the file
        stat_info: Pre-fetched stat info
        expected_mtime: Timestamp to match for skipping hash
        expected_size: File size to match for skipping hash
        
    Returns:
        (file_hash, file_mtime, file_size). 
        file_hash is None if it matches expected_mtime and expected_size.
    """
    # Use pre-fetched stat info
    file_size = stat_info.st_size
    mtime_timestamp = stat_info.st_mtime
    file_mtime = datetime.fromtimestamp(mtime_timestamp)
    
    # Check if we can skip hashing
    # We use a small epsilon for float comparison of mtimes just in case of precision issues,
    # though usually they are exact from the fs.
    force_rehash = os.environ.get("FORCE_REHASH", "0") == "1"
    
    if (not force_rehash and 
        expected_mtime is not None and 
        expected_size is not None and 
        file_size == expected_size and 
        abs(mtime_timestamp - expected_mtime) < 0.001):
        
        return None, file_mtime, file_size
        
    # Compute hash if new or changed
    file_hash = compute_file_hash(file_path, file_size=file_size)
    return file_hash, file_mtime, file_size


def _extract_metadata_sync(file_path: Path) -> dict[str, Any]:
    """Extract metadata from file (runs in thread pool)."""
    from app.services.metadata import extract_metadata
    return {key: _without_nul(value) for key, value in extract_metadata(file_path).items()}


def _without_nul(value: Any) -> Any:
    """A tag value Postgres will store: no NUL characters (issue #6).

    Postgres text cannot hold `\x00`, and asyncpg's refusal aborts the whole transaction, so one
    badly tagged file (`"Richie Havens\x00"`, written by a buggy tagger) failed every track after
    it in the sync. A NUL at either end is padding and is dropped; one inside separates values, as
    ID3v2.4 uses it, so the values are kept apart with "; " rather than run together.
    """
    if isinstance(value, str):
        if "\x00" not in value:
            return value
        parts = [part.strip() for part in value.split("\x00")]
        return "; ".join(part for part in parts if part) or None
    if isinstance(value, list):
        return [_without_nul(item) for item in value]
    return value


class LibraryScanner:
    """Scans music library directories for audio files."""

    def __init__(
        self,
        db: AsyncSession,
        scan_state=None,
        initial_import: bool = False,
        library_paths: list[Path] | None = None,
    ):
        self.db = db
        # Every folder the library is made of. A scan looks at one at a time, and needs the others
        # to know that a track kept in one of them has not moved because this one holds a copy.
        self.library_paths = library_paths or []
        self.scan_state = scan_state  # Optional ScanState for progress updates
        # A library's first import: new files are active on arrival, not pending review. Decided by
        # the sync in the API process (`initial_import_complete` in app settings), not here.
        self.initial_import = initial_import

    async def scan(
        self,
        library_path: Path,
        reread_unchanged: bool = False,
        reanalyze_changed: bool = True,
        # Legacy parameter
        full_scan: bool | None = None,
        only: list[Path] | None = None,
    ) -> dict[str, Any]:
        """Scan library for new, changed, or deleted files.

        Args:
            library_path: Root directory to scan
            reread_unchanged: Re-read metadata for files even if unchanged
            reanalyze_changed: Queue changed files for audio analysis
            full_scan: Deprecated. Use reread_unchanged instead.
            only: Folders under `library_path` to look in, instead of all of it (ADR-0142 point 3:
                the watcher's scan of the folders that changed). New and changed files are handled
                as always, moves included (a new path whose content matches a track whose file is
                gone). **Nothing is marked missing:** a scan that has not looked at the whole
                library cannot know what is gone, so that stays with the full sync.

        Returns:
            Dict with scan results: total, new, updated, deleted, queued
        """
        # Handle legacy parameter
        if full_scan is not None:
            reread_unchanged = full_scan
        # Validate library path before scanning
        validation = validate_library_path(library_path)
        if not validation.exists:
            raise LibraryValidationError(f"Library path does not exist: {library_path}")
        if not validation.is_directory:
            raise LibraryValidationError(f"Library path is not a directory: {library_path}")
        if not validation.is_readable:
            raise LibraryValidationError(f"Library path is not readable: {library_path}")
        if validation.is_empty:
            raise EmptyLibraryError(
                f"Library path is empty or has no content: {library_path}. "
                "This may indicate an unmounted volume or misconfigured path. "
                "Scan aborted to prevent accidental track deletion."
            )

        loop = asyncio.get_event_loop()

        # Get all existing tracks from database
        logger.info("Loading existing tracks from database...")
        existing_tracks = await self._get_existing_tracks()
        existing_paths = {t.file_path: t for t in existing_tracks}

        # Build hash lookup for detecting relocated files (same content, different path)
        # First track wins in case of hash collisions (shouldn't happen normally)
        existing_hashes: dict[str, Track] = {}
        for t in existing_tracks:
            if t.file_hash and t.file_hash not in existing_hashes:
                existing_hashes[t.file_hash] = t

        logger.info(f"Found {len(existing_tracks)} existing tracks in database ({len(existing_hashes)} unique hashes)")

        # Find all audio files (in thread pool to not block)
        logger.info(f"Discovering audio files in {library_path}...")

        # Create progress callback that updates scan_state
        def discovery_progress(dirs_scanned: int, files_found: int):
            if self.scan_state:
                self.scan_state.set_discovery(dirs_scanned, files_found)

        if only is None:
            found_files_with_stats = await loop.run_in_executor(
                _file_executor, _discover_files_sync, library_path, discovery_progress
            )
        else:
            found_files_with_stats = []
            for folder in only:
                if folder.is_dir():
                    found_files_with_stats += await loop.run_in_executor(
                        _file_executor, _discover_files_sync, folder, discovery_progress
                    )
        found_paths = {str(p) for p, _ in found_files_with_stats}
        # Create list of just paths for compatibility with existing logic
        found_files = [p for p, _ in found_files_with_stats]
        logger.info(f"Discovered {len(found_files)} audio files")

        found_stats = {str(p): stat for p, stat in found_files_with_stats}
        known_hashes = await self._get_known_hashes()

        results = {
            "total": len(found_files),
            "new": 0,
            "updated": 0,
            "unchanged": 0,
            "queued": 0,
            "marked_missing": 0,  # Newly marked as missing this scan
            "still_missing": 0,   # Already missing, still not found
            "recovered": 0,       # Previously missing, now found
            "relocated": 0,       # Found at different path
            "duplicates": 0,      # Identical copies of a file a track already has
            "pending_review": 0,  # New tracks awaiting user review
            "skipped_empty": 0,   # Zero-byte files rejected before insert
            "skipped_unreadable": 0,  # Listed, but could not be opened
        }

        # Track IDs to queue for analysis after commit
        pending_analysis_ids: list[str] = []

        # Paths of identical copies, which belong to a track kept at another path
        duplicate_paths: set[str] = set()

        # Process found files
        processed = 0
        for file_path, file_stat in found_files_with_stats:
            path_str = str(file_path)
            processed += 1

            # Reject zero-byte files before any DB work. mutagen.File() returns
            # None on an empty file, leaving every metadata field (including format)
            # null and producing a Track row that can never be analyzed.
            if file_stat.st_size == 0:
                logger.warning(f"SKIP (empty file, 0 bytes): {path_str}")
                results["skipped_empty"] += 1
                continue

            # Update progress state
            if self.scan_state and processed % 10 == 0:
                self.scan_state.set_processing(
                    processed=processed,
                    total=len(found_files_with_stats),
                    new=results["new"],
                    updated=results["updated"],
                    unchanged=results["unchanged"],
                    current=file_path.name,
                    recovered=results["recovered"],
                )

            # Log progress every 100 files
            if processed % 100 == 0:
                logger.info(f"Progress: {processed}/{len(found_files_with_stats)} files ({results['new']} new, {results['updated']} updated, {results['unchanged']} unchanged)")

            # Get file info in thread pool
            # Prepare expected mtime/size if track exists to skip hashing
            expected_mtime = None
            expected_size = None
            if path_str in existing_paths:
                 existing_track = existing_paths[path_str]
                 if existing_track.file_modified_at and existing_track.file_size is not None:
                     expected_mtime = existing_track.file_modified_at.timestamp()
                     expected_size = existing_track.file_size
            elif path_str in known_hashes:
                expected_mtime = known_hashes[path_str].file_mtime
                expected_size = known_hashes[path_str].file_size

            # A file the listing returned can still refuse to open. Found 2026-10-02 on a NAS share
            # mounted over SMB on macOS: a name with a decomposed é is listed, and stat and open
            # fail under every normal form. One such file used to end the whole scan, so the sync
            # never reached analysis. Skip it and say so; it stays in found_paths, so a track
            # already held for it is not marked missing over one bad read.
            try:
                file_hash, file_mtime, file_size = await loop.run_in_executor(
                    _file_executor,
                    _get_file_info_sync,
                    file_path,
                    file_stat,
                    expected_mtime,
                    expected_size,
                )
            except OSError as e:
                logger.warning(f"SKIP (unreadable: {e.strerror or e}): {path_str}")
                results["skipped_unreadable"] += 1
                continue
            
            # If hash is None, it matched the expectation (optimization)
            if file_hash is None:
                # We know it exists because we passed expected_mtime
                known = existing_paths.get(path_str) or known_hashes[path_str]
                file_hash = known.file_hash

            if path_str not in existing_paths:
                # Path not found - check if same file exists at different path (by hash)
                if file_hash in existing_hashes:
                    existing = existing_hashes[file_hash]
                    old_path = existing.file_path

                    # Check if the existing track's file still exists on disk.
                    # If it does, this could be a partial-hash collision (two different
                    # files with identical first/last 8KB + size).  Compute full hashes
                    # to be sure.
                    old_file_exists = Path(old_path).exists()
                    is_collision = False
                    if old_file_exists:
                        try:
                            full_hash_new = await self._full_hash(
                                file_path, file_stat, file_hash, known_hashes
                            )
                            full_hash_old = await self._full_hash(
                                Path(old_path), found_stats.get(old_path), file_hash, known_hashes
                            )
                        except OSError as e:
                            # Without both files there is no telling a copy from a collision. Leave
                            # the track as it is and try again next scan.
                            logger.warning(f"SKIP (unreadable: {e.strerror or e}): {path_str}")
                            results["skipped_unreadable"] += 1
                            continue
                        if full_hash_new != full_hash_old:
                            is_collision = True
                            # Store full hashes for future reference
                            existing.full_file_hash = full_hash_old
                            logger.info(
                                f"HASH COLLISION: {file_path.name} and {Path(old_path).name} "
                                f"share partial hash {file_hash[:12]}… but differ in full content"
                            )

                    if is_collision:
                        # Different files that happen to share a partial hash.
                        # Treat the new file as truly new — pending review.
                        logger.info(f"NEW (collision, pending review): {file_path.name}")
                        track = await self._create_track(file_path, file_hash, file_mtime, file_size)
                        track.full_file_hash = full_hash_new
                        track.status = TrackStatus.PENDING_REVIEW
                        # Run duplicate detection for review_info
                        from app.services.duplicate_detection import detect_duplicate_for_track
                        track.review_info = await detect_duplicate_for_track(self.db, track) or {}
                        results["pending_review"] += 1
                    elif old_file_exists and self._still_in_library(
                        old_path, library_path, found_paths if only is None else None
                    ):
                        # A second copy of a file the track still has, not a move. Following it
                        # would move the track to whichever copy the scan reached last, on every
                        # scan, so the track keeps its path and its status.
                        logger.debug(f"DUPLICATE: {path_str} is a copy of {old_path}")
                        duplicate_paths.add(path_str)
                        results["duplicates"] += 1
                    else:
                        # Genuine relocation: the old file is gone, or no longer in the library
                        logger.info(f"RELOCATED (by hash): {Path(old_path).name} -> {path_str}")
                        existing.file_path = path_str
                        existing.file_modified_at = file_mtime
                        existing.file_size = file_size
                        # Moving a file does not review it: only a track that was missing changes
                        # status, so a skipped one stays skipped and a pending one stays pending.
                        if existing.status in (TrackStatus.MISSING, TrackStatus.PENDING_DELETION):
                            existing.status = (
                                TrackStatus.PENDING_REVIEW
                                if existing.review_info is not None
                                else TrackStatus.ACTIVE
                            )
                        existing.missing_since = None
                        results["relocated"] += 1
                        # Update path lookup so we don't process old path as missing
                        existing_paths[path_str] = existing
                        if old_path in existing_paths:
                            del existing_paths[old_path]
                elif self.initial_import:
                    # A first import: nothing to review it against, so it joins the library now.
                    logger.info(f"NEW (initial import): {file_path.name}")
                    track = await self._create_track(file_path, file_hash, file_mtime, file_size)
                    track.status = TrackStatus.ACTIVE
                    results["new"] += 1
                    existing_hashes[file_hash] = track
                else:
                    # Truly new file — pending review
                    logger.info(f"NEW (pending review): {file_path.name}")
                    track = await self._create_track(file_path, file_hash, file_mtime, file_size)
                    track.status = TrackStatus.PENDING_REVIEW
                    # Run duplicate detection for review_info (default to {} so recovery knows it was pending)
                    from app.services.duplicate_detection import detect_duplicate_for_track
                    track.review_info = await detect_duplicate_for_track(self.db, track) or {}
                    results["pending_review"] += 1
                    # Add to hash lookup so subsequent files with same hash are detected
                    existing_hashes[file_hash] = track
            else:
                existing = existing_paths[path_str]

                # Check if track was previously missing and is now recovered
                if existing.status in (TrackStatus.MISSING, TrackStatus.PENDING_DELETION):
                    logger.info(f"RECOVERED: {file_path.name}")
                    # Restore to pre-missing status: PENDING_REVIEW if never approved, ACTIVE otherwise
                    existing.status = TrackStatus.PENDING_REVIEW if existing.review_info is not None else TrackStatus.ACTIVE
                    existing.missing_since = None
                    results["recovered"] += 1

                file_changed = existing.file_hash != file_hash
                if reread_unchanged or file_changed:
                    # Re-read metadata (reread_unchanged=True or file changed)
                    logger.info(f"UPDATED: {file_path.name}")
                    # Only reset analysis if file content actually changed AND reanalyze_changed is True
                    reset_analysis = file_changed and reanalyze_changed
                    track = await self._update_track(
                        existing, file_hash, file_mtime, file_size, reset_analysis=reset_analysis
                    )
                    if reset_analysis:
                        # Delete TrackAnalysis so track gets re-queued
                        await self.db.execute(
                            delete(TrackAnalysis).where(TrackAnalysis.track_id == track.id)
                        )
                        pending_analysis_ids.append(str(track.id))
                        results["queued"] += 1
                    results["updated"] += 1
                else:
                    # Backfill file_size if missing (for tracks added before this column existed)
                    if existing.file_size is None:
                        existing.file_size = file_size
                    results["unchanged"] += 1

            # Commit periodically to make tracks visible and free memory
            if processed % 200 == 0:
                await self.db.commit()
                # Note: Analysis is now queued after scan completes via queue_unanalyzed_tracks
                pending_analysis_ids = []
                await asyncio.sleep(0)

        # Commit any remaining tracks from the last batch
        if pending_analysis_ids:
            await self.db.commit()
            # Note: Analysis is now queued after scan completes via queue_unanalyzed_tracks
            pending_analysis_ids = []

        # Handle missing files - only check files that were under this library_path. Not on a scan of
        # some folders (`only`), which has not looked anywhere else.
        library_prefix = str(library_path)
        missing_paths = set() if only is not None else set(
            p for p in existing_paths.keys()
            if p.startswith(library_prefix)
        ) - found_paths

        if missing_paths:
            logger.info(f"Found {len(missing_paths)} missing files, searching for relocated files...")

        # Build filename -> path map for relocated file search
        filename_to_path: dict[str, str] = {}
        for path_str in found_paths - duplicate_paths:
            filename = Path(path_str).name.lower()
            # Only use first occurrence to avoid ambiguity
            if filename not in filename_to_path:
                filename_to_path[filename] = path_str

        now = datetime.now()
        for path_str in missing_paths:
            track = existing_paths[path_str]
            filename = Path(path_str).name.lower()

            # Check if file exists at a new location
            if filename in filename_to_path:
                new_path = filename_to_path[filename]
                # Verify it's not already tracked by another record
                if new_path not in existing_paths:
                    logger.info(f"RELOCATED: {Path(path_str).name} -> {new_path}")
                    track.file_path = new_path
                    # If it was missing, recover it
                    if track.status in (TrackStatus.MISSING, TrackStatus.PENDING_DELETION):
                        track.status = TrackStatus.PENDING_REVIEW if track.review_info is not None else TrackStatus.ACTIVE
                        track.missing_since = None
                        results["recovered"] += 1
                    results["relocated"] += 1
                    continue

            # File not found - mark as missing instead of deleting
            if track.status in (TrackStatus.ACTIVE, TrackStatus.PENDING_REVIEW):
                # First time this track is missing
                logger.info(f"MISSING: {Path(path_str).name}")
                track.status = TrackStatus.MISSING
                track.missing_since = now
                results["marked_missing"] += 1
            elif track.status == TrackStatus.MISSING:
                # Already missing, check if >30 days
                if track.missing_since and (now - track.missing_since).days >= 30:
                    logger.info(f"PENDING_DELETION: {Path(path_str).name} (missing >30 days)")
                    track.status = TrackStatus.PENDING_DELETION
                results["still_missing"] += 1
            else:
                # PENDING_DELETION - stays in that state until user confirms
                results["still_missing"] += 1

        # Update cleanup progress with final counts
        if self.scan_state and (results["marked_missing"] > 0 or results["still_missing"] > 0):
            self.scan_state.set_cleanup(results["marked_missing"], results["still_missing"])

        if only is None:
            await self._forget_hashes(
                p for p in known_hashes
                if p not in found_paths and Path(p).is_relative_to(library_path)
            )

        await self.db.commit()

        logger.info(
            f"Scan complete: {results['new']} new, {results['updated']} updated, "
            f"{results['relocated']} relocated, {results['recovered']} recovered, "
            f"{results['marked_missing']} marked missing, {results['still_missing']} still missing, "
            f"{results['unchanged']} unchanged, {results['duplicates']} duplicate files"
        )

        return results

    def _still_in_library(
        self, path_str: str, library_path: Path, found_paths: set[str] | None
    ) -> bool:
        """Whether a file that exists is one the library holds.

        `found_paths` is what a scan of the whole of `library_path` listed, and decides for a path
        under it: a file in a hidden folder exists and is not in the library. Without a listing
        (a scan of some folders) or for another library folder, being under one is the answer.
        """
        path = Path(path_str)
        if found_paths is not None and path.is_relative_to(library_path):
            return path_str in found_paths
        return any(path.is_relative_to(root) for root in [library_path, *self.library_paths])

    async def _get_known_hashes(self) -> dict[str, FileHash]:
        result = await self.db.execute(select(FileHash))
        return {row.file_path: row for row in result.scalars()}

    async def _full_hash(
        self,
        path: Path,
        stat: os.stat_result | None,
        file_hash: str,
        known_hashes: dict[str, FileHash],
    ) -> str:
        """The hash of a whole file, read once and remembered until its size or mtime changes.

        Telling a copy from a partial-hash collision needs both files read in full. Unremembered,
        that was every duplicate in the library read again on every sync.
        """
        loop = asyncio.get_event_loop()
        if stat is None:
            stat = await loop.run_in_executor(_file_executor, path.stat)
        path_str = str(path)
        known = known_hashes.get(path_str)
        if (
            known is not None
            and known.file_hash == file_hash
            and known.file_size == stat.st_size
            and abs(known.file_mtime - stat.st_mtime) < 0.001
            and os.environ.get("FORCE_REHASH", "0") != "1"
        ):
            return known.full_hash

        full_hash = await loop.run_in_executor(_file_executor, compute_full_hash, path)
        if known is None:
            known = FileHash(file_path=path_str)
            self.db.add(known)
            known_hashes[path_str] = known
        known.file_hash = file_hash
        known.file_size = stat.st_size
        known.file_mtime = stat.st_mtime
        known.full_hash = full_hash
        return full_hash

    async def _forget_hashes(self, paths: Iterable[str]) -> None:
        """Drop what is remembered about files that are gone."""
        gone = list(paths)
        for start in range(0, len(gone), 1000):
            await self.db.execute(
                delete(FileHash).where(FileHash.file_path.in_(gone[start : start + 1000]))
            )

    async def cleanup_orphaned_tracks(self, configured_paths: list[Path]) -> dict[str, int]:
        """Mark tracks as missing if they're not under any configured library path.

        This handles the case where a library path is removed from config -
        tracks from that path should be marked as missing.
        """
        from datetime import datetime

        results = {"orphaned": 0}
        now = datetime.now()

        # Get all active tracks
        result = await self.db.execute(
            select(Track).where(Track.status == TrackStatus.ACTIVE)
        )
        active_tracks = list(result.scalars().all())

        # Convert configured paths to strings for prefix matching
        path_prefixes = [str(p) for p in configured_paths]

        for track in active_tracks:
            # Check if track is under any configured path
            is_under_configured_path = any(
                track.file_path.startswith(prefix) for prefix in path_prefixes
            )

            if not is_under_configured_path:
                logger.info(f"ORPHANED: {track.file_path} (not under any configured library path)")
                track.status = TrackStatus.MISSING
                track.missing_since = now
                results["orphaned"] += 1

        if results["orphaned"] > 0:
            await self.db.commit()
            logger.info(f"Marked {results['orphaned']} orphaned tracks as missing")

        return results

    async def _get_existing_tracks(self) -> list[Track]:
        """Get all tracks currently in database."""
        result = await self.db.execute(select(Track))
        return list(result.scalars().all())

    async def _resolve_canonical_artist_id(
        self, artist_tag: str | None, mbid: str | None
    ) -> Any | None:
        """Resolve a track's artist tag to ``Artist.id`` (Pass 1 dual-write).

        Failures don't abort the scan — the track is inserted with a NULL
        ``canonical_artist_id`` and the next backfill run reconciles it.
        """
        if not artist_tag or not artist_tag.strip():
            return None
        try:
            # A savepoint, because catching the exception is not enough: once Postgres rejects a
            # statement the transaction is aborted, and every later track in the batch would fail
            # with InFailedSQLTransactionError (issue #6). Rolling back to here keeps it usable.
            async with self.db.begin_nested():
                artist = await resolve_canonical_artist(
                    self.db,
                    artist_tag,
                    musicbrainz_artist_id=mbid,
                    do_mb_lookup=settings.scanner_mb_artist_lookup,
                    create_if_missing=True,
                )
        except Exception as e:
            logger.warning(
                f"canonical artist resolve failed for {artist_tag!r}: {e}"
            )
            return None
        return artist.id if artist else None

    async def _resolve_canonical_album_id(
        self,
        album_tag: str | None,
        *,
        album_artist_id: Any | None,
        file_path: str,
        release_id: str | None = None,
        year: int | None = None,
    ) -> Any | None:
        """Resolve a track's album tag to ``Album.id`` (ADR-0052 dual-write).

        Same failure policy as the artist resolve above: never abort a scan. The track
        goes in with a NULL ``canonical_album_id`` and the backfill reconciles it.

        ``file_path`` is passed even when there *is* an album tag, because the resolver
        only falls back to the directory when the tag is blank — 801 tracks in this
        library are in that position, and they otherwise share one bucket.
        """
        try:
            # A savepoint for the reason the artist resolve has one (issue #6).
            async with self.db.begin_nested():
                album = await resolve_canonical_album(
                    self.db,
                    album_tag,
                    album_artist_id=album_artist_id,
                    file_path=file_path,
                    musicbrainz_release_id=release_id,
                    year=year,
                    create_if_missing=True,
                )
        except Exception as e:
            logger.warning(f"canonical album resolve failed for {album_tag!r}: {e}")
            return None
        return album.id if album else None

    async def _create_track(
        self, file_path: Path, file_hash: str, file_mtime: datetime, file_size: int | None = None
    ) -> Track:
        """Create a new track record, or update if it already exists (upsert)."""
        from sqlalchemy.dialects.postgresql import insert as pg_insert

        loop = asyncio.get_event_loop()

        # Extract metadata from file (in thread pool)
        metadata = await loop.run_in_executor(
            _file_executor, _extract_metadata_sync, file_path
        )

        # Resolve canonical artist (Pass 1+ dual-write). MB lookup gated
        # off by default; unknown tags become standalone Artist rows and
        # reconcile via the next backfill run. Pass 3 also resolves the
        # ``album_artist`` tag — distinct FK so a track tagged
        # ``artist="John Lennon" album_artist="The Beatles"`` surfaces
        # under both canonical artists in get_artist_detail.
        canonical_artist_id = await self._resolve_canonical_artist_id(
            metadata.get("artist"),
            metadata.get("musicbrainz_artist_id"),
        )
        canonical_album_artist_id = await self._resolve_canonical_artist_id(
            metadata.get("album_artist"),
            None,  # album_artist tag rarely carries a per-artist MBID
        )
        # After both artists, because the album's alias key holds the canonical artist
        # *id* — which is what makes album identity inherit artist identity (ADR-0052).
        canonical_album_id = await self._resolve_canonical_album_id(
            metadata.get("album"),
            album_artist_id=canonical_album_artist_id or canonical_artist_id,
            file_path=str(file_path),
            release_id=metadata.get("musicbrainz_album_id"),
            year=metadata.get("year"),
        )

        values = {
            "file_path": str(file_path),
            "file_hash": file_hash,
            "file_size": file_size,
            "file_modified_at": file_mtime,
            "title": metadata.get("title"),
            "artist": metadata.get("artist"),
            "album": metadata.get("album"),
            "album_artist": metadata.get("album_artist"),
            "track_number": metadata.get("track_number"),
            "disc_number": metadata.get("disc_number"),
            "year": metadata.get("year"),
            "genre": metadata.get("genre"),
            "duration_seconds": metadata.get("duration_seconds"),
            "sample_rate": metadata.get("sample_rate"),
            "bit_depth": metadata.get("bit_depth"),
            "bitrate": metadata.get("bitrate"),
            "bitrate_mode": metadata.get("bitrate_mode"),
            "format": metadata.get("format"),
            "codec": metadata.get("codec"),
            "needs_transcode": metadata.get("needs_transcode", False),
            "lyrics_language": metadata.get("lyrics_language"),
            "canonical_artist_id": canonical_artist_id,
            "canonical_album_artist_id": canonical_album_artist_id,
            "canonical_album_id": canonical_album_id,
        }

        # Use upsert to handle race conditions (another process may have inserted this track)
        insert_stmt = pg_insert(Track).values(**values)
        upsert_stmt = insert_stmt.on_conflict_do_update(
            index_elements=["file_path"],
            set_={
                # `Track.updated_at` carries `onupdate=func.now()`, and SQLAlchemy applies that to
                # ORM flushes and Core `update()` — but *not* to an `on_conflict_do_update` `set_`
                # clause, which is emitted verbatim. So this branch rewrote 22 columns and left the
                # timestamp reading whenever the row was last touched by some other path.
                #
                # Narrow, but real: this branch fires only when two scans race on the same
                # `file_path`, since the ordinary rescan goes through `_update_track` and is a plain
                # ORM update. It matters because the timestamp is the cursor an incremental client
                # would page from — a row whose tags changed but whose `updated_at` did not is
                # invisible to a delta, and invisible in the silent direction.
                "updated_at": func.now(),
                "file_hash": insert_stmt.excluded.file_hash,
                "file_size": insert_stmt.excluded.file_size,
                "file_modified_at": insert_stmt.excluded.file_modified_at,
                "title": insert_stmt.excluded.title,
                "artist": insert_stmt.excluded.artist,
                "album": insert_stmt.excluded.album,
                "album_artist": insert_stmt.excluded.album_artist,
                "track_number": insert_stmt.excluded.track_number,
                "disc_number": insert_stmt.excluded.disc_number,
                "year": insert_stmt.excluded.year,
                "genre": insert_stmt.excluded.genre,
                "duration_seconds": insert_stmt.excluded.duration_seconds,
                "sample_rate": insert_stmt.excluded.sample_rate,
                "bit_depth": insert_stmt.excluded.bit_depth,
                "bitrate": insert_stmt.excluded.bitrate,
                "bitrate_mode": insert_stmt.excluded.bitrate_mode,
                "format": insert_stmt.excluded.format,
                "codec": insert_stmt.excluded.codec,
                "needs_transcode": insert_stmt.excluded.needs_transcode,
                "lyrics_language": insert_stmt.excluded.lyrics_language,
                "canonical_artist_id": insert_stmt.excluded.canonical_artist_id,
                "canonical_album_artist_id": insert_stmt.excluded.canonical_album_artist_id,
                "canonical_album_id": insert_stmt.excluded.canonical_album_id,
            },
        ).returning(Track)

        result = await self.db.execute(upsert_stmt)
        track = result.scalar_one()

        # Note: Analysis is queued by the caller after commit
        return track

    async def detect_compilation_albums(self) -> dict[str, int]:
        """Label compilation tracks that have no album artist "Various Artists" (ADR-0167).

        Which tracks form a compilation is decided by ``compilations.compilation_track_ids``:
        one record, not one title. The rule this replaced grouped by title across the whole
        library, so Portishead's *Third* became a compilation because Soft Machine also has a
        *Third*, and the two records became one album.

        The evidence is every active, titled track whose album artist is blank or already
        "Various Artists" (a compilation half-labelled by an earlier run still counts as one).
        Only a **blank** album artist is ever written; a value from a tag is never replaced.
        Returns dict with albums_detected and tracks_updated counts.
        """
        from sqlalchemy import update

        from app.services.compilations import CompilationEvidence, compilation_track_ids

        rows = (
            await self.db.execute(
                select(
                    Track.id,
                    Track.album,
                    Track.artist,
                    Track.file_path,
                    Track.disc_number,
                    Track.track_number,
                    Track.album_artist,
                ).where(
                    Track.album.isnot(None),
                    Track.album != "",
                    Track.status == TrackStatus.ACTIVE,
                    Track.album_artist.is_(None)
                    | (Track.album_artist == "")
                    | (Track.album_artist == VARIOUS_ARTISTS),
                )
            )
        ).all()

        evidence = [
            CompilationEvidence(
                id=row.id,
                album=row.album,
                artist=row.artist or "",
                folder=str(Path(row.file_path).parent),
                disc_number=row.disc_number,
                track_number=row.track_number,
            )
            for row in rows
        ]
        compilation_ids = compilation_track_ids(evidence)
        blank = {row.id: row.album for row in rows if not (row.album_artist or "").strip()}
        to_label = [tid for tid in compilation_ids if tid in blank]

        if not to_label:
            logger.info("No compilation albums detected")
            return {"albums_detected": 0, "tracks_updated": 0}

        albums = {blank[tid].strip().lower() for tid in to_label}
        logger.info(f"Detected {len(albums)} compilation albums: {sorted(albums)[:5]}...")

        tracks_updated = 0
        for start in range(0, len(to_label), 1000):
            chunk = to_label[start : start + 1000]
            result = await self.db.execute(
                update(Track)
                .where(
                    Track.id.in_(chunk),
                    Track.album_artist.is_(None) | (Track.album_artist == ""),
                )
                .values(album_artist=VARIOUS_ARTISTS)
            )
            tracks_updated += result.rowcount  # type: ignore[attr-defined]

        await self.db.commit()

        logger.info(
            f"Compilation detection complete: {len(albums)} albums, "
            f"{tracks_updated} tracks updated"
        )

        return {"albums_detected": len(albums), "tracks_updated": tracks_updated}

    async def _update_track(
        self,
        track: Track,
        file_hash: str,
        file_mtime: datetime,
        file_size: int | None = None,
        reset_analysis: bool = True,
    ) -> Track:
        """Update an existing track record.

        Args:
            track: Existing track to update
            file_hash: New file hash
            file_mtime: New file modification time
            reset_analysis: If True, reset analysis status to trigger re-analysis
        """
        loop = asyncio.get_event_loop()

        # Re-extract metadata (in thread pool)
        metadata = await loop.run_in_executor(
            _file_executor, _extract_metadata_sync, Path(track.file_path)
        )

        track.file_hash = file_hash
        track.file_size = file_size
        track.file_modified_at = file_mtime
        track.title = metadata.get("title")
        track.artist = metadata.get("artist")
        track.album = metadata.get("album")
        track.album_artist = metadata.get("album_artist")
        track.track_number = metadata.get("track_number")
        track.disc_number = metadata.get("disc_number")
        track.year = metadata.get("year")
        track.genre = metadata.get("genre")
        track.duration_seconds = metadata.get("duration_seconds")
        track.sample_rate = metadata.get("sample_rate")
        track.bit_depth = metadata.get("bit_depth")
        track.bitrate = metadata.get("bitrate")
        track.bitrate_mode = metadata.get("bitrate_mode")
        track.format = metadata.get("format")
        track.codec = metadata.get("codec")
        track.needs_transcode = metadata.get("needs_transcode", False)
        track.lyrics_language = metadata.get("lyrics_language")
        track.canonical_artist_id = await self._resolve_canonical_artist_id(
            metadata.get("artist"),
            metadata.get("musicbrainz_artist_id"),
        )
        track.canonical_album_artist_id = await self._resolve_canonical_artist_id(
            metadata.get("album_artist"),
            None,
        )
        # After both artists, because the album's alias key holds the canonical artist
        # *id* (ADR-0052). Resolved from the file's tags like the artists above, and
        # like them it is identity rather than a display field — which is why it comes
        # before the overrides below rather than after.
        track.canonical_album_id = await self._resolve_canonical_album_id(
            metadata.get("album"),
            album_artist_id=track.canonical_album_artist_id or track.canonical_artist_id,
            file_path=track.file_path,
            release_id=metadata.get("musicbrainz_album_id"),
            year=metadata.get("year"),
        )

        # **A correction made in Familiar wins over the file.**
        #
        # Everything above assigns straight from the file's tags, which is right for a field nobody
        # has touched and wrong for one somebody deliberately fixed. Re-tagging a file in another
        # app, re-encoding it, or replacing it changes its hash and brings us here — and until this
        # existed, that silently restored the old spelling with nothing to show it had happened.
        #
        # Applied last, after the canonical artist and album ids are resolved from the file, because
        # those resolve identity from the tag the file carries; the override then corrects the
        # display fields on top. A field with no override is untouched and still follows the file.
        #
        # The ordering has a consequence worth knowing: an album *renamed* in Familiar keeps its
        # `canonical_album_id` — the id came from the file's tag, which has not changed — so the
        # artwork stays put, which is the whole point of ADR-0052. What it does *not* do is move the
        # track to a different album because somebody edited the album field; that would need the
        # override to feed the resolver, and is deliberately not attempted here.
        restored = metadata_overrides.apply(track, track.metadata_overrides)
        if restored:
            logger.info(
                f"KEPT EDITS: {Path(track.file_path).name} — {', '.join(sorted(restored))}"
            )

        # Only reset analysis status if requested (when file content changed)
        if reset_analysis:
            track.analyzed_at = None
            track.analysis_error = None
            track.analysis_failed_at = None

        # Note: Analysis is queued by the caller after commit
        return track

