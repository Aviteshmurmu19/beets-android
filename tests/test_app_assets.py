"""Static guards for Android 7 TLS trust and error-surface assets."""

from __future__ import annotations

import base64
import hashlib
import xml.etree.ElementTree as ET
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
APP_MAIN = REPO_ROOT / "app" / "src" / "main"

# SHA-256 of the DER-encoded Let's Encrypt ISRG roots (official certs).
ISRG_ROOT_X1_SHA256 = (
    "96bcec06264976f37460779acf28c5a7cfe8a3c0aae11a8ffcee05c0bddf08c6"
)
ISRG_ROOT_X2_SHA256 = (
    "69729b8e15a86efc177a57afb7171dfc64add28c2fca8cf1507e34453ccb1470"
)


def _pem_sha256(path: Path) -> str:
    lines = [
        line.strip()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("-----")
    ]
    der = base64.b64decode("".join(lines))
    return hashlib.sha256(der).hexdigest()


def test_bundled_isrg_roots_present_and_match_expected_fingerprints() -> None:
    raw = APP_MAIN / "res" / "raw"
    assert _pem_sha256(raw / "isrg_root_x1.pem") == ISRG_ROOT_X1_SHA256
    assert _pem_sha256(raw / "isrg_root_x2.pem") == ISRG_ROOT_X2_SHA256


def test_network_security_config_trusts_system_and_isrg_roots() -> None:
    config_path = APP_MAIN / "res" / "xml" / "network_security_config.xml"
    root = ET.parse(config_path).getroot()
    assert root.tag == "network-security-config"
    anchors = root.findall(".//base-config/trust-anchors/certificates")
    sources = {node.attrib.get("src") for node in anchors}
    assert {"system", "@raw/isrg_root_x1", "@raw/isrg_root_x2"} <= sources


def test_manifest_references_network_security_config() -> None:
    manifest = APP_MAIN / "AndroidManifest.xml"
    root = ET.parse(manifest).getroot()
    ns = "{http://schemas.android.com/apk/res/android}"
    app = root.find("application")
    assert app is not None
    assert (
        app.attrib.get(ns + "networkSecurityConfig")
        == "@xml/network_security_config"
    )
