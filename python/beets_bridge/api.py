"""Stateless JSON-string bridge API consumed by Chaquopy / Kotlin.

Every public function takes and returns plain Python/JSON-friendly values so
Kotlin can call it through Chaquopy without sharing Python objects across the
language boundary. Per-file failures are isolated into ``errors`` entries and
cancellation is honored before each file is touched.
"""

from __future__ import annotations

import importlib
import json
import os
import re
import shutil
import sys
import tempfile
import traceback
from collections.abc import Callable
from pathlib import Path
from typing import Any
from uuid import uuid4

from beets.library.exceptions import ReadError, WriteError
from loguru import logger
from mediafile import MediaFile
from mediafile.exceptions import MediaFileError

from beets_bridge.atomic_io import atomic_tag_file, embed_jpeg_cover
from beets_bridge.runtime import (
    bridge_log_path,
    init_runtime,
    open_ephemeral_library,
)

__all__ = [
    "apply_match",
    "find_matches",
    "get_bridge_log",
    "group_albums",
    "init_bridge",
    "inspect_folder",
    "run_self_test",
]

AUDIO_EXTENSIONS: frozenset[str] = frozenset(
    {".m4a", ".mp3", ".flac", ".ogg", ".opus", ".wav"}
)

_FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "silence.m4a"
_COVERART_URL = "https://coverartarchive.org/release/{mbid}/front-1200"
_MAX_CANDIDATES = 10

_ALBUM_TAG_FIELDS = (
    "album",
    "albumartist",
    "year",
    "month",
    "day",
    "mb_albumid",
    "mb_releasegroupid",
    "mb_albumartistid",
)
_TRACK_TAG_FIELDS = (
    "title",
    "artist",
    "track",
    "tracktotal",
    "disc",
    "disctotal",
    "mb_artistid",
    "mb_releasetrackid",
    "mb_trackid",
)
_WRITABLE_TAG_FIELDS = _ALBUM_TAG_FIELDS + _TRACK_TAG_FIELDS
_INT_TAG_FIELDS = frozenset(
    {"year", "month", "day", "track", "tracktotal", "disc", "disctotal"}
)
_PROTECTED_TAG_FIELDS = (
    "lyrics",
    "synced_lyrics",
    "isrc",
    "rg_track_gain",
    "rg_album_gain",
    "rg_track_peak",
    "rg_album_peak",
    "r128_track_gain",
    "r128_album_gain",
)

_CACHE_DIR: Path | None = None

_PER_FILE_ERRORS = (
    ReadError,
    WriteError,
    OSError,
    MediaFileError,
    RuntimeError,
    ValueError,
    TypeError,
    KeyError,
    AttributeError,
)


def init_bridge(cache_dir: str, user_agent: str = "BeetsAndroid/0.1") -> str:
    """Initialize the bridge cache/runtime once and remember ``cache_dir``."""
    global _CACHE_DIR
    try:
        cache_path = Path(str(cache_dir))
        cache_path.mkdir(parents=True, exist_ok=True)
        init_runtime(cache_path, str(user_agent))
    except Exception as exc:  # noqa: BLE001 - JSON boundary must not crash Chaquopy
        logger.opt(exception=exc).warning("init_bridge failed: {}", exc)
        return _dumps(
            {
                "ok": False,
                "error": _format_error(exc),
                "traceback": _format_traceback(exc),
            }
        )
    _CACHE_DIR = cache_path
    return _dumps({"ok": True})


def run_self_test(cache_dir: str) -> str:
    """Run on-device shim, assignment, CJK Levenshtein, and round-trip checks."""
    cache_path = Path(str(cache_dir))
    errors: list[str] = []
    tracebacks: list[str] = []
    try:
        cache_path.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        errors.append(f"cache_dir: {exc}")
        tracebacks.append(_format_traceback(exc))

    page_size = 0
    try:
        page_size = int(os.sysconf("SC_PAGE_SIZE"))
    except (AttributeError, OSError, ValueError) as exc:
        errors.append(f"page_size: {exc}")
        tracebacks.append(_format_traceback(exc))

    shims = {
        name: _module_file(name, errors, tracebacks)
        for name in ("numpy", "lap", "jellyfish", "yaml")
    }
    checks = {
        "assign_items": _check_assign_items(errors, tracebacks),
        "levenshtein_cjk": _check_levenshtein_cjk(errors, tracebacks),
        "atomic_m4a_roundtrip": _check_atomic_m4a_roundtrip(
            cache_path, errors, tracebacks
        ),
    }
    ok = bool(all(checks.values()) and all(shims.values()) and not errors)
    logger.info("run_self_test ok={} checks={} errors={}", ok, checks, len(errors))
    return _dumps(
        {
            "ok": ok,
            "python_version": sys.version,
            "page_size": page_size,
            "shims": shims,
            "checks": checks,
            "error": "; ".join(errors) if errors else None,
            "tracebacks": tracebacks,
            "diagnostics": {
                "cache_dir": str(cache_path),
                "log_path": str(bridge_log_path(cache_path)),
            },
        }
    )


def get_bridge_log(cache_dir: str, max_lines: int = 120) -> str:
    """Return a JSON tail of the persistent bridge JSONL log."""
    path = bridge_log_path(Path(str(cache_dir)))
    try:
        limit = max(1, min(int(max_lines), 500))
    except (TypeError, ValueError):
        limit = 120
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return _dumps({"path": str(path), "tail": "", "error": None})
    except OSError as exc:
        return _dumps(
            {
                "path": str(path),
                "tail": "",
                "error": _format_error(exc),
                "traceback": _format_traceback(exc),
            }
        )
    lines = text.splitlines()[-limit:]
    return _dumps({"path": str(path), "tail": "\n".join(lines), "error": None})


def inspect_folder(folder_path: str) -> str:
    """Read supported audio files under ``folder_path``, isolating errors."""
    folder = str(folder_path)
    paths, errors = _scan_audio_files(folder)
    files: list[dict[str, Any]] = []
    for path in paths:
        try:
            mf = MediaFile(Path(path))
            entry = {"path": path, **_serialize_file_tags(mf)}
        except _PER_FILE_ERRORS as exc:
            # Hostile/corrupt/permission-denied files must never abort siblings.
            logger.opt(exception=exc).warning(
                "inspect_folder skipped {}: {}", path, exc
            )
            errors.append(
                {
                    "path": path,
                    "error": _format_error(exc),
                    "traceback": _format_traceback(exc),
                }
            )
            continue
        files.append(entry)
    return _dumps({"folder": folder, "files": files, "errors": errors})


def group_albums(folder_path: str) -> str:
    """Group readable audio files by parent directory (album folder)."""
    inspection = json.loads(inspect_folder(folder_path))
    groups: dict[str, list[str]] = {}
    for entry in inspection["files"]:
        path = str(entry["path"])
        groups.setdefault(str(Path(path).parent), []).append(path)
    grouped = [
        {"dir": directory, "paths": sorted(paths)}
        for directory, paths in sorted(groups.items())
    ]
    return _dumps({"groups": grouped, "errors": inspection["errors"]})


_FILENAME_PATTERNS = (
    # 01 - Artist - Title
    re.compile(
        r"^(?P<track>\d+)\.?\s*-\s*(?P<artist>.+?)\s*-\s*"
        r"(?P<title>.+?)(?:\s*-\s*(?P<tag>.*))?$"
    ),
    # 01. Title / 01 - Title / 01_Title (numeric prefix wins over
    # "Artist - Title" so "01 - Thriller" stays a track/title pair).
    re.compile(r"^(?P<track>\d+)\.?[\s_-]+(?P<title>.+)$"),
    # Artist - Title
    re.compile(
        r"^(?P<artist>.+?)\s*-\s*(?P<title>.+?)(?:\s*-\s*(?P<tag>.*))?$"
    ),
    # Title by Artist
    re.compile(r"^(?P<title>.+?)\s+by\s+(?P<artist>.+)$", re.IGNORECASE),
    # Title only
    re.compile(r"^(?P<title>.+)$"),
)


def _clean_optional(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = str(value).strip()
    return cleaned or None


def _parse_filename_metadata(stem: str) -> dict[str, str] | None:
    for pattern in _FILENAME_PATTERNS:
        match = pattern.match(stem)
        if match:
            parsed: dict[str, str] = {}
            for key, value in match.groupdict().items():
                if value is None or not value.strip():
                    continue
                cleaned = value.strip()
                if key == "track":
                    cleaned = str(int(cleaned))
                parsed[key] = cleaned
            return parsed
    return None


def _fill_missing_metadata_from_filenames(items: list[Any]) -> None:
    """Fill only empty title/track/artist item fields from filenames."""
    for item in items:
        stem = Path(os.fsdecode(item.path)).stem
        parsed = _parse_filename_metadata(stem)
        if not parsed:
            continue
        if not str(item.title or "").strip() and parsed.get("title"):
            item.title = parsed["title"]
        if not str(item.artist or "").strip() and parsed.get("artist"):
            item.artist = parsed["artist"]
        if not getattr(item, "track", 0) and parsed.get("track"):
            try:
                item.track = int(parsed["track"])
            except ValueError:
                pass


def _album_hint_from_paths(paths: list[str]) -> str | None:
    """Derive an album name from the common parent folder of items."""
    parents = [Path(path).parent for path in paths if path]
    if not parents:
        return None
    try:
        common = Path(os.path.commonpath([str(parent) for parent in parents]))
    except ValueError:
        common = parents[0]
    name = common.name.strip()
    if not name:
        return None
    cleaned = re.sub(
        r"\s*[\(\[\{][^\)\]\}]*\b(?:19|20)\d{2}\b[^\)\]\}]*[\)\]\}]\s*$",
        "",
        name,
    ).strip()
    cleaned = re.sub(r"[\s._-]+(?:19|20)\d{2}\s*$", "", cleaned).strip()
    return cleaned or name


def _infer_artist_from_titles(autotag: Any, items: list[Any]) -> str | None:
    title_item = next(
        (item for item in items if str(item.title or "").strip()),
        None,
    )
    if title_item is None:
        return None
    try:
        source = autotag.Source.from_item(title_item)
        proposal = autotag.tag_item(
            source,
            search_artist=None,
            search_name=None,
            search_ids=[],
        )
    except Exception as exc:  # noqa: BLE001 - inference is best-effort
        logger.opt(exception=exc).warning(
            "find_matches artist inference failed for {}: {}",
            os.fsdecode(title_item.path),
            exc,
        )
        return None
    for match in list(getattr(proposal, "candidates", []) or []):
        info = getattr(match, "info", None)
        if info is None:
            continue
        artists = getattr(info, "artists", None)
        if artists:
            for artist in artists:
                if isinstance(artist, str) and artist.strip():
                    return artist.strip()
        artist = getattr(info, "artist", None)
        if isinstance(artist, str) and artist.strip():
            return artist.strip()
    return None


def _resolve_album_search_terms(
    autotag: Any,
    items: list[Any],
    source: Any,
    *,
    artist: str | None,
    album: str | None,
    search_ids: list[str],
) -> tuple[str | None, str | None]:
    explicit_artist = _clean_optional(artist)
    explicit_album = _clean_optional(album)
    if search_ids:
        return explicit_artist, explicit_album
    search_artist = explicit_artist or _clean_optional(
        getattr(source, "artist", None)
    )
    search_name = explicit_album or _clean_optional(
        getattr(source, "name", None)
    )
    if not search_artist:
        search_artist = _infer_artist_from_titles(autotag, items)
    if not search_name:
        search_name = _album_hint_from_paths(
            [os.fsdecode(item.path) for item in items]
        )
    return search_artist, search_name


def find_matches(
    paths: list[str],
    search_id: str | None = None,
    artist: str | None = None,
    album: str | None = None,
    singleton: bool = False,
) -> str:
    """Query beets autotagging and return payload-compatible candidates."""
    path_list = _coerce_paths(paths)
    try:
        from beets import autotag
        from beets.library import Item

        read_errors: list[str] = []
        read_tracebacks: list[str] = []
        items = []
        for path in path_list:
            try:
                items.append(Item.from_path(path))
            except (ReadError, WriteError, OSError, MediaFileError) as exc:
                read_errors.append(f"{path}: {_format_error(exc)}")
                read_tracebacks.append(_format_traceback(exc))
                logger.opt(exception=exc).warning(
                    "find_matches skipped unreadable {}: {}", path, exc
                )
        if not items:
            message = (
                "; ".join(read_errors)
                if read_errors
                else "no readable audio files"
            )
            return _dumps(
                {
                    "candidates": [],
                    "error": message,
                    "traceback": (
                        "\n\n".join(read_tracebacks)
                        if read_tracebacks
                        else None
                    ),
                    "tracebacks": read_tracebacks,
                }
            )

        _fill_missing_metadata_from_filenames(items)

        search_ids = [search_id] if search_id else []
        cache_dir = _effective_cache_dir()
        with open_ephemeral_library(cache_dir):
            if singleton:
                source = autotag.Source.from_item(items[0])
                proposal = autotag.tag_item(
                    source,
                    search_artist=artist,
                    search_name=album,
                    search_ids=search_ids,
                )
            else:
                source = autotag.Source.from_items(items)
                search_artist, search_name = _resolve_album_search_terms(
                    autotag,
                    items,
                    source,
                    artist=artist,
                    album=album,
                    search_ids=search_ids,
                )
                logger.info(
                    "find_matches album terms artist={!r} album={!r} "
                    "search_ids={} items={}",
                    search_artist,
                    search_name,
                    search_ids,
                    len(items),
                )
                proposal = autotag.tag_album(
                    source,
                    search_artist=search_artist,
                    search_name=search_name,
                    search_ids=search_ids,
                )
        matches = list(getattr(proposal, "candidates", []) or [])
        candidates = [_serialize_match(match) for match in matches[:_MAX_CANDIDATES]]
        error = "; ".join(read_errors) if read_errors else None
        return _dumps(
            {
                "candidates": candidates,
                "error": error,
                "traceback": (
                    "\n\n".join(read_tracebacks) if read_tracebacks else None
                ),
                "tracebacks": read_tracebacks,
            }
        )
    except Exception as exc:  # noqa: BLE001 - return JSON error instead of crashing
        logger.opt(exception=exc).warning("find_matches failed: {}", exc)
        return _dumps(
            {
                "candidates": [],
                "error": _format_error(exc),
                "traceback": _format_traceback(exc),
            }
        )


def apply_match(
    paths: list[str],
    match_payload_json: str,
    cover_jpeg_bytes: bytes | None = None,
    overwrite_cover: bool = False,
    progress_cb: Callable[[int, int, str], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
) -> str:
    """Apply a candidate payload to each mapped path via atomic writes."""
    path_list = _coerce_paths(paths)
    result: dict[str, Any] = {
        "tagged": [],
        "skipped": [],
        "errors": [],
        "cancelled": False,
    }

    try:
        payload = _parse_payload(match_payload_json)
    except (TypeError, ValueError) as exc:
        result["skipped"] = list(path_list)
        result["errors"].append(
            {
                "path": "",
                "error": f"invalid match payload JSON: {exc}",
                "traceback": _format_traceback(exc),
            }
        )
        return _dumps(result)

    tracks = payload.get("tracks")
    track_lookup = _build_track_lookup(tracks if isinstance(tracks, dict) else {})
    cover_bytes = bytes(cover_jpeg_bytes) if cover_jpeg_bytes else None
    cache_dir = _effective_cache_dir()
    try:
        cache_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        logger.opt(exception=exc).warning("apply_match cache_dir error: {}", exc)

    logger.info(
        "apply_match start count={} cache_dir={} cover={} overwrite_cover={}",
        len(path_list),
        cache_dir,
        cover_bytes is not None,
        bool(overwrite_cover),
    )
    total = len(path_list)
    for processed, path_str in enumerate(path_list, start=1):
        if _cancel_requested(cancel_check):
            result["cancelled"] = True
            break

        track = track_lookup.get(path_str)
        if track is None:
            track = track_lookup.get(os.path.abspath(path_str))
        if track is None:
            result["skipped"].append(path_str)
        else:
            try:
                mutator = _make_mutator(
                    payload,
                    track,
                    cover_bytes,
                    bool(overwrite_cover),
                )
                atomic_tag_file(Path(path_str), cache_dir, mutator)
            except _PER_FILE_ERRORS as exc:
                # Bound per-file isolation so one odd file never aborts siblings.
                logger.opt(exception=exc).warning(
                    "apply_match failed for {}: {}", path_str, exc
                )
                result["errors"].append(
                    {
                        "path": path_str,
                        "error": _format_error(exc),
                        "traceback": _format_traceback(exc),
                    }
                )
            else:
                result["tagged"].append(path_str)
                logger.info("apply_match tagged {}", path_str)

        _notify_progress(progress_cb, processed, total, path_str)

    logger.info(
        "apply_match done tagged={} skipped={} errors={} cancelled={}",
        len(result["tagged"]),
        len(result["skipped"]),
        len(result["errors"]),
        result["cancelled"],
    )
    return _dumps(result)


# ---------------------------------------------------------------------------
# Self-test helpers


def _module_file(
    name: str, errors: list[str], tracebacks: list[str]
) -> str:
    try:
        module = importlib.import_module(name)
    except Exception as exc:  # noqa: BLE001 - self-test reports any import failure
        errors.append(f"import {name}: {exc}")
        tracebacks.append(_format_traceback(exc))
        logger.opt(exception=exc).warning(
            "self-test import {} failed: {}", name, exc
        )
        return ""
    return str(getattr(module, "__file__", "") or "")


def _run_self_test_check(
    name: str,
    errors: list[str],
    check: Callable[[], bool],
    tracebacks: list[str] | None = None,
) -> bool:
    try:
        return bool(check())
    except Exception as exc:  # noqa: BLE001 - self-test reports broken shims
        errors.append(f"{name}: {exc}")
        if tracebacks is not None:
            tracebacks.append(_format_traceback(exc))
        logger.opt(exception=exc).warning("self-test {} failed: {}", name, exc)
        return False


def _check_assign_items(errors: list[str], tracebacks: list[str]) -> bool:
    def check() -> bool:
        lap = importlib.import_module("lap")
        _, row_to_col, col_to_row = lap.lapjv(
            [[0.1, 0.9], [0.9, 0.1]], extend_cost=True
        )
        return list(row_to_col) == [0, 1] and list(col_to_row) == [0, 1]

    return _run_self_test_check("assign_items", errors, check, tracebacks)


def _check_levenshtein_cjk(errors: list[str], tracebacks: list[str]) -> bool:
    def check() -> bool:
        jellyfish = importlib.import_module("jellyfish")
        distance = jellyfish.levenshtein_distance(
            "悲しみがとまらない", "悲しみが止まらない"
        )
        return int(distance) == 1

    return _run_self_test_check(
        "levenshtein_cjk", errors, check, tracebacks
    )


def _check_atomic_m4a_roundtrip(
    cache_path: Path, errors: list[str], tracebacks: list[str]
) -> bool:
    target = cache_path / f"selftest-{uuid4().hex}.m4a"

    def check() -> bool:
        if not _FIXTURE_PATH.is_file():
            raise FileNotFoundError(f"missing fixture: {_FIXTURE_PATH}")
        cache_path.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(_FIXTURE_PATH, target)

        def mutator(work_copy: Path) -> None:
            mf = MediaFile(work_copy)
            mf.title = "Beets Self Test"
            mf.mb_trackid = "00000000-0000-0000-0000-000000000001"
            mf.save()

        atomic_tag_file(target, cache_path, mutator)
        tagged = MediaFile(target)
        return (
            tagged.title == "Beets Self Test"
            and tagged.mb_trackid == "00000000-0000-0000-0000-000000000001"
        )

    try:
        return _run_self_test_check(
            "atomic_m4a_roundtrip", errors, check, tracebacks
        )
    finally:
        try:
            target.unlink(missing_ok=True)
        except OSError:
            pass


# ---------------------------------------------------------------------------
# Filesystem / inspection helpers


def _scan_audio_files(
    folder_path: str,
) -> tuple[list[str], list[dict[str, str]]]:
    paths: list[str] = []
    errors: list[dict[str, str]] = []
    root = Path(folder_path)
    if not root.is_dir():
        errors.append({"path": str(folder_path), "error": "not a directory"})
        return paths, errors

    def on_error(exc: OSError) -> None:
        failed = exc.filename or folder_path
        errors.append(
            {
                "path": os.path.abspath(str(failed)),
                "error": str(exc),
                "traceback": _format_traceback(exc),
            }
        )

    for dirpath, dirnames, filenames in os.walk(
        folder_path, onerror=on_error, followlinks=False
    ):
        dirnames.sort()
        for name in sorted(filenames):
            candidate = Path(dirpath) / name
            if candidate.suffix.lower() not in AUDIO_EXTENSIONS:
                continue
            if not candidate.is_file():
                continue
            paths.append(os.path.abspath(str(candidate)))
    paths.sort()
    return paths, errors


def _serialize_file_tags(mf: MediaFile) -> dict[str, Any]:
    return {
        "title": _text(mf.title),
        "artist": _text(mf.artist),
        "album": _text(mf.album),
        "albumartist": _text(mf.albumartist),
        "year": _as_int(mf.year),
        "month": _as_int(mf.month),
        "day": _as_int(mf.day),
        "track": _as_int(mf.track),
        "tracktotal": _as_int(mf.tracktotal),
        "disc": _as_int(mf.disc),
        "disctotal": _as_int(mf.disctotal),
        "genre": _text(mf.genre),
        "length": float(mf.length or 0.0),
        "bitrate": _as_int(mf.bitrate),
        "format": _text(mf.format),
        "mb_albumid": _text(mf.mb_albumid),
        "mb_releasegroupid": _text(mf.mb_releasegroupid),
        "mb_albumartistid": _text(mf.mb_albumartistid),
        "mb_artistid": _text(mf.mb_artistid),
        "mb_releasetrackid": _text(mf.mb_releasetrackid),
        "mb_trackid": _text(mf.mb_trackid),
    }


# ---------------------------------------------------------------------------
# Candidate serialization helpers


def _serialize_match(match: Any) -> dict[str, Any]:
    info = getattr(match, "info", None)
    if info is None:
        raise ValueError("candidate is missing info")
    if isinstance(getattr(match, "mapping", None), dict):
        return _serialize_album_candidate(match, info)
    return _serialize_track_candidate(match, info)


def _serialize_album_candidate(match: Any, info: Any) -> dict[str, Any]:
    data = _item_data(info)
    album = _info_text(info, data, "album")
    albumartist = _info_text(info, data, "albumartist", "artist")
    artist = _info_text(info, data, "artist") or albumartist
    mb_albumid = _info_text(info, data, "mb_albumid", "album_id")
    mb_releasegroupid = _info_text(
        info, data, "mb_releasegroupid", "releasegroup_id"
    )
    mb_albumartistid = _info_text(info, data, "mb_albumartistid", "artist_id")
    track_count = _track_count(info)

    tracks: dict[str, dict[str, Any]] = {}
    for item, track_info in (getattr(match, "mapping", None) or {}).items():
        path = _item_path(item)
        merged = _merged_track_data(info, track_info, track_count)
        tracks[path] = _serialize_track_info(track_info, merged)

    extra_tracks = [
        _serialize_track_info(
            track_info,
            _merged_track_data(info, track_info, track_count),
        )
        for track_info in (getattr(match, "extra_tracks", None) or [])
    ]
    extra_items = [
        _item_path(item)
        for item in (getattr(match, "extra_items", None) or [])
    ]

    return {
        "album": album,
        "albumartist": albumartist,
        "artist": artist,
        "year": _info_int(info, data, "year"),
        "month": _info_int(info, data, "month"),
        "day": _info_int(info, data, "day"),
        "mb_albumid": mb_albumid,
        "mb_releasegroupid": mb_releasegroupid,
        "mb_albumartistid": mb_albumartistid,
        "cover_url": _cover_url(mb_albumid),
        "data_source": _info_text(info, data, "data_source"),
        "distance": _match_distance(match),
        "tracks": tracks,
        "extra_items": extra_items,
        "extra_tracks": extra_tracks,
    }


def _serialize_track_candidate(match: Any, info: Any) -> dict[str, Any]:
    data = _item_data(info)
    item = getattr(match, "item", None)
    tracks: dict[str, dict[str, Any]] = {}
    if item is not None:
        tracks[_item_path(item)] = _serialize_track_info(info, data)
    mb_albumid = _info_text(info, data, "mb_albumid", "album_id")
    mb_releasegroupid = _info_text(
        info, data, "mb_releasegroupid", "releasegroup_id"
    )
    mb_albumartistid = _info_text(
        info,
        data,
        "mb_albumartistid",
        "artist_id",
        "mb_artistid",
        "albumartist_id",
    )
    return {
        "album": _info_text(info, data, "album"),
        "albumartist": _info_text(info, data, "albumartist"),
        "artist": _info_text(info, data, "artist"),
        "year": _info_int(info, data, "year"),
        "month": _info_int(info, data, "month"),
        "day": _info_int(info, data, "day"),
        "mb_albumid": mb_albumid,
        "mb_releasegroupid": mb_releasegroupid,
        "mb_albumartistid": mb_albumartistid,
        "cover_url": _cover_url(mb_albumid),
        "data_source": _info_text(info, data, "data_source"),
        "distance": _match_distance(match),
        "tracks": tracks,
        "extra_items": [],
        "extra_tracks": [],
    }


def _serialize_track_info(
    track_info: Any, data: dict[str, Any]
) -> dict[str, Any]:
    return {
        "title": _info_text(track_info, data, "title"),
        "artist": _info_text(track_info, data, "artist"),
        "track": _info_int(track_info, data, "track", "index"),
        "tracktotal": _info_int(
            track_info, data, "tracktotal", "medium_total"
        ),
        "disc": _info_int(track_info, data, "disc", "medium"),
        "disctotal": _info_int(track_info, data, "disctotal"),
        "mb_artistid": _info_text(track_info, data, "mb_artistid", "artist_id"),
        "mb_releasetrackid": _info_text(
            track_info,
            data,
            "mb_releasetrackid",
            "release_track_id",
            "track_id",
        ),
        "mb_trackid": _info_text(track_info, data, "mb_trackid", "track_id"),
    }


def _item_data(info: Any) -> dict[str, Any]:
    data = getattr(info, "item_data", {})
    return data if isinstance(data, dict) else {}


def _info_value(info: Any, data: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        value = data.get(key)
        if _present(value):
            return value
    for key in keys:
        value = getattr(info, key, None)
        if _present(value):
            return value
    return None


def _info_text(info: Any, data: dict[str, Any], *keys: str) -> str:
    value = _info_value(info, data, *keys)
    return "" if value is None else str(value)


def _info_int(info: Any, data: dict[str, Any], *keys: str) -> int:
    return _as_int(_info_value(info, data, *keys))


def _present(value: Any) -> bool:
    return value is not None and value != ""


def _merged_track_data(
    info: Any, track_info: Any, track_count: int
) -> dict[str, Any]:
    merge = getattr(track_info, "merge_with_album", None)
    if callable(merge):
        try:
            merged = merge(info)
        except (AttributeError, KeyError, TypeError, ValueError):
            merged = None
        if isinstance(merged, dict):
            return merged
    data = dict(_item_data(track_info))
    if track_count and not data.get("tracktotal"):
        data["tracktotal"] = track_count
    return data


def _track_count(info: Any) -> int:
    tracks = getattr(info, "tracks", None) or []
    try:
        return len(tracks)
    except TypeError:
        return 0


def _match_distance(match: Any) -> float:
    try:
        return round(float(getattr(match, "distance", 0.0)), 6)
    except (TypeError, ValueError):
        return 0.0


def _cover_url(mb_albumid: str) -> str:
    if not mb_albumid:
        return ""
    return _COVERART_URL.format(mbid=mb_albumid)


def _item_path(item: Any) -> str:
    raw = getattr(item, "path", "")
    if isinstance(raw, (bytes, bytearray)):
        text = os.fsdecode(bytes(raw))
    else:
        text = str(raw)
    return os.path.abspath(text)


# ---------------------------------------------------------------------------
# Apply helpers


def _parse_payload(match_payload_json: str) -> dict[str, Any]:
    if isinstance(match_payload_json, (bytes, bytearray)):
        text = bytes(match_payload_json).decode("utf-8")
    else:
        text = str(match_payload_json)
    payload = json.loads(text)
    if not isinstance(payload, dict):
        raise TypeError("match payload must be a JSON object")
    nested = payload.get("payload")
    if isinstance(nested, dict):
        payload = nested
    return payload


def _build_track_lookup(
    tracks: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    lookup: dict[str, dict[str, Any]] = {}
    for raw_key, raw_track in tracks.items():
        if not isinstance(raw_track, dict):
            continue
        key = str(raw_key)
        lookup[key] = raw_track
        lookup.setdefault(os.path.abspath(key), raw_track)
    return lookup


def _build_tag_updates(
    payload: dict[str, Any], track: dict[str, Any]
) -> dict[str, Any]:
    updates: dict[str, Any] = {}
    for field in _WRITABLE_TAG_FIELDS:
        value = track.get(field)
        if value is None or value == "":
            value = payload.get(field)
        if value is None:
            continue
        if field in _INT_TAG_FIELDS:
            int_value = _as_int(value)
            if not int_value:
                continue
            updates[field] = int_value
        else:
            text = value if isinstance(value, str) else str(value)
            if not text:
                continue
            updates[field] = text
    return updates


def _make_mutator(
    payload: dict[str, Any],
    track: dict[str, Any],
    cover_bytes: bytes | None,
    overwrite_cover: bool,
) -> Callable[[Path], None]:
    updates = _build_tag_updates(payload, track)

    def mutator(work_copy: Path) -> None:
        mf = MediaFile(work_copy)
        protected = _capture_protected_tags(mf)
        for field, value in updates.items():
            setattr(mf, field, value)
        mf.save()
        if cover_bytes is not None:
            embed_jpeg_cover(
                work_copy, cover_bytes, if_empty=not overwrite_cover
            )
        post_save = MediaFile(work_copy)
        _verify_protected_tags(protected, post_save)

    return mutator


def _capture_protected_tags(mf: MediaFile) -> dict[str, Any]:
    captured: dict[str, Any] = {}
    for field in _PROTECTED_TAG_FIELDS:
        try:
            value = getattr(mf, field)
        except (AttributeError, TypeError, ValueError):
            continue
        if _has_protected_value(value):
            captured[field] = value
    return captured


def _verify_protected_tags(captured: dict[str, Any], mf: MediaFile) -> None:
    for field, before in captured.items():
        try:
            after = getattr(mf, field)
        except (AttributeError, TypeError, ValueError):
            after = None
        if after != before:
            raise RuntimeError(
                f"protected tag changed during tagging: {field}"
            )


def _has_protected_value(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value)
    if isinstance(value, (list, tuple, dict, set)):
        return bool(value)
    return True


def _cancel_requested(cancel_check: Any) -> bool:
    if cancel_check is None:
        return False
    if callable(cancel_check):
        fn = cancel_check
    else:
        fn = getattr(cancel_check, "isCancelled", None) or getattr(
            cancel_check, "is_cancelled", None
        )
    if fn is None:
        return False
    return bool(fn())


def _notify_progress(
    progress_cb: Any, done: int, total: int, path: str
) -> None:
    if progress_cb is None:
        return
    if callable(progress_cb):
        fn = progress_cb
    else:
        fn = getattr(progress_cb, "onProgress", None) or getattr(
            progress_cb, "on_progress", None
        )
    if fn is not None:
        fn(done, total, path)


# ---------------------------------------------------------------------------
# Small coercion / JSON helpers


def _effective_cache_dir() -> Path:
    if _CACHE_DIR is not None:
        return _CACHE_DIR
    return Path(tempfile.gettempdir()) / "beets_bridge_cache"


def _coerce_paths(paths: Any) -> list[str]:
    if paths is None:
        return []
    if isinstance(paths, (str, bytes, bytearray, os.PathLike)):
        return [_coerce_path(paths)]
    return [_coerce_path(path) for path in paths]


def _coerce_path(value: Any) -> str:
    if isinstance(value, (bytes, bytearray)):
        return os.fsdecode(bytes(value))
    return str(value)


def _text(value: Any) -> str:
    return "" if value is None else str(value)


def _as_int(value: Any, default: int = 0) -> int:
    if value is None or value == "":
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        try:
            return int(float(value))
        except (TypeError, ValueError):
            return default


def _format_error(exc: BaseException) -> str:
    return f"{type(exc).__name__}: {exc}"


def _format_traceback(exc: BaseException) -> str:
    return "".join(
        traceback.format_exception(type(exc), exc, exc.__traceback__)
    ).rstrip()


def _dumps(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False)
