# AGENTS.md — beets-android (Repo 2: Stage 3A `beets_bridge` + Smoke APK)

This file is the root contract. Nested `AGENTS.md` files govern their subtrees
(closest file wins). Read this file, the nearest nested `AGENTS.md` to any file
you touch, your current plan task, and `reports/latest-status.md` (if present)
before changing anything.

## What this project is
- Sister repo to `beets-android-wheels` (Repo 1): a framework-agnostic Python
  `beets_bridge` package plus a minimal 1-screen Kotlin + Jetpack Compose
  Material 3 + Chaquopy 17.2.0 two-flavor Smoke APK (`modern` Python 3.13
  `arm64-v8a`/`x86_64`, `legacyV7a` Python 3.11 `armeabi-v7a`).
- Plan (source of truth): `docs/superpowers/plans/2026-12-16-beets-android-stage3a-bridge-and-smoke-apk.md`
  (Tasks 1–8). Execute task-by-task; one fresh reviewer pass per task.
- Prerequisite (met): Plan 1 `/shims/simple/` index live at
  `https://aviteshmurmu19.github.io/beets-android-wheels/shims/simple/`.
- Stage 3B (full multi-screen tagger UI, SAF/Google Play, signed releases,
  optional ffmpeg) is a separate future plan — do not start it here.

## Hard rules — never break
1. **Never fork, vendor, or patch upstream library source.** Fetch official
   PyPI sdists/wheels unmodified; upstream failures are reported, not patched.
2. **Never push directly to `main`.** Branch (`feat/task-<N>-<slug>` or
   `feat/stage3a-<lane>`), open a PR, green checks, owner merges. No force-push.
3. **Never print, log, commit, or commit-adjacent-store secrets** (`GH_TOKEN`,
   `.env`, tokens, private keys). Boolean presence only; loguru `diagnose=False`.
4. **Zero native Python wheels built here.** Chaquopy uses `--extra-index-url`
   with the `/shims/simple/` index alongside PyPI/chaquo.com so transitive pure
   deps (`confuse`, `requests`, `mediafile`, …) resolve normally; shims
   (`numpy 2.99.0`, `lap 0.99.0`, `jellyfish 1.99.0`, `PyYAML 6.0.5`,
   `langdetect 1.0.9`) resolve from `/shims/simple/`. Never replace with
   `--index-url` (breaks transitive deps) and never build native wheels here.
5. **Atomic audio writes are mandatory:** stage to `.tmp` in the target file's
   parent dir, `os.fsync()`, `os.replace()`; never call `mutagen.save()` on the
   user's original file. FLAC cover clearing uses `mf.art = None; mf.save()`.
6. **Single-writer discipline:** one Foreground-Service single-threaded worker
   executes all `beets_bridge` calls; `beets.config` initializes once per
   process; ephemeral SQLite DB lives in `cacheDir`.
7. **Headless rule:** this Colab/local Linux environment edits and lints only —
   `uv`, `ruff`, `pytest`, `actionlint`, `yamllint`, `shellcheck`, `gh`.
   Never install/run JDK, Android SDK/NDK, Gradle, emulator, or APK builds
   locally; all Gradle/JVM/APK builds run on GitHub Actions `ubuntu-latest`.
8. **16 KB page alignment:** every `lib/arm64-v8a/*.so` in the built `modern`
   APK must have `PT_LOAD` `p_align >= 0x4000`; `verify_apk_16kb.py` fails if
   any `.so` is misaligned or if zero `.so` files are found.
9. **Device scope:** Moto G4 Plus (Android 7 `v7a`, Phone 1) is the only active
   test device. Phones 2–5 physical testing is postponed — do not claim or
   require them. Use `phone-ssh` on Tailscale; one agent on the phone at a time.
10. **Commit identity:** commits must be authored with the agent's name, never
    the owner's name — use `git -c user.name="Deepseek 1214"
    -c user.email="deepseek-1214@agents.local"` or `git -c user.name="GLM 5.3F"
    -c user.email="glm-5.3f@agents.local"` (shared repo config must not be
    trusted).
11. **Environment:** `UV_CACHE_DIR=/tmp/opencode/uv-cache`,
    `UV_PROJECT_ENVIRONMENT=/tmp/opencode/beets-android-venv`; work on local SSD
    clone `/content/work/beets-android*`, never on Drive FUSE.

## Required skills — load BEFORE starting your dedicated task

Skills are installed globally at `$XDG_CONFIG_HOME/opencode/skills` on the
owner's machine (mirrored from the Drive workspace skill set). In this harness
skill IDs are bare (e.g. `test-driven-development`). **Invoke the `skill` tool
with the exact ID before touching code.** If the skill tool is unavailable,
read `$XDG_CONFIG_HOME/opencode/skills/<id>/SKILL.md` directly and state that
in your report. Starting a task without loading its skill is a process
violation; every subagent prompt must explicitly require this.

| Who / when | Load skill(s) first |
|---|---|
| Orchestrator, before any plan execution | `using-superpowers`, `subagent-driven-development` (or `executing-plans` for inline mode), `using-git-worktrees` |
| Implementer, Tasks 2–4 (Python `beets_bridge`) | `python-developer`, `test-driven-development`, `python-testing-patterns`; use short `/tmp` probe scripts for runtime/API facts (`runtime-behavior-probe` practice — never guess) |
| Implementer, Tasks 5–8 (Kotlin / Gradle / Compose / manifest / CI) | `kotlin-specialist`, `android-permissions-security`, `android-intent-security`, `jetpack-compose-performance`, `testing-setup`, `test-driven-development` |
| Implementer, on any test/build failure | `systematic-debugging` — before proposing fixes |
| Any agent, before claiming done / committing / opening a PR | `verification-before-completion` |
| Reviewer subagent, per task | `requesting-code-review`, `verification-before-completion` |
| Agent receiving review feedback | `receiving-code-review` |
| Authoring/reviewing `.github/workflows/**` | `authoring-github-workflows`, `github-actions-hardening`, `github-actions-efficiency` |
| Debugging failing GitHub PR checks / CI logs | `gh-fix-ci` |
| Any Python env / manifest / tooling work | `uv`, `modern-python` |
| Finishing a development branch / merging | `finishing-a-development-branch` |
| Amending the plan | `writing-plans` |
| Parallelising independent tasks | `dispatching-parallel-agents` |
| Needing a capability no installed skill covers | `find-skills` — search, then verify installs/source/stars/audit before installing |

## Nested AGENTS.md map
| File | Scope |
|---|---|
| `python/AGENTS.md` | `beets_bridge`: atomic I/O, runtime config, JSON API, loguru |
| `app/AGENTS.md` | Kotlin/Gradle/Compose: no Python logic in UI, FGS worker |
| `.github/AGENTS.md` | Workflow YAML: thin orchestrators, permissions, linting |

## reports/latest-status.md contract
Update after every task and every failed CI run; five sections, under 120 lines:
1. Stage & current goal; 2. State (branch, SHA, PR, CI run); 3. Checks run;
4. Verbatim failure excerpt (or "none"); 5. Next single step / blocker. No secrets.
