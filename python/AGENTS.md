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
- **Logging:** `loguru` only, every sink `diagnose=False`; never log secrets.
- **Dependencies:** stdlib + `beets==2.15.0`, `mediafile`, `mutagen`, `loguru`,
  `pyelftools`; zero native wheels — resolve shims through Plan 1
  `/shims/simple/` via `--extra-index-url` with PyPI/chaquo.com (never
  `--index-url`).
- **Tests:** pytest; no real network (mock MusicBrainz/CAA); use ffmpeg fixtures
  on desktop and committed `fixtures/silence.m4a` for Android-free test.
- Type annotations on public functions; ruff clean (`uv run ruff check python tests`).
