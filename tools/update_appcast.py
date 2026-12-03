#!/usr/bin/env python3
"""Add a released version to the update list Clayline checks (guide/appcast.xml).

Clayline 0.16.0 and later look at https://peterkatz.github.io/clayline/appcast.xml
(SUFeedURL in app/ClaylineMac/Info.plist) and offer any newer version listed
there. Each entry points at the zip attached to the GitHub release and carries
an Ed25519 signature of that exact zip; the app installs it only if the
signature matches SUPublicEDKey. The text shown in the update window is the
CHANGELOG.md entry for each version since the previous entry.

Run it once per release, AFTER the notarized zip is uploaded to the GitHub
release (the list must never name a file that is not there yet) and BEFORE the
guide is published:

    python tools/update_appcast.py build/Clayline-0.16.0.zip

It reads the version and build number from the app inside the zip, signs the
zip with the private key in ~/Library/Application Support/Clayline/signing/
(override with CLAYLINE_UPDATE_KEY), checks the signature against the public
key the app carries, and rewrites guide/appcast.xml with the new entry first.
The private key never enters this repository.
"""

from __future__ import annotations

import argparse
import email.utils
import hashlib
import os
import plistlib
import re
import subprocess
import sys
import zipfile
from datetime import date, datetime, time, timezone
from pathlib import Path
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
APPCAST = ROOT / "guide" / "appcast.xml"
CHANGELOG = ROOT / "CHANGELOG.md"
INFO_PLIST = ROOT / "app" / "ClaylineMac" / "Info.plist"
SIGN_UPDATE = ROOT / "app/ClaylineMac/.build/artifacts/sparkle/Sparkle/bin/sign_update"
DEFAULT_KEY = Path.home() / "Library/Application Support/Clayline/signing/sparkle-ed25519.key"
REPOSITORY = "https://github.com/peterkatz/clayline"
WHATS_NEW = "https://peterkatz.github.io/clayline/whats-new/"
SPARKLE_NS = "http://www.andymatuschak.org/xml-namespaces/sparkle"
KEEP_ITEMS = 20

HEADING = re.compile(r"^## (\d+\.\d+\.\d+) — (\d{4}-\d{2}-\d{2})\s*$")


def fail(message: str) -> None:
    print(f"update_appcast.py: {message}", file=sys.stderr)
    raise SystemExit(1)


def version_key(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


# --- Ed25519 verification (RFC 8032), so the check needs nothing installed ---

_P = 2**255 - 19
_L = 2**252 + 27742317777372353535851937790883648493
_D = -121665 * pow(121666, _P - 2, _P) % _P
_I = pow(2, (_P - 1) // 4, _P)


def _recover_x(y: int, sign: int) -> int | None:
    if y >= _P:
        return None
    x2 = (y * y - 1) * pow(_D * y * y + 1, _P - 2, _P) % _P
    if x2 == 0:
        return None if sign else 0
    x = pow(x2, (_P + 3) // 8, _P)
    if (x * x - x2) % _P != 0:
        x = x * _I % _P
    if (x * x - x2) % _P != 0:
        return None
    if (x & 1) != sign:
        x = _P - x
    return x


def _decode_point(data: bytes) -> tuple[int, int, int, int] | None:
    y = int.from_bytes(data, "little")
    sign = y >> 255
    y &= (1 << 255) - 1
    x = _recover_x(y, sign)
    if x is None:
        return None
    return (x, y, 1, x * y % _P)


def _add(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    A = (a[1] - a[0]) * (b[1] - b[0]) % _P
    B = (a[1] + a[0]) * (b[1] + b[0]) % _P
    C = 2 * a[3] * b[3] * _D % _P
    D = 2 * a[2] * b[2] % _P
    E, F, G, H = B - A, D - C, D + C, B + A
    return (E * F % _P, G * H % _P, F * G % _P, E * H % _P)


def _multiply(scalar: int, point: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    result = (0, 1, 1, 0)
    while scalar:
        if scalar & 1:
            result = _add(result, point)
        point = _add(point, point)
        scalar >>= 1
    return result


def _equal(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> bool:
    return (a[0] * b[2] - b[0] * a[2]) % _P == 0 and (a[1] * b[2] - b[1] * a[2]) % _P == 0


_BASE_Y = 4 * pow(5, _P - 2, _P) % _P
_BASE = (_recover_x(_BASE_Y, 0) or 0, _BASE_Y, 1, (_recover_x(_BASE_Y, 0) or 0) * _BASE_Y % _P)


def ed25519_verify(public_key: bytes, message: bytes, signature: bytes) -> bool:
    if len(public_key) != 32 or len(signature) != 64:
        return False
    point_a = _decode_point(public_key)
    point_r = _decode_point(signature[:32])
    if point_a is None or point_r is None:
        return False
    s = int.from_bytes(signature[32:], "little")
    if s >= _L:
        return False
    h = int.from_bytes(hashlib.sha512(signature[:32] + public_key + message).digest(), "little") % _L
    return _equal(_multiply(s, _BASE), _add(point_r, _multiply(h, point_a)))


# --- the release being added ---


def read_app_versions(archive: Path) -> tuple[str, str, int]:
    """CFBundleShortVersionString, CFBundleVersion and the minimum macOS of the zipped app."""
    with zipfile.ZipFile(archive) as bundle:
        plists = [
            name
            for name in bundle.namelist()
            if re.fullmatch(r"[^/]+\.app/Contents/Info\.plist", name)
        ]
        if len(plists) != 1:
            fail(f"{archive} must hold exactly one app; found Info.plist entries {plists}")
        info = plistlib.loads(bundle.read(plists[0]))
    short = info.get("CFBundleShortVersionString")
    build = info.get("CFBundleVersion")
    minimum = info.get("LSMinimumSystemVersion", "14.0")
    if not isinstance(short, str) or not isinstance(build, str):
        fail("the zipped app has no version")
    return short, build, int(str(minimum).split(".")[0])


def changelog_sections() -> list[tuple[str, str, str]]:
    """(version, date, body) for every entry in CHANGELOG.md, newest first."""
    sections: list[tuple[str, str, list[str]]] = []
    for line in CHANGELOG.read_text(encoding="utf-8").splitlines():
        match = HEADING.match(line)
        if match:
            sections.append((match.group(1), match.group(2), []))
        elif sections:
            sections[-1][2].append(line)
    return [(version, day, "\n".join(body).strip()) for version, day, body in sections]


def release_notes(version: str, previous: str | None) -> tuple[str, str]:
    """Markdown for the update window: this version's entry and any versions
    between it and the previous listed one (versions never offered on their own).
    Also returns this version's release date."""
    chosen = []
    released = None
    for entry_version, day, body in changelog_sections():
        if version_key(entry_version) > version_key(version):
            continue
        if previous is not None and version_key(entry_version) <= version_key(previous):
            continue
        if entry_version == version:
            released = day
        chosen.append(f"## {entry_version}\n\n{body}")
        if previous is None:
            break
    if released is None:
        fail(f"CHANGELOG.md has no entry for {version}")
    return "\n\n".join(chosen), released


def sign(archive: Path, key: Path) -> tuple[str, int]:
    if not SIGN_UPDATE.is_file():
        fail(f"Sparkle's signing tool is missing ({SIGN_UPDATE}); run `swift package resolve` in app/ClaylineMac")
    if not key.is_file():
        fail(f"the update signing key is missing: {key}")
    result = subprocess.run(
        [str(SIGN_UPDATE), "--ed-key-file", str(key), str(archive)],
        text=True,
        capture_output=True,
        check=False,
    )
    match = re.search(r'sparkle:edSignature="([^"]+)"\s+length="(\d+)"', result.stdout)
    if result.returncode != 0 or match is None:
        fail(f"signing failed: {result.stdout}{result.stderr}")
    return match.group(1), int(match.group(2))


def check_signature(archive: Path, signature: str) -> None:
    import base64

    info = plistlib.loads(INFO_PLIST.read_bytes())
    public_key = base64.b64decode(info["SUPublicEDKey"])
    if not ed25519_verify(public_key, archive.read_bytes(), base64.b64decode(signature)):
        fail("the zip's signature does not match SUPublicEDKey in Info.plist; the app would refuse it")


def existing_items() -> list[ElementTree.Element]:
    if not APPCAST.exists():
        return []
    tree = ElementTree.parse(APPCAST)
    channel = tree.getroot().find("channel")
    return [] if channel is None else list(channel.findall("item"))


def item_version(item: ElementTree.Element) -> str:
    value = item.findtext(f"{{{SPARKLE_NS}}}shortVersionString")
    return value or "0.0.0"


def build_item(
    short: str, build: str, minimum_macos: int, notes: str, released: str, signature: str, length: int
) -> ElementTree.Element:
    s = f"{{{SPARKLE_NS}}}"
    item = ElementTree.Element("item")
    ElementTree.SubElement(item, "title").text = f"Clayline {short}"
    ElementTree.SubElement(item, "link").text = f"{REPOSITORY}/releases/tag/v{short}"
    ElementTree.SubElement(item, f"{s}version").text = build
    ElementTree.SubElement(item, f"{s}shortVersionString").text = short
    ElementTree.SubElement(item, f"{s}minimumSystemVersion").text = f"{minimum_macos}.0.0"
    ElementTree.SubElement(item, f"{s}hardwareRequirements").text = "arm64"
    ElementTree.SubElement(item, f"{s}fullReleaseNotesLink").text = WHATS_NEW
    publication = datetime.combine(date.fromisoformat(released), time(12, 0), tzinfo=timezone.utc)
    ElementTree.SubElement(item, "pubDate").text = email.utils.format_datetime(publication)
    description = ElementTree.SubElement(item, "description", {f"{s}format": "markdown"})
    description.text = notes
    ElementTree.SubElement(
        item,
        "enclosure",
        {
            "url": f"{REPOSITORY}/releases/download/v{short}/Clayline-{short}.zip",
            "length": str(length),
            "type": "application/octet-stream",
            f"{s}edSignature": signature,
        },
    )
    return item


def write_appcast(items: list[ElementTree.Element]) -> None:
    ElementTree.register_namespace("sparkle", SPARKLE_NS)
    rss = ElementTree.Element("rss", {"version": "2.0"})
    channel = ElementTree.SubElement(rss, "channel")
    ElementTree.SubElement(channel, "title").text = "Clayline"
    ElementTree.SubElement(channel, "link").text = WHATS_NEW
    ElementTree.SubElement(channel, "description").text = "New versions of Clayline."
    ElementTree.SubElement(channel, "language").text = "en"
    channel.extend(items[:KEEP_ITEMS])
    ElementTree.indent(rss, space="  ")
    payload = ElementTree.tostring(rss, encoding="unicode", xml_declaration=False)
    # Sparkle reads the namespace from the root; ElementTree puts it there
    # only once an element in it exists, so name it explicitly.
    if "xmlns:sparkle" not in payload:
        payload = payload.replace("<rss ", f'<rss xmlns:sparkle="{SPARKLE_NS}" ', 1)
    APPCAST.write_text('<?xml version="1.0" encoding="utf-8"?>\n' + payload + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("archive", type=Path, help="the notarized Clayline-<version>.zip, as uploaded")
    args = parser.parse_args(argv)
    archive = args.archive.resolve()
    if not archive.is_file():
        fail(f"no such zip: {archive}")
    short, build, minimum_macos = read_app_versions(archive)
    if archive.name != f"Clayline-{short}.zip":
        fail(f"the zip should be named Clayline-{short}.zip to match the release asset")

    items = existing_items()
    if any(item_version(item) == short for item in items):
        fail(f"{short} is already in {APPCAST.relative_to(ROOT)}")
    previous = max((item_version(item) for item in items), key=version_key, default=None)
    if previous is not None and version_key(previous) >= version_key(short):
        fail(f"{short} is not newer than {previous}, the newest version already listed")

    key = Path(os.environ.get("CLAYLINE_UPDATE_KEY", DEFAULT_KEY))
    signature, length = sign(archive, key)
    if length != archive.stat().st_size:
        fail("the signed length differs from the zip's size")
    check_signature(archive, signature)

    notes, released = release_notes(short, previous)
    item = build_item(short, build, minimum_macos, notes, released, signature, length)
    write_appcast([item, *items])

    # Read it back the way the app will.
    top = ElementTree.parse(APPCAST).getroot().find("channel/item")
    if top is None or item_version(top) != short:
        fail("the rewritten list does not start with the new version")
    print(f"Added Clayline {short} (build {build}) to {APPCAST.relative_to(ROOT)}; {length} bytes, signature checked.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
