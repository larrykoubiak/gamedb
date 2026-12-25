"""Resolve a complete software-list edition before considering a TOSEC title match."""

from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from zipfile import ZipFile

from sqlalchemy import text

from .computer_local import BASE, local_matches
from .computer_platforms import ROSTER
from .sharp_disks import MESS, _complete, _index

NO_INTRO = {
    "msx": ("Microsoft - MSX", "Microsoft - MSX2"),
    "spectrum": ("Sinclair - ZX Spectrum +3",),
    "plus4": ("Commodore - Plus-4",),
    "vic20": ("Commodore - VIC-20",),
}
OLD_LISTS = {"apple2": ("apple2",), "apple2gs": ("apple2gs",), "bbc": ("bbca_cass", "bbcb_cass", "bbcm_cass"),
             "spectrum": ("spectrum_flop",)}


def originals(connection, platform):
    paths = [f"/mnt/synology/roms/No-Intro/{folder}/%" for folder in NO_INTRO.get(platform, ())]
    if not paths:
        return []
    return list(connection.execute(text("""
        SELECT p.resolved_path, p.staged_file_count, f.member_path, f.sha1_hex, f.size, f.crc_hex
        FROM catalog.package p JOIN catalog.package_file f ON p.id = f.package_id
        WHERE p.source_collection = 'No-Intro' AND p.resolved_path LIKE ANY(:paths)
          AND f.sha1_verified AND p.staged_file_count = 1 ORDER BY p.resolved_path
    """), {"paths": paths}))


def relevant(platform, folder):
    return folder.startswith(tuple(ROSTER[platform].lists.split())) or folder in OLD_LISTS.get(platform, ())


def inventory(root, platform, workers):
    def inspect(path):
        if path.resolve(strict=True) != path:
            raise ValueError(f"Unexpected MESS archive path: {path}")
        with ZipFile(path) as archive:
            return [(str(path.relative_to(root)), m.filename, m.file_size, f"{m.CRC:08x}")
                    for m in archive.infolist() if not m.is_dir()]

    folders = [p for p in (root / MESS).glob("*") if relevant(platform, p.name)]
    paths = (path for folder in folders for path in sorted(folder.glob("*.zip")))
    with ThreadPoolExecutor(workers) as pool:
        for group in pool.map(inspect, paths):
            yield from group


def resolve(report, rows, mess, original=(), *, root=BASE):
    platform = report["platform"]
    indexes = {"No-Intro": _index(original, ())["TOSEC"], **_index(rows, mess)}
    matches = local_matches(report, rows)
    if platform == "ti99":
        from .ti99 import resolve_cartridge
    for game in report["software"]:
        for release in game["releases"]:
            candidates = [ref for k in release["recordIds"] for ref in report["records"][k]["mediaReferences"]]
            candidates.sort(key=lambda e: (bool(e.get("variant")), "_orig/" not in e["record"]))
            if platform == "ti99":
                for ref in candidates:
                    if "board" in ref and (item := resolve_cartridge(ref, indexes["MESS"], root)):
                        matches[release["key"]] = item
                        break
                continue
            options = (_complete(ref, platform, source, index)
                       for ref in candidates for source, index in indexes.items())
            if selected := next(filter(None, options), None):
                matches[release["key"]] = selected
    # A single set assigned to different works needs review, even with exact hashes.
    uses = defaultdict(set)
    for key, (_, source) in matches.items():
        uses[tuple(m["sha1"] for m in source["members"])].add(key)
    for same in uses.values():
        if len(same) > 1:
            for key in same:
                del matches[key]
    return matches
