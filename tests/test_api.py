"""Tests pinning Review Focus #3 (hostile files, cancellation) and #4 (preservation)."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

import mutagen.mp4
import pytest
from beets import autotag
from beets.autotag import (
    AlbumInfo,
    AlbumMatch,
    Distance,
    Proposal,
    Recommendation,
    TrackInfo,
    TrackMatch,
)
from beets_bridge import api, runtime
from mediafile import MediaFile


@pytest.fixture(autouse=True)
def _reset_bridge_cache(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(api, "_CACHE_DIR", None)
    monkeypatch.setattr(runtime, "_INITIALIZED", False)


def _make_m4a(path: Path, title: str, artist: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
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
            "sine=frequency=440:sample_rate=44100:duration=1",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            str(path),
        ],
        check=True,
    )
    mf = MediaFile(path)
    mf.title = title
    mf.artist = artist
    mf.lyrics = "[00:22.11] 飛び散る 恋のつぶては"
    mf.isrc = "JPFL08510330"
    mf.save()
    return path


def _make_tagless_m4a(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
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
            "sine=frequency=440:sample_rate=44100:duration=1",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            str(path),
        ],
        check=True,
    )
    return path


def _make_jpeg_bytes(tmp_path: Path, name: str = "cover.jpg", color: str = "red") -> bytes:
    path = tmp_path / name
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
    return path.read_bytes()


def _single_track_payload(path: Path) -> dict[str, Any]:
    return {
        "album": "16 BEAT",
        "albumartist": "杏里",
        "artist": "杏里",
        "year": 1985,
        "month": 4,
        "day": 21,
        "mb_albumid": "906da9bc-af48-464b-be5e-c0efc91fa262",
        "mb_releasegroupid": "fdb3d107-472a-48d3-b0a3-e5c27cc8f83f",
        "mb_albumartistid": "2e178faf-fbe6-44b3-8339-1b13e8ecc754",
        "tracks": {
            str(path): {
                "title": "16 BEAT",
                "artist": "杏里",
                "track": 1,
                "tracktotal": 2,
                "disc": 1,
                "disctotal": 1,
                "mb_artistid": "2e178faf-fbe6-44b3-8339-1b13e8ecc754",
                "mb_releasetrackid": "4e8bc01a-61eb-32fd-b04c-7ee0c873fee0",
                "mb_trackid": "58828846-77e9-43d4-9f65-7cdf299f25ba",
            }
        },
    }


def test_init_bridge_creates_cache_dir_and_returns_ok(tmp_path: Path) -> None:
    cache = tmp_path / "cache"
    res = json.loads(api.init_bridge(str(cache), user_agent="BeetsAndroidTest/0.1"))
    assert res == {"ok": True}
    assert cache.is_dir()


def test_run_self_test_reports_ok_and_pure_python_shims(tmp_path: Path) -> None:
    api.init_bridge(str(tmp_path / "cache"))
    res = json.loads(api.run_self_test(str(tmp_path / "cache")))
    assert res["ok"] is True
    assert res["checks"]["assign_items"] is True
    assert res["checks"]["levenshtein_cjk"] is True
    assert res["checks"]["atomic_m4a_roundtrip"] is True
    assert res["error"] is None
    assert res["diagnostics"]["cache_dir"] == str(tmp_path / "cache")
    assert res["diagnostics"]["log_path"] == str(
        tmp_path / "cache" / "logs" / "bridge.jsonl"
    )
    assert Path(res["diagnostics"]["log_path"]).is_file()
    assert res["tracebacks"] == []
    assert res["python_version"]
    assert res["page_size"] > 0
    assert set(res["shims"]) == {"numpy", "lap", "jellyfish", "yaml"}
    assert all(Path(path).is_file() for path in res["shims"].values())
    assert list((tmp_path / "cache").glob("selftest-*")) == []


def test_run_self_test_includes_traceback_for_failed_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache = tmp_path / "cache"
    api.init_bridge(str(cache))

    def boom(*args: Any, **kwargs: Any) -> None:
        raise PermissionError(
            13, "Permission denied", str(cache / ".hidden.m4a")
        )

    monkeypatch.setattr(api, "atomic_tag_file", boom)
    res = json.loads(api.run_self_test(str(cache)))

    assert res["ok"] is False
    assert res["checks"]["atomic_m4a_roundtrip"] is False
    assert "Permission denied" in res["error"]
    assert len(res["tracebacks"]) == 1
    assert "Traceback (most recent call last)" in res["tracebacks"][0]
    assert "PermissionError" in res["tracebacks"][0]
    assert ".hidden.m4a" in res["tracebacks"][0]


def test_init_bridge_failure_includes_traceback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("runtime boom")

    monkeypatch.setattr(api, "init_runtime", boom)
    res = json.loads(api.init_bridge(str(tmp_path / "cache")))

    assert res["ok"] is False
    assert "runtime boom" in res["error"]
    assert "Traceback (most recent call last)" in res["traceback"]
    assert "RuntimeError" in res["traceback"]


def test_get_bridge_log_returns_bounded_tail_and_missing_is_empty(
    tmp_path: Path,
) -> None:
    from loguru import logger

    cache = tmp_path / "cache"
    api.init_bridge(str(cache))
    for index in range(5):
        logger.info("bridge-log-probe-{}", index)

    res = json.loads(api.get_bridge_log(str(cache), max_lines=2))
    assert res["error"] is None
    assert res["path"].endswith("logs/bridge.jsonl")
    assert len(res["tail"].splitlines()) == 2
    assert "bridge-log-probe-4" in res["tail"].splitlines()[-1]
    assert "bridge-log-probe-3" in res["tail"].splitlines()[0]

    missing = json.loads(api.get_bridge_log(str(tmp_path / "missing"), max_lines=5))
    assert missing["error"] is None
    assert missing["tail"] == ""
    assert missing["path"].endswith("logs/bridge.jsonl")
    assert not (tmp_path / "missing").exists()


def test_run_self_test_includes_traceback_for_shim_import_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache = tmp_path / "cache"
    api.init_bridge(str(cache))
    real_import = api.importlib.import_module

    def fail_yaml(name: str, *args: Any, **kwargs: Any) -> Any:
        if name == "yaml":
            raise ImportError("libyaml load failed")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(api.importlib, "import_module", fail_yaml)
    res = json.loads(api.run_self_test(str(cache)))

    assert res["ok"] is False
    assert res["shims"]["yaml"] == ""
    assert all(res["checks"].values())
    assert "import yaml: libyaml load failed" in res["error"]
    assert len(res["tracebacks"]) == 1
    assert "ImportError" in res["tracebacks"][0]
    assert "libyaml load failed" in res["tracebacks"][0]


def test_inspect_folder_isolates_corrupted_zero_byte_and_unicode_files(
    tmp_path: Path,
) -> None:
    api.init_bridge(str(tmp_path / "cache"))
    folder = tmp_path / "album"
    folder.mkdir()
    good = _make_m4a(
        folder / "[1977.06.25] $100 'Quote' 翼に乗せて.m4a",
        "翼に乗せて",
        "山下達郎",
    )
    bad = folder / "broken.m4a"
    bad.write_bytes(b"")

    out = json.loads(api.inspect_folder(str(folder)))
    assert [Path(f["path"]).name for f in out["files"]] == [good.name]
    assert len(out["errors"]) == 1
    assert "broken.m4a" in out["errors"][0]["path"]
    assert "Traceback (most recent call last)" in out["errors"][0]["traceback"]
    assert out["folder"] == str(folder)
    entry = out["files"][0]
    assert entry["path"] == str(good)
    assert entry["title"] == "翼に乗せて"
    assert entry["artist"] == "山下達郎"


def test_inspect_folder_isolates_corrupted_flac_and_ignores_unsupported(
    tmp_path: Path,
) -> None:
    folder = tmp_path / "album"
    folder.mkdir()
    good = _make_m4a(folder / "ok.m4a", "ok", "artist")
    corrupt = folder / "broken.flac"
    corrupt.write_bytes(b"not a flac file at all")
    (folder / "notes.txt").write_text("ignore", encoding="utf-8")
    (folder / "cover.jpg").write_bytes(b"\xff\xd8\xff")

    out = json.loads(api.inspect_folder(str(folder)))
    assert [Path(f["path"]).name for f in out["files"]] == [good.name]
    assert [Path(e["path"]).name for e in out["errors"]] == [corrupt.name]


def test_group_albums_groups_audio_by_parent_dir_and_isolates_errors(
    tmp_path: Path,
) -> None:
    root = tmp_path / "music"
    album_a = root / "Album A"
    album_b = root / "Album B"
    album_a.mkdir(parents=True)
    album_b.mkdir()
    a1 = _make_m4a(album_a / "01.m4a", "one", "A")
    a2 = _make_m4a(album_a / "02.m4a", "two", "A")
    b1 = _make_m4a(album_b / "01.m4a", "three", "B")
    broken = album_a / "broken.m4a"
    broken.write_bytes(b"")
    (root / "readme.txt").write_text("ignore", encoding="utf-8")

    out = json.loads(api.group_albums(str(root)))
    assert out["groups"] == [
        {"dir": str(album_a), "paths": sorted([str(a1), str(a2)])},
        {"dir": str(album_b), "paths": [str(b1)]},
    ]
    assert [Path(e["path"]).name for e in out["errors"]] == [broken.name]


def test_apply_match_preserves_lyrics_isrc_writes_mbids_and_honors_cancel(
    tmp_path: Path,
) -> None:
    api.init_bridge(str(tmp_path / "cache"))
    t1 = _make_m4a(tmp_path / "1.m4a", "old1", "Anri")
    t2 = _make_m4a(tmp_path / "2.m4a", "old2", "Anri")
    payload = {
        "album": "16 BEAT",
        "albumartist": "杏里",
        "year": 1985,
        "month": 4,
        "day": 21,
        "mb_albumid": "906da9bc-af48-464b-be5e-c0efc91fa262",
        "mb_releasegroupid": "fdb3d107-472a-48d3-b0a3-e5c27cc8f83f",
        "mb_albumartistid": "2e178faf-fbe6-44b3-8339-1b13e8ecc754",
        "tracks": {
            str(t1): {
                "title": "16 BEAT",
                "artist": "杏里",
                "track": 1,
                "tracktotal": 2,
                "disc": 1,
                "disctotal": 1,
                "mb_artistid": "2e178faf-fbe6-44b3-8339-1b13e8ecc754",
                "mb_releasetrackid": "4e8bc01a-61eb-32fd-b04c-7ee0c873fee0",
                "mb_trackid": "58828846-77e9-43d4-9f65-7cdf299f25ba",
            },
            str(t2): {
                "title": "瞳は永遠の香り",
                "artist": "杏里",
                "track": 2,
                "tracktotal": 2,
                "disc": 1,
                "disctotal": 1,
                "mb_artistid": "2e178faf-fbe6-44b3-8339-1b13e8ecc754",
                "mb_releasetrackid": "0d44e198-9085-308a-8459-cf6155d6da98",
                "mb_trackid": "e822a330-1fed-4ae1-b84a-ca034fd17ed3",
            },
        },
    }
    calls = 0

    def cancel_after_first() -> bool:
        nonlocal calls
        calls += 1
        return calls > 1

    res = json.loads(
        api.apply_match(
            [str(t1), str(t2)],
            json.dumps(payload),
            cancel_check=cancel_after_first,
        )
    )
    assert res["cancelled"] is True
    assert res["tagged"] == [str(t1)]
    assert str(t2) not in res["tagged"]
    assert res["errors"] == []
    assert MediaFile(t2).title == "old2"

    # Verify str keys (mutagen >= 2.0), preserved lyrics & ISRC, and all 6 MBIDs on t1
    mp4 = mutagen.mp4.MP4(t1)
    assert mp4["\xa9nam"] == ["16 BEAT"]
    assert mp4["\xa9lyr"] == ["[00:22.11] 飛び散る 恋のつぶては"]
    assert "----:com.apple.iTunes:ISRC" in mp4
    for atom in (
        "MusicBrainz Album Id",
        "MusicBrainz Release Group Id",
        "MusicBrainz Artist Id",
        "MusicBrainz Album Artist Id",
        "MusicBrainz Release Track Id",
        "MusicBrainz Track Id",
    ):
        assert f"----:com.apple.iTunes:{atom}" in mp4


def test_apply_match_isolates_corrupted_sibling_and_tags_remaining(
    tmp_path: Path,
) -> None:
    api.init_bridge(str(tmp_path / "cache"))
    good = _make_m4a(
        tmp_path / "[1977.06.25] $100 'Quote' 翼に乗せて.m4a",
        "old",
        "Anri",
    )
    bad = tmp_path / "broken.m4a"
    bad.write_bytes(b"")
    payload = _single_track_payload(good)
    payload["tracks"][str(bad)] = {
        "title": "bad",
        "artist": "broken",
        "track": 2,
    }

    res = json.loads(
        api.apply_match([str(bad), str(good)], json.dumps(payload))
    )
    assert res["errors"]
    assert res["errors"][0]["path"] == str(bad)
    assert res["tagged"] == [str(good)]
    assert res["skipped"] == []
    assert MediaFile(good).title == "16 BEAT"
    assert bad.read_bytes() == b""


def test_apply_match_preserves_replaygain_fields(tmp_path: Path) -> None:
    api.init_bridge(str(tmp_path / "cache"))
    t1 = _make_m4a(tmp_path / "rg.m4a", "old", "Anri")
    mf = MediaFile(t1)
    mf.rg_track_gain = -6.5
    mf.rg_album_gain = -5.5
    mf.rg_track_peak = 0.9
    mf.rg_album_peak = 0.8
    mf.save()

    res = json.loads(
        api.apply_match([str(t1)], json.dumps(_single_track_payload(t1)))
    )
    assert res["tagged"] == [str(t1)]
    assert res["errors"] == []

    after = MediaFile(t1)
    assert after.title == "16 BEAT"
    assert after.rg_track_gain is not None
    assert abs(after.rg_track_gain - (-6.5)) < 1e-6
    assert after.rg_album_gain is not None
    assert abs(after.rg_album_gain - (-5.5)) < 1e-6
    assert after.rg_track_peak is not None
    assert abs(after.rg_track_peak - 0.9) < 1e-6
    assert after.rg_album_peak is not None
    assert abs(after.rg_album_peak - 0.8) < 1e-6
    assert after.lyrics == "[00:22.11] 飛び散る 恋のつぶては"
    assert after.isrc == "JPFL08510330"


def test_apply_match_handles_nested_payload_cover_and_progress(tmp_path: Path) -> None:
    api.init_bridge(str(tmp_path / "cache"))
    t1 = _make_m4a(tmp_path / "1.m4a", "old1", "Anri")
    t2 = _make_m4a(tmp_path / "2.m4a", "old2", "Anri")
    cover1 = _make_jpeg_bytes(tmp_path, "cover1.jpg", "red")
    cover2 = _make_jpeg_bytes(tmp_path, "cover2.jpg", "blue")

    payload = _single_track_payload(t1)
    payload["cover_url"] = "https://coverartarchive.org/release/x/front-1200"
    payload["extra_items"] = []
    payload["extra_tracks"] = []
    events: list[tuple[int, int, str]] = []

    res = json.loads(
        api.apply_match(
            [str(t1), str(t2)],
            json.dumps({"payload": payload}),
            cover_jpeg_bytes=cover1,
            progress_cb=lambda done, total, path: events.append((done, total, path)),
        )
    )
    assert res["tagged"] == [str(t1)]
    assert res["skipped"] == [str(t2)]
    assert res["errors"] == []
    assert res["cancelled"] is False
    assert events == [(1, 2, str(t1)), (2, 2, str(t2))]
    assert MediaFile(t1).art == cover1
    assert MediaFile(t2).title == "old2"

    # Existing embedded cover is preserved unless overwrite_cover=True.
    res2 = json.loads(
        api.apply_match(
            [str(t1)],
            json.dumps(payload),
            cover_jpeg_bytes=cover2,
            overwrite_cover=False,
        )
    )
    assert res2["tagged"] == [str(t1)]
    assert MediaFile(t1).art == cover1

    res3 = json.loads(
        api.apply_match(
            [str(t1)],
            json.dumps(payload),
            cover_jpeg_bytes=cover2,
            overwrite_cover=True,
        )
    )
    assert res3["tagged"] == [str(t1)]
    assert MediaFile(t1).art == cover2


def test_apply_match_accepts_java_style_callback_objects(tmp_path: Path) -> None:
    api.init_bridge(str(tmp_path / "cache"))
    t1 = _make_m4a(tmp_path / "1.m4a", "old1", "Anri")
    t2 = _make_m4a(tmp_path / "2.m4a", "old2", "Anri")
    payload = _single_track_payload(t1)

    class FakeProgress:
        def __init__(self) -> None:
            self.events: list[tuple[int, int, str]] = []

        def onProgress(self, done: int, total: int, path: str) -> None:
            self.events.append((done, total, path))

    class FakeCancel:
        def __init__(self) -> None:
            self.calls = 0

        def isCancelled(self) -> bool:
            self.calls += 1
            return self.calls > 1

    progress = FakeProgress()
    cancel = FakeCancel()
    res = json.loads(
        api.apply_match(
            (str(t1), str(t2)),
            json.dumps(payload),
            progress_cb=progress,
            cancel_check=cancel,
        )
    )
    assert res["cancelled"] is True
    assert res["tagged"] == [str(t1)]
    assert progress.events == [(1, 2, str(t1))]
    assert MediaFile(t2).title == "old2"


def test_apply_match_errors_when_protected_tag_is_changed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    api.init_bridge(str(tmp_path / "cache"))
    t1 = _make_m4a(tmp_path / "guard.m4a", "old", "Anri")
    before = t1.read_bytes()
    cover = _make_jpeg_bytes(tmp_path, "cover.jpg", "green")
    payload = _single_track_payload(t1)

    def damaging_embed(
        audio_path: Path, jpeg_bytes: bytes, if_empty: bool = True
    ) -> bool:
        mf = MediaFile(audio_path)
        mf.lyrics = "REPLACED"
        mf.isrc = "XXXX"
        mf.save()
        return True

    monkeypatch.setattr(api, "embed_jpeg_cover", damaging_embed)
    res = json.loads(
        api.apply_match(
            [str(t1)], json.dumps(payload), cover_jpeg_bytes=cover
        )
    )
    assert res["tagged"] == []
    assert len(res["errors"]) == 1
    assert res["errors"][0]["path"] == str(t1)
    assert "lyrics" in res["errors"][0]["error"]
    assert "Traceback (most recent call last)" in res["errors"][0]["traceback"]
    assert "protected tag changed" in res["errors"][0]["traceback"]
    assert t1.read_bytes() == before
    assert MediaFile(t1).lyrics == "[00:22.11] 飛び散る 恋のつぶては"
    assert MediaFile(t1).isrc == "JPFL08510330"


def test_apply_match_handles_invalid_payload_json_without_touching_files(
    tmp_path: Path,
) -> None:
    api.init_bridge(str(tmp_path / "cache"))
    t1 = _make_m4a(tmp_path / "badpayload.m4a", "old", "Anri")
    res = json.loads(api.apply_match([str(t1)], "{not json"))
    assert res["tagged"] == []
    assert res["skipped"] == [str(t1)]
    assert res["errors"]
    assert "payload" in res["errors"][0]["error"].lower()
    assert "Traceback (most recent call last)" in res["errors"][0]["traceback"]
    assert MediaFile(t1).title == "old"


def test_find_matches_serializes_album_candidate_and_apply_accepts_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    api.init_bridge(str(tmp_path / "cache"))
    t1 = _make_m4a(tmp_path / "m.m4a", "old", "Anri")
    captured: dict[str, Any] = {}

    def fake_tag_album(
        source: Any,
        search_artist: str | None = None,
        search_name: str | None = None,
        search_ids: list[str] | None = None,
    ) -> Proposal:
        captured["source_type"] = source.type
        captured["artist"] = search_artist
        captured["album"] = search_name
        captured["search_ids"] = list(search_ids or [])
        captured["item_paths"] = [
            str(Path(os.fsdecode(item.path))) for item in source.items
        ]
        ti1 = TrackInfo(
            title="16 BEAT",
            artist="杏里",
            artist_id="artist-mbid",
            index=1,
            medium=1,
            medium_index=1,
            medium_total=2,
            release_track_id="reltrack-1",
            track_id="track-1",
            length=240.0,
            album="16 BEAT",
        )
        ti2 = TrackInfo(
            title="瞳は永遠の香り",
            artist="杏里",
            artist_id="artist-mbid",
            index=2,
            medium=1,
            medium_index=2,
            medium_total=2,
            release_track_id="reltrack-2",
            track_id="track-2",
            length=250.0,
            album="16 BEAT",
        )
        ainfo = AlbumInfo(
            tracks=[ti1, ti2],
            album="16 BEAT",
            artist="杏里",
            artist_id="artist-mbid",
            album_id="album-mbid",
            releasegroup_id="rg-mbid",
            year=1985,
            month=4,
            day=21,
            mediums=1,
            data_source="MusicBrainz",
            albumtype="album",
        )
        match = AlbumMatch(
            distance=Distance(),
            info=ainfo,
            mapping={source.items[0]: ti1},
            extra_items=[],
            extra_tracks=[ti2],
        )
        return Proposal([match], Recommendation.strong)

    monkeypatch.setattr(autotag, "tag_album", fake_tag_album)
    res = json.loads(
        api.find_matches(
            [str(t1)],
            search_id="album-mbid",
            artist="杏里",
            album="16 BEAT",
        )
    )
    assert res["error"] is None
    assert captured == {
        "source_type": "album",
        "artist": "杏里",
        "album": "16 BEAT",
        "search_ids": ["album-mbid"],
        "item_paths": [str(t1)],
    }
    assert len(res["candidates"]) == 1
    cand = res["candidates"][0]
    assert cand["album"] == "16 BEAT"
    assert cand["albumartist"] == "杏里"
    assert cand["artist"] == "杏里"
    assert (cand["year"], cand["month"], cand["day"]) == (1985, 4, 21)
    assert cand["mb_albumid"] == "album-mbid"
    assert cand["mb_releasegroupid"] == "rg-mbid"
    assert cand["mb_albumartistid"] == "artist-mbid"
    assert (
        cand["cover_url"]
        == "https://coverartarchive.org/release/album-mbid/front-1200"
    )
    assert cand["tracks"][str(t1)] == {
        "title": "16 BEAT",
        "artist": "杏里",
        "track": 1,
        "tracktotal": 2,
        "disc": 1,
        "disctotal": 1,
        "mb_artistid": "artist-mbid",
        "mb_releasetrackid": "reltrack-1",
        "mb_trackid": "track-1",
    }
    assert cand["extra_items"] == []
    assert len(cand["extra_tracks"]) == 1
    assert cand["extra_tracks"][0]["title"] == "瞳は永遠の香り"

    # Pass the candidate JSON straight to apply_match like Kotlin does.
    applied = json.loads(api.apply_match([str(t1)], json.dumps(cand)))
    assert applied["tagged"] == [str(t1)]
    assert applied["errors"] == []
    mf = MediaFile(t1)
    assert mf.title == "16 BEAT"
    assert mf.artist == "杏里"
    assert mf.album == "16 BEAT"
    assert mf.albumartist == "杏里"
    assert (mf.year, mf.month, mf.day) == (1985, 4, 21)
    assert (mf.track, mf.tracktotal, mf.disc, mf.disctotal) == (1, 2, 1, 1)
    assert mf.mb_albumid == "album-mbid"
    assert mf.mb_releasegroupid == "rg-mbid"
    assert mf.mb_albumartistid == "artist-mbid"
    assert mf.mb_artistid == "artist-mbid"
    assert mf.mb_releasetrackid == "reltrack-1"
    assert mf.mb_trackid == "track-1"
    assert mf.lyrics == "[00:22.11] 飛び散る 恋のつぶては"
    assert mf.isrc == "JPFL08510330"
    assert list((tmp_path / "cache").glob("beets-*.db*")) == []


def test_find_matches_singleton_serializes_track_candidate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    api.init_bridge(str(tmp_path / "cache"))
    t1 = _make_m4a(tmp_path / "single.m4a", "old", "Anri")
    captured: dict[str, Any] = {}

    def fake_tag_item(
        source: Any,
        search_artist: str | None = None,
        search_name: str | None = None,
        search_ids: list[str] | None = None,
    ) -> Proposal:
        captured["source_type"] = source.type
        captured["artist"] = search_artist
        captured["album"] = search_name
        captured["search_ids"] = list(search_ids or [])
        info = TrackInfo(
            title="悲しみがとまらない",
            artist="杏里",
            artist_id="artist-mbid",
            index=1,
            medium=1,
            medium_index=1,
            medium_total=1,
            release_track_id="reltrack-9",
            track_id="track-9",
            length=245.0,
            album="16 BEAT",
            album_id="album-9",
        )
        match = TrackMatch(distance=Distance(), info=info, item=source.items[0])
        return Proposal([match], Recommendation.strong)

    monkeypatch.setattr(autotag, "tag_item", fake_tag_item)
    res = json.loads(
        api.find_matches(
            [str(t1)],
            artist="杏里",
            album="悲しみがとまらない",
            singleton=True,
        )
    )
    assert res["error"] is None
    assert captured == {
        "source_type": "track",
        "artist": "杏里",
        "album": "悲しみがとまらない",
        "search_ids": [],
    }
    cand = res["candidates"][0]
    assert cand["album"] == "16 BEAT"
    assert "albumartist" in cand
    assert cand["artist"] == "杏里"
    assert cand["mb_albumid"] == "album-9"
    assert cand["mb_albumartistid"] == "artist-mbid"
    assert (
        cand["cover_url"]
        == "https://coverartarchive.org/release/album-9/front-1200"
    )
    track = cand["tracks"][str(t1)]
    assert track["title"] == "悲しみがとまらない"
    assert track["artist"] == "杏里"
    assert track["track"] == 1
    assert track["mb_artistid"] == "artist-mbid"
    assert track["mb_releasetrackid"] == "reltrack-9"
    assert track["mb_trackid"] == "track-9"


def test_find_matches_returns_error_json_when_tagging_raises(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    api.init_bridge(str(tmp_path / "cache"))
    t1 = _make_m4a(tmp_path / "err.m4a", "old", "Anri")

    def boom(*args: Any, **kwargs: Any) -> Proposal:
        raise RuntimeError("musicbrainz unreachable")

    monkeypatch.setattr(autotag, "tag_album", boom)
    res = json.loads(api.find_matches([str(t1)]))
    assert res["candidates"] == []
    assert "musicbrainz unreachable" in res["error"]
    assert "Traceback (most recent call last)" in res["traceback"]
    assert "RuntimeError" in res["traceback"]


def test_find_matches_reports_error_for_unreadable_paths(tmp_path: Path) -> None:
    bad = tmp_path / "bad.m4a"
    bad.write_bytes(b"")
    res = json.loads(api.find_matches([str(bad)]))
    assert res["candidates"] == []
    assert res["error"] is not None
    assert "Traceback (most recent call last)" in res["traceback"]
    assert "bad.m4a" in res["traceback"]
    assert len(res["tracebacks"]) == 1
    assert "Traceback (most recent call last)" in res["tracebacks"][0]


def test_find_matches_untagged_album_infers_artist_and_folder_hint(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    api.init_bridge(str(tmp_path / "cache"))
    folder = tmp_path / "Thriller 1982"
    f1 = _make_tagless_m4a(folder / "01. Wanna Be Startin' Somethin'.m4a")
    f2 = _make_tagless_m4a(folder / "02. Baby Be Mine.m4a")
    infer_calls: list[dict[str, Any]] = []
    album_calls: list[dict[str, Any]] = []

    def fake_tag_item(
        source: Any,
        search_artist: str | None = None,
        search_name: str | None = None,
        search_ids: list[str] | None = None,
    ) -> Proposal:
        infer_calls.append(
            {
                "type": source.type,
                "title": source.items[0].title,
                "artist": source.items[0].artist,
                "track": source.items[0].track,
                "search_artist": search_artist,
                "search_name": search_name,
                "search_ids": list(search_ids or []),
            }
        )
        info = TrackInfo(
            title="Wanna Be Startin' Somethin'",
            artist="Michael Jackson",
            artists=["Michael Jackson"],
            artist_id="artist-mj",
            index=1,
            medium=1,
            medium_index=1,
            medium_total=9,
            length=362.0,
            album="Thriller",
            track_id="track-rec-1",
        )
        match = TrackMatch(
            distance=Distance(),
            info=info,
            item=source.items[0],
        )
        return Proposal([match], Recommendation.strong)

    def fake_tag_album(
        source: Any,
        search_artist: str | None = None,
        search_name: str | None = None,
        search_ids: list[str] | None = None,
    ) -> Proposal:
        album_calls.append(
            {
                "artist": search_artist,
                "album": search_name,
                "search_ids": list(search_ids or []),
                "items": [
                    (item.title, item.track, item.artist)
                    for item in source.items
                ],
            }
        )
        return Proposal([], Recommendation.none)

    monkeypatch.setattr(autotag, "tag_item", fake_tag_item)
    monkeypatch.setattr(autotag, "tag_album", fake_tag_album)
    res = json.loads(api.find_matches([str(f1), str(f2)]))

    assert res["error"] is None
    assert res["candidates"] == []
    assert infer_calls == [
        {
            "type": "track",
            "title": "Wanna Be Startin' Somethin'",
            "artist": "",
            "track": 1,
            "search_artist": None,
            "search_name": None,
            "search_ids": [],
        }
    ]
    assert album_calls == [
        {
            "artist": "Michael Jackson",
            "album": "Thriller",
            "search_ids": [],
            "items": [
                ("Wanna Be Startin' Somethin'", 1, ""),
                ("Baby Be Mine", 2, ""),
            ],
        }
    ]
    # Filename metadata is only used in memory; files on disk stay untouched.
    assert MediaFile(f1).title is None
    assert MediaFile(f2).title is None


def test_find_matches_explicit_artist_album_and_search_id_precedence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    api.init_bridge(str(tmp_path / "cache"))
    folder = tmp_path / "Thriller 1982"
    f1 = _make_tagless_m4a(folder / "01. Wanna Be Startin' Somethin'.m4a")
    captured: dict[str, Any] = {}

    def fail_tag_item(*args: Any, **kwargs: Any) -> Proposal:
        raise AssertionError("artist inference must be skipped")

    def fake_tag_album(
        source: Any,
        search_artist: str | None = None,
        search_name: str | None = None,
        search_ids: list[str] | None = None,
    ) -> Proposal:
        captured["artist"] = search_artist
        captured["album"] = search_name
        captured["search_ids"] = list(search_ids or [])
        return Proposal([], Recommendation.none)

    monkeypatch.setattr(autotag, "tag_item", fail_tag_item)
    monkeypatch.setattr(autotag, "tag_album", fake_tag_album)
    res = json.loads(
        api.find_matches(
            [str(f1)],
            search_id="release-mbid",
            artist="Michael Jackson",
            album="Thriller",
        )
    )

    assert res["error"] is None
    assert captured == {
        "artist": "Michael Jackson",
        "album": "Thriller",
        "search_ids": ["release-mbid"],
    }


def test_find_matches_explicit_album_still_infers_missing_artist(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    api.init_bridge(str(tmp_path / "cache"))
    folder = tmp_path / "Thriller 1982"
    f1 = _make_tagless_m4a(folder / "01. Wanna Be Startin' Somethin'.m4a")
    captured: dict[str, Any] = {}

    def fake_tag_item(
        source: Any,
        search_artist: str | None = None,
        search_name: str | None = None,
        search_ids: list[str] | None = None,
    ) -> Proposal:
        info = TrackInfo(
            title=source.items[0].title,
            artist="Michael Jackson",
            artists=["Michael Jackson", "Paul McCartney"],
            artist_id="artist-mj",
            index=1,
            medium=1,
            medium_index=1,
            medium_total=9,
            length=240.0,
            track_id="track-rec-1",
        )
        return Proposal(
            [TrackMatch(Distance(), info, source.items[0])],
            Recommendation.strong,
        )

    def fake_tag_album(
        source: Any,
        search_artist: str | None = None,
        search_name: str | None = None,
        search_ids: list[str] | None = None,
    ) -> Proposal:
        captured["artist"] = search_artist
        captured["album"] = search_name
        captured["search_ids"] = list(search_ids or [])
        return Proposal([], Recommendation.none)

    monkeypatch.setattr(autotag, "tag_item", fake_tag_item)
    monkeypatch.setattr(autotag, "tag_album", fake_tag_album)
    res = json.loads(api.find_matches([str(f1)], album="Greatest Hits"))

    assert res["error"] is None
    assert captured == {
        "artist": "Michael Jackson",
        "album": "Greatest Hits",
        "search_ids": [],
    }


def test_find_matches_inference_failure_falls_back_gracefully(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    api.init_bridge(str(tmp_path / "cache"))
    folder = tmp_path / "Thriller (1982)"
    f1 = _make_tagless_m4a(folder / "01. Wanna Be Startin' Somethin'.m4a")
    captured: dict[str, Any] = {}

    def boom_tag_item(*args: Any, **kwargs: Any) -> Proposal:
        raise RuntimeError("recording search unavailable")

    def fake_tag_album(
        source: Any,
        search_artist: str | None = None,
        search_name: str | None = None,
        search_ids: list[str] | None = None,
    ) -> Proposal:
        captured["artist"] = search_artist
        captured["album"] = search_name
        captured["search_ids"] = list(search_ids or [])
        return Proposal([], Recommendation.none)

    monkeypatch.setattr(autotag, "tag_item", boom_tag_item)
    monkeypatch.setattr(autotag, "tag_album", fake_tag_album)
    res = json.loads(api.find_matches([str(f1)]))

    assert res["error"] is None
    assert captured == {
        "artist": None,
        "album": "Thriller",
        "search_ids": [],
    }


def test_find_matches_fills_only_missing_metadata_from_filenames(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    api.init_bridge(str(tmp_path / "cache"))
    folder = tmp_path / "Mix 2024"
    tagged = _make_m4a(
        folder / "05 - Wrong Artist - Wrong Title.m4a",
        "Existing Title",
        "Existing Artist",
    )
    tagless_track = _make_tagless_m4a(folder / "02. Baby Be Mine.m4a")
    tagless_artist = _make_tagless_m4a(
        folder / "07 - Michael Jackson - Thriller.m4a"
    )
    captured: dict[str, Any] = {}

    def fail_tag_item(*args: Any, **kwargs: Any) -> Proposal:
        raise AssertionError("inference must be skipped with explicit artist")

    def fake_tag_album(
        source: Any,
        search_artist: str | None = None,
        search_name: str | None = None,
        search_ids: list[str] | None = None,
    ) -> Proposal:
        captured["items"] = {
            Path(os.fsdecode(item.path)).name: (
                item.title,
                item.track,
                item.artist,
            )
            for item in source.items
        }
        return Proposal([], Recommendation.none)

    monkeypatch.setattr(autotag, "tag_item", fail_tag_item)
    monkeypatch.setattr(autotag, "tag_album", fake_tag_album)
    res = json.loads(
        api.find_matches(
            [str(tagged), str(tagless_track), str(tagless_artist)],
            artist="Explicit Artist",
            album="Explicit Album",
        )
    )

    assert res["error"] is None
    assert captured["items"] == {
        "05 - Wrong Artist - Wrong Title.m4a": (
            "Existing Title",
            5,
            "Existing Artist",
        ),
        "02. Baby Be Mine.m4a": ("Baby Be Mine", 2, ""),
        "07 - Michael Jackson - Thriller.m4a": (
            "Thriller",
            7,
            "Michael Jackson",
        ),
    }


@pytest.mark.parametrize(
    ("stem", "expected"),
    [
        ("01 - Thriller", {"track": "1", "title": "Thriller"}),
        (
            "01 - Michael Jackson - Thriller",
            {"track": "1", "artist": "Michael Jackson", "title": "Thriller"},
        ),
        (
            "Michael Jackson - Thriller",
            {"artist": "Michael Jackson", "title": "Thriller"},
        ),
        ("01. Thriller", {"track": "1", "title": "Thriller"}),
    ],
)
def test_parse_filename_metadata_handles_numeric_hyphen_titles(
    stem: str, expected: dict[str, str]
) -> None:
    assert api._parse_filename_metadata(stem) == expected


def test_find_matches_numeric_hyphen_filename_keeps_empty_artist_for_inference(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    api.init_bridge(str(tmp_path / "cache"))
    folder = tmp_path / "Thriller 1982"
    f1 = _make_tagless_m4a(folder / "01 - Thriller.m4a")
    infer_calls: list[dict[str, Any]] = []
    album_calls: list[dict[str, Any]] = []

    def fake_tag_item(
        source: Any,
        search_artist: str | None = None,
        search_name: str | None = None,
        search_ids: list[str] | None = None,
    ) -> Proposal:
        item = source.items[0]
        infer_calls.append(
            {
                "title": item.title,
                "artist": item.artist,
                "track": item.track,
            }
        )
        info = TrackInfo(
            title="Thriller",
            artist="Michael Jackson",
            artists=["Michael Jackson"],
            artist_id="artist-mj",
            index=1,
            medium=1,
            medium_index=1,
            medium_total=9,
            length=358.0,
            track_id="track-rec-1",
        )
        return Proposal(
            [TrackMatch(Distance(), info, item)],
            Recommendation.strong,
        )

    def fake_tag_album(
        source: Any,
        search_artist: str | None = None,
        search_name: str | None = None,
        search_ids: list[str] | None = None,
    ) -> Proposal:
        album_calls.append(
            {
                "artist": search_artist,
                "album": search_name,
                "items": [
                    (item.title, item.track, item.artist)
                    for item in source.items
                ],
            }
        )
        return Proposal([], Recommendation.none)

    monkeypatch.setattr(autotag, "tag_item", fake_tag_item)
    monkeypatch.setattr(autotag, "tag_album", fake_tag_album)
    res = json.loads(api.find_matches([str(f1)]))

    assert res["error"] is None
    assert infer_calls == [
        {"title": "Thriller", "artist": "", "track": 1}
    ]
    assert album_calls == [
        {
            "artist": "Michael Jackson",
            "album": "Thriller",
            "items": [("Thriller", 1, "")],
        }
    ]


@pytest.mark.parametrize(
    ("folder", "expected"),
    [
        ("Thriller 1982", "Thriller"),
        ("Thriller (1982)", "Thriller"),
        ("Thriller [1982]", "Thriller"),
        ("Thriller - 1982", "Thriller"),
        ("Thriller (1982 Deluxe Edition)", "Thriller"),
        ("Thriller", "Thriller"),
    ],
)
def test_album_hint_from_paths_strips_trailing_year_and_brackets(
    tmp_path: Path, folder: str, expected: str
) -> None:
    paths = [str(tmp_path / folder / "01. Song.m4a")]
    assert api._album_hint_from_paths(paths) == expected
