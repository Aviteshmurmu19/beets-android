# Stage 3A Status

## 1. Stage & current goal
- Stage 3A (`beets_bridge` + two-flavor Smoke APK), Repo 2 `beets-android`.
- All 8 Stage 3A tasks + Android cache-copy fix merged on `main` @ `119a34f`;
  Moto G4 Plus (`legacyV7a`) hardware smoke attempt 1 failed on Android FUSE
  metadata copy, and smoke attempt 2 is held while we add persistent,
  traceback-rich device diagnostics (owner requirement: good device logs).
- Current goal: merge diagnostics PRs (Python lane GLM, Kotlin lane Deepseek),
  rebuild `legacyV7a`, reinstall, rerun smoke with automated log capture.

## 2. State
- `main` @ `119a34f` (PR #2 `dc87435`, PR #3 `375ad95`, PR #4 `35fa301`,
  PR #5 `119a34f`); `protect-main` ruleset active (required checks
  `Lint and Python tests`, `Build two-flavor APKs & 16 KB check`).
- PR #5 (`fix/stage3a-android-cache-copy`): `atomic_io.py` `shutil.copy2` →
  `shutil.copyfile` + regression test; merged on owner authorization; main CI
  `50061939019` both jobs SUCCESS.
- Fixed APK pushed to Moto G4 Plus as fallback (not yet smoke-tested):
  `app-legacyV7a-debug.apk` sha256
  `341e2d4591c1f2e88a0c9a14c3f2eec71b1f96598eba1177f90c171b0559549d`
  (30,684,770 bytes) at `/sdcard/Download/` + Termux home + Drive
  `handover-2026-12-17/`.
- Diagnostics branch (GLM Python lane): `feat/stage3a-diagnostics-python`
  (base `119a34f`): full `traceback` in error payloads, self-test `tracebacks`
  + `diagnostics`, persistent `cache_dir/logs/bridge.jsonl` loguru sink
  (`diagnose=False`), `get_bridge_log(cache_dir, max_lines)` JSON tail API.
- Diagnostics branch (Deepseek Kotlin lane): `feat/stage3a-diagnostics-kotlin`
  (base `119a34f`): full error stack traces, persistent service log +
  diagnostics report under app external files dir for `phone-ssh` pull,
  bridge log tail + service log tail in diagnostics.
- Phone token: released by Deepseek; no agent touching phone while diagnostics
  PRs land. Owner tap required for next reinstall.

## 3. Checks run
- Main CI run `50061939019` on `119a34f`: both jobs SUCCESS (pytest 46 passed;
  BUILD SUCCESSFUL 52s; 16 KB PASS modern APK 49.18 MB / 10 arm64 `.so`;
  legacyV7a 29.26 MB).
- PR #5 CI run `50056454965` on `97d947f`: both jobs SUCCESS (pytest 46
  passed; BUILD SUCCESSFUL 55s; same 16 KB PASS).
- Device smoke attempt 1 (Moto G4 Plus, legacyV7a, SDK 24, `armeabi-v7a`,
  `Storage access granted: true`, page_size 4096):
  - `assign_items`: true; `levenshtein_cjk`: true; `atomic_m4a_roundtrip`: false
  - apply_match: all 9 Thriller MP3s failed with cache_copy `PermissionError`.
- Root cause verified independently: local Python probe reproduced
  `[Errno 13] Permission denied` on cache_copy when dest chmod/utime denied via
  `shutil.copy2`; `shutil.copyfile` succeeded. Moto G4 Termux probe on
  `/sdcard/Download`: hidden-file write/fsync/replace/fchmod OK; `os.utime` →
  `PermissionError(1, 'Operation not permitted')`.
- Android permissions audit (`android-permissions-security` skill): manifest
  `WRITE_EXTERNAL_STORAGE` + `MANAGE_EXTERNAL_STORAGE` +
  `requestLegacyExternalStorage`; device `Storage access granted: true`;
  failure is not a permission-policy gap.
- Diagnostics Python lane local gates at current branch:
  - `uv run pytest -q` → 51 passed in 8.25s
  - `uv run ruff check python scripts tests` → All checks passed
  - `actionlint`, `yamllint` (relaxed/140), `shellcheck colab/bootstrap.sh` clean
  - New tests confirmed RED first (missing `bridge_log_path`, `get_bridge_log`,
    `traceback` keys), GREEN after implementation; review follow-ups added
    shim-import and `find_matches` read-error traceback tests.

## 4. Verbatim failure excerpt
Moto G4 Plus smoke attempt 1 diagnostics (APK from `35fa301`):

```text
"checks": {"assign_items": true, "levenshtein_cjk": true, "atomic_m4a_roundtrip": false},
"error": "atomic_m4a_roundtrip: [Errno 13] Permission denied:
'/mnt/expand/85ab7e77-1bd7-46a8-8f93-e8c9dc431eee/user/0/com.beetsandroid/cache/beets_bridge/.selftest-58f9d690859a48e29b0c34c50874023c.9fab5624c3d2482c9b3dea2153db7e25.m4a'"
```

```text
{"path": "/storage/emulated/0/Music/To_Convert/Thriller 1982/04. Thriller.mp3",
 "error": "PermissionError: [Errno 13] Permission denied:
'/mnt/expand/85ab7e77-1bd7-46a8-8f93-e8c9dc431eee/user/0/com.beetsandroid/cache/beets_bridge/.04. Thriller.982fb53373a94850b5cdb9993cbccfe2.mp3'"}
```

Root cause: `shutil.copy2` calls `copystat()` (`utime`/xattr/chmod) on the
cache copy, which raises `EACCES` on the device's app-cache filesystem;
`shutil.copyfile` (content only) works there.

## 5. Next single step / blocker
- Review + owner merge diagnostics PRs (Python + Kotlin lanes), then main CI.
- After main CI green: download fresh `beets-android-legacyV7a-debug` artifact,
  sha256, push to Moto G4 Plus, owner tap reinstall, rerun
  `docs/smoke-test-moto-g4.md`; pull diagnostics from app external files dir
  via `phone-ssh` plus Copy Diagnostics for PASS/FAIL evidence. Phones 2–5
  remain POSTPONED.
- Deviations: no Gradle wrapper jar (CI uses setup-gradle@v4 / Gradle 8.14
  calling `gradle`); Chaquopy SAM callbacks passed directly; flat candidate JSON
  normalized before `apply_match`.
