# Stage 3A Status

## 1. Stage & current goal
- Stage 3A (`beets_bridge` + two-flavor Smoke APK), Repo 2 `beets-android`:
  **COMPLETE — Moto G4 Plus smoke attempt 2 FINAL PASS**.
- Final smoke on `2bd47f3` / PR #9 APK (`legacyV7a`, Moto G4 Plus, SDK 24,
  `armeabi-v7a`, `LEGACY_RUNTIME`, storage granted true):
  - Self-test: PASS (`ok=true`, all checks true, `tracebacks=[]`).
  - URL-less Find Matches on tagless Thriller folder: PASS
    (`artist='Michael Jackson' album='Thriller' search_ids=[] items=9`,
    top `Thriller | Michael Jackson | 1982`).
  - Apply in Foreground Service + 30s screen lock: PASS
    (`coverStatus='downloaded raw=25166 B -> jpeg=23333 B'`,
    `apply_match start cover=True overwrite_cover=False`,
    `tagged=9 skipped=0 errors=0 cancelled=false bytes=76720`,
    `mediaStoreStatus='requested MediaScanner.scanFile for 9 path(s)'`,
    `error none`, `Last Error none`, `Error Stack Trace none`).
  - Folder: 9 MP3s, no `.tmp` leftovers; ID3 probe confirms title/artist/
    album/track/date/MBIDs intact and original APIC preserved (77,317 B,
    sha256 prefix `1bc167af05e1e862`; `if_empty=True` keeps existing art;
    downloaded cover path verified separately).
- Next: Stage 3B is future work (Phones 2–5 postponed). No technical blocker.
  No device failure drill for error surfacing was run (success path clean;
  6 JVM tests cover `ErrorReporting`).

## 2. State
- `main` @ `2bd47f3` (PR #2 `dc87435`, #3 `375ad95`, #4 `35fa301`, #5 `119a34f`,
  #6 `930c5f5`, #7 `41da7b0`, #8 `051132b`, #9 `2bd47f3`); `protect-main`
  active (required `Lint and Python tests`, `Build two-flavor APKs & 16 KB check`).
- PR #8 (`051132b`, head `130e963`): Find Matches for untagged albums —
  fill only missing title/track/artist from filenames; infer missing artist
  via MusicBrainz recording search (`autotag.tag_item`, guarded);
  album hint from common parent folder with trailing year/brackets stripped
  (`Thriller 1982` → `Thriller`); explicit `search_id`/artist/album precedence.
- PR #9 (`2bd47f3`, head `6053083`): Android 7 cover TLS trust + error
  reporting — bundled ISRG Root X1/X2 PEMs (`res/raw`), Network Security
  Config trusting system + both roots, manifest link; `ErrorReporting.kt`
  promotes cover/self-test/find_matches/apply/MediaStore failures into
  `error`/`errorStackTrace` + service log while preserving partial `lastJson`;
  `ErrorReportingTest.kt` (6 tests) + `tests/test_app_assets.py` (3 tests).
- Final device APK: `app-legacyV7a-debug.apk` 30,720,109 bytes sha256
  `46c4656ded0771aa1864a251b1dba9521d61f5c1b4853c49d207acd6fbce06bb`
  (main `2bd47f3`); on phone at `/sdcard/Download/` + Termux home and Drive
  `handover-2026-12-17/`. Installed base.apk verified same size 22:06:11 +0530.
- Device diagnostics: `latest.md` at
  `/storage/emulated/0/Android/data/com.beetsandroid/files/diagnostics/latest.md`
  (internal copy `filesDir/diagnostics/latest.md`); service log
  `filesDir/logs/service.log`; Python bridge log
  `cacheDir/beets_bridge/logs/bridge.jsonl`.
- Phone token: released; no further phone work needed for Stage 3A.

## 3. Checks run
- Main CI: `50084032847` on `051132b` SUCCESS; `50099689515` on `2bd47f3`
  both jobs SUCCESS.
- PR #8 branch gates: pytest 67 passed; PR #9 branch gates: pytest 70 passed,
  ruff/actionlint/yamllint/shellcheck clean; `reports/latest-status.md` kept
  <120 lines. TDD RED→GREEN for both fixes (PR #8 tests RED first; PR #9 JVM
  tests RED in run `50094980260`, 18 tests / 6 failed).
- Real MusicBrainz manual verify (`/tmp/opencode/thriller-real/Thriller 1982/`,
  9 tagless MP3s): inferred `Michael Jackson`, hint `Thriller`; top candidates
  `Thriller | Michael Jackson`; explicit `search_id` returns 1983; tagged
  samples unchanged. Chain verify: `openssl verify -CAfile isrgrootx1.pem` OK.

## 4. Evidence (Drive `handover-2026-12-17/`)
- Final smoke raw diagnostics: `smoke-attempt-2-apply-coverok-2026-12-17.md`
  (22,824 B, sha256 `1fe66c6f98f011736d2f0d8ec0fb0cd31be42bae4c1af4adcc35c6d09724e66d`).
- Summary: `smoke-attempt-2-apply-result-2026-12-17.md`.
- Find Matches raw report: `smoke-attempt-2-findmatches-ok-2026-12-17.md`
  (53,836 B, sha256 `d6e12241bf461540bea66c39a9d83c7e567f4a4d9a58279a759575214a091b12`).
- Earlier cover-failure report (fixed by PR #9):
  `smoke-attempt-2-apply-coverfail-2026-12-17.md` (34,969 B).
- APK + checksum: `beets-android-legacyV7a-debug.apk` (+ `.sha256`).

## 5. Deviations / notes
- No Gradle wrapper jar (CI uses setup-gradle@v4 / Gradle 8.14); Chaquopy SAM
  callbacks passed directly; flat candidate JSON normalized before `apply_match`.
- Static ISRG roots expire 2035/2040; app-wide `@raw` trust anchors chosen for
  coverartarchive.org scope. Phones 2–5 remain POSTPONED.
