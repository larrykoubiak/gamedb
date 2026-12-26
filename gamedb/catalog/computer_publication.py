"""Publish a selection of computer media reports as read-only V2 catalogues."""

import argparse
import csv
import json
import re
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

from sqlalchemy import text

from gamedb.config import PROJECT_ROOT
from gamedb.vgm import uade

from .atarist_genres import atarist_genre
from .computer_disks import FOLDERS, inventory
from .computer_platforms import ROSTER
from .nec_packages import GUIDE_HOSTS, GUIDE_SOURCES
from .nec_packages import PLATFORMS as NEC_PLATFORMS
from .nec_packages import SOURCE as GPS_SOURCE
from .retail import COMPUTER_CATALOGS, catalog_transaction, publish, write_report

SOURCES = {
    **{p: config.source for p, config in ROSTER.items()},
    "x1": {"name": "MAME", "url": "https://github.com/mamedev/mame/blob/mame0285/hash/x1_flop.xml"},
    "x68000": {"name": "MAME", "url": "https://github.com/mamedev/mame/blob/mame0285/hash/x68k_flop.xml"},
    "amiga": {"name": "Hall of Light", "url": "https://amiga.abime.net/games/list/?released=yes&licence-id=1"},
    "atarist": {"name": "Atarimania", "url": "https://www.atarimania.com/machines/atari-st?license=4"},
    "atari8": {"name": "Atarimania", "url": "https://www.atarimania.com/machines/atari-400-800-xl-xe?license=4"},
    "pc98": {"name": "GSDB", "url": "https://gsdb.f5.si/index.php?cat=pc98"},
    "c64": {"name": "Preservation64", "url": "https://preservation64.de/index.php?title=Category:C64_Game"},
}
COMPUTER_IMAGE = re.compile(
    "(" + "|".join(COMPUTER_CATALOGS) + r")/images/([0-9a-f]{2})/\2[0-9a-f]{62}\.(?:jpg|jpeg|png|gif|webp|bmp)"
)


def game_details(game, pages):
    keys = sorted(game["recordIds"], key=lambda k: pages.get(k, {}).get("title") != game["title"])
    images, editions, genres = {}, [], []
    year = ""
    for key in keys:
        if key not in pages:
            continue
        page = pages[key]
        markets = ""
        source = {"url": page["url"], "title": page["title"], "record": key}
        if "versions" in page:
            for v in page["versions"]:
                fields = {**v["info"], **v["credits"], **v["features"], **page["genre"]}
                fields.pop("Unreleased", None)
                for column in ("Languages", "Manual Languages", "Type", "Disks"):
                    values = list(dict.fromkeys(r[column] for r in v["releases"]
                                                if r.get(column) and r[column] != "?"))
                    if values:
                        fields[column] = values
                editions.append({**source, "label": " / ".join(v["chipsets"]), "fields": fields,
                                 "hardware": v["chipsets"]})
            genres.extend(page["genre"].get("Category", ()))
            year = page["year"]
        else:
            fields = page["fields"]
            markets = ", ".join(fields.get("Country", ()))
            version = next(iter(fields.get("Version", ())), "").strip("[]")
            if version[:1].isdigit():
                version = "v" + version
            label = [markets, version, *fields.get("Year", ()), *fields.get("Publisher", ())]
            editions.append({**source, "label": page.get("label") or " · ".join(part for part in label if part)
                             or page["title"], "fields": fields, "hardware": page.get("hardware", [])})
            genres.extend(fields.get("Genre", ()))
        for image in page["artwork"]:
            if "local" not in image:
                continue
            asset = image["local"]
            caption = image.get("caption", "")
            if not caption:
                caption = {"box": "Box scan", "disk": "Disk scan", "package": "Packaging or disk",
                           "screen": "Screenshot"}[image["kind"]]
            if image.get("version"):
                caption += " · " + next(" / ".join(v["chipsets"]) for v in page["versions"]
                                        if v["id"] == image["version"])
            elif markets and not image.get("original"):
                caption += " · " + markets
            images.setdefault(asset["sha256"], {
                "kind": image["kind"], "path": asset["path"], "label": caption,
                "width": asset["width"], "height": asset["height"],
            })
    return editions, sorted(images.values(), key=lambda i: {"disk": 1, "screen": 2}.get(i["kind"], 0)), list(dict.fromkeys(genres)), year


def _album(album):
    # Keep local paths, archive positions and match evidence in the private inventory.
    result = {k: album[k] for k in ("key", "title", "collection")}
    artist = album["sourceEvidence"].get("composer", "")
    if not artist and album["collection"] == "UnExotica":
        parts = album.get("sourceName", "").split("/")
        if len(parts) == 4 and parts[2].count("_") == 1 and parts[2] not in {"Unknown_Author", "Various_Artists"}:
            last, first = parts[2].split("_")
            artist = f"{first} {last}"
    assets = []
    for track in album["tracks"]:
        chip = track["format"] in {"sndh", "sid", "ay", "ym"}
        native = chip or track["format"] in {"mod", "med", "sfx", "okt"}
        if not native and not (track.get("replay") == "uade" and track.get("subsongs") and uade.eligible(track)):
            continue
        if not re.fullmatch("[0-9a-f]{64}", track["key"]):
            raise ValueError("Invalid soundtrack key")
        url = "/related-media/vgm/" + track["key"]
        asset = {k: track[k] for k in ("name", "title", "format", "subsongs", "defaultSubsong",
                                       "subsongTitles", "subsongDurationsMs")
                 if k in track}
        asset.update(kind="track", url=url, artist=artist)
        if not chip and (count := track.get("subsongs")):
            if not 1 <= count <= 1024:
                raise ValueError("Invalid subtune count")
            numbers = track.get("subsongNumbers", list(range(1, count + 1)))
            if (len(numbers) != count or numbers != sorted(set(numbers))
                    or not all(isinstance(n, int) and 1 <= n <= 1024 for n in numbers)):
                raise ValueError("Invalid subtune selection")
            if count > 1:
                asset["subsongUrls"] = [f"{url}?subsong={n}" for n in numbers]
            else:
                asset["playbackUrl"] = f"{url}?subsong={numbers[0]}"
        assets.append(asset)
    return {**result, "formats": dict(Counter(a["format"] for a in assets)), "assets": assets}


def _description(game):
    if not (source := game.get("description")):
        return {}
    key = source["id"]
    if source["source"] == "LaunchBox" and re.fullmatch(r"[1-9][0-9]*", key):
        url = "https://gamesdb.launchbox-app.com/games/dbid/" + key
    elif source["source"] == "OpenRetro" and re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", key):
        url = "https://openretro.org/game/" + key
    else:
        raise ValueError("Invalid description source")
    return {"description": {"source": source["source"], "url": url, "text": source["text"]}}


def _game(game, report):
    platform = report["platform"]
    editions, images, genres, year = game_details(game, report["records"])
    arcade_port = any("Arcade conversion" in e["fields"].get("Origin", ()) for e in editions)
    source_genres = {}
    if platform == "atarist":
        source_genres["sourceGenres"] = genres
        genres = list(dict.fromkeys(map(atarist_genre, genres)))
    hosts = {urlsplit(SOURCES[platform]["url"]).netloc}
    if platform in ROSTER:
        hosts.add("github.com")
    if platform in NEC_PLATFORMS:
        hosts.add("gacn.jp")
        hosts.update(GUIDE_HOSTS.get(platform, ()))
    if platform == "pc8001":
        hosts.add("www.mariomuseum.com")
    if platform == "c64":
        hosts.add("gamesdb.launchbox-app.com")
    if not editions or any(urlsplit(e["url"]).netloc not in hosts
                           or urlsplit(e["url"]).scheme != "https" for e in editions):
        raise ValueError(f"Missing or invalid edition for {game['key']}")
    gallery = []
    for image in images:
        path = image.pop("path")
        match = COMPUTER_IMAGE.fullmatch(path)
        if not match or match[1] != platform:
            raise ValueError(f"Invalid computer artwork path {path!r}")
        gallery.append({**image, "url": "/media/computers/" + path,
                        "preview": "/previews/320/computers/" + path})
    unique_sets = (a for a in game.get("soundtrackLinks", ()) if not a.get("duplicateOf"))
    albums = [a for a in map(_album, unique_sets) if a["assets"]]
    releases = [{"key": row["key"], "titles": [row["title"], *row["aliases"]], "market": row["region"],
                 "publisher": row["publisher"], "year": row["year"]} for row in game["releases"]]
    if platform in {"atari8", "c64"}:
        for release, row in zip(releases, game["releases"], strict=True):
            release["hardware"] = sorted({medium for k in row["recordIds"]
                                          for medium in report["records"][k]["hardware"]})
    if len(releases) != len({r["market"] for r in releases}):
        raise ValueError(f"Duplicate computer market for {game['key']}")
    earliest = min(releases, key=lambda r: r["year"] or "9999", default={})
    credits = {name for e in editions for field in ("Audio", "Sound", "Musician(s)", "Developer", "Developers",
                                                    "Coder(s)", "Publisher", "Publisher or developer")
               for name in e["fields"].get(field, [])}
    credits.update(t["artist"] for a in albums for t in a["assets"] if t["artist"])
    return {
        "key": game["key"], "title": game["title"], **_description(game),
        "aliases": [{"title": t} for t in game["names"] if t.casefold() != game["title"].casefold()],
        **({"arcadePort": True} if arcade_port else {}),
        "genres": genres, **source_genres, "year": year or earliest.get("year") or game.get("year", ""),
        "publisher": earliest.get("publisher") or game.get("publisher", ""),
        "hardware": sorted({chip for e in editions for chip in e.get("hardware", [])}), "credits": sorted(credits),
        "cover": gallery[0] if gallery else None, "gallery": gallery, "editions": editions, "releases": releases,
        "musicFormats": sorted({fmt for a in albums for fmt in a["formats"]}),
        "multipleSubtunes": any(t.get("subsongs", 0) > 1 for a in albums for t in a["assets"]),
        "soundtrackLinks": albums,
    }


def group_st_addons(games, path=PROJECT_ROOT / "reference/atarist_addons.csv"):
    """Keep add-on releases and their original links under a reviewed parent."""
    records = {edition["record"]: (game, edition["title"]) for game in games for edition in game["editions"]}
    grouped = set()
    with path.open(encoding="utf-8", newline="") as stream:
        for pair in csv.DictReader(stream):
            if pair["addon"] not in records:
                continue
            child, title = records[pair["addon"]]
            parent, base = records[pair["base"]]
            if (title != pair["addon_title"] or base != pair["title"] or child is parent
                    or child["key"] in grouped or parent["key"] in grouped or "addonReleases" in child
                    or not child["releases"]):
                raise ValueError(f"Check the Atari ST add-on grouping for {title}")
            grouped.add(child["key"])
            parent.setdefault("formerKeys", []).append(child["key"])
            for release in child["releases"]:
                parent.setdefault("addonReleases", []).append({**release, "addonKey": child["key"]})
            for edition in child["editions"]:
                parent["editions"].append({**edition, "label": edition["title"] + " · " + edition["label"]})
            if "description" in child:
                parent.setdefault("addonDescriptions", []).append({
                    "title": child["title"], **child["description"],
                })
            images = {i["url"] for i in parent["gallery"]}
            parent["gallery"].extend({**i, "label": child["title"] + " · " + i["label"]}
                                     for i in child["gallery"] if i["url"] not in images)
            albums = {album["key"] for album in parent["soundtrackLinks"]}
            parent["soundtrackLinks"].extend(a for a in child["soundtrackLinks"] if a["key"] not in albums)
            parent["multipleSubtunes"] |= child["multipleSubtunes"]
            for key in ("credits", "musicFormats"):
                parent[key] = sorted(set(parent[key] + child[key]))
    return [game for game in games if game["key"] not in grouped]


def catalog(report):
    platform = report["platform"]
    stats = report["summary"]
    if stats["pendingPages"] or stats["artwork"]["pending"] or not report["software"]:
        raise ValueError("Finish collecting the computer catalogue before publishing")
    games = [_game(game, report) for game in report["software"]]
    if len(games) != len({g["key"] for g in games}) or len(games) != stats["software"]:
        raise ValueError("Missing or repeated computer game")
    if platform == "atarist":
        games = group_st_addons(games)
    addons = sum(len(g.get("addonReleases", ())) for g in games)
    releases = sum(len(g["releases"]) for g in games) + addons
    if releases != stats["regionalReleases"]:
        raise ValueError("Regional release count changed")
    summary = {"games": len(games), "releases": releases, "markets": stats["markets"],
               "gamesWithArtwork": sum(bool(g["gallery"]) for g in games),
               "gamesWithDescriptions": sum("description" in g for g in games),
               "gamesWithMusic": sum(bool(g["soundtrackLinks"]) for g in games),
               "gamesWithMultipleSubtunes": sum(g["multipleSubtunes"] for g in games)}
    if addons:
        summary.update(addons=stats["software"] - len(games), addonReleases=addons)
    data = {"platform": platform, "source": SOURCES[platform], "summary": summary, "games": games}
    if stats.get("guideEditions"):
        data["releaseSources"] = [GUIDE_SOURCES[platform]]
    if platform in NEC_PLATFORMS and stats.get("gpsPackages"):
        if platform in {"pc8001", "pc6001"}:
            data["source"] = GPS_SOURCE
        else:
            data["releaseSources"] = [GPS_SOURCE]
    return data


def publish_catalogs(catalogs, *, engine=None):
    """Update only the selected catalogues in a single transaction."""
    if not catalogs or catalogs.keys() - COMPUTER_CATALOGS.keys():
        raise ValueError("Select known computer catalogues")
    with catalog_transaction("computers", engine=engine) as connection:
        for platform, data in catalogs.items():
            if platform != data["platform"] or not data["games"]:
                raise ValueError("Incorrect computer catalogue")
            keys = {asset["url"].rsplit("/", 1)[1]: album["key"] for game in data["games"]
                    for album in game["soundtrackLinks"] for asset in album["assets"]}
            if keys:
                available = dict(connection.execute(text(
                    "SELECT key, soundtrack_key FROM vgm.asset WHERE key = ANY(:keys)"
                ), {"keys": list(keys)}).all())
                if available != keys:
                    raise ValueError(f"{platform} music references differ from the installed VGM index")
            publish(connection, data, platform)


def match_floppies(data, report, rows, directory):
    if report["platform"] == "amiga":
        from .amiga_disks import link_disks

        snapshot = directory / "amiga-disk-sources.json"
        if snapshot.exists():
            sources = json.loads(snapshot.read_bytes())
        else:
            from .amiga_disk_sources import references

            sources = references(directory / "amiga.json")
        return link_disks(data, report, rows, sources)
    from .atarist_disks import link_disks

    return link_disks(data, report, rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports", type=Path, help="Directory containing the computer media reports")
    parser.add_argument("--platform", action="append", choices=COMPUTER_CATALOGS,
                        help="Repeat to select catalogues. Defaults to the original Amiga and Atari ST pair.")
    parser.add_argument("--publish", action="store_true", help="Replace the selected Explorer catalogues")
    parser.add_argument("--disk-library", type=Path, metavar="ROM_ROOT",
                        help="Use verified release ZIPs from ROM_ROOT/roms/GameDB instead of the original archives")
    parser.add_argument("--disk-review", type=Path,
                        help="Write a private JSON audit for one disk library or Amiga/Atari ST inventory")
    args = parser.parse_args()
    if args.disk_review and (not args.platform or len(args.platform) != 1
                             or (not args.disk_library and args.platform[0] not in FOLDERS)):
        parser.error("--disk-review needs one platform with disk support")
    catalogs = {}
    for platform in args.platform or ("amiga", "atarist"):
        report = json.loads((args.reports / f"{platform}-media.json").read_bytes())
        if report["platform"] != platform or platform in catalogs:
            parser.error("Incorrect or repeated platform")
        catalogs[platform] = catalog(report)
        if args.disk_library:
            from .computer_sets import apply_library, directory, scan

            entries = scan(directory(args.disk_library, platform), platform)
            stats = apply_library(catalogs[platform], entries)
            if platform == "pc98":
                from .pc98_translations import apply_translations

                apply_translations(catalogs[platform], args.disk_library)
            if args.disk_review:
                write_report(args.disk_review, {"summary": stats, "entries": list(entries.values())})
        elif platform in FOLDERS and (args.disk_review or args.publish):
            with catalog_transaction() as connection:
                available = connection.exec_driver_sql("SELECT to_regclass('catalog.package_file')").scalar()
                if available or args.disk_review:
                    audit = match_floppies(catalogs[platform], report, inventory(connection, platform), args.reports)
                    if args.disk_review:
                        write_report(args.disk_review, audit)
        print(platform, catalogs[platform]["summary"])
    if args.publish:
        publish_catalogs(catalogs)


if __name__ == "__main__":
    main()
