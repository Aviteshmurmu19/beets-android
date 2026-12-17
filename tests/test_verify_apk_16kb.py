"""Tests for the 16 KB ELF page-alignment APK gate."""

import struct
import zipfile
from pathlib import Path

from scripts.verify_apk_16kb import main, verify_apk_16kb


def _elf64(p_align: int) -> bytes:
    ehdr = struct.pack(
        "<16sHHIQQQIHHHHHH",
        b"\x7fELF\x02\x01\x01" + b"\x00" * 9,
        3,
        183,
        1,
        0,
        64,
        0,
        0,
        64,
        56,
        1,
        0,
        0,
        0,
    )
    phdr = struct.pack("<IIQQQQQQ", 1, 5, 0, 0, 0, 120, 120, p_align)
    return ehdr + phdr


def _write_apk(path: Path, entries: dict[str, bytes]) -> Path:
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return path


def test_verify_apk_16kb_passes_0x4000_and_rejects_0x1000(tmp_path: Path):
    good = _write_apk(
        tmp_path / "good.apk",
        {"lib/arm64-v8a/libpython3.13.so": _elf64(0x4000)},
    )
    ok, errs, count = verify_apk_16kb(good)
    assert ok is True and errs == [] and count == 1

    bad = _write_apk(
        tmp_path / "bad.apk",
        {"lib/arm64-v8a/libbad.so": _elf64(0x1000)},
    )
    ok2, errs2, count2 = verify_apk_16kb(bad)
    assert ok2 is False and count2 == 1
    assert any("libbad.so" in e and "0x1000" in e for e in errs2)


def test_verify_apk_16kb_fails_when_no_arm64_so_found(tmp_path: Path):
    empty = _write_apk(tmp_path / "empty.apk", {"classes.dex": b"dex\n"})
    ok, errs, count = verify_apk_16kb(empty)
    assert ok is False
    assert count == 0
    assert any("no lib/arm64-v8a/*.so" in e for e in errs)


def test_verify_apk_16kb_checks_every_arm64_so_and_ignores_other_abis(tmp_path: Path):
    mixed = _write_apk(
        tmp_path / "mixed.apk",
        {
            "lib/arm64-v8a/libpython3.13.so": _elf64(0x4000),
            "lib/arm64-v8a/libbad.so": _elf64(0x1000),
            "lib/x86_64/libother.so": _elf64(0x1000),
        },
    )
    ok, errs, count = verify_apk_16kb(mixed)
    assert ok is False
    assert count == 2
    assert len(errs) == 1
    assert "libbad.so" in errs[0]


def test_verify_apk_16kb_reports_invalid_elf(tmp_path: Path):
    broken = _write_apk(
        tmp_path / "broken.apk",
        {"lib/arm64-v8a/libbroken.so": b"not-an-elf"},
    )
    ok, errs, count = verify_apk_16kb(broken)
    assert ok is False
    assert count == 1
    assert any("libbroken.so" in e for e in errs)


def test_verify_apk_16kb_cli_summary_and_exit_codes(tmp_path: Path):
    good = _write_apk(
        tmp_path / "good.apk",
        {"lib/arm64-v8a/libpython3.13.so": _elf64(0x4000)},
    )
    summary = tmp_path / "summary.md"
    legacy = _write_apk(tmp_path / "legacy.apk", {"classes.dex": b"dex\n"})
    assert (
        main(
            [
                str(good),
                "--summary-file",
                str(summary),
                "--report-size-apk",
                str(legacy),
            ]
        )
        == 0
    )
    text = summary.read_text(encoding="utf-8")
    assert "PASS" in text
    assert "arm64-v8a .so files checked: 1" in text
    assert "legacy.apk" in text

    bad = _write_apk(
        tmp_path / "bad.apk",
        {"lib/arm64-v8a/libbad.so": _elf64(0x1000)},
    )
    summary_fail = tmp_path / "summary-fail.md"
    assert main([str(bad), "--summary-file", str(summary_fail)]) == 1
    fail_text = summary_fail.read_text(encoding="utf-8")
    assert "FAIL" in fail_text
    assert "libbad.so" in fail_text
