"""Resolve a whole documented Sharp edition by content, preserving part order."""

import re
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from zipfile import ZipFile

from .computer_disks import MAX_DISKS
from .computer_local import BASE
from .computer_sets import FORMATS, MAX_SET, image_limit
from .sharp import LISTS

MESS = Path("isos/MESS/ROMs")


def mess_inventory(root, platform, workers):
    def inspect(path):
        if path.is_symlink() or path.resolve(strict=True) != path:
            raise ValueError(f"Unexpected MESS archive path: {path}")
        with ZipFile(path) as archive:
            return [(str(path.relative_to(root)), m.filename, m.file_size, f"{m.CRC:08x}")
                    for m in archive.infolist() if not m.is_dir()]

    paths = (path for name in LISTS[platform] for path in sorted((root / MESS / name).glob("*.zip")))
    with ThreadPoolExecutor(workers) as pool:
        for group in pool.map(inspect, paths):
            yield from group


def _index(rows, mess):
    indexes = {"TOSEC": defaultdict(list), "MESS": defaultdict(list)}
    for path, count, member, digest, size, crc in rows:
        if count == 1 and digest and not Path(path).name.startswith("[MIA]"):
            indexes["TOSEC"][digest, size].append((str(Path(path).relative_to(BASE)), member))
    for path, member, size, crc in mess:
        indexes["MESS"][crc, size].append((path, member))
    return indexes


def _complete(edition, platform, collection, index):
    parts = edition["disks"]
    if (not 1 <= len(parts) <= MAX_DISKS[platform] or sum(d["size"] for d in parts) > MAX_SET
            or len({d["sha1"] for d in parts}) != len(parts)):
        return None
    members, formats = [], []
    for disk in parts:
        fmt = Path(disk["member"]).suffix[1:].upper()
        if (disk["status"] != "good" or fmt not in FORMATS[platform] or not 0 < disk["size"] <= image_limit(fmt)
                or not re.fullmatch("[a-f0-9]{40}", disk["sha1"] or "")):
            return None
        # The ZIP directory is a shortlist. copy_match verifies the actual bytes
        # against the MAME SHA-1 even if the collection renamed the member.
        lookup = disk["sha1"] if collection != "MESS" else disk["crc"]
        options = index.get((lookup, disk["size"]), ())
        expected = str(MESS / (edition["record"] + ".zip"))
        candidates = [(path != expected, name != disk["member"], path, name) for path, name in options
                      if Path(name).suffix[1:].upper() == fmt and Path(name).name == name and "\\" not in name]
        if not candidates:
            return None
        _, _, path, member = min(candidates)
        members.append({"path": path, "member": member, "size": disk["size"], "sha1": disk["sha1"],
                        "label": disk.get("label") or Path(disk["member"]).stem})
        formats.append(fmt)
    item = {"format": formats[0], "imageFormats": formats, "collection": collection}
    if edition.get("variant"):
        item.update(variant="modified", notes=[edition["variant"]])
    return item, {"record": edition["record"], "members": members}


def sharp_matches(report, rows, mess):
    """Choose one complete set. Never merge siblings or substitute a tape for a floppy part."""
    indexes = _index(rows, mess)
    matches = {}
    for game in report["software"]:
        for release in game["releases"]:
            candidates = [edition for k in release["recordIds"]
                          for edition in report["records"][k]["mediaReferences"]]
            candidates.sort(key=lambda e: bool(e.get("variant")))
            options = (_complete(edition, report["platform"], source, index)
                       for source, index in indexes.items() for edition in candidates)
            if chosen := next(filter(None, options), None):
                matches[release["key"]] = chosen
    return matches
