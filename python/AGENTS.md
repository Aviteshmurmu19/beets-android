# AGENTS.md — python/ (read root AGENTS.md first)

Scope: `python/beets_bridge/` — framework-agnostic headless beets bridge with a
stateless JSON-string API, unit-tested on desktop/Colab and mounted verbatim
into Chaquopy via Gradle `sourceSets`.

## Rules
- **Atomic writes only** (`atomic_io.py`): copy target into `cacheDir` temp,
  tag the copy via `mediafile`/`mutagen`, stream to hidden sibling `.tmp` in
  `target.parent`, `os.fsync()`, then `os.replace()`; clean all temp files in
  `finally:`. Never call `mutagen.save()`/`MediaFile.save()` on the original.
- **FLAC artwork clearing:** `mediafile 0.18.0` `delete()` leaves FLAC
  `PICTURE` blocks; use `mf.art = None; mf.save()`.
- **PIL-free fetchart config:** `FORBIDDEN_FETCHART_KEYS = {"minwidth",
  "maxwidth", "enforce_ratio", "max_filesize", "deinterlace", "cover_format"}`
  must stay unset/zero (beets 2.15.0 raises `RuntimeError` without an image
  backend). Cover resizing happens in Kotlin `CoverDownscaler`.
- **Single init:** module-level lock + flag; `beets.config` and plugins load
  once per process; ephemeral SQLite DB in `cacheDir` deleted on exit.
- **Per-file isolation:** catch `(ReadError, WriteError, OSError)` into
  `errors[]`; hostile filenames (CJK/`$`/quotes) must work; cancellation checked
  before each file; preserve pre-existing lyrics/ISRC/replaygain fields and
  write MP4 atoms with `str` keys (`"\xa9nam"`).
- **Untagged `find_matches`:** before `autotag.tag_album`, fill only missing
  title/track/artist from filenames (`_parse_filename_metadata` +
  `_FILENAME_PATTERNS`: numeric track-title before `Artist - Title`, track
  numbers normalized `01`→`1`); if `search_id` is absent, infer missing artist
  from first titled item via `autotag.tag_item(Source.from_item(...))` (guarded
  try/except, primary artist) and derive album hint from common parent folder
  stripping trailing year/brackets (`Thriller 1982`→`Thriller`). Explicit
  `search_id`/`artist`/`album` take precedence; tagged samples unchanged; tests
  in `tests/test_api.py` mock `autotag` (no network). Known tradeoff: numeric
  leading artist names (`50 Cent - In Da Club`) parse as track 50.
- **Cover embedding:** `embed_jpeg_cover(audio_path, bytes, if_empty=True)`
  preserves any existing embedded APIC and returns `False`; `apply_match`
  passes `if_empty=not overwrite_cover` (Kotlin currently sends
  `overwrite_cover=false`) so downloaded cover is skipped when art exists.
- **Diagnostics helpers:** `get_bridge_log(cache_dir, max_lines=120)` returns
  JSON tail of `cache/beets_bridge/logs/bridge.jsonl`; `find_matches` and
  `run_self_test` return `error`/`traceback`/`tracebacks` fields (Kotlin
  promotes them via `ErrorReporting`). `atomic_io.py` uses `shutil.copyfile`
  (not `copy2`/copystat) when staging the cache working copy — Android FUSE
  cache raises `[Errno 13]` on metadata copy.
- **Logging:** `loguru` only, every sink `diagnose=False`; never log secrets.
- **Dependencies:** stdlib + `beets==2.15.0`, `mediafile`, `mutagen`, `loguru`,
  `pyelftools`; zero native wheels — resolve shims through Plan 1
  `/shims/simple/` via `--extra-index-url` with PyPI/chaquo.com (never
  `--index-url`).
- **Tests:** pytest; no real network (mock MusicBrainz/CAA); use ffmpeg fixtures
  on desktop and committed `fixtures/silence.m4a` for Android-free test.
- Type annotations on public functions; ruff clean (`uv run ruff check python tests`).
