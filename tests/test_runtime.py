"""Tests pinning Review Focus #2 (PIL-safe fetchart config) and #3 (single init)."""

import json
import sys
from pathlib import Path

import pytest
from beets import config, plugins
from beets_bridge import api, runtime
from beets_bridge.runtime import (
    FORBIDDEN_FETCHART_KEYS,
    bridge_log_path,
    configure_logging,
    init_runtime,
    open_ephemeral_library,
)
from loguru import logger


@pytest.fixture(autouse=True)
def _reset_init_guard(monkeypatch: pytest.MonkeyPatch) -> None:
    """Simulate a fresh process for the module-level one-time init guard."""
    monkeypatch.setattr(runtime, "_INITIALIZED", False)


def _live_handler_diagnose_flags() -> list[bool]:
    return [
        bool(handler._exception_formatter._diagnose)
        for handler in logger._core.handlers.values()
    ]


def test_init_runtime_is_idempotent_and_forbids_pil_fetchart_keys(tmp_path: Path):
    init_runtime(tmp_path, user_agent="BeetsAndroidTest/0.1")
    listeners_first = (
        {k: len(v) for k, v in plugins._classes_listeners().items()}
        if hasattr(plugins, "_classes_listeners")
        else len(plugins._instances)
    )
    init_runtime(tmp_path, user_agent="BeetsAndroidTest/0.1")
    listeners_second = (
        {k: len(v) for k, v in plugins._classes_listeners().items()}
        if hasattr(plugins, "_classes_listeners")
        else len(plugins._instances)
    )
    assert listeners_first == listeners_second

    fetchart_cfg = config["fetchart"].flatten()
    for bad_key in FORBIDDEN_FETCHART_KEYS:
        assert not fetchart_cfg.get(bad_key), f"Forbidden PIL fetchart key enabled: {bad_key}"


def test_forbidden_fetchart_keys_matches_pinned_set():
    assert FORBIDDEN_FETCHART_KEYS == frozenset(
        {
            "minwidth",
            "maxwidth",
            "enforce_ratio",
            "max_filesize",
            "deinterlace",
            "cover_format",
        }
    )


def test_init_runtime_configures_global_config_once(tmp_path: Path):
    config["fetchart"]["maxwidth"] = 640

    init_runtime(tmp_path, user_agent="BeetsAndroidTest/0.1")

    assert config["import"]["write"].get() is False
    assert config["import"]["copy"].get() is False
    assert config["import"]["move"].get() is False
    assert config["embedart"]["ifempty"].get() is True
    assert config["plugins"].as_str_seq() == [
        "musicbrainz",
        "fetchart",
        "embedart",
        "fromfilename",
    ]
    assert config["musicbrainz"]["useragent"].as_str() == "BeetsAndroidTest/0.1"
    assert {type(p).__name__ for p in plugins.find_plugins()} == {
        "MusicBrainzPlugin",
        "FetchArtPlugin",
        "EmbedCoverArtPlugin",
        "FromFilenamePlugin",
    }
    fetchart_cfg = config["fetchart"].flatten()
    assert {k: fetchart_cfg.get(k) for k in FORBIDDEN_FETCHART_KEYS} == {
        "minwidth": 0,
        "maxwidth": 0,
        "enforce_ratio": False,
        "max_filesize": 0,
        "deinterlace": False,
        "cover_format": None,
    }

    # A second call must not mutate process-global config per session.
    init_runtime(tmp_path, user_agent="OtherAgent/9.9")
    assert config["musicbrainz"]["useragent"].as_str() == "BeetsAndroidTest/0.1"


def test_init_runtime_configures_logging_with_diagnose_false_once(tmp_path: Path):
    logger.remove()
    logger.add(sys.stderr)
    assert _live_handler_diagnose_flags() == [True]

    init_runtime(tmp_path, user_agent="BeetsAndroidTest/0.1")

    flags = _live_handler_diagnose_flags()
    assert flags
    assert all(flag is False for flag in flags)
    handler_count = len(logger._core.handlers)
    init_runtime(tmp_path, user_agent="BeetsAndroidTest/0.1")
    assert len(logger._core.handlers) == handler_count


def test_init_bridge_configures_logging_without_duplicate_sinks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(api, "_CACHE_DIR", None)
    logger.remove()
    logger.add(sys.stderr)
    assert _live_handler_diagnose_flags() == [True]

    assert json.loads(api.init_bridge(str(tmp_path / "cache"))) == {"ok": True}
    flags = _live_handler_diagnose_flags()
    assert flags and all(flag is False for flag in flags)
    handler_count = len(logger._core.handlers)
    assert json.loads(api.init_bridge(str(tmp_path / "cache"))) == {"ok": True}
    assert len(logger._core.handlers) == handler_count


def test_init_runtime_writes_persistent_bridge_log_with_diagnose_false(
    tmp_path: Path,
):
    init_runtime(tmp_path, user_agent="BeetsAndroidTest/0.1")
    log_path = bridge_log_path(tmp_path)
    assert log_path == tmp_path / "logs" / "bridge.jsonl"
    assert log_path.is_file()
    assert _live_handler_diagnose_flags() == [False, False]

    logger.info("persistent-log-probe")
    entries = [
        json.loads(line)
        for line in log_path.read_text(encoding="utf-8").splitlines()
        if line
    ]
    assert any(
        entry["record"]["message"] == "persistent-log-probe"
        for entry in entries
    )


def test_configure_logging_sets_diagnose_false_on_every_sink(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    log_path = tmp_path / "logs" / "bridge.jsonl"
    added: list[dict[str, object]] = []
    real_add = runtime.logger.add

    def spy_add(sink, *args, **kwargs):
        added.append(kwargs)
        return real_add(sink, *args, **kwargs)

    monkeypatch.setattr(runtime.logger, "add", spy_add)
    try:
        configure_logging(log_path)
        logger.info("log-probe")
        assert log_path.exists()
        entries = [
            json.loads(line)
            for line in log_path.read_text(encoding="utf-8").splitlines()
            if line
        ]
        assert any(entry["record"]["message"] == "log-probe" for entry in entries)

        configure_logging()
        assert len(added) == 3
        assert all(call.get("diagnose") is False for call in added)
    finally:
        runtime.logger.remove()
        runtime.logger.add(sys.stderr, diagnose=False)


def test_configure_logging_omits_local_variables_when_logging_exception(tmp_path: Path):
    log_path = tmp_path / "bridge.jsonl"
    configure_logging(log_path)
    try:
        local_only_marker = "LOCAL_ONLY_SENTINEL_42"
        try:
            raise ValueError("bad input")
        except ValueError:
            logger.exception("processing failed")
    finally:
        runtime.logger.remove()
        runtime.logger.add(sys.stderr, diagnose=False)

    text = log_path.read_text(encoding="utf-8")
    assert "processing failed" in text
    assert "bad input" in text
    assert local_only_marker not in text


def test_open_ephemeral_library_creates_and_cleans_up_db(tmp_path: Path):
    init_runtime(tmp_path)
    with open_ephemeral_library(tmp_path) as lib:
        db_path = Path(
            lib.path.decode("utf-8") if isinstance(lib.path, bytes) else lib.path
        )
        assert db_path.exists()
    assert not db_path.exists()


def test_open_ephemeral_library_uses_fresh_db_and_cleans_aux_files_on_error(
    tmp_path: Path,
):
    cache_dir = tmp_path / "cache"
    init_runtime(cache_dir)

    seen: list[Path] = []
    with (
        pytest.raises(RuntimeError, match="simulated failure"),
        open_ephemeral_library(cache_dir) as lib,
    ):
        db_path = Path(lib.path)
        seen.append(db_path)
        assert db_path.parent == cache_dir
        assert db_path.exists()
        Path(f"{db_path}-wal").write_bytes(b"")
        Path(f"{db_path}-shm").write_bytes(b"")
        raise RuntimeError("simulated failure")

    assert not seen[0].exists()
    assert not Path(f"{seen[0]}-wal").exists()
    assert not Path(f"{seen[0]}-shm").exists()

    with open_ephemeral_library(cache_dir) as lib:
        second_path = Path(lib.path)
        assert second_path.parent == cache_dir
        assert second_path != seen[0]
        assert second_path.exists()
    assert not second_path.exists()
    assert list(cache_dir.glob("beets-*")) == []
