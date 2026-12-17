"""Tests pinning Review Focus #1 (same-FS atomic tagging) and #2 (FLAC art clear)."""

import errno
import os
import shutil
import stat
import subprocess
from pathlib import Path

import mutagen.flac
import pytest
from beets_bridge.atomic_io import atomic_tag_file, clear_artwork, embed_jpeg_cover
from mediafile import MediaFile


def _make_audio(path: Path, codec: str) -> Path:
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=44100:duration=0.5",
            "-c:a",
            codec,
            str(path),
        ],
        check=True,
    )
    return path


def _make_jpeg(path: Path, color: str) -> Path:
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            f"color={color}:s=16x16",
            "-frames:v",
            "1",
            str(path),
        ],
        check=True,
    )
    return path


def test_atomic_tag_file_preserves_original_on_mutator_failure_and_cleans_tmp(
    tmp_path: Path,
) -> None:
    music_dir = tmp_path / "music"
    cache_dir = tmp_path / "cache"
    music_dir.mkdir()
    cache_dir.mkdir()
    target = _make_audio(music_dir / "track.flac", "flac")
    before = target.read_bytes()

    def failing_mutator(work_copy: Path) -> None:
        work_copy.write_bytes(b"corrupted-partial")
        raise RuntimeError("simulated crash")

    with pytest.raises(RuntimeError, match="simulated crash"):
        atomic_tag_file(target, cache_dir, failing_mutator)

    assert target.read_bytes() == before
    assert list(music_dir.glob("*.tmp")) == []
    assert list(cache_dir.iterdir()) == []


def test_atomic_tag_file_success_swaps_in_mutated_copy(tmp_path: Path) -> None:
    music_dir = tmp_path / "music"
    cache_dir = tmp_path / "cache"
    music_dir.mkdir()
    cache_dir.mkdir()
    target = _make_audio(music_dir / "track.mp3", "libmp3lame")
    before = target.read_bytes()
    mutated_seen: list[Path] = []

    def mutator(work_copy: Path) -> None:
        mutated_seen.append(work_copy)
        mf = MediaFile(work_copy)
        mf.title = "tagged-in-cache"
        mf.save()

    atomic_tag_file(target, cache_dir, mutator)

    # Mutator ran on a cache copy, never on the original target.
    assert len(mutated_seen) == 1
    assert mutated_seen[0].parent == cache_dir
    assert mutated_seen[0] != target
    assert mutated_seen[0].suffix == target.suffix
    # Target now carries the mutation, still a valid audio file.
    assert MediaFile(target).title == "tagged-in-cache"
    assert target.read_bytes() != before
    # No temp leftovers in either directory.
    assert list(music_dir.glob("*.tmp")) == []
    assert list(cache_dir.iterdir()) == []


def test_atomic_tag_file_propagates_streaming_oserror_and_cleans_tmp(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    music_dir = tmp_path / "music"
    cache_dir = tmp_path / "cache"
    music_dir.mkdir()
    cache_dir.mkdir()
    target = _make_audio(music_dir / "track.flac", "flac")
    before = target.read_bytes()

    def failing_copyfileobj(
        src: object, dst: object, *args: object, **kwargs: object
    ) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(shutil, "copyfileobj", failing_copyfileobj)

    with pytest.raises(OSError, match="No space left on device") as exc_info:
        atomic_tag_file(target, cache_dir, lambda _: None)

    assert exc_info.value.errno == errno.ENOSPC
    assert target.read_bytes() == before
    assert list(music_dir.glob("*.tmp")) == []
    assert list(cache_dir.iterdir()) == []


def test_atomic_tag_file_survives_copy2_metadata_permission_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Android app-cache FS rejects copy2's copystat metadata copy (EACCES)."""
    music_dir = tmp_path / "music"
    cache_dir = tmp_path / "cache"
    music_dir.mkdir()
    cache_dir.mkdir()
    target = _make_audio(music_dir / "track.mp3", "libmp3lame")
    target.chmod(0o664)

    def deny_copystat(*args: object, **kwargs: object) -> None:
        raise PermissionError(errno.EACCES, "Permission denied", str(cache_dir))

    monkeypatch.setattr(shutil, "copystat", deny_copystat)

    def mutator(work_copy: Path) -> None:
        mf = MediaFile(work_copy)
        mf.title = "copy2-metadata-tolerated"
        mf.save()

    atomic_tag_file(target, cache_dir, mutator)

    assert MediaFile(target).title == "copy2-metadata-tolerated"
    assert stat.S_IMODE(target.stat().st_mode) == 0o664
    assert list(music_dir.glob("*.tmp")) == []
    assert list(cache_dir.iterdir()) == []


@pytest.mark.parametrize("mode", [0o664, 0o640, 0o444])
def test_atomic_tag_file_preserves_target_mode(
    tmp_path: Path, mode: int
) -> None:
    music_dir = tmp_path / "music"
    cache_dir = tmp_path / "cache"
    music_dir.mkdir()
    cache_dir.mkdir()
    target = _make_audio(music_dir / "track.flac", "flac")
    target.chmod(mode)

    def mutator(work_copy: Path) -> None:
        mf = MediaFile(work_copy)
        mf.title = "mode-preserved"
        mf.save()

    atomic_tag_file(target, cache_dir, mutator)

    assert stat.S_IMODE(target.stat().st_mode) == mode
    assert MediaFile(target).title == "mode-preserved"
    assert list(music_dir.glob("*.tmp")) == []
    assert list(cache_dir.iterdir()) == []


def test_atomic_tag_file_tolerates_fchmod_failure_with_0600_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    music_dir = tmp_path / "music"
    cache_dir = tmp_path / "cache"
    music_dir.mkdir()
    cache_dir.mkdir()
    target = _make_audio(music_dir / "track.flac", "flac")
    target.chmod(0o664)
    fchmod_modes: list[int] = []

    def deny_fchmod(fd: int, mode: int) -> None:
        fchmod_modes.append(mode)
        raise OSError(errno.EPERM, "Operation not permitted")

    monkeypatch.setattr(os, "fchmod", deny_fchmod)

    def mutator(work_copy: Path) -> None:
        mf = MediaFile(work_copy)
        mf.title = "fchmod-tolerated"
        mf.save()

    atomic_tag_file(target, cache_dir, mutator)

    assert fchmod_modes == [0o664]
    assert stat.S_IMODE(target.stat().st_mode) == 0o600
    assert MediaFile(target).title == "fchmod-tolerated"
    assert list(music_dir.glob("*.tmp")) == []
    assert list(cache_dir.iterdir()) == []


def test_atomic_tag_file_falls_back_to_0600_when_target_stat_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    music_dir = tmp_path / "music"
    cache_dir = tmp_path / "cache"
    music_dir.mkdir()
    cache_dir.mkdir()
    target = _make_audio(music_dir / "track.flac", "flac")
    real_stat = Path.stat

    def fail_target_stat(self: Path, *args: object, **kwargs: object):
        if self == target:
            raise OSError(errno.ESTALE, "Stale file handle")
        return real_stat(self, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", fail_target_stat)

    def mutator(work_copy: Path) -> None:
        mf = MediaFile(work_copy)
        mf.title = "stat-fallback"
        mf.save()

    atomic_tag_file(target, cache_dir, mutator)

    assert stat.S_IMODE(os.stat(target).st_mode) == 0o600
    assert list(music_dir.glob("*.tmp")) == []
    assert list(cache_dir.iterdir()) == []


def test_embed_jpeg_cover_if_empty_and_flac_clear_artwork(tmp_path: Path) -> None:
    target = _make_audio(tmp_path / "track.flac", "flac")
    jpg1 = _make_jpeg(tmp_path / "c1.jpg", "red")
    jpg2 = _make_jpeg(tmp_path / "c2.jpg", "blue")

    assert embed_jpeg_cover(target, jpg1.read_bytes(), if_empty=True) is True
    assert embed_jpeg_cover(target, jpg2.read_bytes(), if_empty=True) is False
    assert MediaFile(target).art == jpg1.read_bytes()

    clear_artwork(target)
    assert MediaFile(target).art is None
    assert len(mutagen.flac.FLAC(target).pictures) == 0


def test_embed_jpeg_cover_overwrite_when_not_if_empty(tmp_path: Path) -> None:
    target = _make_audio(tmp_path / "track.flac", "flac")
    jpg1 = _make_jpeg(tmp_path / "c1.jpg", "red")
    jpg2 = _make_jpeg(tmp_path / "c2.jpg", "blue")

    assert embed_jpeg_cover(target, jpg1.read_bytes(), if_empty=False) is True
    assert embed_jpeg_cover(target, jpg2.read_bytes(), if_empty=False) is True
    assert MediaFile(target).art == jpg2.read_bytes()
