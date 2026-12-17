"""Contract tests for Repo 2 (beets-android) scaffold configuration."""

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


def test_pyproject_resolves_beets_from_zero_native_shims_index():
    pyproject = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))
    project = pyproject["project"]
    assert project["requires-python"] == ">=3.11.5"
    assert "beets==2.15.0" in project["dependencies"]

    indexes = pyproject.get("tool", {}).get("uv", {}).get("index", [])
    assert any(
        index.get("url") == "https://aviteshmurmu19.github.io/beets-android-wheels/shims/simple/"
        for index in indexes
    )
    assert pyproject["tool"]["uv"]["index-strategy"] == "unsafe-best-match"
    assert "python" in pyproject["tool"]["pytest"]["ini_options"]["pythonpath"]
    assert "." in pyproject["tool"]["pytest"]["ini_options"]["pythonpath"]


def test_repo_contract_and_stage3a_plan_are_present():
    for path in (
        ".gitignore",
        "AGENTS.md",
        "python/AGENTS.md",
        "app/AGENTS.md",
        ".github/AGENTS.md",
        "colab/bootstrap.sh",
        "settings.gradle.kts",
        "build.gradle.kts",
        "gradle.properties",
        "gradle/wrapper/gradle-wrapper.properties",
        "python/beets_bridge/__init__.py",
        "docs/superpowers/plans/2026-12-16-beets-android-stage3a-bridge-and-smoke-apk.md",
    ):
        assert Path(path).is_file(), f"missing {path}"

    agents = Path("AGENTS.md").read_text(encoding="utf-8")
    assert "Moto G4 Plus" in agents
    assert "Phones 2" in agents and "postponed" in agents.lower()

    bootstrap = Path("colab/bootstrap.sh").read_text(encoding="utf-8")
    assert 'download-actionlint.bash" 1.7.12 ' in bootstrap
    assert "latest" not in bootstrap
    assert "uv sync --extra dev" in bootstrap
    assert "GH_TOKEN" in bootstrap
