"""One portable, self-describing ZIP per regional computer release."""

import json
import os
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha1, sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from .computer_disks import (
    FOLDERS,
    MAX_DISKS,
    ST_EXTRA_FOLDERS,
    ST_MENU_FOLDER,
    disk_summary,
)
from .computer_platforms import ROSTER
from .retail import COMPUTER_CATALOGS

LIBRARY = Path("roms/GameDB")
MAX_IMAGE = 8 * 1024**2
MAX_SET = 32 * 1024**2
FORMATS = {
    **{p: tuple(config.formats.split()) for p, config in ROSTER.items()},
    "atarist": ("ST", "STX", "IPF", "MSA", "HFE", "STT"),
    "amiga": ("ADF", "IPF"),
    "atari8": ("ATR", "ATX", "XFD", "CAR", "ROM", "CAS", "XEX", "BIN"),
    "c64": ("D64", "D71", "D81", "G64", "T64", "TAP", "CRT", "PRG", "BIN"),
    "x1": ("D88", "2D", "TAP", "WAV"), "x68000": ("DIM", "XDF", "D88"),
    "pc98": ("FDD", "D88", "IMG", "HDM", "FDI", "NFD"),
}
KEY = re.compile(r"[a-f0-9]{32}")
BAD_NAME = re.compile(r'[\x00-\x1f/\\:*?"<>|]+')
META = ("variant", "version", "languages", "languageCount", "flags", "notes", "menu", "chipset",
        "hatari", "puae", "documentedVariant")


def releases(data):
    for game in data["games"]:
        yield from game["releases"]
        yield from game.get("addonReleases", ())


def _filename(name, suffix):
    if (not name.lower().endswith(suffix) or name.startswith((".", "#", " "))
            or re.search(r'[\x00-\x1f/\\:*?"<>|]', name)):
        raise ValueError("Invalid disk name")
    return name


def set_limit(platform):
    # The two original PC-8001 cassette waveforms are each about 40 MiB.
    return 96 * 1024**2 if platform == "pc8001" else MAX_SET


def image_limit(fmt, platform=None):
    if fmt == "WAV" and platform == "pc8001":
        return 48 * 1024**2
    # X1 cassette waveforms need more space than sector images. The overall
    # cap on a whole release still applies, including mixed formats.
    return 16 * 1024**2 if fmt == "WAV" else MAX_IMAGE


def _read_disk(folder, disk, fmt, platform=None):
    archive = (folder / _filename(disk["archive"], ".zip")).resolve(strict=True)
    if archive.parent != folder:
        raise ValueError("Invalid archive location")
    member = _filename(disk["member"], "." + fmt.lower())
    with ZipFile(archive) as source:
        info = source.getinfo(member)
        if info.file_size != disk["size"] or not 0 < info.file_size <= image_limit(fmt, platform):
            raise ValueError("Invalid image size")
        data = source.read(info)
    if sha1(data).hexdigest() != disk["sha1"]:
        raise ValueError("image changed")
    return member, data


def read_images(root, selected, platform, *, paired=False):
    fmt = selected["format"]
    kind = "SPS" if fmt == "IPF" and selected["collection"] == "TOSEC" else fmt
    if selected.get("library"):
        validate(selected, platform, selected["release"])
        source, directory = selected["collection"], LIBRARY / platform
    elif "stCategory" in selected:
        sources = ST_EXTRA_FOLDERS.get(selected["stCategory"], {})
        if platform != "atarist" or selected.get("menu") or kind not in sources:
            raise ValueError("Invalid ST category")
        source, directory = sources[kind]
    elif selected.get("menu"):
        limit = 2 if selected["menu"].get("index") == "ST Compile Index" else 1
        if platform != "atarist" or fmt != "ST" or paired or len(selected["disks"]) > limit:
            raise ValueError("Invalid ST menu disk")
        source, directory = "TOSEC", ST_MENU_FOLDER
    else:
        source, directory = FOLDERS[platform][kind]
    folder = (root / directory).resolve(strict=True)
    if folder != root.resolve() / directory or selected["collection"] != source:
        raise ValueError("Incorrect disk collection")
    if not 1 <= len(selected["disks"]) <= MAX_DISKS[platform]:
        raise ValueError("Invalid disk count")
    for disk in selected["disks"]:
        yield _read_disk(folder, disk, disk.get("format", fmt) if selected.get("library") else fmt, platform)


def basename(release):
    name = BAD_NAME.sub("-", f"{release['titles'][0]} ({release['market']})").strip(". #")
    return name.encode()[:166].decode(errors="ignore").rstrip(". ") or "Release"


def archive_name(release):
    if not KEY.fullmatch(release["key"]):
        raise ValueError("Invalid release key")
    return f"{basename(release)} [{release['key']}].zip"


def directory(root, platform, *, create=False):
    if platform not in COMPUTER_CATALOGS or platform not in FORMATS:
        raise ValueError("Unknown computer platform")
    root = Path(root).resolve(strict=True)
    folder = root / LIBRARY / platform
    if folder.resolve() != folder:
        raise ValueError("Unexpected library directory")
    if create:
        folder.mkdir(parents=True, exist_ok=True)
    return folder


def _signature(platform, key, fmt, disks):
    return sha256(json.dumps([platform, key, fmt, disks], sort_keys=True).encode()).hexdigest()


def validate(item, platform, release):
    """Only permit flat member names in a single release-bound archive."""
    disks = item["disks"]
    fmt = item["format"]
    if (item.get("library") != 1 or not KEY.fullmatch(release) or fmt not in FORMATS[platform]
            or not 1 <= len(disks) <= MAX_DISKS[platform] or len({d["sha1"] for d in disks}) != len(disks)
            or len({d["member"] for d in disks}) != len(disks)
            or len({d["archive"] for d in disks}) != 1 or sum(d["size"] for d in disks) > set_limit(platform)
            or item["key"] != _signature(platform, release, fmt, disks)):
        raise ValueError("Invalid computer release set")
    formats = {d.get("format", fmt) for d in disks}
    if fmt not in formats or not formats.issubset(FORMATS[platform]):
        raise ValueError("Invalid image format")
    for d in disks:
        if (BAD_NAME.search(d["archive"]) or d["archive"].startswith((".", "#", " "))
                or not d["archive"].endswith(f" [{release}].zip") or BAD_NAME.search(d["member"])
                or d["member"].startswith((".", "#", " "))
                or not d["member"].lower().endswith("." + d.get("format", fmt).lower())
                or not 0 < d["size"] <= image_limit(d.get("format", fmt), platform)
                or not re.fullmatch("[a-f0-9]{40}", d["sha1"])):
            raise ValueError("Invalid library member")


def read_entry(file, platform, *, verify=True):
    if file.is_symlink() or file.stat().st_size > set_limit(platform) + 1024**2:
        raise ValueError("Unexpected release archive")
    with ZipFile(file) as z:
        entry = json.loads(z.comment)
        item = entry["set"]
        validate(item, platform, entry["release"])
        if entry["platform"] != platform or file.name != item["disks"][0]["archive"]:
            raise ValueError("Archive and release differ")
        names = [d["member"] for d in item["disks"]]
        expected = names + ([file.stem + ".m3u"] if len(names) > 1 else [])
        if expected != z.namelist():
            raise ValueError("Archive contents differ")
        if verify:
            for disk in item["disks"]:
                m = z.getinfo(disk["member"])
                if m.file_size != disk["size"] or sha1(z.read(m)).hexdigest() != disk["sha1"]:
                    raise ValueError("Disk changed")
            if len(names) > 1:
                playlist = ("\n".join(names) + "\n").encode()
                if z.getinfo(expected[-1]).file_size != len(playlist) or z.read(expected[-1]) != playlist:
                    raise ValueError("Incorrect playlist")
    return entry


def write_set(folder, platform, release, info, images, source):
    """Never replace a release, even if a concurrent run has just installed it."""
    name = archive_name(release)
    target = folder / name
    if target.exists():
        return read_entry(target, platform)
    fmt = info["format"]
    meta = {"variant": "unmarked", "version": "", "languages": [], "languageCount": 0, "flags": [], "notes": []}
    meta.update({k: info[k] for k in META if k in info})
    disks = []
    formats = info.get("imageFormats")
    if formats is None:
        # A verified library entry keeps overrides on the individual disks.
        formats = ([disk.get("format", fmt) for disk in info["disks"]]
                   if info.get("library") else [fmt] * len(images))
    for n, (data, image_format) in enumerate(zip(images, formats, strict=True), 1):
        suffix = f" (Disk {n:02d} of {len(images):02d})" if len(images) > 1 else ""
        member = f"{basename(release)}{suffix}.{image_format.lower()}"
        disks.append({"member": member, "archive": name, "size": len(data), "sha1": sha1(data).hexdigest()})
        if image_format != fmt:
            disks[-1]["format"] = image_format
    item = dict(meta, library=1, key=_signature(platform, release["key"], fmt, disks),
                collection=info["collection"], format=fmt, disks=disks)
    validate(item, platform, release["key"])
    entry = {"release": release["key"], "platform": platform, "title": release["titles"][0],
             "market": release["market"], "source": source, "set": item}
    comment = json.dumps(entry, ensure_ascii=False, separators=(",", ":")).encode()
    if len(comment) > 65535:
        raise ValueError("Excessive ZIP metadata")
    with NamedTemporaryFile(dir=folder, prefix=".building-", delete=False) as tmp:
        path = Path(tmp.name)
        try:
            with ZipFile(tmp, "w") as archive:
                for disk, image in zip(disks, images, strict=True):
                    archive.writestr(ZipInfo(disk["member"]), image, compress_type=ZIP_DEFLATED, compresslevel=1)
                if len(disks) > 1:
                    archive.writestr(ZipInfo(target.stem + ".m3u"), "\n".join(d["member"] for d in disks) + "\n")
                archive.comment = comment
            tmp.flush()
            os.fsync(tmp.fileno())
            tmp.close()
            path.chmod(0o644)
            try:
                os.link(path, target)
            except FileExistsError:
                return read_entry(target, platform)
        finally:
            path.unlink(missing_ok=True)
    return read_entry(target, platform)


def scan(folder, platform, *, verify=True, workers=4):
    def check(file):
        return read_entry(file, platform, verify=verify)

    entries = {}
    with ThreadPoolExecutor(workers) as pool:
        for entry in pool.map(check, sorted(folder.glob("*.zip"))):
            if entry["release"] in entries:
                raise ValueError(f"Duplicate {platform} release {entry['release']}")
            entries[entry["release"]] = entry
    return entries


def apply_library(data, entries):
    """Publish a verified selection. The inventory and original archives remain independent."""
    platform = data["platform"]
    by_key = {r["key"]: r for r in releases(data)}
    if (not entries and platform not in ROSTER) or len(by_key) != data["summary"]["releases"] or entries.keys() - by_key.keys():
        raise ValueError("Missing or stale computer release inventory")
    for key, release in by_key.items():
        for field in ("diskSets", "preferredDiskSet", "diskCoverage", "diskMenu", "diskChipsets"):
            release.pop(field, None)
        release.update(diskStatus="missing", diskFormats=[])
        if key not in entries:
            continue
        entry = entries[key]
        item = dict(entry["set"], release=key)
        if item["collection"] in {"Atarimania", "Neo Kobe"} and len(item["disks"]) > 1:
            item["imageLabels"] = [Path(name).stem for name in entry["source"]["members"]]
        if platform in {"x1", "x68000"} and len(item["disks"]) > 1:
            item["imageLabels"] = [disk["label"] for disk in entry["source"]["members"]]
        if entry["release"] != key or entry["market"] != release["market"] or entry["platform"] != platform:
            raise ValueError("Incorrect regional edition")
        validate(item, platform, key)
        formats = list(dict.fromkeys(d.get("format", item["format"]) for d in item["disks"]))
        release.update(diskStatus="available", diskFormats=formats, diskSets=[item],
                       preferredDiskSet=item["key"])
        if item.get("menu"):
            release["diskMenu"] = True
        if platform == "amiga":
            release["diskChipsets"] = {item["format"]: list(filter(None, item.get("chipset", "").split("/")))}
    for game in data["games"]:
        bases = {r["market"]: r for r in game["releases"] if r.get("diskSets") and not r.get("diskMenu")}
        for addon in game.get("addonReleases", ()):
            if not (base := bases.get(addon["market"])) or not addon.get("diskSets"):
                continue
            original, extra = base["diskSets"][0], addon["diskSets"][0]
            if (not original["languages"] or not extra["languages"]
                    or not set(original["languages"]).isdisjoint(extra["languages"])):
                extra["base"] = {"release": base["key"], "set": original["key"], "format": original["format"]}
    stats = disk_summary(data, by_key)
    stats["collections"] = dict(Counter(e["set"]["collection"] for e in entries.values()))
    return stats
