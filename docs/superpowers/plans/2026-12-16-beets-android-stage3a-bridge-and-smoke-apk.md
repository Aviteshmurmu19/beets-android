# `beets-android` Stage 3A (`beets_bridge` + Two-Flavor Smoke APK) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the new `beets-android` repository containing a thoroughly tested, framework-agnostic Python `beets_bridge` package and a minimal 1-screen Kotlin + Jetpack Compose Material 3 + Chaquopy 17.2.0 two-flavor Smoke APK (`modern` Python 3.13 `arm64-v8a`/`x86_64` + `legacyV7a` Python 3.11 `armeabi-v7a`) consuming Plan 1's pure-Python `/shims/simple/` index, with automated GitHub Actions APK builds and 16 KB ELF verification ready for on-device testing on the owner's Moto G4 Plus (Android 7 `v7a`).

**Architecture:** All `beets 2.15.0` tagging logic lives in a standalone Python package (`python/beets_bridge/`) with a stateless JSON-string API, tested directly with `pytest` in headless Linux/Colab and mounted verbatim into Chaquopy via Gradle `sourceSets`. Android OS concerns—API 24–36 storage permissions, Foreground Service (`dataSync`) lifecycle + WakeLock, `BitmapFactory` cover downscaling (<=1200×1200 JPEG), and `MediaScannerConnection.scanFile()`—live in thin native Kotlin classes invoked around the single-threaded Python bridge.

**Tech Stack:** Kotlin 2.1.21, Jetpack Compose (Material 3), Android Gradle Plugin `8.10.1`, Gradle `8.14`, JDK 17, Chaquopy `17.2.0` (`modern` Python `3.13` / `legacyV7a` Python `3.11`), `beets==2.15.0`, `mediafile`, `mutagen`, `loguru`, `pyelftools`, `uv`, `pytest`, `ruff`, `actionlint`, `yamllint`, GitHub Actions, Renovate.

**Spec:** Derived from `beets-android-prestage3-stresstest-report.md` (2026-12-16) and Plan 1 (`2026-12-16-pure-python-shims-index.md`). Prerequisite: Plan 1's `https://aviteshmurmu19.github.io/beets-android-wheels/shims/simple/` index must be live and green before Task 5/8 CI APK builds run.

## Scope Check
- **In scope (this plan — Stage 3A):** Repo 2 (`beets-android`) scaffolding, headless `beets_bridge` with all stress-test guardrails, native Kotlin OS plumbing (Storage, Foreground Service, Cover Downscaler, MediaScanner), minimal 1-screen Smoke-Test Material 3 UI, GitHub Actions two-flavor APK build + 16 KB ELF check, and Moto G4 Plus (`legacyV7a`) smoke test guide.
- **Out of scope (deferred to Plan 3 — Stage 3B):** Full multi-screen Material 3 tagger UI, SD-card SAF tree write-back UI, signed production GitHub Releases, optional `ffmpeg` batch converter, and physical hardware testing on Phones 2–5 (postponed by owner; only Moto G4 Plus Android 7 `v7a` is free right now).

## Global Constraints
- Target matrix: `minSdk = 24`, `compileSdk = 36`, `targetSdk = 36`; AGP `8.10.1`, Gradle `8.14`, JDK 17, Chaquopy `17.2.0` (Renovate capped to `com.chaquo.python` `17.x`).
- Two Gradle flavors under dimension `"abi"`: `modern` (`version = "3.13"`, `abiFilters += listOf("arm64-v8a", "x86_64")`) and `legacyV7a` (`version = "3.11"`, `abiFilters += listOf("armeabi-v7a")`).
- Zero native Python wheels built in this repo: Chaquopy `pip` consumes `https://aviteshmurmu19.github.io/beets-android-wheels/shims/simple/` + `beets==2.15.0`.
- Atomic writes MUST stage to a `.tmp` file in the **target audio file's own parent directory** before `os.fsync()` + `os.replace()` (never `os.replace()` across `cacheDir` and `/storage/emulated/0`, which raises `EXDEV`, and never call `mutagen.save()` directly on the original file).
- Single-writer discipline: one Foreground-Service-owned single-threaded worker executes all `beets_bridge` calls; `beets.config` and plugins initialize once per service process; SQLite DB is ephemeral in `cacheDir`.
- `fetchart` safety without `PIL`: `minwidth`, `maxwidth`, `enforce_ratio`, `max_filesize`, `deinterlace`, and `cover_format` MUST remain unset; FLAC cover clearing MUST use `mf.art = None; mf.save()`; cover downscaling happens in Kotlin via `BitmapFactory` (<=1200×1200 JPEG, <=1 MB).
- All Python logging uses `loguru` with `diagnose=False`; every MP4 atom key read/written with `mutagen >= 2.0` uses `str` keys (`"\xa9nam"`), never `bytes`.
- Every `lib/arm64-v8a/*.so` inside the built `modern` APK MUST have `PT_LOAD` `p_align >= 0x4000` (16 KB), verified automatically in CI.
- Colab Drive-FUSE constraint: `UV_CACHE_DIR=/tmp/opencode/uv-cache` and `UV_PROJECT_ENVIRONMENT=/tmp/opencode/beets-android-venv`; work on local SSD clone (`/content/work/beets-android`); never push directly to `main`; update `reports/latest-status.md` (<120 lines).

## Review Focus
1. **Cross-device `os.replace()` (`EXDEV`) & mid-write `mutagen` truncation:** Staging temp files in `cacheDir` and calling `os.replace(cache_tmp, sdcard_file)` fails across Android mount points, while in-place `mutagen.save()` truncates files on process kill; `atomic_tag_file()` must copy to `cacheDir` to tag, stream to `<target>.beets.tmp` in `target.parent`, `fsync`, and `os.replace()` atomically, cleaning up `.tmp` on any failure (pinned in Task 2).
2. **`fetchart` `RuntimeError` without `PIL` & `mediafile 0.18.0` FLAC cover-clear bug:** Any of the 6 size-check keys in `fetchart` config triggers `RuntimeError` without `PIL`, and `mediafile.delete()` leaves FLAC `PICTURE` blocks intact; `init_runtime()` must forbid those keys and `clear_artwork()` must explicitly set `mf.art = None; mf.save()` (pinned in Tasks 2 and 3).
3. **Hostile files, process-global `beets.config` bleed, and mid-batch cancellation:** A 0-byte `.m4a`, corrupted `.flac`, read-only `.mp3`, or CJK/`$`/quote filename must yield a per-file error result without aborting sibling files; repeated calls in one long-lived process must not duplicate plugin listeners; cancellation must halt before touching remaining tracks (pinned in Tasks 3 and 4).
4. **Silent loss of synced lyrics (`©lyr`/`USLT`/`LYRICS`), `ISRC`, or MusicBrainz freeform atoms:** `apply_match()` must preserve pre-existing synced lyrics and `ISRC` while writing all 6 MusicBrainz UTF-8 freeform atoms on `.m4a` using `str` keys (pinned in Task 4).
5. **Android 7–16 manifest/permission traps & 4 KB `.so` regression in APK:** Missing `requestLegacyExternalStorage="true"` breaks Android 10 POSIX writes, missing `FOREGROUND_SERVICE_DATA_SYNC` crashes Android 14+ Foreground Services, and any 4 KB `.so` in `lib/arm64-v8a/` breaks Android 15/16 devices (pinned in Tasks 5, 6, and 8).

---

## File Structure

```text
beets-android/
├── AGENTS.md                                                 # Global repo rules, security, handoff contract
├── pyproject.toml                                            # Python dev deps (pytest, ruff, pyelftools, loguru)
├── renovatе.json -> renovate.json                            # Weekly grouped updates; caps Chaquopy to 17.x
├── settings.gradle.kts                                       # Gradle pluginManagement (mavenCentral, google, chaquo)
├── build.gradle.kts                                          # Root plugins via libs.versions.toml
├── gradle.properties                                         # AndroidX, nonTransitiveRClass, JVM heap
├── gradle/
│   ├── libs.versions.toml                                    # Single version catalog (AGP 8.10.1, Chaquopy 17.2.0, Compose BOM)
│   └── wrapper/gradle-wrapper.properties                     # Gradle 8.14
├── colab/
│   └── bootstrap.sh                                          # Headless Colab setup (uv, gh, actionlint, yamllint, shellcheck)
├── python/
│   ├── AGENTS.md                                             # Scoped rules for beets_bridge (atomic_io, loguru diagnose=False)
│   └── beets_bridge/
│       ├── __init__.py
│       ├── atomic_io.py                                      # Same-FS atomic tag writer, cover embedder, FLAC art=None clearer
│       ├── runtime.py                                        # Single-init beets config/plugins + ephemeral SQLite DB context
│       └── api.py                                            # Stateless JSON API (init, self_test, inspect, group, find, apply)
├── scripts/
│   └── verify_apk_16kb.py                                    # Verifies every lib/arm64-v8a/*.so in APK has PT_LOAD Align >= 0x4000
├── tests/
│   ├── test_repo_config.py                                   # Pins Gradle catalog, Renovate 17.x cap, & AndroidManifest permissions
│   ├── test_atomic_io.py                                     # Pins Review Focus #1 & #2 (FLAC art=None)
│   ├── test_runtime.py                                       # Pins Review Focus #2 (fetchart keys) & #3 (single init)
│   ├── test_api.py                                           # Pins Review Focus #3 (hostile files, cancel) & #4 (lyrics/ISRC/MBIDs)
│   └── test_verify_apk_16kb.py                               # Pins Review Focus #5 (16 KB ELF gate on APK zip)
├── app/
│   ├── AGENTS.md                                             # Scoped rules for Kotlin/Gradle (no Python logic in UI, FGS worker)
│   ├── build.gradle.kts                                      # Two-flavor Chaquopy 17.2.0 DSL (modern Py 3.13 + legacyV7a Py 3.11)
│   ├── proguard-rules.pro
│   └── src/
│       ├── main/
│       │   ├── AndroidManifest.xml                           # API 24-36 storage + dataSync FGS + WakeLock + Notifications
│       │   ├── res/values/{strings.xml,themes.xml}
│       │   └── java/com/beetsandroid/
│       │       ├── BeetsApp.kt                               # Starts Chaquopy AndroidPlatform once
│       │       ├── MainActivity.kt                           # 1-screen Material 3 Smoke-Test UI + Diagnostics copy
│       │       ├── os/
│       │       │   ├── StoragePermissions.kt                 # API 24-29 vs API 30+ permission check & Settings intent
│       │       │   ├── CoverDownscaler.kt                    # Two-pass BitmapFactory resize <=1200x1200 JPEG (<=1 MB)
│       │       │   └── MediaStoreNotifier.kt                 # MediaScannerConnection.scanFile() wrapper
│       │       └── service/
│       │           └── TaggingForegroundService.kt           # Single-threaded dataSync FGS calling beets_bridge + MediaScanner
│       └── test/java/com/beetsandroid/os/
│           ├── StoragePermissionsTest.kt                     # JVM tests for API 24, 29, 30, 35, 36 branching
│           └── CoverDownscalerTest.kt                        # JVM tests for sample-size math (2850x2825 -> <=1200)
├── docs/
│   └── smoke-test-moto-g4.md                                 # Hardware smoke checklist for Moto G4 Plus (Phones 2-5 postponed)
├── reports/
│   └── .gitkeep
└── .github/
    ├── AGENTS.md                                             # Scoped YAML rules (minimal permissions, actionlint, yamllint)
    └── workflows/
        └── ci.yml                                            # Lint + Python pytest + two-flavor APK builds + 16 KB ELF gate
```

---

### Task 1: Repo 2 (`beets-android`) Scaffolding, Nested `AGENTS.md`, Version Catalog, & Renovate

**Files:**
- Create: `AGENTS.md`, `python/AGENTS.md`, `app/AGENTS.md`, `.github/AGENTS.md`
- Create: `pyproject.toml`, `renovate.json`, `colab/bootstrap.sh`, `reports/.gitkeep`
- Create: `gradle/libs.versions.toml`, `gradle/wrapper/gradle-wrapper.properties`, `settings.gradle.kts`, `build.gradle.kts`, `gradle.properties`
- Create: `python/beets_bridge/__init__.py`
- Test: `tests/test_repo_config.py`

**Interfaces:**
- Consumes: Plan 1 live index `https://aviteshmurmu19.github.io/beets-android-wheels/shims/simple/`
- Produces: Declarative Gradle catalog (`libs.versions.toml`) pinning `agp = "8.10.1"`, `kotlin = "2.1.21"`, `chaquopy = "17.2.0"`, `minSdk = "24"`, `compileSdk = "36"`, `targetSdk = "36"` and `renovate.json` capping `com.chaquo.python` to `<18.0.0`

- [ ] **Step 1: Scaffold repo root configs, nested `AGENTS.md`, Gradle root files, and `colab/bootstrap.sh`**
  - `AGENTS.md` (~45 lines): Global Constraints + 5-section `reports/latest-status.md` contract (<120 lines) + Moto G4 Plus–only phone scope (Phones 2–5 postponed).
  - `python/AGENTS.md`, `app/AGENTS.md`, `.github/AGENTS.md` (~25 lines each): scoped rules per subtree.
  - `pyproject.toml`: `requires-python = ">=3.11.5"`, dev deps `["pytest>=8.0", "ruff>=0.8", "loguru>=0.7", "pyelftools>=0.31", "mediafile>=0.18.0", "mutagen>=1.48.0", "beets==2.15.0"]`, `[tool.pytest.ini_options] pythonpath = ["python", "."]`. *(Note: in Colab/CI, `uv sync` or test venv resolves `beets==2.15.0` using Plan 1's `--extra-index-url https://aviteshmurmu19.github.io/beets-android-wheels/shims/simple/` so even desktop/Colab tests run zero-native!)*
  - `gradle/libs.versions.toml`: `agp = "8.10.1"`, `kotlin = "2.1.21"`, `chaquopy = "17.2.0"`, `composeBom = "2026.05.00"` (or latest verified BOM at scaffold time), `activityCompose`, `coreKtx`, `junit4`.
  - `settings.gradle.kts`: `pluginManagement` with `google()`, `mavenCentral()`, `gradlePluginPortal()`; `include(":app")`.
  - `renovate.json`: `extends = ["config:recommended"]`, weekly schedule, package rule matching `com.chaquo.python` with `allowedVersions = "<18.0.0"`.
  - `colab/bootstrap.sh`: `set -euo pipefail`, installs `uv`, `gh`, `actionlint` (using `bash download-actionlint.bash latest "$dir"`!), `yamllint`, `shellcheck`.

- [ ] **Step 2: Write failing test in `tests/test_repo_config.py`**
```python
import json
import tomllib
from pathlib import Path

def test_version_catalog_and_renovate_cap_chaquopy():
    catalog = tomllib.loads(Path("gradle/libs.versions.toml").read_text(encoding="utf-8"))
    versions = catalog["versions"]
    assert versions["chaquopy"] == "17.2.0"
    assert versions["agp"].startswith("8.10.") or versions["agp"].startswith("8.11.")
    assert versions["minSdk"] == "24"
    assert versions["compileSdk"] == "36"
    assert versions["targetSdk"] == "36"

    renovate = json.loads(Path("renovate.json").read_text(encoding="utf-8"))
    rules = renovate.get("packageRules", [])
    assert any(
        "com.chaquo.python" in str(r.get("matchPackageNames", []))
        and r.get("allowedVersions") == "<18.0.0"
        for r in rules
    )
```

- [ ] **Step 3: Run test to verify pass after scaffolding (or RED before creating files)**
Run: `uv run pytest tests/test_repo_config.py -v && shellcheck colab/bootstrap.sh`
Expected: PASS

- [ ] **Step 4: Commit**
```bash
git add AGENTS.md python/ app/AGENTS.md .github/AGENTS.md pyproject.toml renovate.json colab/bootstrap.sh reports/.gitkeep gradle/ settings.gradle.kts build.gradle.kts gradle.properties tests/test_repo_config.py
git commit -m "scaffold beets-android repo, nested AGENTS.md, version catalog, and Renovate rules"
```

---

### Task 2: Same-Filesystem Atomic Audio Tagging & Artwork Writer (`python/beets_bridge/atomic_io.py`)

**Files:**
- Create: `python/beets_bridge/atomic_io.py`
- Test: `tests/test_atomic_io.py`

**Interfaces:**
- Consumes: `mediafile.MediaFile`, `mutagen`, `loguru.logger`
- Produces (`python/beets_bridge/atomic_io.py`):
  - `atomic_tag_file(target: Path, cache_dir: Path, mutator: Callable[[Path], None]) -> None`
  - `embed_jpeg_cover(audio_path: Path, jpeg_bytes: bytes, if_empty: bool = True) -> bool`
  - `clear_artwork(audio_path: Path) -> None`

- [ ] **Step 1: Write failing tests in `tests/test_atomic_io.py` (pins Review Focus #1 & #2 FLAC artwork clear)**
```python
import subprocess
from pathlib import Path
import mutagen.flac
import pytest
from mediafile import MediaFile
from beets_bridge.atomic_io import atomic_tag_file, clear_artwork, embed_jpeg_cover

def _make_audio(path: Path, codec: str) -> Path:
    subprocess.run(
        ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
         "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100:duration=0.5",
         "-c:a", codec, str(path)],
        check=True,
    )
    return path

def test_atomic_tag_file_preserves_original_on_mutator_failure_and_cleans_tmp(tmp_path: Path):
    music_dir = tmp_path / "music"
    cache_dir = tmp_path / "cache"
    music_dir.mkdir(); cache_dir.mkdir()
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

def test_embed_jpeg_cover_if_empty_and_flac_clear_artwork(tmp_path: Path):
    target = _make_audio(tmp_path / "track.flac", "flac")
    # Minimal valid 1x1 JPEG header bytes (or PIL/ffmpeg-generated tiny JPEG)
    jpg1 = tmp_path / "c1.jpg"
    jpg2 = tmp_path / "c2.jpg"
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "color=red:s=16x16", "-frames:v", "1", str(jpg1)], check=True)
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "color=blue:s=16x16", "-frames:v", "1", str(jpg2)], check=True)

    assert embed_jpeg_cover(target, jpg1.read_bytes(), if_empty=True) is True
    assert embed_jpeg_cover(target, jpg2.read_bytes(), if_empty=True) is False
    assert MediaFile(target).art == jpg1.read_bytes()

    clear_artwork(target)
    assert MediaFile(target).art is None
    assert len(mutagen.flac.FLAC(target).pictures) == 0
```

- [ ] **Step 2: Run test to verify it fails**
Run: `uv run pytest tests/test_atomic_io.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'beets_bridge.atomic_io'`

- [ ] **Step 3: Implement `python/beets_bridge/atomic_io.py`**
  - `atomic_tag_file(target, cache_dir, mutator)`:
    1. Copy `target` to a unique temp file in `cache_dir` (preserving `target.suffix` so `mediafile`/`mutagen` detects format).
    2. Invoke `mutator(cache_copy)`.
    3. Copy `cache_copy` into a unique hidden sibling temp file in `target.parent` (`f".{target.name}.{uuid4().hex}.tmp"`), `os.fsync(fd)` before closing.
    4. Atomically swap with `os.replace(sibling_tmp, target)` (guaranteed same filesystem, zero `EXDEV`).
    5. In `finally:`, unlink `cache_copy` and any leftover `sibling_tmp` if swap did not complete.
  - `embed_jpeg_cover(audio_path, jpeg_bytes, if_empty=True) -> bool`: open `MediaFile(audio_path)`; if `if_empty and mf.art`: return `False`; set `mf.art = jpeg_bytes; mf.save()`; return `True`.
  - `clear_artwork(audio_path)`: open `MediaFile(audio_path)`, set `mf.art = None; mf.save()` (handles `mediafile 0.18.0` FLAC `PICTURE` bug).

- [ ] **Step 4: Run tests and ruff to verify pass**
Run: `uv run pytest tests/test_atomic_io.py -v && uv run ruff check python tests/test_atomic_io.py`
Expected: PASS

- [ ] **Step 5: Commit**
```bash
git add python/beets_bridge/atomic_io.py tests/test_atomic_io.py
git commit -m "add same-filesystem atomic audio tagger and FLAC artwork clearer"
```

---

### Task 3: Single-Init Ephemeral `beets` Runtime & Safe Config (`python/beets_bridge/runtime.py`)

**Files:**
- Create: `python/beets_bridge/runtime.py`
- Test: `tests/test_runtime.py`

**Interfaces:**
- Consumes: `beets.config`, `beets.library.Library`, `beets.plugins`, `loguru.logger`
- Produces (`python/beets_bridge/runtime.py`):
  - `FORBIDDEN_FETCHART_KEYS: frozenset[str] = frozenset({"minwidth", "maxwidth", "enforce_ratio", "max_filesize", "deinterlace", "cover_format"})`
  - `configure_logging(log_jsonl: Path | None = None) -> None` (`diagnose=False`)
  - `init_runtime(cache_dir: Path, user_agent: str = "BeetsAndroid/0.1") -> None` (idempotent; configures `beets.config` once, loads `["musicbrainz", "fetchart", "embedart", "fromfilename"]` once, asserts zero `FORBIDDEN_FETCHART_KEYS` are set)
  - `open_ephemeral_library(cache_dir: Path) -> Iterator[Library]` (context manager creating a fresh SQLite DB file in `cache_dir` and deleting it on exit)

- [ ] **Step 1: Write failing tests in `tests/test_runtime.py` (pins Review Focus #2 & #3)**
```python
from pathlib import Path
from beets import config, plugins
from beets_bridge.runtime import FORBIDDEN_FETCHART_KEYS, init_runtime, open_ephemeral_library

def test_init_runtime_is_idempotent_and_forbids_pil_fetchart_keys(tmp_path: Path):
    init_runtime(tmp_path, user_agent="BeetsAndroidTest/0.1")
    listeners_first = {k: len(v) for k, v in plugins._classes_listeners().items()} if hasattr(plugins, "_classes_listeners") else len(plugins._instances)
    init_runtime(tmp_path, user_agent="BeetsAndroidTest/0.1")
    listeners_second = {k: len(v) for k, v in plugins._classes_listeners().items()} if hasattr(plugins, "_classes_listeners") else len(plugins._instances)
    assert listeners_first == listeners_second

    fetchart_cfg = config["fetchart"].flatten()
    for bad_key in FORBIDDEN_FETCHART_KEYS:
        assert not fetchart_cfg.get(bad_key), f"Forbidden PIL fetchart key enabled: {bad_key}"

def test_open_ephemeral_library_creates_and_cleans_up_db(tmp_path: Path):
    init_runtime(tmp_path)
    with open_ephemeral_library(tmp_path) as lib:
        db_path = Path(lib.path.decode("utf-8") if isinstance(lib.path, bytes) else lib.path)
        assert db_path.exists()
    assert not db_path.exists()
```

- [ ] **Step 2: Run test to verify it fails**
Run: `uv run pytest tests/test_runtime.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'beets_bridge.runtime'`

- [ ] **Step 3: Implement `python/beets_bridge/runtime.py`**
Guard one-time initialization with a module-level `_INITIALIZED` flag + `threading.Lock()`. Set `beets.config` strictly once: `import.write = False`, `import.copy = False`, `import.move = False`, `plugins = ["musicbrainz", "fetchart", "embedart", "fromfilename"]`, `embedart.ifempty = True`, `musicbrainz.useragent` / custom User-Agent, and explicitly unset/zero all 6 `FORBIDDEN_FETCHART_KEYS` (`minwidth`, `maxwidth`, `enforce_ratio`, `max_filesize`, `deinterlace`, `cover_format`). Call `plugins.load_plugins(...)` and `plugins.find_plugins()` once. In `open_ephemeral_library(cache_dir)`, create a temp `.db` inside `cache_dir`, yield `Library(str(db_path))`, close cleanly in `finally:`, and unlink the `.db` (plus `-wal`/`-shm` if present).

- [ ] **Step 4: Run tests and ruff to verify pass**
Run: `uv run pytest tests/test_runtime.py -v && uv run ruff check python tests/test_runtime.py`
Expected: PASS

- [ ] **Step 5: Commit**
```bash
git add python/beets_bridge/runtime.py tests/test_runtime.py
git commit -m "add single-init beets runtime with ephemeral SQLite DB and PIL-safe config"
```

---

### Task 4: Headless JSON Bridge API (`python/beets_bridge/api.py`)

**Files:**
- Create: `python/beets_bridge/api.py`
- Test: `tests/test_api.py`

**Interfaces:**
- Consumes: `beets_bridge.atomic_io.{atomic_tag_file, embed_jpeg_cover, clear_artwork}`, `beets_bridge.runtime.{init_runtime, open_ephemeral_library}`, `beets.autotag.{tag_album, tag_item, AlbumMatch}`, `beets.importer.albums_in_dir`, `mediafile.MediaFile`
- Produces (`python/beets_bridge/api.py`, all return JSON strings for clean Chaquopy Kotlin interop):
  - `init_bridge(cache_dir: str, user_agent: str = "BeetsAndroid/0.1") -> str`
  - `run_self_test(cache_dir: str) -> str` → JSON `{"ok": bool, "python_version": str, "page_size": int, "shims": dict[str, str], "checks": dict[str, bool], "error": str | None}`
  - `inspect_folder(folder_path: str) -> str` → JSON `{"folder": str, "files": [...], "errors": [...]}`
  - `group_albums(folder_path: str) -> str` → JSON `{"groups": [{"dir": str, "paths": [str, ...]}], "errors": [...]}`
  - `find_matches(paths: list[str], search_id: str | None = None, artist: str | None = None, album: str | None = None, singleton: bool = False) -> str` → JSON `{"candidates": [...], "error": str | None}`
  - `apply_match(paths: list[str], match_payload_json: str, cover_jpeg_bytes: bytes | None = None, overwrite_cover: bool = False, progress_cb: Callable[[int, int, str], None] | None = None, cancel_check: Callable[[], bool] | None = None) -> str` → JSON `{"tagged": [str, ...], "skipped": [str, ...], "errors": [{"path": str, "error": str}], "cancelled": bool}`

- [ ] **Step 1: Write failing tests in `tests/test_api.py` (pins Review Focus #3 & #4)**
```python
import json
import subprocess
from pathlib import Path
import mutagen.mp4
from mediafile import MediaFile
from beets_bridge import api

def _make_m4a(path: Path, title: str, artist: str) -> Path:
    subprocess.run(
        ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
         "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100:duration=1",
         "-c:a", "aac", "-b:a", "128k", str(path)],
        check=True,
    )
    mf = MediaFile(path)
    mf.title = title
    mf.artist = artist
    mf.lyrics = "[00:22.11] 飛び散る 恋のつぶては"
    mf.isrc = "JPFL08510330"
    mf.save()
    return path

def test_run_self_test_reports_ok_and_pure_python_shims(tmp_path: Path):
    api.init_bridge(str(tmp_path / "cache"))
    res = json.loads(api.run_self_test(str(tmp_path / "cache")))
    assert res["ok"] is True
    assert res["checks"]["assign_items"] is True
    assert res["checks"]["levenshtein_cjk"] is True
    assert res["checks"]["atomic_m4a_roundtrip"] is True

def test_inspect_folder_isolates_corrupted_zero_byte_and_unicode_files(tmp_path: Path):
    api.init_bridge(str(tmp_path / "cache"))
    folder = tmp_path / "album"
    folder.mkdir()
    good = _make_m4a(folder / "[1977.06.25] $100 'Quote' 翼に乗せて.m4a", "翼に乗せて", "山下達郎")
    bad = folder / "broken.m4a"
    bad.write_bytes(b"")

    out = json.loads(api.inspect_folder(str(folder)))
    assert [Path(f["path"]).name for f in out["files"]] == [good.name]
    assert len(out["errors"]) == 1
    assert "broken.m4a" in out["errors"][0]["path"]

def test_apply_match_preserves_lyrics_isrc_writes_mbids_and_honors_cancel(tmp_path: Path):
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
            str(t1): {"title": "16 BEAT", "artist": "杏里", "track": 1, "tracktotal": 2, "disc": 1, "disctotal": 1,
                      "mb_artistid": "2e178faf-fbe6-44b3-8339-1b13e8ecc754",
                      "mb_releasetrackid": "4e8bc01a-61eb-32fd-b04c-7ee0c873fee0",
                      "mb_trackid": "58828846-77e9-43d4-9f65-7cdf299f25ba"},
            str(t2): {"title": "瞳は永遠の香り", "artist": "杏里", "track": 2, "tracktotal": 2, "disc": 1, "disctotal": 1,
                      "mb_artistid": "2e178faf-fbe6-44b3-8339-1b13e8ecc754",
                      "mb_releasetrackid": "0d44e198-9085-308a-8459-cf6155d6da98",
                      "mb_trackid": "e822a330-1fed-4ae1-b84a-ca034fd17ed3"},
        },
    }
    calls = 0
    def cancel_after_first() -> bool:
        nonlocal calls
        calls += 1
        return calls > 1

    res = json.loads(api.apply_match([str(t1), str(t2)], json.dumps(payload), cancel_check=cancel_after_first))
    assert res["cancelled"] is True
    assert res["tagged"] == [str(t1)]
    assert str(t2) not in res["tagged"]

    # Verify str keys (mutagen >= 2.0), preserved lyrics & ISRC, and all 6 MBIDs on t1
    mp4 = mutagen.mp4.MP4(t1)
    assert mp4["\xa9nam"] == ["16 BEAT"]
    assert mp4["\xa9lyr"] == ["[00:22.11] 飛び散る 恋のつぶては"]
    assert "----:com.apple.iTunes:ISRC" in mp4
    for atom in (
        "MusicBrainz Album Id", "MusicBrainz Release Group Id",
        "MusicBrainz Artist Id", "MusicBrainz Album Artist Id",
        "MusicBrainz Release Track Id", "MusicBrainz Track Id",
    ):
        assert f"----:com.apple.iTunes:{atom}" in mp4
```

- [ ] **Step 2: Run test to verify it fails**
Run: `uv run pytest tests/test_api.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'beets_bridge.api'`

- [ ] **Step 3: Implement `python/beets_bridge/api.py`**
  - `init_bridge(cache_dir, user_agent)`: stores `_CACHE_DIR`, calls `init_runtime(Path(cache_dir), user_agent)`, returns `{"ok": True}`.
  - `run_self_test(cache_dir)`: checks `os.sysconf("SC_PAGE_SIZE")`, `sys.version`, module `__file__` paths for `numpy`/`lap`/`jellyfish`/`yaml`, runs `lap.lapjv([[0.1, 0.9], [0.9, 0.1]], extend_cost=True)`, `jellyfish.levenshtein_distance("悲しみがとまらない", "悲しみが止まらない") == 1`, and an atomic write check on a tiny temp file inside `cache_dir` (no ffmpeg dependency on Android—embed a tiny 2 KB pre-built silent `.m4a` fixture in `python/beets_bridge/fixtures/silence.m4a` for the on-device atomic round-trip test!).
  - `inspect_folder(folder_path)`: iterates supported audio files (`.m4a`, `.mp3`, `.flac`, `.ogg`, `.opus`, `.wav`), reads via `MediaFile`, catches `(ReadError, OSError)` per file into `errors[]`.
  - `group_albums(folder_path)`: groups audio files using `beets.importer.albums_in_dir` / directory grouping, isolating unreadable files.
  - `find_matches(...)`: uses `open_ephemeral_library`, `beets.autotag.tag_album` (or `tag_item` when `singleton=True`), passes `search_ids=[search_id]` when supplied, serializes top candidates with exact per-file track mapping + missing/extra lists + CAA URL (`https://coverartarchive.org/release/<mbid>/front-1200`).
  - `apply_match(...)`: iterates `paths` sequentially, checking `cancel_check()` BEFORE each file; for each file calls `atomic_tag_file(Path(p), _CACHE_DIR, mutator)` where `mutator` writes only the mapped fields + MBIDs via `MediaFile` (leaving `lyrics`, `isrc`, and `replaygain_*` intact!) and optionally calls `embed_jpeg_cover(work_copy, cover_jpeg_bytes, if_empty=not overwrite_cover)`; invokes `progress_cb(done, total, p)`; catches per-file `(ReadError, WriteError, OSError)` into `errors[]`.

- [ ] **Step 4: Run tests and ruff to verify pass**
Run: `uv run pytest tests/test_api.py -v && uv run ruff check python tests/test_api.py`
Expected: PASS

- [ ] **Step 5: Commit**
```bash
git add python/beets_bridge/api.py python/beets_bridge/fixtures/silence.m4a tests/test_api.py
git commit -m "add headless JSON beets_bridge API with atomic writes, cancellation, and lyric preservation"
```

---

### Task 5: Android App Gradle Configuration (`modern` + `legacyV7a` Flavors) & Manifest

**Files:**
- Create: `app/build.gradle.kts`
- Create: `app/proguard-rules.pro`
- Create: `app/src/main/AndroidManifest.xml`
- Create: `app/src/main/res/values/strings.xml`
- Create: `app/src/main/res/values/themes.xml`
- Modify: `tests/test_repo_config.py`

**Interfaces:**
- Consumes: `gradle/libs.versions.toml`, `python/beets_bridge/`, live Plan 1 index `https://aviteshmurmu19.github.io/beets-android-wheels/shims/simple/`
- Produces: Gradle targets `assembleModernDebug` (Py 3.13, `arm64-v8a`+`x86_64`) and `assembleLegacyV7aDebug` (Py 3.11, `armeabi-v7a`)

- [ ] **Step 1: Write failing manifest/Gradle contract test in `tests/test_repo_config.py` (pins Review Focus #5)**
```python
import xml.etree.ElementTree as ET
from pathlib import Path

def test_android_manifest_declares_api24_to_36_storage_and_fgs():
    ns = "{http://schemas.android.com/apk/res/android}"
    tree = ET.parse(Path("app/src/main/AndroidManifest.xml"))
    root = tree.getroot()
    perms = {el.attrib[f"{ns}name"]: el.attrib for el in root.findall("uses-permission")}
    assert "android.permission.INTERNET" in perms
    assert "android.permission.FOREGROUND_SERVICE" in perms
    assert "android.permission.FOREGROUND_SERVICE_DATA_SYNC" in perms
    assert "android.permission.MANAGE_EXTERNAL_STORAGE" in perms
    assert "android.permission.WRITE_EXTERNAL_STORAGE" in perms
    assert perms["android.permission.WRITE_EXTERNAL_STORAGE"].get(f"{ns}maxSdkVersion") == "29"
    app_el = root.find("application")
    assert app_el is not None
    assert app_el.attrib.get(f"{ns}requestLegacyExternalStorage") == "true"

def test_app_gradle_configures_two_chaquopy_flavors_and_shims_index():
    txt = Path("app/build.gradle.kts").read_text(encoding="utf-8")
    assert "aviteshmurmu19.github.io/beets-android-wheels/shims/simple/" in txt
    assert 'getByName("modern")' in txt and 'version = "3.13"' in txt
    assert 'getByName("legacyV7a")' in txt and 'version = "3.11"' in txt
    assert 'beets==2.15.0' in txt
```

- [ ] **Step 2: Run test to verify it fails**
Run: `uv run pytest tests/test_repo_config.py -v`
Expected: FAIL with `FileNotFoundError`

- [ ] **Step 3: Create `app/build.gradle.kts`, `app/proguard-rules.pro`, `AndroidManifest.xml`, and base resources**
  - `app/build.gradle.kts`:
    - Apply `android.application`, `kotlin.android`, `kotlin.compose`, and `chaquopy` (`com.chaquo.python`).
    - `android`: `namespace = "com.beetsandroid"`, `compileSdk = 36`, `defaultConfig { applicationId = "com.beetsandroid"; minSdk = 24; targetSdk = 36 }`, `flavorDimensions += "abi"`, `productFlavors { create("modern") { dimension = "abi"; ndk { abiFilters += listOf("arm64-v8a", "x86_64") } }; create("legacyV7a") { dimension = "abi"; ndk { abiFilters += listOf("armeabi-v7a") } } }`.
    - Top-level `chaquopy` block (verified Chaquopy 17.2 Kotlin DSL):
      ```kotlin
      chaquopy {
          defaultConfig {
              pip {
                  options("--extra-index-url", "https://aviteshmurmu19.github.io/beets-android-wheels/shims/simple/")
                  install("beets==2.15.0")
                  install("loguru")
              }
          }
          sourceSets {
              getByName("main") {
                  srcDir("../python")
              }
          }
          productFlavors {
              getByName("modern") { version = "3.13" }
              getByName("legacyV7a") { version = "3.11" }
          }
      }
      ```
  - `app/src/main/AndroidManifest.xml`: declare `INTERNET`, `WAKE_LOCK`, `POST_NOTIFICATIONS`, `FOREGROUND_SERVICE`, `FOREGROUND_SERVICE_DATA_SYNC`, `WRITE_EXTERNAL_STORAGE` (`maxSdkVersion="29"`), `READ_EXTERNAL_STORAGE` (`maxSdkVersion="32"`), `READ_MEDIA_AUDIO`, `MANAGE_EXTERNAL_STORAGE`; set `android:name=".BeetsApp"` and `android:requestLegacyExternalStorage="true"` on `<application>`; declare `MainActivity` and `TaggingForegroundService` with `android:foregroundServiceType="dataSync"`.

- [ ] **Step 4: Run test to verify pass**
Run: `uv run pytest tests/test_repo_config.py -v`
Expected: PASS

- [ ] **Step 5: Commit**
```bash
git add app/build.gradle.kts app/proguard-rules.pro app/src/main/AndroidManifest.xml app/src/main/res/ tests/test_repo_config.py
git commit -m "configure two-flavor Chaquopy 17.2 Gradle module and API 24-36 manifest"
```

---

### Task 6: Native Kotlin OS Plumbing (Storage, Cover Downscaler, MediaScanner, & Foreground Service)

**Files:**
- Create: `app/src/main/java/com/beetsandroid/os/StoragePermissions.kt`
- Create: `app/src/main/java/com/beetsandroid/os/CoverDownscaler.kt`
- Create: `app/src/main/java/com/beetsandroid/os/MediaStoreNotifier.kt`
- Create: `app/src/main/java/com/beetsandroid/service/TaggingForegroundService.kt`
- Test: `app/src/test/java/com/beetsandroid/os/StoragePermissionsTest.kt`
- Test: `app/src/test/java/com/beetsandroid/os/CoverDownscalerTest.kt`

**Interfaces:**
- Consumes: Chaquopy `Python.getInstance().getModule("beets_bridge.api")` (Task 4)
- Produces:
  - `StoragePermissions.requiredMode(sdkInt: Int): StorageMode` (`LEGACY_RUNTIME` for 24–29, `ALL_FILES_ACCESS` for 30+) + `hasAccess(context: Context): Boolean` + `allFilesSettingsIntent(packageName: String): Intent`
  - `CoverDownscaler.computeSampleSize(width: Int, height: Int, maxDim: Int = 1200): Int` + `downscaleToJpeg(rawBytes: ByteArray, maxDim: Int = 1200, quality: Int = 88): ByteArray?`
  - `MediaStoreNotifier.scanPaths(context: Context, paths: List<String>)`
  - `TaggingForegroundService` exposing `StateFlow<ServiceState>` (idle / running / progress / lastJson / error) and intents for `ACTION_SELF_TEST`, `ACTION_FIND_MATCHES`, `ACTION_APPLY_MATCH`, `ACTION_CANCEL`

- [ ] **Step 1: Write failing JVM unit tests in `StoragePermissionsTest.kt` and `CoverDownscalerTest.kt`**
  - `StoragePermissionsTest`: assert `requiredMode(24) == LEGACY_RUNTIME`, `requiredMode(29) == LEGACY_RUNTIME`, `requiredMode(30) == ALL_FILES_ACCESS`, `requiredMode(36) == ALL_FILES_ACCESS`.
  - `CoverDownscalerTest`: assert `computeSampleSize(2850, 2825, 1200) == 2`, `computeSampleSize(1200, 1196, 1200) == 1`, `computeSampleSize(4800, 4800, 1200) == 4`, `computeSampleSize(0, 0, 1200) == 1`.

- [ ] **Step 2: Implement `StoragePermissions.kt`, `CoverDownscaler.kt`, `MediaStoreNotifier.kt`, and `TaggingForegroundService.kt`**
  - `CoverDownscaler`: two-pass `BitmapFactory` (`inJustDecodeBounds = true`, compute power-of-2 `inSampleSize`, decode with `RGB_565` or `ARGB_8888`, scale to exact `<= 1200×1200` if still oversized, compress to JPEG quality 88, recycle bitmaps immediately so Moto G4 stays well under heap cap).
  - `TaggingForegroundService`: uses a single-threaded `Executors.newSingleThreadExecutor()`, acquires partial `WakeLock` with 15-minute safety timeout (always released in `finally`), calls `startForeground(101, notification, FOREGROUND_SERVICE_TYPE_DATA_SYNC)` on API 29+/34+ and `startForeground(101, notification)` on API 24–28, initializes `beets_bridge.api.init_bridge(cacheDir.absolutePath)` once on the worker thread, runs `apply_match` passing a cancellation flag (`AtomicBoolean`), and calls `MediaStoreNotifier.scanPaths(this, taggedPaths)` immediately after any successful write.

- [ ] **Step 3: Commit** (JVM tests run cleanly in Task 8 CI once Gradle wrapper is verified; run locally if JDK/Android SDK is available)
```bash
git add app/src/main/java/com/beetsandroid/os/ app/src/main/java/com/beetsandroid/service/ app/src/test/
git commit -m "add Kotlin storage adapter, BitmapFactory cover downscaler, MediaScanner, and dataSync Foreground Service"
```

---

### Task 7: Minimal 1-Screen Material 3 Smoke-Test UI (`BeetsApp.kt` & `MainActivity.kt`)

**Files:**
- Create: `app/src/main/java/com/beetsandroid/BeetsApp.kt`
- Create: `app/src/main/java/com/beetsandroid/MainActivity.kt`

**Interfaces:**
- Consumes: `StoragePermissions`, `TaggingForegroundService` (`StateFlow<ServiceState>`)
- Produces: Installable 1-screen Material 3 Smoke APK for hardware verification on Moto G4 Plus (`legacyV7a`) and future `v8a` phones

- [ ] **Step 1: Implement `BeetsApp.kt`**
In `Application.onCreate()`, start Chaquopy if not already started (`if (!Python.isStarted()) Python.start(AndroidPlatform(this))`).

- [ ] **Step 2: Implement `MainActivity.kt`**
Clean single-screen Jetpack Compose Material 3 UI observing `TaggingForegroundService.state`:
  1. **Device & Permission Card:** Shows `Build.VERSION.SDK_INT`, `Build.SUPPORTED_ABIS[0]`, `BuildConfig.FLAVOR`, storage permission status + 1-tap Grant button (launches runtime `WRITE_EXTERNAL_STORAGE` on API 24–29 or `ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION` on API 30+, plus `POST_NOTIFICATIONS` on API 33+).
  2. **Offline Self-Test Button:** Dispatches `ACTION_SELF_TEST` to `TaggingForegroundService`, renders `SC_PAGE_SIZE`, Python version, shim module paths, and atomic `.m4a` round-trip PASS/FAIL.
  3. **Live Folder Smoke Test Card:** Text field for folder path (default `/storage/emulated/0/Music/To_Convert`), optional MusicBrainz `/release/` URL field, **Find Matches** button → displays top candidate summary → **Apply in Foreground Service** + **Cancel** button (so the owner can lock the screen or switch apps mid-write to verify background survival + MediaStore refresh in Namida/Poweramp!).
  4. **Copy Diagnostics Button:** Copies a compact Markdown report (device info + self-test JSON + last run JSON) to the Android clipboard for pasting back to agents.

- [ ] **Step 3: Commit**
```bash
git add app/src/main/java/com/beetsandroid/BeetsApp.kt app/src/main/java/com/beetsandroid/MainActivity.kt
git commit -m "add 1-screen Material 3 smoke-test activity and Chaquopy bootstrap"
```

---

### Task 8: APK 16 KB ELF Verifier (`scripts/verify_apk_16kb.py`), GitHub Actions CI (`ci.yml`), & Moto G4 Plus Test Guide

**Files:**
- Create: `scripts/verify_apk_16kb.py`
- Test: `tests/test_verify_apk_16kb.py`
- Create: `.github/workflows/ci.yml`
- Create: `docs/smoke-test-moto-g4.md`
- Create: `reports/latest-status.md`

**Interfaces:**
- Consumes: built APKs from `./gradlew assembleModernDebug assembleLegacyV7aDebug`, `pyelftools.elf.elffile.ELFFile`
- Produces:
  - `verify_apk_16kb(apk_path: Path) -> tuple[bool, list[str], int]` (returns `(ok, errors, so_count)` checking EVERY `lib/arm64-v8a/*.so` inside an APK for `PT_LOAD` `p_align >= 0x4000`)
  - GitHub Actions workflow `.github/workflows/ci.yml` producing downloadable debug APK artifacts (`beets-android-modern-debug.apk`, `beets-android-legacyV7a-debug.apk`)

- [ ] **Step 1: Write failing tests in `tests/test_verify_apk_16kb.py` (pins Review Focus #5)**
```python
import struct
import zipfile
from pathlib import Path
from scripts.verify_apk_16kb import verify_apk_16kb

def _elf64(p_align: int) -> bytes:
    ehdr = struct.pack("<16sHHIQQQIHHHHHH", b"\x7fELF\x02\x01\x01" + b"\x00" * 9, 3, 183, 1, 0, 64, 0, 0, 64, 56, 1, 0, 0, 0)
    phdr = struct.pack("<IIQQQQQQ", 1, 5, 0, 0, 0, 120, 120, p_align)
    return ehdr + phdr

def test_verify_apk_16kb_passes_0x4000_and_rejects_0x1000(tmp_path: Path):
    good = tmp_path / "good.apk"
    with zipfile.ZipFile(good, "w") as zf:
        zf.writestr("lib/arm64-v8a/libpython3.13.so", _elf64(0x4000))
    ok, errs, count = verify_apk_16kb(good)
    assert ok is True and errs == [] and count == 1

    bad = tmp_path / "bad.apk"
    with zipfile.ZipFile(bad, "w") as zf:
        zf.writestr("lib/arm64-v8a/libbad.so", _elf64(0x1000))
    ok2, errs2, count2 = verify_apk_16kb(bad)
    assert ok2 is False and count2 == 1
    assert any("libbad.so" in e and "0x1000" in e for e in errs2)
```

- [ ] **Step 2: Run test to verify it fails, then implement `scripts/verify_apk_16kb.py`**
Run: `uv run pytest tests/test_verify_apk_16kb.py -v`
Expected: FAIL, then implement `verify_apk_16kb()` (also fail if `so_count == 0` so an empty/wrong APK cannot false-pass!) and re-run to PASS.

- [ ] **Step 3: Write `.github/workflows/ci.yml`, `docs/smoke-test-moto-g4.md`, and `reports/latest-status.md`**
  - `.github/workflows/ci.yml`:
    - Triggers: `pull_request`, `push` (`main`), `workflow_dispatch`.
    - Top-level `permissions: { contents: read }`.
    - Job 1 (`Lint and Python tests`): runs `actionlint`, `yamllint`, `shellcheck colab/bootstrap.sh`, `uv run ruff check python scripts tests`, `uv run pytest -v` (installs `beets==2.15.0` from Plan 1's `/shims/simple/` index so CI proves zero-native compatibility continuously!).
    - Job 2 (`Build two-flavor APKs & 16 KB check`, `runs-on: ubuntu-latest`, needs Job 1):
      - Sets up JDK 17 (`actions/setup-java@v4`), installs BOTH Python `3.11` and `3.13` via `astral-sh/setup-uv` + `uv python install 3.11 3.13` (adds both to `PATH` for Chaquopy `buildPython` auto-detection!).
      - Runs `./gradlew testModernDebugUnitTest testLegacyV7aDebugUnitTest assembleModernDebug assembleLegacyV7aDebug --no-daemon`.
      - Runs `uv run python -m scripts.verify_apk_16kb app/build/outputs/apk/modern/debug/app-modern-debug.apk`.
      - Appends APK sizes (MB) + `.so` 16 KB alignment count to `$GITHUB_STEP_SUMMARY`.
      - Uploads both APKs as workflow artifacts (`beets-android-modern-debug`, `beets-android-legacyV7a-debug`).
  - `docs/smoke-test-moto-g4.md`: concise 6-step hardware test checklist for **Moto G4 Plus (Android 7 `armeabi-v7a`)** using `app-legacyV7a-debug.apk` (install, grant storage, run Offline Self-Test, run Live Folder Tagging on a test copy with screen locked for 30s, verify tags in Namida/Poweramp, tap Copy Diagnostics). Explicitly mark Phones 2–5 as **POSTPONED**.
  - `reports/latest-status.md`: initial 5-section handoff summary (<120 lines).

- [ ] **Step 4: Run all local lint and test gates**
Run: `uv run pytest -v && uv run ruff check python scripts tests && actionlint && yamllint -d "{extends: relaxed, rules: {line-length: {max: 140}}}" .github/workflows && shellcheck colab/bootstrap.sh`
Expected: Exit code `0` across all checks

- [ ] **Step 5: Commit & open PR**
```bash
git add scripts/verify_apk_16kb.py tests/test_verify_apk_16kb.py .github/workflows/ci.yml docs/smoke-test-moto-g4.md reports/latest-status.md
git commit -m "add 16KB APK verifier, two-flavor CI workflow, and Moto G4 smoke-test guide"
```
Wait for GitHub Actions to build both `modern` and `legacyV7a` debug APKs cleanly and pass the 16 KB ELF check, then download `app-legacyV7a-debug.apk` onto the **Moto G4 Plus (Android 7 `v7a`)** and run `docs/smoke-test-moto-g4.md` before starting Plan 3 (full Material 3 UI).

---

## Execution Handoff

Plan complete — save it to `docs/superpowers/plans/2026-12-16-beets-android-stage3a-bridge-and-smoke-apk.md` (execute only after Plan 1's `/shims/simple/` index is live and verified). Please review the plan. Which execution approach would you prefer OpenCode to use?

- **Subagent-driven** - A fresh subagent implements each task and a fresh reviewer checks it before the next one starts, then a whole-branch review at the end. Most thorough; costs a fresh context per task and per review.
- **Native** - One agent implements every task sequentially in a session, then one fresh reviewer on the most capable model checks the whole branch. Cheapest and fastest; no independent review until the end. Runs well with a mid-tier session model, since the plan carries the design.

For this plan I recommend **Subagent-driven**, because Tasks 2–4 build safety-critical audio file I/O (`atomic_tag_file`, FLAC `art=None`, lyric preservation, cancellation) and Tasks 5–8 cross the Python↔Chaquopy↔Kotlin Foreground Service boundary where an unreviewed interface or manifest bug could corrupt user audio files or break Android 7/10/16 runtime permissions. Does the plan capture what you want, and which approach should we use?