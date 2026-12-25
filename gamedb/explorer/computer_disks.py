"""Build one ordered, authenticated computer disk set from read-only archives."""

import re
from hashlib import sha256
from io import BytesIO
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile, ZipInfo
from zlib import error as ZlibError

from gamedb.catalog import computer_sets, pc98_translations


def package(root, item, base=None, *, platform="atarist"):
    """Check all bytes before sending headers. A missing disk invalidates the whole set."""
    if base and (platform != "atarist" or item["market"] != base["market"] or base["key"] != item["base"]["set"]):
        raise ValueError("Incorrect ST base")
    sets = [base, item] if base else [item]
    if sum(d["size"] for s in sets for d in s["disks"]) > computer_sets.set_limit(platform):
        raise ValueError("Invalid disk set size")
    title = re.sub(r'[\x00-\x1f/\\:*?"<>|]', "-", item["title"]).strip(". ")[:90]
    name = f'{title} ({item["market"]}) ({item["format"]})'
    if platform == "amiga" and item.get("chipset") == "AGA":
        # PUAE auto-detects the machine from the opened playlist or path.
        name += " (A1200)"
    if base:
        name += " (with game)"
    if item.get("menu"):
        name += " (Menu disk)"
    output = BytesIO()
    playlist = []
    with ZipFile(output, "w") as archive:
        for selected in sets:
            for member, data in computer_sets.read_images(root, selected, platform, paired=bool(base)):
                if member in playlist:
                    raise ValueError("Duplicate disk")
                archive.writestr(ZipInfo(member), data, compress_type=ZIP_DEFLATED, compresslevel=1)
                playlist.append(member)
        if len(playlist) > 1:
            archive.writestr(ZipInfo(name + ".m3u"), "\n".join(playlist) + "\n")
    return {"archiveName": name + ".zip", "archiveSize": output.tell()}, output


def serve_translation(handler, release, key):
    item = handler.server.repository.computer_disk_set("pc98", release, key, translation=True)
    if not item or item.get("key") != key or item.get("market") != "Japan":
        return handler._json_response({"error": "Translation not found."}, 404)
    try:
        metadata, stream = pc98_translations.package(handler.server.rom_root, item)
    except (OSError, KeyError, ValueError, BadZipFile, ZlibError, RuntimeError, EOFError):
        return handler._json_response({"error": "The translation could not be verified."}, 409)
    with stream:
        checksum = sha256(stream.getbuffer()).hexdigest() if item["playlist"] else key
        return handler._stream_package(release, checksum, metadata, stream)


def serve(handler, platform, release, key, *, base_key=None):
    item = handler.server.repository.computer_disk_set(platform, release, key)
    if item is None or (base_key and (platform != "atarist" or base_key != item.get("base", {}).get("set"))):
        return handler._json_response({"error": "Disk set not found."}, 404)
    base = None
    if base_key:
        base = handler.server.repository.computer_disk_set(platform, item["base"]["release"], base_key)
        if not base:
            return handler._json_response({"error": "Base game not found."}, 404)
    try:
        if item.get("library") and (item["key"] != key or item["release"] != release):
            raise ValueError("Mismatched library entry")
        if base and base.get("library") and base["release"] != item["base"]["release"]:
            raise ValueError("Mismatched base game")
        if base_key:
            key = sha256((key + base_key).encode()).hexdigest()
        metadata, stream = package(handler.server.rom_root, item, base, platform=platform)
    except (OSError, KeyError, ValueError, BadZipFile, ZlibError, RuntimeError, EOFError):
        return handler._json_response({"error": "The complete disk set could not be verified."}, 409)
    with stream:
        return handler._stream_package(release, key, metadata, stream)
