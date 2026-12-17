# Stage 3A Status

## 1. Stage & current goal
- Stage 3A (`beets_bridge` + two-flavor Smoke APK), Repo 2 `beets-android`.
- Smoke attempt 2 on Moto G4 Plus (`legacyV7a`, main `051132b`, PR #8):
  - Self-test PASS; URL-less Find Matches on tagless Thriller folder **PASS**
    (top `Thriller | Michael Jackson | 1982`, 9 tracks, `error: null`).
  - Apply in Foreground Service **tagged 9/9** (`errors: []`, no `.tmp`
    leftovers, MediaStore scan requested for 9 paths); all 9 files verified on
    device with title/artist/album/track/year/MB IDs and original embedded
    APIC cover preserved.
  - **Cover download failed on Android 7.0** (`SSLHandshakeException: Trust
    anchor for certification path not found`) and the failure was only in
    `coverStatus`/Cover Status, not `Last Error`/`Error Stack Trace` or UI error.
- Current goal: land `fix/stage3a-cover-trust-error-reporting` (bundle Let's
  Encrypt ISRG Root X1/X2 via Network Security Config; surface cover and
  Python action `error`/`tracebacks`/`errors` in canonical error fields/UI),
  rebuild `legacyV7a`, push APK, verify cover + error reporting on device.

## 2. State
- `main` @ `051132b` (PR #2 `dc87435`, #3 `375ad95`, #4 `35fa301`, #5 `119a34f`,
  #6 `930c5f5`, #7 `41da7b0`, #8 `051132b`); `protect-main` active (required
  `Lint and Python tests`, `Build two-flavor APKs & 16 KB check`).
- Branch `fix/stage3a-cover-trust-error-reporting` off `051132b`, PR #9 (draft
  at first commit `6f43bdd`).
  - Assets: `app/src/main/res/raw/isrg_root_x1.pem`,
    `isrg_root_x2.pem`; `res/xml/network_security_config.xml` trusts
    `system` + both ISRG roots; `AndroidManifest.xml` sets
    `android:networkSecurityConfig="@xml/network_security_config"`.
  - Pure helper `ErrorReporting.kt` + `ErrorReportingTest.kt`; service now
    promotes cover failures, `run_self_test` `ok=false`, `find_matches`
    `error`/`traceback`/`tracebacks`, `apply_match` `errors[]` entries and
    MediaStore notify failures into `ServiceState.error`/`errorStackTrace`
    (and service log), while `tagged`/`lastJson` still report partial results.
  - `tests/test_app_assets.py` static guard for cert fingerprints, XML trust
    anchors, manifest link.
- Root cause (verified on device): `/system/etc/security/cacerts` has no
  ISRG Root X1/X2 entry; `coverartarchive.org` chain is leaf -> Let's Encrypt
  YE1 -> ISRG Root YE -> ISRG Root X2 (cross-signed by ISRG Root X1).
  Python TLS works (certifi); Android 7.0 Java trust store fails. Local
  `openssl verify -CAfile isrgrootx1.pem` verifies the chain OK.
- Device diagnostics: `latest.md` at
  `/storage/emulated/0/Android/data/com.beetsandroid/files/diagnostics/latest.md`
  (internal copy `filesDir/diagnostics/latest.md`); service log
  `filesDir/logs/service.log`; Python bridge log
  `cacheDir/beets_bridge/logs/bridge.jsonl`.
- Device APK: `b3fee5f58bb6209ec3dee4ecb37419f1b17d6207c9f0e196dfc3988f982742a9`
  (30,717,748 bytes, main `051132b`); Drive
  `handover-2026-12-17/beets-android-legacyV7a-debug.apk`. Thriller folder now
  tagged 9/9 on device (originals untouched in `/storage/emulated/0/Music/Thriller 1982`).
- Phone token: held by GLM 5.3F; owner taps required for reinstall/UI.

## 3. Checks run
- Main CI `50084032847` on `051132b`: both jobs SUCCESS.
- Smoke attempt 2 evidence saved in Drive handover:
  `smoke-attempt-2-findmatches-ok-2026-12-17.md` (53,836 bytes, sha256
  `d6e12241…91b12`); apply report saved locally; device tag probe verified 9/9.
- Branch local gates (implementation): `uv run pytest -q` **70 passed**
  (12.97s), `uv run ruff check python scripts tests` clean.
- TDD RED: PR #9 CI run `50094980260` on `6f43bdd` — Lint SUCCESS,
  Build FAILED (`18 tests completed, 6 failed`; all 6 new
  `ErrorReportingTest` cases failed against placeholder).
- Local chain verification: `openssl verify -show_chain -CAfile
  isrgrootx1.pem -untrusted <server intermediates> coverartarchive leaf` -> OK.

## 4. Verbatim failure excerpt (smoke attempt 2 apply)
- `apply_match result: tagged=9 skipped=0 errors=0 cancelled=false bytes=76720`
- `cover: download/downscale failed: SSLHandshakeException:
  java.security.cert.CertPathValidatorException: Trust anchor for
  certification path not found.`
- `Last Error: none` / `Error Stack Trace: (none)` (the reporting gap fixed in PR #9).
- PR #9 RED excerpt: `ErrorReportingTest > coverFailureIncludesPrefixAndStackTrace
  FAILED` ... `18 tests completed, 6 failed` / `BUILD FAILED in 1m 3s`.

## 5. Next single step / blocker
- Push implementation commit to PR #9; wait CI green; review + owner merge.
- After merge: main CI green -> download fresh `legacyV7a` APK, sha256, push to
  phone, owner reinstall -> re-run Apply (cover should download via trusted
  ISRG roots) and verify `latest.md` cover status + tags; optionally trigger a
  failing action to confirm `Last Error`/stack surface in diagnostics.
- Phones 2–5 remain POSTPONED. No technical blocker.
