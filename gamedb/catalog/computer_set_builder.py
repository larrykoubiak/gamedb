"""Build the GameDB computer library from verified local sets and regional Atari editions."""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from http.client import HTTPException
from pathlib import Path
from zipfile import BadZipFile
from zlib import error as ZlibError

from . import atarimania_dumps as dumps
from .computer_cache import CACHE, REPORTS, Paused, save_bytes
from .computer_disks import FOLDERS, inventory
from .computer_local import (
    c64_originals,
    copy_match,
    local_matches,
    local_rows,
    unique_additions,
)
from .computer_platforms import ROSTER
from .computer_publication import catalog, match_floppies
from .computer_releases import SURVEY
from .computer_sets import (
    FORMATS,
    apply_library,
    directory,
    read_images,
    releases,
    scan,
    write_set,
)
from .pc98_disks import copy_neo_kobe
from .retail import catalog_transaction


def copy_primary(root, folder, platform, release):
    """Prefer a complete TOSEC set, retaining the catalog order within each source."""
    item = min(release["diskSets"], key=lambda s: s["collection"] != "TOSEC")
    images = [image for _, image in read_images(root, item, platform)]
    return write_set(folder, platform, release, item, images,
                     {"set": item["key"], "members": item["disks"]})


def copy_existing(data, root, entries, workers=4):
    platform = data["platform"]
    folder = directory(root, platform, create=True)
    jobs = [r for r in releases(data) if r.get("diskSets") and r["key"] not in entries]

    def perform(release):
        return copy_primary(root, folder, platform, release)

    with ThreadPoolExecutor(workers) as pool:
        for i, entry in enumerate(pool.map(perform, jobs), 1):
            entries[entry["release"]] = entry
            if i % 200 == 0 or i == len(jobs):
                print(f"{platform} · {i}/{len(jobs)} local releases", flush=True)


def import_dump(folder, platform, release, record, url, images):
    fmt, notes, ordered = dumps.order_images(platform, record, images)
    fields = record["fields"]
    info = {"format": fmt, "imageFormats": [dumps.image_format(name).upper() for name, _ in ordered],
            "collection": "Atarimania", "languages": fields.get("Software", []),
            "version": next(iter(fields.get("Version", [])), ""), "notes": notes}
    source = {"record": record["record"], "page": record["url"], "url": url,
              "members": [name for name, _ in ordered]}
    return write_set(folder, platform, release, info, [data for _, data in ordered], source)


def copy_local(data, report, root, entries, reports, cache, workers):
    platform = data["platform"]
    with catalog_transaction() as connection:
        if platform in FOLDERS:
            rows = list(inventory(connection, platform))
        else:
            rows = list(local_rows(connection, platform))
            if platform in ROSTER:
                from . import roster_media
                original_rows = roster_media.originals(connection, platform)
            if platform == "c64":
                originals = list(local_rows(connection, platform, originals=True))
    if platform in FOLDERS:
        match_floppies(data, report, rows, reports)
        copy_existing(data, root, entries, workers)
        return
    if platform in ROSTER:
        matches = roster_media.resolve(report, rows, roster_media.inventory(root, platform, workers), original_rows, root=root)
    elif platform in {"x1", "x68000"}:
        from .sharp_disks import mess_inventory, sharp_matches

        matches = sharp_matches(report, rows, mess_inventory(root, platform, workers))
    else:
        matches = local_matches(report, rows)
    refs = cache.parent / "c64-originals.json"
    if platform == "c64" and refs.is_file():
        fallback = c64_originals(report, originals, json.loads(refs.read_bytes()))
        matches = fallback | matches
    matches = unique_additions(matches, entries)
    folder = directory(root, platform)
    jobs = [r for r in releases(data) if r["key"] in matches and r["key"] not in entries]

    def perform(release):
        return copy_match(root, folder, platform, release, matches[release["key"]])

    with ThreadPoolExecutor(workers) as pool:
        for entry in pool.map(perform, jobs):
            entries[entry["release"]] = entry


def fill_missing(data, report, root, entries, client, *, cache=CACHE, limit=None):
    """Only request downloads explicitly linked by this release's source records."""
    platform = data["platform"]
    if platform not in dumps.FOLDERS:
        return {}
    folder = directory(root, platform)
    records = {r["key"]: r["recordIds"] for g in report["software"] for r in g["releases"]}
    held = {}
    attempted = failures = 0
    for release in releases(data):
        key = release["key"]
        if key in entries:
            continue
        for record_id in records[key]:
            if limit is not None and attempted >= limit:
                return held
            record = report["records"][record_id]
            try:
                url = dumps.download_url(platform, record, cache)
                if not url:
                    continue
                attempted += 1
                images = dumps.read_images(client, platform, url, record=record)
                failures = 0
                entries[key] = import_dump(folder, platform, release, record, url, images)
                held.pop(key, None)
                break
            except (BadZipFile, ValueError, NotImplementedError, ZlibError) as exc:
                held.setdefault(key, []).append({"record": record_id, "reason": str(exc)})
            except (HTTPException, TimeoutError, ConnectionError) as exc:
                held.setdefault(key, []).append({"record": record_id, "reason": str(exc)})
                client.close()
                failures += 1
                if failures >= 3:
                    raise Paused("Three network failures, installed releases retained") from exc
        if key not in entries:
            held.setdefault(key, [{"reason": "No linked download"}])
        if attempted and attempted % 100 == 0:
            print(f"{platform} · {attempted} requested · {len(entries)} installed", flush=True)
    return held


def build(platform, root, reports, cache, *, download=False, limit=None, workers=4):
    report = json.loads((reports / f"{platform}-media.json").read_bytes())
    if report["platform"] != platform:
        raise ValueError("Wrong platform in media report")
    data = catalog(report)
    folder = directory(root, platform, create=True)
    entries = scan(folder, platform, workers=workers)
    if entries.keys() - {r["key"] for r in releases(data)}:
        raise ValueError("Library contains unknown regional releases")
    copy_local(data, report, root, entries, reports, cache, workers)
    held = {}
    if platform == "pc98" and (cache.parent / SURVEY).is_file():
        held = copy_neo_kobe(data, report, root, entries, cache.parent / SURVEY, workers)
        software_list = cache.parent / "roster/pc98.xml"
        if software_list.is_file():
            from .pc98_disks import mess_matches
            matches = mess_matches(report, cache.parent / SURVEY, software_list, root)
            for release in releases(data):
                key = release["key"]
                if key not in entries and key in matches:
                    entries[key] = copy_match(root, folder, platform, release, matches[key])
                    held.pop(key, None)
    if platform in {*ROSTER, "x1", "x68000"}:
        held = {r["key"]: [{"reason": "No complete supported image set matching the software list"}]
                for r in releases(data) if r["key"] not in entries}
    if platform in {"pc88", "pc6001", "pc8001"}:
        from . import neo_kobe

        if (root / neo_kobe.ROOTS[platform]).is_dir():
            held.update(neo_kobe.copy_neo_kobe(data, root, entries))
    if download and platform in dumps.FOLDERS:
        with closing(dumps.Downloads()) as client:
            held = fill_missing(data, report, root, entries, client, cache=cache, limit=limit)
    stats = apply_library(data, entries) if entries or platform in ROSTER else {"sets": 0}
    missing = [{"release": r["key"], "title": r["titles"][0], "market": r["market"],
                "issues": held.get(r["key"], [])} for r in releases(data) if r["key"] not in entries]
    save_bytes(reports / f"{platform}-library.json", json.dumps({
        "platform": platform, "summary": stats, "missing": missing, "entries": list(entries.values()),
    }, ensure_ascii=False).encode())
    print(platform, stats, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("/mnt/synology"), help="Parent of roms and isos")
    parser.add_argument("--reports", type=Path, default=REPORTS)
    parser.add_argument("--cache", type=Path, default=CACHE, help="Cached computer detail pages")
    parser.add_argument("--platform", action="append", choices=FORMATS, help="Repeat to select platforms")
    parser.add_argument("--download", action="store_true", help="Fill Atari gaps from linked Atarimania images")
    parser.add_argument("--limit", type=int, help="Maximum download attempts per platform")
    parser.add_argument("--workers", type=int, default=4, choices=range(1, 9), help="Local archive readers")
    args = parser.parse_args()
    for platform in dict.fromkeys(args.platform or FORMATS):
        build(platform, args.root.resolve(strict=True), args.reports, args.cache, download=args.download,
              limit=args.limit, workers=args.workers)


if __name__ == "__main__":
    main()
