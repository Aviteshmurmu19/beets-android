# AGENTS.md — .github/ (read root AGENTS.md first)

Scope: GitHub Actions workflow YAML. Workflows are thin orchestrators that call
tested Python scripts in `scripts/`; logic never lives in YAML `run:` blocks.

## Rules
- Top-level `permissions: { contents: read }`; elevate only on a specific job
  that truly needs it. Never print secrets or dump env.
- Every workflow must pass `actionlint` and
  `yamllint -d "{extends: relaxed, rules: {line-length: {max: 140}}}" .github/workflows`
  locally before commit; shell scripts pass `shellcheck`.
- CI job names are contract (repo ruleset requires exact job names once added):
  `Lint and Python tests`, `Build two-flavor APKs & 16 KB check`.
- Triggers: `pull_request`, `push` (`main`), `workflow_dispatch`.
- Job 1: lint (`actionlint`, `yamllint`, `shellcheck colab/bootstrap.sh`),
  `uv run ruff check python scripts tests`, `uv run pytest -v`; uses the
  Plan 1 `/shims/simple/` index alongside PyPI so CI proves zero-native
  compatibility (never `--index-url`). `tests/test_app_assets.py` statically
  guards official ISRG X1/X2 fingerprint PEMs, `network_security_config.xml`
  trust anchors (`system` + both `@raw` roots), and the manifest
  `android:networkSecurityConfig` link; keep it in the lint job.
- Job 2 (needs job 1, `runs-on: ubuntu-latest`): set up JDK 17, install BOTH
  Python `3.11` and `3.13` (verify both are on `PATH` before Gradle), verify
  `ffmpeg` is available, run JVM unit tests (including
  `ErrorReportingTest`/`DiagnosticsTest`/`CoverDownscalerTest`/
  `StoragePermissionsTest`) + `assembleModernDebug` +
  `assembleLegacyV7aDebug`, run `scripts.verify_apk_16kb` on the modern APK
  (fails on misaligned or zero `.so`), append APK sizes/alignment count to
  `$GITHUB_STEP_SUMMARY`, upload both debug APK artifacts (`if: always()`).
  TDD red runs can be observed in CI with a draft PR (e.g. failing JVM tests
  before implementation); only CI runs Gradle — never local.
- Gradle wrapper gap: either commit `gradlew` + valid `gradle-wrapper.jar` or
  use `gradle/actions/setup-gradle@v4` with Gradle `8.14` and call `gradle`;
  document any deviation from the plan in `reports/latest-status.md`.
- `colab/bootstrap.sh` pins actionlint `1.7.12`
  (`bash download-actionlint.bash 1.7.12 "$actionlint_dir"`), not `latest`;
  sets `UV_CACHE_DIR=/tmp/opencode/uv-cache`; boolean-only `GH_TOKEN` check.
- Never mix indexes; never build or publish upstream library source. No
  hard-coded secrets; workflow artifacts contain no credentials.
