#!/usr/bin/env python3
"""Verify an existing APK without installing it or accessing signing keys."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
APP_ID = "dev.omalauncher.another"
CERTIFICATE = "42d3ac1683f9eade8ecba1e4bc8137c4e39c8eab199b83803a5e4efb9ec6f1cf"
LIBRARIES = ("libproot.so", "libproot-loader.so", "libtalloc.so", "libandroid-shmem.so", "libwlbridge.so", "libaap.so", "libfastpath.so")


def validate_badging(text, version):
    match = re.search(r"^package: name='([^']+)' versionCode='([0-9]+)'", text, re.M)
    if not match or match.group(1) != APP_ID or int(match.group(2)) != version:
        raise ValueError(f"APK must be {APP_ID}, versionCode {version}")


def validate_certificate(text, expected):
    # SDK 37 reports signing schemes separately (e.g. V3.0 Signer:).
    # Keep older SDK and phone formats, and never accept a source stamp as an APK signer.
    sdk_range = r" \(minSdkVersion=[0-9]+(?: \(dev release=true\))?, maxSdkVersion=[0-9]+\)"
    label = (
        r"(?:Signer #[0-9]+|Signer" + sdk_range
        + r"|V(?:1|2|3(?:\.[01])?|4) Signer(?: #[0-9]+)?:(?:" + sdk_range + r")?)"
    )
    actual = set()
    for line in text.splitlines():
        if " certificate SHA-256 digest:" not in line:
            continue
        if line.startswith(("Source Stamp Signer certificate SHA-256 digest:",
                            "Source Stamp Signer: certificate SHA-256 digest:")):
            continue
        match = re.fullmatch(label + r" certificate SHA-256 digest: ([0-9a-fA-F]{64})", line)
        if not match:
            raise ValueError("Unrecognized APK signer SHA-256 digest format")
        actual.add(match.group(1).lower())
    if not actual:
        raise ValueError("No APK signer SHA256 found in apksigner output")
    if actual != {expected.lower()}:
        raise ValueError(f"APK signing certificate differs from the expected SHA256: expected {expected.lower()}, got {', '.join(sorted(actual))}")


def validate_libraries(apk):
    with zipfile.ZipFile(apk) as archive:
        names = archive.namelist()
        if len(names) != len(set(names)):
            raise ValueError("Duplicate ZIP entries")
        bad = archive.testzip()
        if bad:
            raise ValueError(f"Corrupt ZIP entry: {bad}")
        for name in LIBRARIES:
            path = "lib/arm64-v8a/" + name
            with archive.open(path) as stream:
                header = stream.read(20)
            if len(header) < 20 or header[:6] != b"\x7fELF\x02\x01" or int.from_bytes(header[18:20], "little") != 183:
                raise ValueError(f"Not an ARM64 ELF library: {path}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("apk", type=Path)
    parser.add_argument("--version-code", type=int, help="Default: current app/build.gradle.kts")
    parser.add_argument("--certificate", default=CERTIFICATE, help="Expected SHA256; override only for isolated CI artifacts")
    parser.add_argument("--build-tools", type=Path, help="SDK build-tools directory containing aapt2 and apksigner")
    args = parser.parse_args()
    if not re.fullmatch(r"[0-9a-fA-F]{64}", args.certificate):
        parser.error("--certificate must be a 64-digit SHA256")
    version = args.version_code
    if version is None:
        version = int(re.search(r"versionCode\s*=\s*(\d+)", (ROOT / "app/build.gradle.kts").read_text()).group(1))
    sdk = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT")
    if not sdk:
        props = ROOT / "local.properties"
        match = re.search(r"^sdk\.dir=(.+)$", props.read_text(), re.M) if props.exists() else None
        sdk = match.group(1) if match else "/root/android-sdk"
    tools = args.build_tools or Path(sdk) / "build-tools/37.0.0"
    try:
        validate_badging(subprocess.check_output([str(tools / "aapt2"), "dump", "badging", str(args.apk)], text=True), version)
        validate_certificate(subprocess.check_output([str(tools / "apksigner"), "verify", "--print-certs", str(args.apk)], text=True), args.certificate)
        validate_libraries(args.apk)
    except (OSError, ValueError, KeyError, zipfile.BadZipFile, subprocess.CalledProcessError) as exc:
        print(f"APK verification FAILED: {exc}", file=sys.stderr)
        return 1
    print(f"APK verified: {APP_ID}, versionCode {version}, certificate {args.certificate.lower()}, {len(LIBRARIES)} ARM64 libraries")
    return 0


if __name__ == "__main__":
    sys.exit(main())
