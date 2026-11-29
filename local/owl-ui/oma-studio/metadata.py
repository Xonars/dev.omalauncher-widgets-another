import hashlib, json, os, re, subprocess, sys, tempfile, zipfile
from pathlib import Path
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


def make_metadata(path, version, code, tools):
    if not path.is_file() or path.name != "OMA-Another-" + version + ".apk":
        raise ValueError("Rename the signed APK to OMA-Another-" + version + ".apk")
    badging = subprocess.check_output([str(tools / "aapt2"), "dump", "badging", str(path)], text=True, timeout=40)
    validate_badging(badging, code)
    match = re.search(r"^package:.*\bversionName='([^']*)'", badging, re.M)
    if not match or match[1] != version:
        raise ValueError("APK versionName differs from the selected release")
    cert = subprocess.check_output([str(tools / "apksigner"), "verify", "--print-certs", str(path)], text=True, timeout=60)
    validate_certificate(cert, CERTIFICATE)
    validate_libraries(path)
    with path.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    return dict(schema=1, applicationId=APP_ID, versionName=version, versionCode=code,
                apk=path.name, size=path.stat().st_size, sha256=digest)

