"""Populate the pinned computer reference cache. Never downloads software images."""

import argparse
import csv
import re
from hashlib import sha256
from pathlib import Path
from urllib.request import Request, urlopen

from gamedb.config import PROJECT_ROOT

from .computer_cache import CACHE, save_bytes
from .computer_platforms import QL_LIST

REFERENCE = PROJECT_ROOT / "reference"
MAX_BYTES = 32 * 1024**2
TOKUGAWA_SCREEN = re.compile(
    r"http://fullmotionvideo\.free\.fr/screen/[a-zA-Z0-9-]/[A-Za-z0-9._~%()!&'+$,@=-]+\.(?:png|jpg|gif)"
)


def _get(url):
    request = Request(url, headers={"User-Agent": "GameDB/1.0"})
    with urlopen(request, timeout=60) as response:
        content = response.read(MAX_BYTES + 1)
    if not content or len(content) > MAX_BYTES:
        raise ValueError(f"Unexpected reference size at {url}")
    return content


def sources(directory, *, art=False, offline=False):
    for line in (REFERENCE / "computer_software_lists.sha256").read_text().splitlines():
        digest, name = line.split()
        if not re.fullmatch(r"(?:mame0190/)?[a-z0-9_]+\.xml", name):
            raise ValueError("Invalid software list")
        filename = directory / name
        tag = "mame0190" if "/" in name else "mame0285"
        url = f"https://raw.githubusercontent.com/mamedev/mame/{tag}/hash/{filename.name}"
        _verified_file(filename, url, digest, offline)
    ql = directory / "ql.html"
    if not ql.exists() and not offline:
        content = _get(QL_LIST.split("#")[0] + "?oldid=1393196540")
        if b'id="Games"' not in content:
            raise ValueError("Missing QL games table")
        save_bytes(ql, content)
    if not ql.is_file() or b'id="Games"' not in ql.read_bytes():
        raise ValueError("Missing QL reference")
    if art:
        with (REFERENCE / "computer_roster_artwork.csv").open(encoding="utf-8") as file:
            for row in csv.DictReader(file):
                digest = row["sha256"]
                if not re.fullmatch(r"[a-f0-9]{64}", digest):
                    raise ValueError("Invalid artwork reference")
                path = directory / "art" / digest
                if row["source"] == "Neo Kobe":
                    _local_scan(path, row)
                elif (row["source"] == "Tokugawa Corp" and row["record"].startswith("pc98:")
                      and row["kind"] in {"title", "gameplay"} and TOKUGAWA_SCREEN.fullmatch(row["image"])):
                    # The original screenshot archive only serves HTTP. Pin each image by digest.
                    _verified_file(path, row["image"], digest, offline)
                elif row["image"].startswith("https://"):
                    _verified_file(path, row["image"], digest, offline)
                else:
                    raise ValueError("Invalid artwork URL")


def _embedded_scan(data):
    """Extract the original JPEG when the first PDF page is a single scan."""
    import subprocess
    from tempfile import TemporaryDirectory

    with TemporaryDirectory() as folder:
        subprocess.run(["pdfimages", "-f", "1", "-l", "1", "-all", "-", "scan"],
                       input=data, cwd=folder, check=True, timeout=30)
        first = Path(folder) / "scan-000.jpg"
        if list(Path(folder).iterdir()) != [first] or not 0 < first.stat().st_size <= MAX_BYTES:
            raise ValueError("Expected one embedded JPEG on the first page")
        return first.read_bytes()


def _local_scan(path, row):
    """Cache only the named scan from a local Neo Kobe extras archive."""
    from zipfile import ZipFile

    from libarchive import memory_reader

    from .computer_local import BASE
    from .neo_kobe import ROOTS
    from .pc98_disks import ROOT as PC98_ROOT

    archive = BASE / row["image"]
    pc98 = row["record"].startswith("pc98:")
    root = BASE / (PC98_ROOT if pc98 else ROOTS["pc6001"])
    suffix = " [extras].zip" if pc98 else " [extras].7z"
    if (not archive.is_relative_to(root) or len(archive.relative_to(root).parts) != (3 if pc98 else 2)
            or archive.resolve() != archive or not archive.name.endswith(suffix)
            or not row["page"] or Path(row["page"]).name != row["page"] or "\\" in row["page"]):
        raise ValueError("Invalid Neo Kobe scan path")
    if path.exists():
        if sha256(path.read_bytes()).hexdigest() != row["sha256"]:
            raise ValueError("Cached Neo Kobe scan changed")
        return
    if not archive.exists():
        return
    if pc98:
        with ZipFile(archive) as source:
            matches = [m for m in source.infolist() if m.filename == row["page"]]
            pdf = row["page"].lower().endswith(".pdf")
            limit = MAX_BYTES * 2 if pdf else MAX_BYTES
            if len(matches) != 1 or not 0 < matches[0].file_size <= limit:
                raise ValueError("Missing or oversized Neo Kobe scan")
            data = source.read(matches[0])
        if pdf:
            data = _embedded_scan(data)
        if sha256(data).hexdigest() != row["sha256"]:
            raise ValueError("Changed Neo Kobe scan")
        save_bytes(path, data)
        return
    if archive.stat().st_size > MAX_BYTES:
        raise ValueError("Unexpected Neo Kobe extras size")
    with memory_reader(archive.read_bytes(), format_name="7zip") as entries:
        for item in entries:
            if item.pathname != row["page"]:
                continue
            if not item.isfile or not 0 < (item.size or 0) <= MAX_BYTES:
                break
            data = b"".join(item.get_blocks())
            if len(data) != item.size or sha256(data).hexdigest() != row["sha256"]:
                break
            save_bytes(path, data)
            return
    raise ValueError("Missing or changed Neo Kobe scan")


def _verified_file(path, url, digest, offline):
    if path.exists() or offline:
        content = path.read_bytes()
    else:
        content = _get(url)
    if sha256(content).hexdigest() != digest:
        raise ValueError(f"Reference differs from reviewed input: {path.name}")
    if not path.exists():
        save_bytes(path, content)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=CACHE.parent / "roster")
    parser.add_argument("--art", action="store_true", help="Include separately reviewed cover scans and screenshots")
    parser.add_argument("--offline", action="store_true", help="Verify existing sources only")
    args = parser.parse_args()
    sources(args.directory, art=args.art, offline=args.offline)


if __name__ == "__main__":
    main()
