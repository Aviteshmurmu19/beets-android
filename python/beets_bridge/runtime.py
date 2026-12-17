"""Single-init beets runtime configuration and ephemeral SQLite library."""

from __future__ import annotations

import sys
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from beets import config, plugins
from beets.library import Library
from loguru import logger

__all__ = [
    "FORBIDDEN_FETCHART_KEYS",
    "bridge_log_path",
    "configure_logging",
    "init_runtime",
    "open_ephemeral_library",
]

FORBIDDEN_FETCHART_KEYS: frozenset[str] = frozenset(
    {
        "minwidth",
        "maxwidth",
        "enforce_ratio",
        "max_filesize",
        "deinterlace",
        "cover_format",
    }
)

_PLUGINS = ["musicbrainz", "fetchart", "embedart", "fromfilename"]
_FETCHART_SAFE_DEFAULTS: dict[str, object] = {
    "minwidth": 0,
    "maxwidth": 0,
    "enforce_ratio": False,
    "max_filesize": 0,
    "deinterlace": False,
    "cover_format": None,
}

_INIT_LOCK = threading.Lock()
_INITIALIZED = False


def bridge_log_path(cache_dir: Path) -> Path:
    """Return the persistent JSONL bridge log path under ``cache_dir``."""
    return Path(cache_dir) / "logs" / "bridge.jsonl"


def configure_logging(log_jsonl: Path | None = None) -> None:
    """Configure loguru sinks, with ``diagnose=False`` on every sink."""
    logger.remove()
    logger.add(
        sys.stderr,
        level="INFO",
        colorize=False,
        backtrace=False,
        diagnose=False,
    )
    if log_jsonl is not None:
        log_jsonl = Path(log_jsonl)
        log_jsonl.parent.mkdir(parents=True, exist_ok=True)
        logger.add(
            str(log_jsonl),
            level="INFO",
            serialize=True,
            backtrace=False,
            diagnose=False,
        )


def init_runtime(cache_dir: Path, user_agent: str = "BeetsAndroid/0.1") -> None:
    """Configure process-global beets config and load plugins exactly once."""
    global _INITIALIZED
    with _INIT_LOCK:
        if _INITIALIZED:
            return

        configure_logging(bridge_log_path(cache_dir))

        Path(cache_dir).mkdir(parents=True, exist_ok=True)

        config["import"]["write"] = False
        config["import"]["copy"] = False
        config["import"]["move"] = False
        config["plugins"] = list(_PLUGINS)
        config["embedart"]["ifempty"] = True
        config["musicbrainz"]["useragent"] = user_agent
        for key, value in _FETCHART_SAFE_DEFAULTS.items():
            config["fetchart"][key] = value

        plugins.load_plugins()
        plugins.find_plugins()

        fetchart_cfg = config["fetchart"].flatten()
        enabled = sorted(
            key for key in FORBIDDEN_FETCHART_KEYS if fetchart_cfg.get(key)
        )
        if enabled:
            raise RuntimeError(
                f"Forbidden PIL fetchart keys enabled: {', '.join(enabled)}"
            )
        _INITIALIZED = True
        logger.info(
            "beets runtime initialized cache_dir={} user_agent={}",
            cache_dir,
            user_agent,
        )


@contextmanager
def open_ephemeral_library(cache_dir: Path) -> Iterator[Library]:
    """Yield a fresh ephemeral beets SQLite library stored in ``cache_dir``."""
    cache_dir = Path(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    db_path = cache_dir / f"beets-{uuid4().hex}.db"
    lib: Library | None = None
    try:
        lib = Library(str(db_path))
        yield lib
    finally:
        try:
            if lib is not None:
                # beets 2.15.0 exposes only the private ``_close`` method.
                lib._close()
        finally:
            for suffix in ("", "-wal", "-shm", "-journal"):
                Path(f"{db_path}{suffix}").unlink(missing_ok=True)
