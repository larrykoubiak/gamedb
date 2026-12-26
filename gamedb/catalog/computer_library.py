"""Artwork from the installed thumbnail library and identified LaunchBox games."""

import argparse
import csv
import json
import re
import time
import zlib
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
from urllib.error import HTTPError

from gamedb.config import PROJECT_ROOT
from gamedb.launchbox.image_cache import LaunchBoxImageCache, valid_filename

from .computer_artwork import fetch_images, inspect_image
from .computer_cache import CACHE, REPORTS, save_bytes
from .computer_platforms import ROSTER
from .computer_releases import BoxTitles, box_index, keys, name_key

THUMBNAILS = {**{p: c.thumbnails for p, c in ROSTER.items()},
              "x1": "Sharp - X1", "x68000": "Sharp - X68000",
              "pc98": "NEC - PC-98", "atari8": "Atari - 8-bit Family", "c64": "Commodore - 64",
              "amiga": "Commodore - Amiga", "atarist": "Atari - ST"}
KINDS = {
    "Named_Boxarts": "Box - Front", "Named_Snaps": "Screenshot - Gameplay",
    "Named_Titles": "Screenshot - Game Title",
}
CAPTIONS = {
    "Box - Front": ("box", "Front cover"), "Cart - Front": ("disk", "Cartridge"), "Disc": ("disk", "Disc"),
    "Screenshot - Gameplay": ("screen", "Gameplay"), "Screenshot - Game Title": ("screen", "Title screen"),
}
SUFFIXES = {"PNG": "png", "GIF": "gif", "JPEG": "jpg", "WEBP": "webp", "BMP": "bmp"}


def _thumbs(source, platform):
    index = defaultdict(list)
    for folder, kind in KINDS.items():
        paths = (path for root in THUMBNAILS[platform].split("|") if root
                 for path in (source / root / folder).glob("*.png"))
        for path in sorted(paths):
            # Some legacy entries contain the text of an old download error.
            with path.open("rb") as stream:
                if stream.read(8) != b"\x89PNG\r\n\x1a\n":
                    continue
            name, _, attributes = path.stem.partition(" (")
            year = re.match(r"[12]\d{3}\)", attributes)
            index[name_key(name)].append((kind, year[0][:4] if year else "", path))
    return index


def _local_choices(game, names, thumbs, owners):
    years = {row["year"] for row in game["releases"] if row["year"]}
    if game.get("year"):
        years.add(game["year"])
    results = {}
    for name in names:
        key = name_key(name)
        for kind, year, path in thumbs.get(key, ()):
            if year and years and year not in years:
                continue
            if len(owners[key]) > 1 and (not year or sum(year in years for years in owners[key]) != 1):
                continue
            results.setdefault(kind, path)
    return results


def choices(roster, cache):
    platform = roster["platform"]
    boxes = BoxTitles(box_index(cache.parent), platform)
    thumbs = _thumbs(cache.parent / "thumbnail-source", platform)
    owners = defaultdict(list)
    games = roster["software"]
    box_use = Counter(g.get("boxId") for g in games)
    for game in games:
        for key in keys(game["names"]):
            owners[key].append({r["year"] for r in game["releases"]})
    for game in games:
        local = _local_choices(game, game["names"], thumbs, owners)
        box = game.get("boxId")
        found = boxes.rows.get(box, {}) if box_use[box] == 1 else {}
        requested = ["Box - Front", "Screenshot - Game Title"]
        if platform != "pc98":
            requested.append("Screenshot - Gameplay")
        for kind in requested:
            if kind in local:
                yield game, kind, local[kind], None
                continue
            candidates = [i for i in found.get("images", []) if i["Type"] == kind and valid_filename(i["FileName"])]
            if (not candidates or platform in ROSTER) and kind == "Box - Front":
                candidates += [i for i in found.get("images", []) if i["Type"] == "Cart - Front"
                              and valid_filename(i["FileName"])]
            if candidates:
                image = candidates[0]
                if platform in ROSTER:
                    image = next((i for i in candidates if
                                  (cache.parent / "computer-launchbox" / i["FileName"]).is_file()), image)
                yield game, image["Type"], cache.parent / "computer-launchbox" / image["FileName"], image


def fetch_missing(roster, cache):
    library = LaunchBoxImageCache(cache.parent / "computer-launchbox")
    pending = {p.name: r["CRC32"] for _, _, p, r in choices(roster, cache) if r and not p.is_file()}
    return fetch_launchbox(library, pending)


def fetch_launchbox(library, pending):
    print(f"{len(pending)} missing LaunchBox images", flush=True)

    def download(pair):
        name, crc = pair
        try:
            library.get(name, crc or None)
            return "saved"
        except HTTPError as exc:
            if exc.code in (401, 403, 429, 503):
                raise
            return str(exc.code)
        except (ValueError, OSError) as exc:
            return str(exc)

    totals = Counter()
    # Bounded batches keep the queue small and allow the CDN to signal a pause.
    with ThreadPoolExecutor(max_workers=3) as pool:
        items = list(pending.items())
        for offset in range(0, len(items), 12):
            batch = Counter(pool.map(download, items[offset:offset+12]))
            totals.update(batch)
            if offset % 120 == 0:
                print(offset, totals.most_common(5), flush=True)
            # Changed CDN encodings have a different CRC. Reject those files
            # individually, even when several from the same platform changed.
            if not (batch["saved"] or batch["404"] or batch["LaunchBox image checksum differs from imported reference"]
                    or batch["Invalid LaunchBox image bytes"]) and sum(batch.values()) >= 12:
                raise RuntimeError(f"Image source unavailable: {batch}")
            time.sleep(.25)
    return totals


def store_local(cache, platform, path, crc=None):
    data = path.read_bytes()
    if crc and zlib.crc32(data) != int(crc):
        raise ValueError("Unexpected LaunchBox checksum")
    facts = inspect_image(data)
    digest = facts["sha256"]
    suffix = SUFFIXES[facts["format"]]
    relative = Path(platform, "images", digest[:2], digest + "." + suffix)
    destination = cache / relative
    if not destination.exists() or sha256(destination.read_bytes()).hexdigest() != digest:
        save_bytes(destination, data)
    return {**facts, "path": relative.as_posix()}


def _reviewed_pictures(platform, cache, pages):
    """Use a reviewed platform-specific image only on its recorded edition."""
    with (PROJECT_ROOT / "reference/computer_roster_artwork.csv").open(encoding="utf-8") as file:
        for row in csv.DictReader(file):
            # GSDB's numeric IDs need a namespace in the shared reference.
            if platform == "pc98":
                if not row["record"].startswith("pc98:"):
                    continue
                row["record"] = row["record"].removeprefix("pc98:")
            digest = row["sha256"]
            if row["record"] not in pages or not re.fullmatch(r"[a-f0-9]{64}", digest):
                continue
            path = cache.parent / "roster" / "art" / digest
            if not path.is_file():
                continue
            if sha256(path.read_bytes()).hexdigest() != digest:
                raise ValueError(f"Changed artwork for {row['record']}")
            tag = row["kind"]
            kind = {"title": "screen", "gameplay": "screen", "manual": "package",
                    "back": "package", "box-scan": "box"}.get(tag, tag)
            label = {"box": "Front cover", "box-scan": "Box scan", "package": "Packaging", "screen": "Screenshot",
                     "title": "Title screen", "gameplay": "Gameplay", "manual": "Manual scan",
                     "back": "Back cover", "disk": "Media"}[tag]
            picture = {"kind": kind, "caption": label + " · " + row["source"], "source": row["source"],
                       "original": row["page"], "local": store_local(cache, platform, path)}
            pages[row["record"]]["artwork"].append(picture)
            yield row["record"], kind


def assemble_collection(roster, cache, vgm_root=None):
    platform = roster["platform"]
    if platform == "atari8":
        from .atari8 import atari8_roster
        roster = atari8_roster(roster, cache, BoxTitles(box_index(cache.parent), platform))
    pages, games, summary = roster["records"], roster["software"], roster["summary"]
    hits, group = {}, defaultdict(set)
    problems, unavailable = [], set()
    for game, kind, path, item in choices(roster, cache):
        if not path.is_file():
            unavailable.add(path.name)
            continue
        try:
            if path not in hits:
                hits[path] = store_local(cache, platform, path, item.get("CRC32") if item else None)
        except (OSError, ValueError) as exc:
            problems.append({"file": path.name, "error": str(exc)})
            continue
        tag, caption = CAPTIONS[kind]
        picture = {"kind": tag, "caption": caption, "local": hits[path],
                   "source": "LaunchBox" if item else "Libretro", "original": path.name}
        pages[game["recordIds"][0]]["artwork"].append(picture)
        group[game["key"]].add(tag)
    if platform in {"pcjr", "pc6001", "pc8001", "pc98", "ql"}:
        owner = {record: game["key"] for game in games for record in game["recordIds"]}
        for record, kind in _reviewed_pictures(platform, cache, pages):
            group[owner[record]].add(kind)
    if platform == "atari8":
        from .atari8 import add_atari_art
        add_atari_art(roster, cache, group)
    if platform == "c64" and vgm_root:
        from .c64 import add_sid
        add_sid(roster, cache.parent / "sid.jsonl.gz", Path(vgm_root))
    if platform in {"cpc", "spectrum"} and vgm_root:
        from .computer_ay import add_ay_music
        add_ay_music(roster, Path(vgm_root))
    gallery = {a["local"]["sha256"]: a["local"] for p in pages.values() for a in p["artwork"] if "local" in a}
    summary.update(
        gamesWithArtwork=sum(bool(tags) for tags in group.values()),
        gamesWithScans=sum(bool(tags & {"box", "disk", "package"}) for tags in group.values()),
        gamesWithScreens=sum("screen" in tags for tags in group.values()),
        artwork={"cached": len(gallery), "bytes": sum(a["bytes"] for a in gallery.values()),
                 "pending": 0, "invalid": len(problems), "unavailable": len(unavailable)},
        soundtracks={"titles": sum(bool(g.get("soundtrackLinks")) for g in games)},
    )
    roster["artworkReview"] = problems
    roster["unavailableImages"] = sorted(unavailable)
    return roster


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("platform", choices=THUMBNAILS)
    parser.add_argument("--roster", type=Path)
    parser.add_argument("--cache", type=Path, default=CACHE)
    parser.add_argument("--fetch", action="store_true", help="Cache missing LaunchBox scans")
    parser.add_argument("--gallery-gaps", action="store_true", help="Fill gaps using Atari 8-bit edition galleries")
    args = parser.parse_args()
    roster = json.loads((args.roster or REPORTS / (args.platform + ".json")).read_bytes())
    if roster["platform"] != args.platform:
        parser.error("Incorrect platform")
    if args.platform == "atari8" and "listings" in roster:
        from .atari8 import atari8_roster
        roster = atari8_roster(roster, args.cache, BoxTitles(box_index(args.cache.parent), args.platform))
    if args.gallery_gaps and args.platform != "atari8":
        parser.error("Gallery gap collection applies to Atari 8-bit")
    if args.fetch:
        print(fetch_missing(roster, args.cache))
    if args.gallery_gaps:
        from .atari8 import gallery_gaps
        installed = defaultdict(set)
        for game, kind, path, _ in choices(roster, args.cache):
            if path.is_file():
                installed[game["key"]].add("screen" if kind.startswith("Screenshot") else "package")
        print(fetch_images("atari8", args.cache, gallery_gaps(roster, args.cache, installed), delay=0.35))
    if not args.fetch and not args.gallery_gaps:
        print(Counter((k, "installed" if p.exists() else "missing") for _, k, p, _ in choices(roster, args.cache)))


if __name__ == "__main__":
    main()
