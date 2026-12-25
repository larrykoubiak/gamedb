"""Install reviewed Neo Kobe NEC sets from the local game folders."""

import csv
from hashlib import sha1, sha256
from pathlib import Path

from libarchive import memory_reader
from libarchive.exception import ArchiveError

from gamedb.config import PROJECT_ROOT

from .computer_disks import MAX_DISKS
from .computer_sets import FORMATS, MAX_IMAGE, MAX_SET, directory, write_set

ROOT = Path("isos/Scene/NEC PC-88")
ROOTS = {"pc6001": Path("isos/Scene/NEC PC-6001"), "pc8001": Path("isos/Scene/NEC PC-8001"), "pc88": ROOT}
# Only these particular 7z volumes have been checked for menu selections.
GAME_PACKS = {
    "14484c47b2d4fdfd6864bd27174729da857354be6a7f10d8f006f6e01f15b29e": ("PC-8001 Game Pack", "1234", ""),
    "ebd6835ac19096f2cac3bb8505cb332d823d6cb6c5472bc99710dd0d77d36e51": ("PC-8001mkIISR Game Pack", "123", ""),
    "c105627342ee1d581c4af74bc3f4b644a43c0c8eba3f0a7af84f2107d0619e5e": ("PC-8001 Games", "1", " {pass=123}"),
    "fbb4bdb7185a1f3cc7b5e725233ac6577f87f8937eab6b5702417d2cae8be719": ("The Final Weapon V-001", "1", None),
}


def _menu(row, platform, names):
    volume = row.get("volume")
    pack = GAME_PACKS.get(row["sha256"])
    if not (pack or volume):
        return
    if not pack or platform != "pc8001" or not row.get("launch"):
        raise ValueError("Invalid Neo Kobe menu association")
    title, volumes, suffix = pack
    if not volume or len(volume) != 1 or volume not in volumes:
        raise ValueError("Invalid Neo Kobe menu volume")
    label = f" (Disk {volume}){suffix}" if suffix is not None else ""
    if names != [f"[Compilation] {title}{label}.d88"]:
        raise ValueError("Unexpected menu disk")
    return {"name": f"{title} {volume}" if label else title, "index": "Neo Kobe",
            "title": row["title"], "launch": row["launch"]}


def read_set(root, row, platform="pc88"):
    """Recheck the reviewed archive, all primary members and their playback order."""
    relative = Path(row["archive"])
    if (len(relative.parts) != 2 or relative.is_absolute() or ".." in relative.parts
            or "\\" in row["archive"] or relative.suffix != ".7z"):
        raise ValueError("Invalid Neo Kobe path")
    path = root / ROOTS[platform] / relative
    names = row["members"].split("|")
    hashes = row["ordered_sha1"].split()
    if (not 1 <= len(names) <= MAX_DISKS[platform] or len(set(names)) != len(names)
            or len(hashes) != len(names) or len(set(hashes)) != len(names)
            or any(Path(n).name != n or "\\" in n for n in names)):
        raise ValueError("Ambiguous Neo Kobe set")
    formats = {Path(n).suffix[1:].upper() for n in names}
    if len(formats) != 1 or not formats <= set(FORMATS[platform]):
        raise ValueError("Unexpected NEC media")
    if path.resolve(strict=True) != path or not path.is_file() or path.stat().st_size > MAX_SET:
        raise ValueError("Unexpected Neo Kobe archive")
    with path.open("rb") as stream:
        packed = stream.read(MAX_SET + 1)
    if len(packed) > MAX_SET or sha256(packed).hexdigest() != row["sha256"]:
        raise ValueError("Neo Kobe archive changed")
    menu = _menu(row, platform, names)
    contents = {}
    total = 0
    with memory_reader(packed, format_name="7zip") as archive:
        for item in archive:
            name = item.pathname
            if item.isdir or name.startswith("alts/") or (menu and name not in names):
                continue
            if (not item.isfile or name not in names or name in contents
                    or not 0 < (item.size or 0) <= MAX_IMAGE or total + item.size > MAX_SET):
                raise ValueError("Unexpected Neo Kobe member")
            data = b"".join(item.get_blocks())
            if len(data) != item.size:
                raise ValueError("Truncated NEC image")
            contents[name] = data
            total += len(data)
    if set(contents) != set(names) or [sha1(contents[n]).hexdigest() for n in names] != hashes:
        raise ValueError("NEC image list or contents changed")
    source = {"record": row["record"], "path": str(ROOTS[platform] / relative), "sha256": row["sha256"], "members": names}
    if row.get("evidence"):
        source["evidence"] = row["evidence"]
    info = {"collection": "Neo Kobe", "format": formats.pop()}
    if menu:
        info["menu"] = menu
    elif row.get("launch"):
        info["notes"] = [row["launch"]]
    if row["record"] == "gps-8811007162002":
        info["variant"] = "modified"
    return info, [contents[n] for n in names], source


def copy_neo_kobe(data, root, entries, *, review=None):
    """Fill an existing release only when its reviewed edition, title and market agree."""
    platform = data["platform"]
    if platform not in ROOTS:
        raise ValueError("Unexpected Neo Kobe platform")
    folder = directory(root, platform)
    review = review or PROJECT_ROOT / "reference" / f"{platform}_neo_kobe.csv"
    with review.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    reviewed = {row["record"]: row for row in rows}
    if len(reviewed) != len(rows):
        raise ValueError("Duplicate NEC association")
    used = {}
    for entry in entries.values():
        item = entry["set"]
        identity = frozenset(d["sha1"] for d in item["disks"])
        used.setdefault(identity, set()).add(item.get("menu", {}).get("launch"))
    held = {}
    for game in data["games"]:
        if len(game["releases"]) != 1:
            continue
        release = game["releases"][0]
        key = release["key"]
        hits = [reviewed[e["record"]] for e in game["editions"] if e["record"] in reviewed]
        if len(hits) != 1:
            continue
        row, = hits
        if (key in entries or release["market"] != row.get("market", "Unspecified")
                or row["title"] != game["title"]):
            continue
        try:
            info, images, source = read_set(root, row, platform)
            identity = frozenset(row["ordered_sha1"].split())
            launch = info.get("menu", {}).get("launch")
            if identity in used and (not launch or None in used[identity] or launch in used[identity]):
                raise ValueError("Images already linked to another release")
        except (ArchiveError, FileNotFoundError, ValueError) as exc:
            held[key] = [{"reason": str(exc)}]
            continue
        entries[key] = write_set(folder, platform, release, info, images, source)
        used.setdefault(identity, set()).add(launch)
    return held
