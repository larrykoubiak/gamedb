"""Reconcile the Hall of Light Amiga game index with regional floppy records."""

import csv
import gzip
import io
import json
import re
import unicodedata
from collections import Counter, defaultdict
from hashlib import sha256
from urllib.parse import unquote
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile

from gamedb.launchbox.importer import SOURCE_URL, records, sha256_file
from gamedb.launchbox.matching import title_key

from .retail_media import LAUNCHBOX_GAME

SITE = "https://amiga.abime.net"
COMMERCIAL = SITE + "/games/list/?view=grid&released=yes&licence-id=1"
LEGACY_ID = re.compile(r"(?:https?://)?(?:hol|amiga)\.abime\.net/(\d+)/?")
OTHER_FORMATS = re.compile(r"\b(?:cd32|cdtv|cd(?:[- ]?rom)?|amiga[- ]?cd)\b", re.IGNORECASE)
CHIPSETS = ("OCS", "ECS", "AGA")
NON_RETAIL = re.compile(
    r"\b(?:demo|promo|preview|pre-release|proto(?:type)?|unreleased|beta|pd|fw|lw|sw|freeware|"
    r"shareware|public domain|coverdisk|bootleg|hack|crack|compilation|save|trainer|bundle|install)\b",
    re.IGNORECASE,
)
STOCK_FIELDS = {
    "slug", "title_display", "year", "hardware_display", "matched_hardware",
    "licence", "released", "title_truncated", "url", "page",
}


def _title(value):
    """Match complete names, including articles moved to the end of localized titles."""
    value = value.casefold().replace("&", " and ").replace("+", " plus ")
    value = unicodedata.normalize("NFKD", value).translate(str.maketrans({"ł": "l", "æ": "ae", "œ": "oe", "ø": "o"}))
    value = re.sub(r"^(.+),\s*(le|la|les|der|das|die|el|los|il|lo|i|gli|las|un|une|l[’'])$", r"\2 \1", value)
    return title_key("".join(c for c in value if not unicodedata.combining(c))).replace(" ", "")


def _values(text):
    return [" ".join(part.split()) for part in text.split(",") if part.strip()]


def read_stock(path):
    """Use the supplied game list for scope. Its rows carry no territory information."""
    content = path.read_bytes()
    reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig"), newline=""), strict=True)
    try:
        games, records = _parse_stock(reader, path)
    except csv.Error as error:
        raise ValueError(f"Malformed Hall of Light CSV near line {reader.line_num}") from error
    source = {"id": "hol-stock", "url": COMMERCIAL, "file": path.name, "sha256": sha256(content).hexdigest(),
              "records": records, "inScope": len(games)}
    return games, source


def _parse_stock(reader, path):
    if set(reader.fieldnames or ()) != STOCK_FIELDS or len(reader.fieldnames) != len(STOCK_FIELDS):
        raise ValueError(f"Unexpected Hall of Light columns in {path.name}")
    games, seen = {}, set()
    for row in reader:
        if None in row or None in row.values():
            raise ValueError(f"Malformed Hall of Light record at line {reader.line_num}")
        slug, display = row["slug"], row["title_display"].strip()
        if (not re.fullmatch(r"[\w-]+", slug) or slug in seen or not display
                or unquote(row["url"]) != f"{SITE}/games/view/{slug}"
                or row["title_truncated"].lower() not in ("true", "false")
                or not row["page"].isdecimal() or int(row["page"]) < 1
                or (row["year"] and (not re.fullmatch(r"\d{4}(?:-\d{4})?", row["year"])
                                     or row["year"][:4] > row["year"][-4:]))):
            raise ValueError(f"Invalid or duplicate Hall of Light record at line {reader.line_num}: {slug}")
        seen.add(slug)
        licences = _values(row["licence"])
        matched = _values(row["matched_hardware"])
        displayed = _values(row["hardware_display"])
        chipsets = [model for model in CHIPSETS if model in matched and model in displayed]
        if row["released"] != "yes" or "Commercial" not in licences or not chipsets:
            continue
        truncated = row["title_truncated"].lower() == "true"
        names = display.split(" / ")
        # A combined AGA/CD32 page can still cover an AGA release. A title
        # specifically identifying a CD edition needs independent floppy evidence.
        cd_edition = all(re.search(r"\bCD(?:[ -]?ROM)?\b", name, re.IGNORECASE) for name in names)
        games[slug] = {
            "slug": slug, "url": row["url"], "page": int(row["page"]),
            "titleDisplay": display, "titleTruncated": truncated,
            "titles": names[:-1] if truncated else names, "year": row["year"],
            "chipsets": chipsets, "licences": licences, "released": True,
            "formatReview": cd_edition,
        }
    if not games:
        raise ValueError("No released commercial OCS, ECS or AGA games in Hall of Light stock")
    return games, len(seen)


def read_reviewed_links(path):
    links = {}
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != ["mame_work", "hol_slug"]:
            raise ValueError(f"Unexpected Hall of Light link columns in {path.name}")
        for row in reader:
            mame = row["mame_work"]
            if mame in links:
                raise ValueError(f"Duplicate Hall of Light mapping for {mame}")
            links[mame] = row["hol_slug"]
    return links


def title_index(games):
    index = defaultdict(set)
    for slug, game in games.items():
        if game["formatReview"]:
            continue
        # Slugs can be historic names. For an intact display title prefer the
        # actual list of aliases, even when the URL names a different game.
        names = list(game["titles"])
        if game["titleTruncated"]:
            names.append(slug)
        for name in names:
            if key := _title(name):
                index[key].add(slug)
    return index


def year_matches(game, year):
    years = game["year"].split("-")
    return bool(years[0] and len(year) == 4 and year.isdecimal() and years[0] <= year <= years[-1])


def resolve_works(works, games, index, links):
    """Key regional releases by HOL game, keeping unresolved identities available for review."""
    resolved = defaultdict(list)
    unused = set(links)
    for identity, editions in works.items():
        source_id = "/".join(identity)
        if source_id in links:
            unused.remove(source_id)
            slug = links[source_id]
            if slug not in games or games[slug]["formatReview"]:
                raise ValueError(f"Invalid reviewed Hall of Light link for {source_id}: {slug}")
            method = "reviewed"
        else:
            names = {name for row in editions for name in (row["title"], *row["alternateTitles"])}
            candidates = {slug for name in names for slug in index.get(_title(name), ())}
            compatible = {slug for slug in candidates if any(
                row["chipset"] in games[slug]["chipsets"] and year_matches(games[slug], row["year"])
                for row in editions
            )}
            if len(compatible) != 1:
                for edition in editions:
                    edition["candidateSlugs"] = sorted(candidates)
                    edition["reason"] = ("Multiple matching games" if compatible else
                                         "Check year or chipset" if candidates else "No matching title")
                resolved[identity].extend(editions)
                continue
            slug, = compatible
            method = "title-year-chipset"
        for edition in editions:
            edition["holMatch"] = method
            if method == "reviewed":
                edition["reviewedWork"] = source_id
        resolved[("hall-of-light", slug)].extend(editions)
    if unused:
        raise ValueError(f"Unknown MAME works in Hall of Light mappings: {sorted(unused)}")
    return resolved


def regional_gaps(records, games, index, works, known_disks):
    """Choose one explicit floppy reference per missing market, preferring IPF."""
    known = {(key[1], region) for key, rows in works.items() if key[0] == "hall-of-light"
             for row in rows for region in row["regions"]}
    selected = {}
    for number, row in enumerate(records, 1):
        market = row.get("region")
        filename = row.get("rom_name", "")
        digest = row.get("sha1")
        if (not market or market in {"World", "Unknown"} or not filename.lower().endswith((".ipf", ".adf"))
                or not isinstance(digest, bytes) or digest.hex() in known_disks):
            continue
        # Ignore modified dumps, later disks and non-retail labels. A language,
        # machine model or video standard alone cannot establish a territory.
        name = row.get("name", "")
        title, separator, _ = name.partition(f" ({market})")
        if (not separator or "[" in filename or "[" in name or OTHER_FORMATS.search(filename)
                or NON_RETAIL.search(filename) or re.search(r"\(Disk (?!0?1\b|A\b)", filename, re.IGNORECASE)):
            continue
        title = re.sub(r" \((?:AGA|ECS|OCS|OCS-AGA)\)$", "", title)
        title = re.sub(r" v\d[\w.]*$", "", title)
        models = set(re.findall(r"\b(?:OCS|ECS|AGA)\b", name))
        year = str(row.get("releaseyear", ""))
        matches = {slug for slug in index.get(_title(title), ()) if year_matches(games[slug], year)
                   and (not models or models.intersection(games[slug]["chipsets"]))}
        if len(matches) != 1:
            continue
        slug, = matches
        region = {"USA": "United States", "Czech Republic": "Czechia"}.get(market, market)
        key = slug, region
        rank = (not filename.lower().endswith(".ipf"), len(filename), filename)
        if key in known or (key in selected and selected[key][0] <= rank):
            continue
        selected[key] = rank, {
            "source": "libretro-amiga", "record": str(number), "sourceTitle": name,
            "title": title, "year": year, "chipset": next(iter(models)) if len(models) == 1 else None,
            "regions": [region], "regionEvidenceOnly": True, "holMatch": "title-year-region",
            "publisher": "", "cloneOf": None, "distribution": None, "alternateTitles": [], "qualifiers": [],
        }
    for (slug, _), (_, edition) in sorted(selected.items()):
        yield slug, edition


def attach_stock(roster, games):
    """Represent every eligible game once, including those still missing a region."""
    for game in games.values():
        game["regions"] = []
        game["softwareKeys"] = []
    checks = Counter()
    for row in roster["software"]:
        game = games[row["hallOfLightSlug"]]
        game["regions"].append(row["region"])
        game["softwareKeys"].append(row["key"])
        row["hallOfLightUrl"] = game["url"]
        # A reviewed identity can be sound even when the regional source
        # disagrees about the date or the minimum chipset. Preserve both.
        fields = []
        if not game["year"] or not row["year"].isdecimal():
            fields.append("incompleteYear")
        elif not year_matches(game, row["year"]):
            fields.append("yearOutsideRange")
        if any(e["chipset"] and e["chipset"] not in game["chipsets"] for e in row["editions"]):
            fields.append("chipsetMismatch")
        if fields:
            row["sourceChecks"] = fields
            checks.update(fields)
    statuses = Counter()
    for game in games.values():
        if game["formatReview"]:
            status = "formatReview"
        elif not game["regions"]:
            status = "needsRegion"
        else:
            status = "regionalized"
        game["status"] = status
        statuses[status] += 1
    roster["summary"]["hallOfLight"] = {
        "games": len(games), "regionalized": statuses["regionalized"], "needsRegion": statuses["needsRegion"],
        "formatReview": statuses["formatReview"],
        "truncatedTitles": sum(game["titleTruncated"] for game in games.values()),
        "mixedLicences": sum(len(game["licences"]) > 1 for game in games.values()),
        "libretroRegions": sum(row["editions"][0].get("regionEvidenceOnly", False) for row in roster["software"]),
        "sourceChecks": dict(sorted(checks.items())),
        "chipsets": {chip: sum(chip in game["chipsets"] for game in games.values()) for chip in CHIPSETS},
    }
    roster["hallOfLight"] = {"target": COMMERCIAL, "source": "hol-stock", "liveSiteVerified": False,
                             "games": list(games.values())}


def add_box_leads(roster, games, path):
    """Keep matching front/back labels as review leads, outside the software totals."""
    index = title_index(games)
    candidates = defaultdict(list)
    sides = defaultdict(lambda: defaultdict(set))
    try:
        with ZipFile(path) as archive, archive.open("Metadata.xml") as stream:
            for _, kind, fields, _ in records(stream):
                record = fields.get("DatabaseID", "")
                if not record.isdecimal():
                    continue
                if kind == "GameImage" and fields.get("Type") in {"Box - Front", "Box - Back"}:
                    region = fields.get("Region", "")
                    if region and region not in {"World", "Unknown"}:
                        sides[record][region].add(fields["Type"])
                elif (kind == "Game" and fields.get("Platform") == "Commodore Amiga"
                      and fields.get("ReleaseType") == "Released"):
                    name = fields.get("Name", "")
                    slugs = index.get(_title(name), ())
                    if len(slugs) != 1 or OTHER_FORMATS.search(name):
                        continue
                    slug, = slugs
                    year = fields.get("ReleaseYear") or fields.get("ReleaseDate", "")[:4]
                    if games[slug]["status"] == "needsRegion" and year_matches(games[slug], year):
                        candidates[slug].append((record, name, year))
    except (BadZipFile, KeyError, ElementTree.ParseError) as error:
        raise ValueError(f"Invalid LaunchBox metadata archive: {path}") from error
    count = 0
    for slug, matches in candidates.items():
        if len(matches) != 1:
            continue
        (record, name, year), = matches
        labels = sorted(label for label, kinds in sides[record].items() if len(kinds) == 2)
        if labels:
            games[slug]["boxReview"] = {"url": LAUNCHBOX_GAME + record, "title": name,
                                        "year": year, "labels": labels}
            count += 1
    roster["summary"]["hallOfLight"]["boxReview"] = count
    roster["sources"].append({"id": "launchbox", "url": SOURCE_URL, "file": path.name, "sha256": sha256_file(path)})


def disk_set(files):
    """Match complete floppy sets, preserving duplicate disks and ignoring filenames."""
    if not files or not all(item.get("sha1") and item.get("size") and
                            item.get("name", "").lower().endswith((".ipf", ".adf")) for item in files):
        return None
    return tuple(sorted((item["sha1"].lower(), int(item["size"])) for item in files))


def _openretro_ids(records):
    matches = defaultdict(set)
    for variant in records.values():
        parent_id = variant.get("parent_uuid")
        parent = records.get(parent_id, {})
        if (variant.get("platform") != "Amiga" or parent.get("platform") != "Amiga"
                or parent.get("publish") != "1" or variant.get("publish") == "0"
                or OTHER_FORMATS.search(variant.get("variant_name", ""))):
            continue
        match = LEGACY_ID.fullmatch(parent.get("hol_url", ""))
        if match and variant.get("file_list") and (key := disk_set(json.loads(variant["file_list"]))):
            matches[key].add((match[1], parent_id, parent.get("game_name", "")))
    return {key: next(iter(hits)) for key, hits in matches.items() if len(hits) == 1}


def read_openretro(directory):
    snapshot = directory / "openretro-amiga.json.gz"
    if not snapshot.is_file():
        return {}, []
    with gzip.open(snapshot, "rb") as stream:
        content = stream.read()
    return _openretro_ids(json.loads(content)), [{
        "id": "openretro-amiga", "url": "https://openretro.org/api/sync",
        "sha256Uncompressed": sha256(content).hexdigest(),
    }]
