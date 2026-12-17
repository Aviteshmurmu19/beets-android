# Stage 3A Status

## 1. Stage & current goal
- Stage 3A (`beets_bridge` + two-flavor Smoke APK), Repo 2 `beets-android`.
- All 8 Stage 3A tasks are merged on `main` @ `35fa301`; Moto G4 Plus
  (`legacyV7a`) hardware smoke is in progress.
- Current goal: fix Android cache-copy `PermissionError` found by device smoke
  (`shutil.copy2` metadata copy), rebuild `legacyV7a`, reinstall, rerun smoke.

## 2. State
- `main` @ `35fa301` (PR #2 `dc87435`, PR #3 `375ad95`, PR #4 `35fa301`);
  `protect-main` ruleset active (required checks `Lint and Python tests`,
  `Build two-flavor APKs & 16 KB check`).
- Fix branch: `fix/stage3a-android-cache-copy` (base `35fa301`), PR #5:
  https://github.com/Aviteshmurmu19/beets-android/pull/5
- `python/beets_bridge/atomic_io.py`: `shutil.copy2(target, cache_copy)`
  replaced with `shutil.copyfile(...)` (context only); regression test added in
  `tests/test_atomic_io.py`.
- Installed smoke APK: `app-legacyV7a-debug.apk` sha256
  `b252fd897704bd00e715a35a85a911367c313eb7fb7131540e32bf075605466d`
  (main CI run `50046915028`), on Moto G4 Plus in `/sdcard/Download/`;
  Drive copy under `handover-2026-12-17/`.
- Phone token: held by GLM 5.3F (smoke lead).

## 3. Checks run
- Main CI run `50046915028` on `35fa301`: both jobs SUCCESS
  (`Lint and Python tests`: pytest 45 passed; `Build two-flavor APKs & 16 KB
  check`: BUILD SUCCESSFUL 48s; 16 KB PASS modern APK 49.18 MB / 10 arm64 `.so`;
  legacyV7a 29.26 MB).
- Device smoke (Moto G4 Plus, legacyV7a, `SDK_INT 24`, `armeabi-v7a`,
  `Storage access granted: true`, page_size 4096):
  - `assign_items`: true; `levenshtein_cjk`: true; `atomic_m4a_roundtrip`: false
  - apply_match: all 9 Thriller MP3s failed with cache_copy `PermissionError`.
- Fix branch local gates after change:
  - `uv run pytest -q` → 46 passed in 8.66s
  - `uv run ruff check python scripts tests` → All checks passed
  - `actionlint`, `yamllint` (relaxed/140), `shellcheck colab/bootstrap.sh` clean
  - New regression test confirmed RED on `35fa301` (copy2→copystat raised
    `PermissionError [Errno 13]`), GREEN after `copyfile` fix.
- Android permissions audit (`android-permissions-security` skill): runtime
  storage permission is granted (`Storage access granted: true`), manifest
  legacy permissions present; failure is not a permission-policy gap but
  `os`/`shutil` metadata copy on Android app-cache FS.

## 4. Verbatim failure excerpt
Moto G4 Plus smoke diagnostics (APK from `35fa301`):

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
`shutil.copyfile` (content only) works there. Earlier CI flake `50020449683`
(Chaquopy plugin-marker resolution) remains documented in git history.

## 5. Next single step / blocker
- GLM 5.3F review + owner merge of PR #5; watch CI (pytest 46 expected).
- After merge/main CI green: download new `beets-android-legacyV7a-debug`
  artifact, sha256, replace APK on Moto G4 Plus, reinstall (owner tap), rerun
  `docs/smoke-test-moto-g4.md` steps (self-test + apply + MediaStore/Namida +
  diagnostics). Phones 2–5 remain POSTPONED.
- Deviations: no Gradle wrapper jar (CI uses setup-gradle@v4 / Gradle 8.14
  calling `gradle`); Chaquopy SAM callbacks passed directly; flat candidate JSON
  normalized before `apply_match`.
