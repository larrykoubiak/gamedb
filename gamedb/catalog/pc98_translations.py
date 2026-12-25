"""Install reviewed, pretranslated PC-98 images alongside the original releases."""

import argparse
import csv
import os
import re
from collections import Counter
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import ZipFile, ZipInfo

from gamedb.config import PROJECT_ROOT

from .computer_sets import BAD_NAME, directory

REFERENCE = PROJECT_ROOT / "reference/pc98_translations.csv"
SOURCE = Path("isos/Scene/nec-pc-9801-translations")
KINDS = {".": "Translation", "Alternates": "Alternate", "Incomplete": "Incomplete", "AI": "AI translation"}
FLOPPY = {"D88", "HDM", "FDI", "FDD"}
CD = {"CCD", "IMG", "SUB"}
MAX_ARCHIVE = 40 * 1024**2
MAX_EXPANDED = 80 * 1024**2


def _flat(name):
    return bool(name and not name.startswith((".", "#", " ")) and not BAD_NAME.search(name))


def _verified(path, digest):
    if (path.resolve(strict=True) != path or not path.is_file()
            or not 0 < path.stat().st_size <= MAX_ARCHIVE):
        raise ValueError("Invalid translation path or size")
    data = path.read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError(f"Changed translation archive {path.name}")
    return data


def _inspect(data):
    with ZipFile(BytesIO(data)) as archive:
        members = archive.infolist()
        if (not 1 <= len(members) <= 24 or sum(m.file_size for m in members) > MAX_EXPANDED
                or len({m.filename.casefold() for m in members}) != len(members)):
            raise ValueError("Unexpected translation archive layout")
        formats = Counter()
        for m in members:
            fmt = Path(m.filename).suffix[1:].upper()
            if (not _flat(m.filename) or m.orig_filename != m.filename or m.flag_bits & 1
                    or m.external_attr >> 28 == 10 or fmt not in FLOPPY | CD | {"HDI", "TXT", "RTF"}
                    or (not m.file_size and fmt not in {"TXT", "RTF"})):
                raise ValueError("Invalid translation member")
            formats[fmt] += 1
        if CD.intersection(formats) and any(formats[fmt] != 1 for fmt in CD):
            raise ValueError("Incomplete translation CD image")
        media = [f"{count} × {fmt}" if count > 1 else fmt for fmt, count in sorted(formats.items())
                 if fmt in FLOPPY | {"HDI", "CCD"}]
        if not media or archive.testzip() is not None:
            raise ValueError("Missing or corrupt translated media")
        # A boot floppy plus an HDI, and bundles of separate episodes, are not swap sets.
        playlist = []
        if not formats["HDI"] and not formats["CCD"] and sum(formats[f] for f in FLOPPY) > 1:
            disks = [m.filename for m in members if Path(m.filename).suffix[1:].upper() in FLOPPY]
            playlist = _ordered(disks)
        return " + ".join(media), playlist, bool(formats["TXT"] or formats["RTF"])


def _ordered(disks):
    positions = {}
    for name in disks:
        match = re.search(r"\(Disk ([1-9][0-9]?|[A-Z])(?: of ([0-9]+))?\)", name)
        if match:
            number = int(match[1]) if match[1].isdigit() else ord(match[1]) - ord("A") + 1
            if match[2] and int(match[2]) != len(disks):
                raise ValueError("Incomplete translated set")
        elif "(User Disk)" in name:
            number = len(disks)
        else:
            raise ValueError("Unknown translated disk order")
        positions[number] = name
    if set(positions) != set(range(1, len(disks) + 1)):
        raise ValueError("Ambiguous translated disk order")
    return [positions[n] for n in sorted(positions)]


def _install(source, target, digest):
    data = _verified(source, digest)
    _inspect(data)
    with NamedTemporaryFile(dir=target.parent, prefix=".translation-", delete=False) as tmp:
        path = Path(tmp.name)
        try:
            tmp.write(data)
            tmp.flush()
            os.fsync(tmp.fileno())
            tmp.close()
            path.chmod(0o644)
            try:
                os.link(path, target)
            except FileExistsError:
                _verified(target, digest)
        finally:
            path.unlink(missing_ok=True)


def library(root):
    folder = directory(root, "pc98") / "translations"
    if folder.resolve() != folder:
        raise ValueError("Unexpected translation directory")
    return folder


def inventory(root, *, install=False, reference=REFERENCE):
    """Read each unique ZIP once, even when it contains several catalogued episodes."""
    folder = library(root)
    if install:
        folder.mkdir(parents=True, exist_ok=True)
    if not folder.exists():
        return
    seen = set()
    with reference.open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            path = Path(row["source"])
            kind = KINDS.get(str(path.parent))
            records = row["records"].split()
            digest = row["sha256"]
            if (not kind or not _flat(path.name) or path.suffix != ".zip" or not records
                    or not all(r.isdecimal() for r in records) or digest in seen
                    or not re.fullmatch("[0-9a-f]{64}", digest)):
                raise ValueError(f"Check PC-98 translation reference {path}")
            seen.add(digest)
            target = folder / path.name
            if install and not target.exists():
                _install(Path(root).resolve() / SOURCE / path, target, digest)
            data = _verified(target, digest)
            media, playlist, notes = _inspect(data)
            yield records, {
                "key": digest, "filename": path.name, "title": row["title"], "language": "English",
                "credits": row["credits"], "version": row["version"], "notes": row["notes"], "kind": kind,
                "media": media, "readme": notes, "playlist": playlist, "size": len(data),
            }


def apply_translations(catalog, root, *, reference=REFERENCE):
    if catalog["platform"] != "pc98":
        raise ValueError("Expected PC-98 catalogue")
    by_record = {}
    for game in catalog["games"]:
        for release in game["releases"]:
            for field in ("translations", "hasTranslations", "translationTitles", "translationKinds"):
                release.pop(field, None)
            if release["market"] == "Japan":
                for edition in game["editions"]:
                    record = edition["record"]
                    if record in by_record:
                        raise ValueError(f"Ambiguous Japanese edition {record}")
                    by_record[record] = release
    counts = Counter()
    updated = set()
    for records, item in inventory(root, reference=reference):
        counts[item["kind"]] += 1
        for record in records:
            release = by_record.get(record)
            if not release or item in release.get("translations", ()):
                raise ValueError(f"Missing or duplicate PC-98 translation target {record}")
            release.setdefault("translations", []).append(item)
            release["hasTranslations"] = True
            for field, attr in (("translationTitles", "title"), ("translationKinds", "kind")):
                if item[attr] not in release.setdefault(field, []):
                    release[field].append(item[attr])
            updated.add(release["key"])
    if updated:
        catalog["summary"]["translations"] = {"releases": len(updated), "archives": counts.total(), "kinds": dict(counts)}
    else:
        catalog["summary"].pop("translations", None)


def package(root, item):
    """Keep the original disk names, CD companions and translators' documentation."""
    name = item["filename"]
    if not _flat(name) or not name.endswith(".zip"):
        raise ValueError("Unexpected translation filename")
    data = _verified(library(root) / name, item["key"])
    out = BytesIO(data)
    if item["playlist"]:
        _, playlist, _ = _inspect(data)
        if playlist != item["playlist"]:
            raise ValueError("Changed translated disk order")
        with ZipFile(out, "a") as archive:
            archive.writestr(ZipInfo(name[:-4] + ".m3u"), "\n".join(playlist) + "\n")
    return {"archiveName": name, "archiveSize": out.getbuffer().nbytes}, out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="Mount containing isos/Scene and roms/GameDB")
    parser.add_argument("--install", action="store_true", help="Copy missing reviewed archives without replacing existing files")
    args = parser.parse_args()
    print(Counter(item["kind"] for _, item in inventory(args.root, install=args.install)))
