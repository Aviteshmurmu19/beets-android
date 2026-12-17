"""Contract tests for Repo 2 (beets-android) scaffold configuration."""

import json
import tomllib
import xml.etree.ElementTree as ET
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


def test_android_manifest_declares_api24_to_36_storage_and_fgs():
    ns = "{http://schemas.android.com/apk/res/android}"
    tree = ET.parse(Path("app/src/main/AndroidManifest.xml"))
    root = tree.getroot()
    perms = {el.attrib[f"{ns}name"]: el.attrib for el in root.findall("uses-permission")}
    assert "android.permission.INTERNET" in perms
    assert "android.permission.WAKE_LOCK" in perms
    assert "android.permission.POST_NOTIFICATIONS" in perms
    assert "android.permission.FOREGROUND_SERVICE" in perms
    assert "android.permission.FOREGROUND_SERVICE_DATA_SYNC" in perms
    assert "android.permission.MANAGE_EXTERNAL_STORAGE" in perms
    assert "android.permission.READ_MEDIA_AUDIO" in perms
    assert "android.permission.WRITE_EXTERNAL_STORAGE" in perms
    assert perms["android.permission.WRITE_EXTERNAL_STORAGE"].get(f"{ns}maxSdkVersion") == "29"
    assert perms["android.permission.READ_EXTERNAL_STORAGE"].get(f"{ns}maxSdkVersion") == "32"
    app_el = root.find("application")
    assert app_el is not None
    assert app_el.attrib.get(f"{ns}requestLegacyExternalStorage") == "true"
    assert app_el.attrib.get(f"{ns}name") == ".BeetsApp"
    services = {el.attrib[f"{ns}name"]: el.attrib for el in app_el.findall("service")}
    service = services[".service.TaggingForegroundService"]
    assert service.get(f"{ns}foregroundServiceType") == "dataSync"
    assert service.get(f"{ns}exported") == "false"
    activities = {el.attrib[f"{ns}name"]: el.attrib for el in app_el.findall("activity")}
    assert activities[".MainActivity"].get(f"{ns}exported") == "true"


def test_app_gradle_configures_two_chaquopy_flavors_and_shims_index():
    txt = Path("app/build.gradle.kts").read_text(encoding="utf-8")
    assert "aviteshmurmu19.github.io/beets-android-wheels/shims/simple/" in txt
    assert "--extra-index-url" in txt
    assert "--index-url" not in txt
    assert 'getByName("modern")' in txt and 'version = "3.13"' in txt
    assert 'getByName("legacyV7a")' in txt and 'version = "3.11"' in txt
    assert 'beets==2.15.0' in txt
    assert 'abiFilters += listOf("arm64-v8a", "x86_64")' in txt
    assert 'abiFilters += listOf("armeabi-v7a")' in txt
    assert "minSdk = libs.versions.minSdk.get().toInt()" in txt
    assert "compileSdk = libs.versions.compileSdk.get().toInt()" in txt
    assert "targetSdk = libs.versions.targetSdk.get().toInt()" in txt
    assert "srcDir(\"../python\")" in txt
