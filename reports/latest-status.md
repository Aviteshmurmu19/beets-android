# Stage 3A Status

## 1. Stage & current goal
- Stage 3A (`beets_bridge` + two-flavor Smoke APK), Repo 2 `beets-android`.
- Goal: complete Tasks 5–8 PR #2 review + owner merge, coordinate with GLM
  5.3F's Tasks 2–4 `feat/stage3a-beets-bridge`, then run Moto G4 Plus
  (`legacyV7a`) smoke test.

## 2. State
- Branch: `feat/stage3a-android-app` (base `main` @ `bc5aa61`), PR #2:
  https://github.com/Aviteshmurmu19/beets-android/pull/2
- Commits: Task 5 `d8c0667`, Task 6 `fea6b95`, Task 7 `3a85251`, Task 8
  `147fbd2`, AGENTS.md required-skills table `17f7287`, plus this status-only
  commit.
- CI run `50019116904` on `147fbd2`: both jobs SUCCESS
  (`Lint and Python tests`, `Build two-flavor APKs & 16 KB check`).
- CI run `50020449683` on docs-only `6ad2486`: Build job failed on transient
  Chaquopy plugin-marker resolution (same code passed on `147fbd2`); GLM
  triggered a rerun. Docs/status tweaks pushed for the next run.
- Owner merges PRs (D3); GLM 5.3F reviewed PR #2 → APPROVE (0 Critical /
  0 Important), ready to merge once final-head CI is green; both Stage 3A PRs
  must be merged before device smoke.

## 3. Checks run
- Local (headless) gates on `147fbd2`:
  - `uv run pytest -v` → 10 passed
  - `uv run ruff check python scripts tests` → All checks passed
  - `actionlint` → clean
  - `yamllint -d "{extends: relaxed, rules: {line-length: {max: 140}}}" .github/workflows` → clean
  - `shellcheck colab/bootstrap.sh` → clean
- GitHub Actions run `50019116904` on `147fbd2`:
  - `Lint and Python tests` → SUCCESS
  - `Build two-flavor APKs & 16 KB check` → SUCCESS: JVM unit tests
    (`testModernDebugUnitTest`, `testLegacyV7aDebugUnitTest`) + both debug APKs
    built (`BUILD SUCCESSFUL in 2m 29s`).
  - 16 KB gate on `app-modern-debug.apk`: PASS, size 49.15 MB,
    `arm64-v8a .so files checked: 10` (all `PT_LOAD p_align >= 0x4000`);
    `app-legacyV7a-debug.apk`: 29.25 MB.
  - Artifacts uploaded: `beets-android-modern-debug`,
    `beets-android-legacyV7a-debug`.

## 4. Verbatim failure excerpt
Run `50020449683` on `6ad2486` (Build job, configuration; transient external
plugin-marker resolution flake; identical code passed in run `50019116904`):

```text
Plugin [id: 'com.chaquo.python', version: '17.2.0', apply: false] was not
found in any of the following sources:
- Gradle Core Plugins (plugin is not in 'org.gradle' namespace)
- Included Builds (No included builds contain this plugin)
- Plugin Repositories (could not resolve plugin artifact
'com.chaquo.python:com.chaquo.python.gradle.plugin:17.2.0')
  Searched in the following repositories:
    Google
    MavenRepo
    Gradle Central Plugin Repository
BUILD FAILED in 35s
```

Earlier run `50019116904` (same code on `147fbd2`) failed none.

## 5. Next single step / blocker
- GLM 5.3F review of PR #2 + owner merge; confirm CI green on final head.
- Post-merge: add `protect-main` ruleset on Repo 2 with exact required check
  names `Lint and Python tests` and `Build two-flavor APKs & 16 KB check`;
  then run `docs/smoke-test-moto-g4.md` on Moto G4 Plus using the
  `beets-android-legacyV7a-debug` artifact (serialized, one agent on phone;
  Phones 2–5 POSTPONED).
- Deviations (documented per `.github/AGENTS.md`): Gradle wrapper jar/scripts
  not committed; CI uses `gradle/actions/setup-gradle@v4` with Gradle `8.14`
  and invokes `gradle` (not `./gradlew`). Kotlin passes SAM callbacks
  (`ProgressCallback`, `CancelCheck`) directly to Python via Chaquopy
  functional-interface call semantics; candidate JSON from `find_matches` is
  normalised (`payload` key or candidate object) and passed to `apply_match`.
