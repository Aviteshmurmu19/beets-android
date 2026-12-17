"""Verify 16 KB page alignment of arm64-v8a shared libraries inside an APK.

Every ``lib/arm64-v8a/*.so`` entry must be a valid ELF with all ``PT_LOAD``
segments aligned to at least ``0x4000``. An APK with zero arm64-v8a shared
libraries fails: an empty or wrong-flavor APK must never false-pass the gate.
"""

from __future__ import annotations

import argparse
import io
import sys
import zipfile
from pathlib import Path

from elftools.elf.elffile import ELFFile

ARM64_LIB_PREFIX = "lib/arm64-v8a/"
REQUIRED_P_ALIGN = 0x4000


def verify_apk_16kb(apk_path: Path) -> tuple[bool, list[str], int]:
    """Return ``(ok, errors, so_count)`` for ``apk_path``."""
    apk_path = Path(apk_path)
    errors: list[str] = []
    so_count = 0
    try:
        zf = zipfile.ZipFile(apk_path)
    except (FileNotFoundError, OSError, zipfile.BadZipFile) as exc:
        return False, [f"{apk_path}: cannot open APK: {exc}"], 0

    with zf:
        names = sorted(
            name
            for name in zf.namelist()
            if name.startswith(ARM64_LIB_PREFIX) and name.endswith(".so")
        )
        for name in names:
            so_count += 1
            data = zf.read(name)
            try:
                elf = ELFFile(io.BytesIO(data))
            except Exception as exc:  # noqa: BLE001 - malformed ELF is a gate failure
                errors.append(f"{name}: not a valid ELF file: {exc}")
                continue

            load_segments = [
                segment
                for segment in elf.iter_segments()
                if segment["p_type"] == "PT_LOAD"
            ]
            if not load_segments:
                errors.append(f"{name}: no PT_LOAD segments found")
                continue

            for segment in load_segments:
                align = int(segment["p_align"])
                if align < REQUIRED_P_ALIGN:
                    errors.append(
                        f"{name}: PT_LOAD p_align {hex(align)} < 0x4000 "
                        f"(PT_LOAD p_align must be >= 0x4000)"
                    )

    if so_count == 0:
        errors.append(f"{apk_path}: no lib/arm64-v8a/*.so files found")

    return (not errors), errors, so_count


def format_summary(
    apk_path: Path,
    ok: bool,
    errors: list[str],
    so_count: int,
    report_size_apks: list[Path] | tuple[Path, ...] = (),
) -> str:
    size_mb = apk_path.stat().st_size / (1024 * 1024) if apk_path.exists() else 0.0
    lines = [
        f"### 16 KB APK check — `{apk_path.name}`",
        "",
        f"- Result: **{'PASS' if ok else 'FAIL'}**",
        f"- APK size: {size_mb:.2f} MB",
        f"- arm64-v8a .so files checked: {so_count}",
    ]
    for extra in report_size_apks:
        extra_path = Path(extra)
        extra_size = extra_path.stat().st_size / (1024 * 1024) if extra_path.exists() else 0.0
        lines.append(f"- APK size (`{extra_path.name}`): {extra_size:.2f} MB")
    if errors:
        lines.append("- Errors:")
        lines.extend(f"  - {error}" for error in errors)
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Verify every lib/arm64-v8a/*.so in an APK has PT_LOAD p_align >= 0x4000.",
    )
    parser.add_argument("apk", type=Path, help="Path to the APK to verify")
    parser.add_argument(
        "--summary-file",
        type=Path,
        default=None,
        help="Optional Markdown file (e.g. $GITHUB_STEP_SUMMARY) to append a summary to.",
    )
    parser.add_argument(
        "--report-size-apk",
        type=Path,
        action="append",
        default=[],
        help="Additional APK whose size (MB) should be appended to the summary (not alignment-checked).",
    )
    args = parser.parse_args(argv)

    ok, errors, so_count = verify_apk_16kb(args.apk)
    summary = format_summary(
        args.apk,
        ok,
        errors,
        so_count,
        report_size_apks=args.report_size_apk,
    )
    if args.summary_file is not None:
        with args.summary_file.open("a", encoding="utf-8") as handle:
            handle.write(summary)
    print(summary)
    for error in errors:
        print(f"ERROR: {error}", file=sys.stderr)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
