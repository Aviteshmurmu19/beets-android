"""Same-filesystem atomic audio tagging and artwork writing.

All tag writes stage through a temp copy in ``cache_dir`` (never mutating the
user's original in place), then stream the result into a hidden sibling temp
file in the target's own parent directory, ``os.fsync()`` it, and finish with
``os.replace()`` — guaranteed same-filesystem, so no ``EXDEV`` across Android
mount points (cacheDir vs /storage/emulated/0) and no truncated originals if
the process dies mid-write.
"""

from __future__ import annotations

import os
import shutil
import stat
from collections.abc import Callable
from pathlib import Path
from uuid import uuid4

from loguru import logger
from mediafile import MediaFile

__all__ = ["atomic_tag_file", "clear_artwork", "embed_jpeg_cover"]

_TMP_SUFFIX = ".tmp"


def atomic_tag_file(
    target: Path,
    cache_dir: Path,
    mutator: Callable[[Path], None],
) -> None:
    """Tag a copy of ``target`` in ``cache_dir`` and atomically swap it in.

    Steps: copy ``target`` to a unique temp file in ``cache_dir`` (preserving
    the suffix so mediafile/mutagen detect the format), invoke
    ``mutator(cache_copy)``, copy the result into a unique hidden sibling temp
    file in ``target.parent``, ``os.fsync()`` before close, then
    ``os.replace(sibling_tmp, target)``. All temps are cleaned up in ``finally``
    on both success and failure; the original ``target`` is never opened for
    writing by mediafile/mutagen.
    """
    target = Path(target)
    cache_dir = Path(cache_dir)
    try:
        target_mode = stat.S_IMODE(target.stat().st_mode)
    except OSError as exc:
        logger.debug("could not stat target {}: {}", target, exc)
        target_mode = 0o600
    cache_copy = cache_dir / f".{target.stem}.{uuid4().hex}{target.suffix}"
    sibling_tmp = target.parent / f".{target.name}.{uuid4().hex}{_TMP_SUFFIX}"
    try:
        # copy2() copies metadata via copystat(), which can raise
        # PermissionError (EACCES) on Android app-cache destinations
        # (adoptable/FUSE storage). The cache copy is transient, so copy
        # content only; the final sibling restores the target mode below.
        shutil.copyfile(target, cache_copy)
        try:
            cache_mode = stat.S_IMODE(cache_copy.stat().st_mode)
            os.chmod(cache_copy, cache_mode | stat.S_IWUSR)
        except OSError as exc:
            logger.debug("could not make cache copy writable {}: {}", cache_copy, exc)
        mutator(cache_copy)
        with open(cache_copy, "rb") as src:
            fd = os.open(sibling_tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            try:
                dst = os.fdopen(fd, "wb")
            except BaseException:
                os.close(fd)
                raise
            with dst:
                shutil.copyfileobj(src, dst)
                dst.flush()
                try:
                    os.fchmod(dst.fileno(), target_mode)
                except OSError as exc:
                    logger.debug("could not preserve mode for {}: {}", target, exc)
                os.fsync(dst.fileno())
        os.replace(sibling_tmp, target)
    finally:
        _unlink_quietly(cache_copy)
        _unlink_quietly(sibling_tmp)


def embed_jpeg_cover(audio_path: Path, jpeg_bytes: bytes, if_empty: bool = True) -> bool:
    """Embed ``jpeg_bytes`` as artwork; return ``False`` if art already present.

    With ``if_empty=True`` (the default), an existing embedded image is left
    untouched and ``False`` is returned. Otherwise the bytes are written via
    ``MediaFile`` and ``True`` is returned after a successful save.
    """
    mf = MediaFile(Path(audio_path))
    if if_empty and mf.art:
        return False
    mf.art = jpeg_bytes
    mf.save()
    return True


def clear_artwork(audio_path: Path) -> None:
    """Remove embedded artwork via ``mf.art = None; mf.save()``.

    mediafile 0.18.0's ``delete()`` leaves FLAC ``PICTURE`` blocks intact, so
    clearing must go through the ``art`` field explicitly.
    """
    mf = MediaFile(Path(audio_path))
    mf.art = None
    mf.save()


def _unlink_quietly(path: Path) -> None:
    """Unlink ``path`` ignoring missing-file and permission errors."""
    try:
        path.unlink()
    except FileNotFoundError:
        pass
    except OSError as exc:
        logger.debug("could not unlink temp {}: {}", path, exc)
