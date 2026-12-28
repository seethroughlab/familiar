"""Identical copies of one file: one track, which stays where it is.

On a real library 665 recordings had two or three identical copies, and every sync reported the
same 1,372 "relocations": the track followed each copy in turn and was set active each time.
"""

import os
import shutil
from pathlib import Path

import pytest
import pytest_asyncio
from sqlalchemy import delete, select

import app.services.scanner as scanner_module
from app.db.models import FileHash, Track, TrackStatus
from app.services.scanner import LibraryScanner
from tests.test_scanner import FIXTURES_DIR, clean_db  # noqa: F401

pytestmark = pytest.mark.asyncio(loop_scope="function")

SOURCE = FIXTURES_DIR / "electronic_short.mp3"


@pytest_asyncio.fixture
async def db(clean_db):  # noqa: F811
    await clean_db.execute(delete(FileHash))
    await clean_db.commit()
    yield clean_db
    await clean_db.execute(delete(FileHash))
    await clean_db.commit()


@pytest.fixture
def library(tmp_path):
    root = tmp_path / "music"
    for name in ("a", "b", "c"):
        (root / name).mkdir(parents=True)
        shutil.copy(SOURCE, root / name / f"{name}.mp3")
    return root


@pytest.fixture
def full_reads(monkeypatch):
    reads: list[str] = []
    real = scanner_module.compute_full_hash

    def counted(path):
        reads.append(str(path))
        return real(path)

    monkeypatch.setattr(scanner_module, "compute_full_hash", counted)
    return reads


async def _scan(db, root: Path, **kwargs):
    paths = kwargs.pop("library_paths", None)
    return await LibraryScanner(db, library_paths=paths).scan(root, **kwargs)


async def _track(db) -> Track:
    db.expire_all()
    return (await db.execute(select(Track))).scalar_one()


async def test_repeated_scans_leave_the_track_alone(db, library):
    first = await _scan(db, library)
    assert (first["pending_review"], first["duplicates"], first["relocated"]) == (1, 2, 0)
    track = await _track(db)
    path, updated = track.file_path, track.updated_at

    for _ in range(2):
        again = await _scan(db, library)
        assert (again["unchanged"], again["duplicates"], again["relocated"]) == (1, 2, 0)
        track = await _track(db)
        assert (track.file_path, track.updated_at) == (path, updated)


@pytest.mark.parametrize("name", ["a", "b", "c"])
async def test_the_track_stays_at_any_copy_whatever_the_order(db, library, name):
    await _scan(db, library)
    track = await _track(db)
    track.file_path = str(library / name / f"{name}.mp3")
    await db.commit()

    results = await _scan(db, library)
    assert (results["duplicates"], results["relocated"]) == (2, 0)
    assert (await _track(db)).file_path == str(library / name / f"{name}.mp3")


@pytest.mark.parametrize("status", [TrackStatus.SKIPPED, TrackStatus.PENDING_REVIEW])
async def test_a_copy_does_not_change_the_review_status(db, library, status):
    await _scan(db, library)
    track = await _track(db)
    track.status = status
    await db.commit()

    await _scan(db, library)
    assert (await _track(db)).status == status


@pytest.mark.parametrize("status", [TrackStatus.SKIPPED, TrackStatus.PENDING_REVIEW, TrackStatus.ACTIVE])
async def test_when_the_tracks_file_goes_it_moves_to_a_copy_and_keeps_its_status(db, library, status):
    await _scan(db, library)
    track = await _track(db)
    track_id, track.status = track.id, status
    old = Path(track.file_path)
    await db.commit()
    old.unlink()

    results = await _scan(db, library)
    assert (results["relocated"], results["duplicates"], results["marked_missing"]) == (1, 1, 0)
    track = await _track(db)
    assert track.id == track_id and track.status == status
    assert track.file_path != str(old) and Path(track.file_path).exists()


async def test_a_missing_track_comes_back_when_a_copy_appears(db, library):
    await _scan(db, library)
    track = await _track(db)
    track.status, track.review_info = TrackStatus.MISSING, None
    track.file_path = str(library / "gone" / "x.mp3")
    await db.commit()

    await _scan(db, library)
    assert (await _track(db)).status == TrackStatus.ACTIVE


async def test_copies_are_read_in_full_once(db, library, full_reads):
    await _scan(db, library)
    assert len(full_reads) == len(set(full_reads)) == 3
    full_reads.clear()

    await _scan(db, library)
    assert full_reads == []


async def test_a_copy_that_changes_is_read_again(db, library, full_reads):
    """Same size, same first and last 8 KB, different middle: only a full read can tell."""
    await _scan(db, library)
    kept = (await _track(db)).file_path
    copy = next(p for p in sorted(library.rglob("*.mp3")) if str(p) != kept)
    data = bytearray(copy.read_bytes())
    data[len(data) // 2] ^= 0xFF
    copy.write_bytes(data)
    os.utime(copy, (1_700_000_000, 1_700_000_000))
    full_reads.clear()

    results = await _scan(db, library)
    assert str(copy) in full_reads
    assert (results["pending_review"], results["duplicates"]) == (1, 1)


async def test_hashes_of_deleted_copies_are_forgotten(db, library):
    await _scan(db, library)
    kept = (await _track(db)).file_path
    copy = next(p for p in library.rglob("*.mp3") if str(p) != kept)
    copy.unlink()

    await _scan(db, library)
    remembered = set((await db.execute(select(FileHash.file_path))).scalars())
    assert str(copy) not in remembered and len(remembered) == 2


async def test_copies_in_two_library_folders_do_not_take_turns(db, tmp_path):
    roots = [tmp_path / "one", tmp_path / "two"]
    for root in roots:
        root.mkdir()
        shutil.copy(SOURCE, root / "song.mp3")
    for _ in range(2):
        relocated = 0
        for root in roots:
            relocated += (await _scan(db, root, library_paths=roots))["relocated"]
        assert relocated == 0
        assert (await _track(db)).file_path == str(roots[0] / "song.mp3")


async def test_a_scan_of_one_folder_does_not_take_the_track(db, library):
    """The watcher's scan (ADR-0142) lists only the changed folder, not where the track is."""
    await _scan(db, library)
    track = await _track(db)
    track.file_path = str(library / "a" / "a.mp3")
    await db.commit()

    results = await _scan(db, library, only=[library / "c"])
    assert (results["duplicates"], results["relocated"]) == (1, 0)
    assert (await _track(db)).file_path == str(library / "a" / "a.mp3")


async def test_a_track_whose_file_was_hidden_moves_to_the_visible_copy(db, library):
    """A hidden folder is not in the library (ADR-0155), though its files exist."""
    await _scan(db, library)
    hidden = library / ".trash"
    hidden.mkdir()
    shutil.copy(SOURCE, hidden / "a.mp3")
    track = await _track(db)
    track.file_path = str(hidden / "a.mp3")
    await db.commit()

    results = await _scan(db, library)
    assert (results["relocated"], results["marked_missing"]) == (1, 0)
    assert ".trash" not in (await _track(db)).file_path


async def test_an_unreadable_file_does_not_end_the_scan(db, library, monkeypatch):
    def refuse(path):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(scanner_module, "compute_full_hash", refuse)
    results = await _scan(db, library)
    assert (results["skipped_unreadable"], results["relocated"]) == (2, 0)
