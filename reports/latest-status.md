# Stage 3A Status

## 1. Stage & current goal
- Stage 3A (`beets_bridge` + two-flavor Smoke APK), Repo 2 `beets-android`.
- Goal: finish Tasks 5–8 on branch `feat/stage3a-android-app`, open PR for
  GLM 5.3F review + owner merge, then run Moto G4 Plus (`legacyV7a`) smoke.

## 2. State
- Branch: `feat/stage3a-android-app` (base `main` @ `bc5aa61`).
- Tasks 5–8 implemented locally; PR and CI run pending initial push.
- Reviews/merges: owner merges PRs (D3); GLM 5.3F reviews in parallel with
  its Tasks 2–4 branch `feat/stage3a-beets-bridge`.

## 3. Checks run
- Local (headless) gates before push:
  - `uv run pytest -v` (repo config + 16 KB verifier tests)
  - `uv run ruff check python scripts tests`
  - `actionlint`, `yamllint -d "{extends: relaxed, rules: {line-length: {max: 140}}}" .github/workflows`,
    `shellcheck colab/bootstrap.sh`
- CI (pending): `Lint and Python tests` then
  `Build two-flavor APKs & 16 KB check` (modern + legacyV7a debug APKs,
  JVM unit tests, 16 KB ELF gate on modern APK).

## 4. Verbatim failure excerpt
none

## 5. Next single step / blocker
- Push branch and open PR #2 for GLM review; watch CI job
  `Build two-flavor APKs & 16 KB check`.
- Deviations from plan (documented per `.github/AGENTS.md`): Gradle wrapper
  jar/scripts not committed; CI uses `gradle/actions/setup-gradle@v4` with
  Gradle `8.14` and invokes `gradle` (not `./gradlew`) per the agreed wrapper
  gap resolution. Kotlin passes SAM callbacks (`ProgressCallback`,
  `CancelCheck`) directly to Python via Chaquopy functional-interface call
  semantics; candidate JSON from `find_matches` is passed to `apply_match`.
- Blocker: full APK runtime smoke requires GLM's Tasks 2–4 Python modules
  merged as well; Moto G4 Plus testing is serialized (one agent at a time;
  Phones 2–5 postponed).
