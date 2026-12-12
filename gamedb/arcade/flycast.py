"""Match Naomi optical releases to the MAME sets Flycast expects."""

import csv
from dataclasses import dataclass
from functools import lru_cache
from pathlib import PurePosixPath
import re
from zipfile import BadZipFile, ZipFile

from gamedb.arcade.resolver import safe_path
from gamedb.config import PROJECT_ROOT


_FLYCAST_CORE = "flycast_libretro.so"
_FLYCAST_REVISION = "5aa091fde632fb332c8d8c34e280d62dc951954c"
_BIOS_BY_SYSTEM = {"NAOMI": "naomi", "NAOMI 2": "naomi2"}
_BOOT_ROM_CRC = {
    "naomi": {"d4895685", "d2a1c6bf", "7b452946", "55413214", "fdf17452", "25f64af7", "33513691", "cce01f1f"},
    "naomi2": {"297ea6ed", "3a3242d4", "750e254b", "f308c5e9", "6ef1dd8e", "a554b1e3", "99e3751f", "353fdbcd"},
}
_PRODUCT_CODE = re.compile(rb"gd[sl]-[0-9]{4}[a-z]?", re.I)
_GDI_TRACK = re.compile(r'^3\s+45000\s+4\s+(2048|2352)\s+(?:"([^"]+)"|([^"\s]+))\s+(\d+)$')
_CUE_FILE = re.compile(r'^FILE\s+(?:"([^"]+)"|([^"\s]+))\s+BINARY$', re.I)
_CUE_TRACK = re.compile(r"^TRACK\s+(\d+)\s+MODE1/(2048|2352)$", re.I)
_CUE_INDEX = re.compile(r"^INDEX\s+01\s+(\d+):([0-5]\d):([0-7]\d)$", re.I)
_DESCRIPTOR_LIMIT = 256 * 1024


@dataclass(frozen=True)
class FlycastDisc:
    bios: str
    disc: str
    shortname: str
    parent: str
    required_roms: frozenset[tuple[int, str]]


@lru_cache(maxsize=1)
def _flycast_discs():
    with (PROJECT_ROOT / "reference" / "flycast_naomi_gdroms.csv").open(newline="", encoding="utf-8") as source:
        rows = csv.DictReader(source)
        return {
            (row["bios"], row["disc"]): FlycastDisc(
                row["bios"], row["disc"], row["shortname"], row["parent"],
                frozenset((int(size), crc) for size, crc in (item.split(":") for item in row["required_roms"].split())),
            )
            for row in rows
        }


def _gd_track(lines, suffix):
    if suffix == ".gdi":
        for line in lines:
            if track := _GDI_TRACK.fullmatch(line):
                return track[2] or track[3], int(track[1]), int(track[4])
        return None
    name = None
    sector_size = 0
    for line in lines:
        if not line:
            continue
        command = line.split(maxsplit=1)[0].upper()
        if command == "FILE":
            file = _CUE_FILE.fullmatch(line)
            name = (file[1] or file[2]) if file else None
            sector_size = 0
        elif command == "TRACK":
            track = _CUE_TRACK.fullmatch(line)
            sector_size = int(track[2]) if track and int(track[1]) == 3 else 0
        elif name and sector_size and (index := _CUE_INDEX.fullmatch(line)):
            minutes, seconds, frames = map(int, index.groups())
            if frames < 75:
                return name, sector_size, ((minutes * 60 + seconds) * 75 + frames) * sector_size
    return None


@lru_cache(maxsize=256)
def _disc_product(path, _archive_size, _archive_mtime, members):
    files = dict(members)
    descriptors = [name for name in files if name.casefold().endswith((".gdi", ".cue"))]
    if len(descriptors) != 1:
        return None
    descriptor, = descriptors
    with ZipFile(path) as archive:
        entry = archive.getinfo(descriptor)
        if entry.file_size != files[descriptor] or entry.file_size > _DESCRIPTOR_LIMIT:
            return None
        lines = archive.read(entry).decode("utf-8-sig", errors="surrogateescape").splitlines()
        track = _gd_track((line.strip() for line in lines), PurePosixPath(descriptor).suffix.casefold())
        if not track:
            return None
        name, sector_size, offset = track
        member = str(PurePosixPath(descriptor).parent / safe_path(name.replace("\\", "/")))
        if member not in files:
            return None
        data = archive.getinfo(member)
        if data.file_size != files[member] or offset + sector_size > data.file_size:
            return None
        with archive.open(data) as image:
            image.seek(offset + (16 if sector_size == 2352 else 0))
            header = image.read(74)
    if not header.startswith(b"SEGA SEGAKATANA SEGA ENTERPRISES"):
        return None
    product = header[64:74].strip()
    return product.decode("ascii").lower() if _PRODUCT_CODE.fullmatch(product) else None


def flycast_disc(source):
    system = source["system"]
    bios = _BIOS_BY_SYSTEM.get(system.get("name")) if system.get("manufacturer") == "Sega" else None
    if bios is None or len(source["packages"]) != 1:
        return None
    package, = source["packages"]
    try:
        path = package["_path"]
        info = path.stat()
        members = tuple((safe_path(file["memberPath"]), file["size"]) for file in package["files"])
        product = _disc_product(path, info.st_size, info.st_mtime_ns, members)
    except (OSError, ValueError, KeyError, BadZipFile):
        return None
    return _flycast_discs().get((bios, product))


def _roms(assets):
    return {
        (member["size"], member["crc"])
        for asset in assets for member in asset.get("requiredMembers", ())
    }


def flycast_manifest(source, arcade, disc):
    """Keep the original catalogue identity and expose the verified Flycast files."""
    assets = {asset["installPath"]: asset for asset in arcade["packages"]}
    launch = f"roms/{disc.shortname}.zip"
    disk = assets.get(f"roms/{disc.shortname}/{disc.disc}.chd")
    game_zips = [assets[path] for path in (launch, f"roms/{disc.parent}.zip") if path in assets]
    verified_roms = _roms(game_zips)
    # Flycast finds the PIC by CRC and reads the declared length. Some MAME
    # PIC files include a trailing configuration block.
    matches_roms = all(
        any(crc == found_crc and found_size >= size for found_size, found_crc in verified_roms)
        for size, crc in disc.required_roms
    )
    if (
        not arcade["complete"] or arcade["launchPath"] != launch or launch not in assets
        or disk is None or disk["kind"] != "disk" or not matches_roms
    ):
        return None

    bios_paths = [f"roms/{disc.bios}.zip"]
    if disc.bios == "naomi":
        bios_paths.append("roms/naomigd.zip")
    boot_roms = {(0x200000, crc) for crc in _BOOT_ROM_CRC[disc.bios]}
    bios = next(
        (assets[path] for path in bios_paths if path in assets and _roms((assets[path],)) & boot_roms),
        None,
    )
    if bios is None:
        return None

    signature = source["releaseSignature"]
    return {
        **arcade,
        "releaseSignature": signature,
        "signatureKind": "source_release",
        "machineSignature": arcade["releaseSignature"],
        "system": source["system"],
        "title": source["title"],
        "emulator": {"name": "Flycast", "version": "2.7"},
        "preferredCore": _FLYCAST_CORE,
        "compatibleEmulators": [{
            "name": "Flycast", "core": _FLYCAST_CORE, "version": "2.7",
            "validation": "rom_and_disc_matched", "revision": _FLYCAST_REVISION,
        }],
        "systemDirectory": "system",
        "packages": [*game_zips, disk, {**bios, "installPath": f"system/dc/{disc.bios}.zip"}],
        "bundleUrl": f"/api/v1/releases/{signature}/install-bundle?emulator=flycast",
    }
