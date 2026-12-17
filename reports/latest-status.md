# Stage 3A Status

## 1. Stage & current goal
- Stage 3A (`beets_bridge` + two-flavor Smoke APK), Repo 2 `beets-android`.
- Diagnostics PRs #6 (Python) and #7 (Kotlin) are merged on `main` @ `41da7b0`;
  Moto G4 Plus (`legacyV7a`) smoke attempt 2 diagnostics build works (self-test
  PASS `ok=true`, `latest.md` pulled over SSH), but Find Matches on a tagless
  Thriller folder returned a wrong release.
- Current goal: land `fix/stage3a-find-matches-untagged` (filename metadata
  fill, MusicBrainz recording artist inference, folder album hint), rebuild
  `legacyV7a`, reinstall, complete smoke attempt 2 apply/MediaStore/diagnostics.

## 2. State
- `main` @ `41da7b0` (PR #2 `dc87435`, #3 `375ad95`, #4 `35fa301`, #5 `119a34f`,
  #6 `930c5f5`, #7 `41da7b0`); `protect-main` ruleset active (required checks
  `Lint and Python tests`, `Build two-flavor APKs & 16 KB check`).
- Diagnostics on device: `latest.md` at
  `/storage/emulated/0/Android/data/com.beetsandroid/files/diagnostics/latest.md`
  (internal copy in `filesDir/diagnostics/latest.md`); service log
  `filesDir/logs/service.log`; Python bridge log
  `cacheDir/beets_bridge/logs/bridge.jsonl`; full tracebacks, cover/MediaStore
  status, dirs/free space persisted after every action and on Copy Diagnostics.
- Fresh smoke APK on Moto G4 Plus (`/sdcard/Download/app-legacyV7a-debug.apk`
  + Termux home) and Drive `handover-2026-12-17/`:
  `app-legacyV7a-debug.apk` sha256
  `349e6bec8b48f7caaa8dd35e465f0b8841dbb0b0105b2269eff79af9f8531b9d`
  (30,700,872 bytes); remote sha256 verified on phone.
- Fix branch `fix/stage3a-find-matches-untagged` (base `41da7b0`):
  `_fill_missing_metadata_from_filenames`, `_infer_artist_from_titles`
  (`autotag.tag_item` on first titled item, guarded), `_album_hint_from_paths`
  (common parent folder, trailing year/bracket stripped), explicit
  `search_id`/`artist`/`album` precedence preserved.
- Phone token: held by GLM 5.3F (smoke lead); smoke apply held pending fix;
  owner tap required for reinstall.

## 3. Checks run
- Main CI run `50068460349` on `41da7b0`: both jobs SUCCESS (pytest 51 passed
  in 5.26s; BUILD SUCCESSFUL 1m 10s; 16 KB PASS modern 49.20 MB / 10 arm64
  `.so`, legacyV7a 29.28 MB).
- Device smoke attempt 2 (Moto G4 Plus, legacyV7a, SDK 24, `armeabi-v7a`,
  storage granted true): self-test PASS `ok=true`, `atomic_m4a_roundtrip=true`;
  `latest.md` pulled via `phone-ssh`; tagged samples Dawn FM and After Hours
  match correctly; tagless Thriller Find Matches returned Samurai Champloo.
- Fix branch local gates:
  - `uv run pytest -q` → 62 passed in 10.86s
  - `uv run ruff check python scripts tests` → All checks passed
  - `actionlint`, `yamllint` (relaxed/140), `shellcheck colab/bootstrap.sh` clean
  - New tests confirmed RED then GREEN: untagged album inference + folder hint,
    explicit precedence, explicit album still infers artist, inference failure
    fallback, fill only missing metadata, folder-hint year/bracket stripping.
- Manual real-MusicBrainz verification on
  `/tmp/opencode/thriller-real/Thriller 1982/` (9 tagless MP3s): inferred
  artist `Michael Jackson`, album hint `Thriller`; top candidates
  `Thriller | Michael Jackson` (2008, 1999, 1983, 2006, 1984); explicit
  `search_id` returns 1983 Thriller; tagged samples unchanged
  (`Dawn FM | The Weeknd | 2022`, `After Hours | The Weeknd | 2020`).

## 4. Root cause: Find Matches on untagged folder
- All 9 Thriller MP3s have zero embedded tags, so `Source` artist/album are
  empty; beets `fromfilename` plugin only hooks `import_task_start` and never
  runs; `autotag.tag_album` searched empty terms and returned arbitrary
  MusicBrainz releases. Pasting an MB release URL (`search_id`) works and
  remains optional.
- Fix: fill only missing title/track/artist from filenames; when `search_id`
  is absent, infer missing search artist from track titles via MusicBrainz
  recording search (best-effort, try/except) and derive album name from common
  parent folder with trailing year/brackets stripped (`Thriller 1982` →
  `Thriller`); pass both terms to `tag_album`. Explicit args/search_id win.

## 5. Next single step / blocker
- Review + owner merge fix PR; after main CI green rebuild `legacyV7a`, push
  fresh APK, owner tap reinstall, rerun smoke attempt 2 (self-test, tagless
  Thriller Find Matches → top Thriller | Michael Jackson, apply, MediaStore /
  Namida, diagnostics `latest.md`). Phones 2–5 remain POSTPONED.
- Deviations: no Gradle wrapper jar (CI uses setup-gradle@v4 / Gradle 8.14
  calling `gradle`); Chaquopy SAM callbacks passed directly; flat candidate JSON
  normalized before `apply_match`.
