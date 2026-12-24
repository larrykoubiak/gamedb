"""Prepare international PlayStation release evidence without reading game archives."""

import json
import re
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile

from gamedb.config import PROJECT_ROOT
from gamedb.derive.extractors import ArchiveNameExtractor
from gamedb.launchbox.importer import records, sha256_file
from gamedb.launchbox.matching import title_key

from .cartridges import LIBRETRO_DB
from .playstation_supplement import ARTWORK, supplement_plan
from .retail import write_report

DEFAULT_PLAN = PROJECT_ROOT / "data/logs/playstation-retail/world/plan.json"
REVIEWS = PROJECT_ROOT / "reference/playstation_world.json"
PLATFORM = "Sony - PlayStation"
REDUMP = "http://redump.org/discs/system/psx/"
REGIONS = {
    "JP": {"JP"}, "PAL": {
        "EU", "GB", "FR", "DE", "IT", "ES", "AU", "NL", "RU", "SE", "PT", "DK", "NO",
        "FI", "SCANDINAVIA", "GR", "IE", "IL", "BE", "AT", "PL", "CH", "CZ",
    },
    "AS": {"AS", "TW"}, "KR": {"KR"}, "CA": {"CA"},
}
FORMAT = "playstation-dat-v1"
# These editions have different labels on each disc. Keep the edition tag
# even when the per-disc captions are dropped for the second grouping pass.
EDITION_TAGS = {
    "Shokai Tokuten Reinhart Genteiban", "Shokai Tokuten Yan Genteiban", "GameVillage The Best",
    "Artdink Best Choice", "Controller Doukon Set", "Nescafe-ban", "Genteiban",
}


def digest(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def member_digest(members):
    """Include every BIN and the CUE, preserving duplicates and ignoring ZIP directory order."""
    return digest(sorted((name, int(size), sha1.lower()) for name, size, sha1 in members))


def _disc(name, game, record):
    facts = defaultdict(list)
    for assertion in record.assertions:
        facts[assertion.key].append(assertion.value)
    regions = facts["region"]
    if "US" in regions:
        return "Game-Rave"
    if ({"bios", "demo", "release_status", "dump_status", "dump_modification"} & facts.keys()
            or "unlicensed" in facts["license"]):
        return "Excluded status"
    # Japan, Asia is one pressing, also when the RDB has multiple serials for it.
    market = next((key for key, codes in REGIONS.items() if codes.intersection(regions)), None)
    if not market or record.parse_issues or not record.title:
        raise ValueError(f"Unrecognized PlayStation release or region: {name}")
    files = [node.attrib for node in game.findall("rom")]
    first = [f for f in files if f.get("name") in (name + ".bin", name + " (Track 1).bin", name + " (Track 01).bin")]
    if (len(first) != 1 or not re.fullmatch("[0-9a-f]{32}", first[0].get("md5", ""), re.IGNORECASE)
            or any(not f.get("name") for f in files) or sum(f["name"] == name + ".cue" for f in files) != 1
            or len({f["name"] for f in files}) != len(files)
            or any(not re.fullmatch("[0-9a-f]{40}", f.get("sha1", ""), re.IGNORECASE) or not f.get("size", "").isdigit()
                   or int(f["size"]) <= 0 for f in files)):
        raise ValueError(f"Incomplete PlayStation DAT entry: {name}")
    track, = first
    number = None
    if record.media_parts:
        # A descriptive label such as "Honpen Disc Ni" can follow the numbered disc.
        media = record.media_parts[0]
        number = media.sequence or (ord(media.part) - 64 if media.part in ("A", "B", "C", "D") else None)
        if not number or media.media_type != "disc":
            raise ValueError(f"Unexpected PlayStation disc number: {name}")
    return {
        "name": name + ".zip", "title": record.title, "market": market, "regions": regions,
        "number": number, "group": record.grouping_signature, "revisions": facts["revision"],
        "edition": [tag.raw_value for tag in record.tags if tag.raw_value in EDITION_TAGS],
        "versions": facts["version"], "languages": facts["language"],
        "track": {"sha1": track["sha1"].lower(), "size": int(track["size"]), "md5": track["md5"].lower()},
        "members": member_digest((f["name"], f["size"], f["sha1"]) for f in files),
    }


def read_dat(path, reviews=None):
    try:
        root = ElementTree.parse(path).getroot()
    except ElementTree.ParseError as error:
        raise ValueError(f"Invalid PlayStation DAT: {error}") from error
    if root.tag != "datafile" or root.findtext("header/name") != PLATFORM:
        raise ValueError("Expected the Redump Sony - PlayStation XML DAT")
    extractor = ArchiveNameExtractor()
    reviews = reviews or {}
    discs, skipped, extras = {}, Counter(), set()
    for game in root.findall("game"):
        if game.findtext("category") != "Games":
            if game.findtext("category") in {"Bonus Discs", "Add-Ons"}:
                prefix, marker, _ = game.get("name", "").partition(" (Disc 2)")
                if marker:
                    extras.add(prefix)
            skipped["Other categories"] += 1
            continue
        name = game.get("name", "")
        if not name or Path(name).name != name or "\\" in name:
            raise ValueError(f"Invalid PlayStation DAT name: {name!r}")
        record, = extractor.extract("Redump", name + ".zip").records
        disc = _disc(name, game, record)
        if isinstance(disc, str):
            skipped[disc] += 1
        elif disc["name"] in discs:
            raise ValueError(f"Duplicate DAT entry: {name}")
        else:
            for kind in ("exclude", "standalone"):
                decision = reviews.get(kind, {}).get(disc["name"])
                if decision and disc["track"]["sha1"] == decision["trackSha1"]:
                    disc[kind] = decision
            if "exclude" in disc:
                skipped["Reviewed demo or club disc"] += 1
                continue
            discs[disc["name"]] = disc
    if not discs:
        raise ValueError("No international PlayStation games in the DAT")
    for disc in discs.values():
        if disc["number"] == 1 and disc["name"].partition(" (Disc 1)")[0] in extras:
            disc["bonusFollows"] = True
    return discs, dict(skipped), root.findtext("header/version")


def _complete(parts, count):
    return count >= 2 and sorted(disc["number"] for disc in parts) == list(range(1, count + 1))


def disc_sets(discs):
    """Keep distinct pressings. Only combine split labels when the slots are unambiguous."""
    groups, expected, sets = defaultdict(list), defaultdict(int), []
    for disc in discs:
        if not disc["number"]:
            sets.append([disc["name"]])
            continue
        territory = tuple(disc["regions"])
        expected[territory] = max(expected[territory], disc["number"])
        groups[disc["group"]].append(disc)
    split = defaultdict(list)
    for items in groups.values():
        first = items[0]
        territory = tuple(first["regions"])
        if expected[territory] == 1 and len(items) == 1 and (first.get("bonusFollows") or first.get("standalone")):
            sets.append([first["name"]])
        elif _complete(items, expected[territory]):
            sets.append([item["name"] for item in sorted(items, key=lambda x: x["number"])])
        else:
            split[territory, tuple(first["revisions"]), tuple(first["versions"]), tuple(first["edition"])].extend(items)
    for (territory, _, _, _), items in split.items():
        languages = {tuple(disc["languages"]) for disc in items if disc["languages"]}
        if len(languages) <= 1 and _complete(items, expected[territory]):
            sets.append([item["name"] for item in sorted(items, key=lambda x: x["number"])])
    return sorted(sets)


def _launchbox(path):
    games, names = {}, defaultdict(set)
    with ZipFile(path) as archive, archive.open("Metadata.xml") as stream:
        for _, kind, fields, _ in records(stream):
            if kind == "Game" and fields.get("Platform") == "Sony Playstation":
                key = int(fields["DatabaseID"])
                games[key] = fields
                names[title_key(fields["Name"])].add(key)
            elif kind == "GameAlternateName" and fields.get("AlternateName"):
                names[title_key(fields["AlternateName"])].add(int(fields["DatabaseID"]))
    if not games:
        raise ValueError("No Sony Playstation records in LaunchBox metadata")
    ids = {}
    keys = set(games)
    for name, candidates in names.items():
        choices = candidates & keys
        if name and len(choices) == 1:
            ids[name] = next(iter(choices))
    return games, ids


def _rdb_index(path):
    from gamedb.rdb.reader import RdbReader

    by_track = defaultdict(list)
    for row in RdbReader(path).records():
        if row.get("sha1") and row.get("size") and row.get("md5"):
            by_track[row["sha1"].hex(), row["size"], row["md5"].hex()].append(row)
    if not by_track:
        raise ValueError("No hashed discs in PlayStation RDB")
    return by_track


def _metadata(title, discs, rdb, games, ids):
    matches = []
    for disc in discs:
        track = disc["track"]
        candidates = rdb.get((track["sha1"], track["size"], track["md5"]), ())
        matches.extend(candidates)
        disc["rdb"] = bool(candidates)
    result = {}
    for field in ("description", "developer", "publisher", "genre", "releaseyear"):
        values = {row[field] for row in matches if row.get(field)}
        if field == "description":
            values = {value for value in values if value.strip().upper() not in ("STORY:", "PLOT:")}
        if len(values) == 1:
            result[field] = next(iter(values))
    serials = set()
    for row in matches:
        serial = row.get("serial", "")
        if isinstance(serial, bytes):
            serial = serial.decode("ascii", "ignore")
        if code := re.fullmatch(r"([A-Z]{4}-\d{5})(?:-\d+|[-/][A-Z/]+)?", serial):
            serials.add(code[1])
    result["serials"] = sorted(serials)
    if key := ids.get(title_key(title)):
        result["launchbox"] = key
        if not result.get("description") and (overview := games[key].get("Overview", "").strip()):
            result["overview"] = overview
    return result


def _review_metadata(meta, title, items, reviews, games, ids):
    correction = reviews["serials"].get(title)
    if correction and all(d["track"]["sha1"] in correction["tracks"] for d in items):
        meta["serials"] = [correction["serial"]]
        meta["serialSource"] = correction["url"]
    for serial in meta["serials"]:
        local = reviews["localizedTitles"].get(serial)
        if local and local["title"] == title:
            target = local["launchbox"]
            game = games.get(target, {})
            if game.get("Name") == local["name"] and ids.get(title_key(title), target) == target:
                ids[title_key(title)] = target
                meta["launchbox"] = target
                if game.get("Overview"):
                    meta.setdefault("overview", game["Overview"].strip())
            break
        review = reviews["japan"].get(serial)
        if not review or review["title"] != title:
            continue
        meta["review"] = review
        meta.setdefault("genre", review["genre"])
        if "year" in review:
            meta.setdefault("releaseyear", review["year"])
        if alias := review.get("alias"):
            target = ids.get(title_key(alias))
            if target and ids.get(title_key(title), target) == target:
                ids[title_key(title)] = target
                meta["launchbox"] = target
        break


def build_plan(dat, rdb, launchbox, *, duckstation=None):
    reviews = json.loads(REVIEWS.read_text(encoding="utf-8"))
    discs, skipped, revision = read_dat(dat, reviews)
    by_track = _rdb_index(rdb)
    games, ids = _launchbox(launchbox)
    grouped = defaultdict(list)
    for disc in discs.values():
        grouped[disc["market"], disc["title"]].append(disc)
    releases, held = [], []
    for (market, title), items in sorted(grouped.items()):
        sets = disc_sets(items)
        assigned = {name for names in sets for name in names}
        held.extend(disc["name"] for disc in items if disc["name"] not in assigned)
        meta = _metadata(title, items, by_track, games, ids)
        _review_metadata(meta, title, items, reviews, games, ids)
        releases.append({"market": market, "title": title, "sets": sets, "metadata": meta,
                         "discs": sorted(disc["name"] for disc in items)})
    for disc in discs.values():
        del disc["group"]
    summary = {
        "discs": len(discs), "excluded": skipped, "rdbDiscs": sum(d["rdb"] for d in discs.values()),
        "releases": len(releases), "byMarket": dict(Counter(r["market"] for r in releases)),
        "sets": sum(len(r["sets"]) for r in releases), "heldDiscs": len(held),
        "descriptions": sum(bool(r["metadata"].get("description") or r["metadata"].get("overview")
                                 or r["metadata"].get("review"))
                            for r in releases),
    }
    sources = [{"name": "Redump", "url": REDUMP, "revision": revision, "sha256": sha256_file(dat)},
               {"name": "Libretro", "url": LIBRETRO_DB, "sha256": sha256_file(rdb)},
               {"name": "LaunchBox", "url": "https://gamesdb.launchbox-app.com/", "sha256": sha256_file(launchbox)}]
    plan = {"format": FORMAT, "sources": sources, "summary": summary, "held": sorted(held),
            "releases": releases, "discs": discs, "titleIds": ids}
    supplement_plan(plan, duckstation)
    summary["localizedTitles"] = sum(any("localizedTitle" in r["metadata"].get(key, {})
                                         for key in ("supplement", "review")) for r in releases)
    summary["reviewedImages"] = sum(len(r["metadata"].get("artwork", {})) for r in releases)
    return plan


def prepare(dat, output, *, rdb, launchbox, duckstation=None):
    if output.resolve() in {path.resolve() for path in (dat, rdb, launchbox, REVIEWS, ARTWORK, duckstation) if path}:
        raise ValueError("Choose a separate output file for the PlayStation plan")
    try:
        plan = build_plan(dat, rdb, launchbox, duckstation=duckstation)
    except BadZipFile as error:
        raise ValueError(f"Invalid LaunchBox metadata archive: {launchbox}") from error
    plan["digest"] = digest(plan)
    write_report(output, plan)
    return {**plan["summary"], "plan": str(output), "digest": plan["digest"]}


def load_plan(path):
    plan = json.loads(path.read_text(encoding="utf-8"))
    fingerprint = plan.pop("digest", None) if isinstance(plan, dict) else None
    if not fingerprint or plan.get("format") != FORMAT or fingerprint != digest(plan):
        raise ValueError(f"Invalid PlayStation plan. Run prepare-playstation again for {path}")
    plan["digest"] = fingerprint
    return plan
