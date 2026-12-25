"""Install single, inventory-checked floppy sets for PC-98 regional releases."""

import csv
import json
import re
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha1, sha256
from io import BytesIO
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from gamedb.config import PROJECT_ROOT

from .computer_disks import MAX_DISKS
from .computer_sets import MAX_IMAGE, MAX_SET, directory, releases, write_set
from .pc98 import ALIASES, _reviewed_paths

ROOT = Path("isos/Scene/NEC PC-98")
FORMATS = ("HDM", "D88", "FDI", "NFD")
ARCHIVE = re.compile(r"(.+) \[FD(?: \w+)?\](?: \[Set (\d+)\])?\.zip")
VERSION = re.compile(r" \((?:AMD-98|\d+-color version|FD version|v[\d.]+)\)$")
TAG = re.compile(r" \[([^]]+)\]")
CLEAN = re.compile(r"Set \d+|[hd][a-z0-9]{2}|nfd r1|original(?: uncracked)?")
NUMBER = re.compile(r"(?P<group>.*?disk) (?P<num>\d+|[a-z])(?: - .*)?")
ORDER = ("boot", "startup", "system", "user boot", "master", "program", "main", "opening", "intro", "install", "disk",
         "game", "player", "scenario", "data", "map", "visual", "character", "briefing", "event",
         "ending", "utility", "demo", "special", "omake", "user", "save")


def disk_order(labels):
    """Check numbered runs separately (e.g. system, data A/B, user)."""
    series = defaultdict(list)
    order = {}
    for label in labels:
        role = label.casefold().strip("()")
        match = NUMBER.fullmatch(role)
        number = 0
        if match:
            role, token = match.groups()
            numeric = token.isdecimal()
            number = int(token) if numeric else ord(token) - ord("a") + 1
            series[role, numeric].append(number)
        role = role.removesuffix(" disk")
        if role and role not in ORDER:
            raise ValueError(f"Unrecognized disk label {label}")
        order[label] = (ORDER.index(role or "disk"), number)
    if any(min(nums) > 1 or sorted(nums) != list(range(min(nums), min(nums) + len(nums)))
           for nums in series.values()):
        raise ValueError("Nonconsecutive disk labels")
    if len(set(order.values())) != len(order) or not any(i <= ORDER.index("game") for i, _ in order.values()):
        raise ValueError("Ambiguous disk set or missing program disk")
    return sorted(order, key=order.get)


def selection(base, members):
    """One clean image per disk from a single pressing, never mix alternate sets."""
    choices = defaultdict(dict)
    for name, size, crc in members:
        if name.startswith("alts/"):
            continue
        path = Path(name)
        fmt = path.suffix[1:].upper()
        stem = TAG.sub("", path.stem)
        if (path.name != name or "\\" in name or not stem.startswith(base)
                or fmt not in FORMATS or not 0 < size <= MAX_IMAGE):
            raise ValueError("Unexpected Neo Kobe member")
        label = stem[len(base):].strip()
        if label.casefold() == "(demo)":
            raise ValueError("Demo image in retail set")
        images = choices[label]
        if all(CLEAN.fullmatch(t) for t in TAG.findall(path.stem)):
            if fmt in images:
                # The untagged main set takes priority over a second original dump.
                marked = "[original" in name
                if marked == ("[original" in images[fmt][0]):
                    raise ValueError("Ambiguous disk variant")
                if marked:
                    continue
            images[fmt] = (name, fmt, size, crc)
    if not 1 <= len(choices) <= MAX_DISKS["pc98"] or not all(choices.values()):
        raise ValueError("Incomplete or marked disk set")
    common = set.intersection(*(set(images) for images in choices.values()))
    result = []
    for label in disk_order(choices):
        images = choices[label]
        fmt = next(f for f in FORMATS if f in (common or images))
        result.append(images[fmt])
    if sum(m[2] for m in result) > MAX_SET or len({m[2:] for m in result}) != len(result):
        raise ValueError("Oversized or repeated disk")
    return result


def candidates(game, release, survey, reviewed, records):
    """Recheck the roster association. A date suggestion alone never qualifies."""
    for ident in release["recordIds"]:
        listing = survey["gsdb"][ident]
        if listing["title"] != records[ident]["title"] or not listing["price"] or listing["price"] < 0:
            continue
        for path in game.get("localEvidence", ()):
            folder = survey["neoKobe"][path]
            if (len(Path(path).parts) != 2 or ".." in Path(path).parts or "\\" in path
                    or Path(path).is_absolute() or Path(path).name != folder["name"]):
                raise ValueError("Unsafe PC-98 folder")
            if folder["status"] == "Check date lead":
                if reviewed.get(ident) != path:
                    continue
            elif (folder["status"] not in {"Price + day", "Price + label"}
                  or path not in listing["folders"] or ident not in folder["g"]):
                continue
            if folder["status"] == "Price + day" and listing["date"].replace("-", "") not in folder["dates"]:
                continue
            for name in sorted(folder["fd"], key=lambda n: ("[Set " in n, len(n), n)):
                match = ARCHIVE.fullmatch(name)
                if (match and Path(name).name == name and "\\" not in name
                        and VERSION.sub("", match[1]).rstrip(".") == folder["name"]):
                    yield ident, Path(path) / name, match[1], folder["fd"][name]


def _reviewed_order(row, members):
    """Nonstandard disk labels are ordered explicitly for one pinned pressing."""
    names = row["members"].split("|")
    if not 1 <= len(names) <= MAX_DISKS["pc98"] or len(set(names)) != len(names):
        raise ValueError("Invalid reviewed disk list")
    selected = []
    for name in names:
        fmt = Path(name).suffix[1:].upper()
        matches = [(size, crc) for n, size, crc in members if n == name]
        if (len(matches) != 1 or fmt not in FORMATS or Path(name).name != name or "\\" in name
                or not 0 < matches[0][0] <= MAX_IMAGE):
            raise ValueError("Unexpected reviewed PC-98 disk")
        selected.append((name, fmt, *matches[0]))
    if sum(m[2] for m in selected) > MAX_SET:
        raise ValueError("Oversized PC-98 set")
    return selected


def read_set(root, relative, base, expected, *, review=None):
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError("Unsafe PC-98 archive path")
    folder = root / ROOT
    source = folder / relative
    if source.resolve(strict=True) != folder.resolve(strict=True) / relative:
        raise ValueError("Unexpected Neo Kobe path")
    if review is not None:
        with source.open("rb") as stream:
            packed = stream.read(MAX_SET + 1)
        if len(packed) > MAX_SET or sha256(packed).hexdigest() != review["sha256"]:
            raise ValueError("Reviewed PC-98 archive changed")
        source = BytesIO(packed)
    with ZipFile(source) as archive:
        members = [(m.filename, m.file_size, f"{m.CRC:08x}") for m in archive.infolist() if not m.is_dir()]
        if [list(m[1:]) for m in members] != expected:
            raise ValueError("Neo Kobe inventory changed")
        selected = selection(base, members) if review is None else _reviewed_order(review, members)
        images = [archive.read(name) for name, *_ in selected]
    if review is not None:
        hashes = [sha1(data).hexdigest() for data in images]
        if hashes != review["ordered_sha1"].split() or len(set(hashes)) != len(hashes):
            raise ValueError("Reviewed PC-98 disk order or contents changed")
    for (_, fmt, size, _), data in zip(selected, images, strict=True):
        if (len(data) != size or (fmt == "HDM" and size not in (1261568, 1474560))
                or (fmt == "D88" and int.from_bytes(data[28:32], "little") != size)
                or (fmt == "NFD" and not data.startswith(b"T98FDDIMAGE.R"))):
            raise ValueError(f"Invalid {fmt} disk")
    return selected, images


def copy_reviewed(data, report, root, entries, survey, *, review=None):
    """Fill reviewed Japanese releases missed by the automatic index or label parser."""
    review = review or PROJECT_ROOT / "reference/pc98_neo_kobe.csv"
    with review.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    reviewed = {row["record"]: row for row in rows}
    if len(reviewed) != len(rows):
        raise ValueError("Duplicate reviewed PC-98 record")
    targets = {r["key"]: r for r in releases(data) if r["market"] == "Japan" and r["key"] not in entries}
    used = {frozenset(d["sha1"] for d in e["set"].get("disks", ())) for e in entries.values()}
    folder = directory(root, "pc98")
    issues = {}
    for game in report["software"]:
        for release in game["releases"]:
            key = release["key"]
            if key not in targets or release.get("region") != "Japan":
                continue
            matches = [ident for ident in release["recordIds"] if ident in reviewed]
            if len(matches) != 1:
                continue
            ident, = matches
            row = reviewed[ident]
            listing = survey["gsdb"].get(ident)
            path = Path(row["archive"])
            if (not listing or (listing.get("price") or 0) <= 0 or row["title"] != listing["title"]
                    or row["title"] != report["records"][ident]["title"] or path.is_absolute()
                    or len(path.parts) != 3 or ".." in path.parts or "\\" in row["archive"]
                    or not ARCHIVE.fullmatch(path.name.replace(" [original].zip", ".zip"))):
                continue
            inventory = survey["neoKobe"].get(str(path.parent), {}).get("fd", {}).get(path.name)
            if not inventory:
                continue
            try:
                selected, images = read_set(root, path, None, inventory, review=row)
                identity = frozenset(row["ordered_sha1"].split())
                if identity in used:
                    raise ValueError("PC-98 images already assigned to another release")
            except (BadZipFile, ValueError, FileNotFoundError) as exc:
                issues[key] = [{"archive": str(path), "reason": str(exc)}]
                continue
            formats = [m[1] for m in selected]
            info = {"collection": "Neo Kobe", "format": formats[0], "imageFormats": formats}
            if row.get("launch"):
                info["notes"] = [row["launch"]]
            source = {"record": ident, "path": str(ROOT / path), "members": [m[0] for m in selected],
                      "sha256": row["sha256"]}
            entries[key] = write_set(folder, "pc98", targets[key], info, images, source)
            used.add(identity)
    return issues


def copy_neo_kobe(data, report, root, entries, survey_path, workers):
    survey = json.loads(survey_path.read_bytes())["pc98"]
    reviewed = _reviewed_paths(survey, ALIASES)
    folder = directory(root, "pc98")
    by_key = {r["key"]: (g, r) for g in report["software"] if g.get("localEvidence") for r in g["releases"]}
    jobs = [r for r in releases(data) if r["key"] not in entries and r["key"] in by_key]

    def perform(release):
        issues = []
        game, regional = by_key[release["key"]]
        for ident, path, base, inventory in candidates(game, regional, survey, reviewed, report["records"]):
            try:
                selected, images = read_set(root, path, base, inventory)
            except (BadZipFile, ValueError, FileNotFoundError) as exc:
                issues.append({"archive": str(path), "reason": str(exc)})
                continue
            formats = [m[1] for m in selected]
            info = {"collection": "Neo Kobe", "format": formats[0], "imageFormats": formats}
            source = {"record": ident, "path": str(ROOT / path), "members": [m[0] for m in selected]}
            return write_set(folder, "pc98", release, info, images, source), []
        return None, issues or [{"reason": "No matching full-game floppy archive in Neo Kobe"}]

    held = {r["key"]: [{"reason": "No confirmed local match"}] for r in releases(data)
            if r["key"] not in entries and r["key"] not in by_key}
    with ThreadPoolExecutor(workers) as pool:
        for i, (entry, issues) in enumerate(pool.map(perform, jobs), 1):
            if entry:
                entries[entry["release"]] = entry
            else:
                held[jobs[i - 1]["key"]] = issues
            if i % 200 == 0 or i == len(jobs):
                print(f"pc98 · {i}/{len(jobs)} Neo Kobe candidates · {len(entries)} installed", flush=True)
    held.update(copy_reviewed(data, report, root, entries, survey))
    return {key: issues for key, issues in held.items() if key not in entries}


def mess_matches(report, survey_path, software_list, root):
    """Match complete MESS floppies to a unique GSDB Japan release in the source survey."""
    from xml.etree import ElementTree

    from .pc98 import _japanese_matches, _mame_indexes
    from .sharp_disks import MESS, _complete

    survey = json.loads(survey_path.read_bytes())["pc98"]
    source = {k: m for k, m in survey["mame"].items() if k.startswith("mame98/")}
    index = _mame_indexes(source)
    folder = root / MESS / "pc98"
    archives = {"mame98/" + path.stem: path for path in folder.glob("*.zip")}
    candidates, owners = {}, defaultdict(set)
    for game in report["software"]:
        for release in game["releases"]:
            if release["region"] != "Japan":
                continue
            rows = [survey["gsdb"][i] for i in release["recordIds"]]
            choices = {m["id"] for row in rows for m in _japanese_matches([row], index, source)
                       if m["id"] in archives}
            for record in choices:
                owners[record].add(release["key"])
            if len(choices) == 1:
                candidates[release["key"]] = choices.pop()
    xml = ElementTree.parse(software_list).getroot()
    if xml.get("name") != "pc98":
        raise ValueError("Wrong PC-98 software list")
    records = {"mame98/" + row.get("name"): row for row in xml.findall("software")}
    matches = {}
    for key, record in candidates.items():
        path = archives[record]
        if len(owners[record]) != 1 or record not in records or path.resolve(strict=True) != path:
            continue
        parts = records[record].findall("part")
        if any(len(part.findall("dataarea/rom")) != 1 for part in parts):
            continue
        disks = [{"member": rom.get("name", ""), "size": int(rom.get("size", "0"), 0),
                  "crc": rom.get("crc", ""), "sha1": rom.get("sha1", ""), "status": rom.get("status", "good")}
                 for rom in records[record].findall("part/dataarea/rom")]
        if sorted((d["size"], d["crc"]) for d in disks) != sorted(
                (size, crc.lower()) for size, crc in source[record]["disks"]):
            continue
        with ZipFile(path) as archive:
            members = {(f"{m.CRC:08x}", m.file_size): [(str(path.relative_to(root)), m.filename)]
                       for m in archive.infolist() if not m.is_dir()}
        if len(disks) != len(members) or any((d["crc"], d["size"]) not in members for d in disks):
            continue
        if item := _complete({"record": record, "disks": disks}, "pc98", "MESS", members):
            matches[key] = item
    return matches
