"""Resolve verified ST archives to a single existing Atarimania regional release."""

import csv
import json
import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass, replace
from hashlib import sha256

from gamedb.config import PROJECT_ROOT

from .computer_disks import (
    ST_EXTRA_FOLDERS,
    ST_MENU_FOLDER,
    attach_sets,
    disk_summary,
    note_partial,
    packages,
    tosec_default_language,
    variant,
    verified_archives,
)
from .computer_disks import ST_FOLDERS as FOLDERS
from .computer_titles import name_key

ALIASES = PROJECT_ROOT / "reference/atarist_disk_titles.csv"
REVIEWS = PROJECT_ROOT / "reference/atarist_disk_editions.csv"
HATARI = PROJECT_ROOT / "reference/atarist_hatari.csv"
REPACKS = PROJECT_ROOT / "reference/atarist_repacked.csv"
LAYOUTS = PROJECT_ROOT / "reference/atarist_disk_layouts.csv"
CREDITS = PROJECT_ROOT / "reference/atarist_disk_credits.csv"
DATES = PROJECT_ROOT / "reference/atarist_disk_dates.csv"
MENUS = PROJECT_ROOT / "reference/atarist_menu_disks.csv"
INDEXED_MENUS = PROJECT_ROOT / "reference/atarist_indexed_menus.csv"
# This purported one-disk edition of Zak contains only 16 of 59 room files.
INCOMPLETE = {"5f9375a0c5ca7151086f401236413eb94488ab7f"}
PUBLISHERS = {
    "ere": "ereinformatique", "gremlin": "gremlingraphics", "sierra": "sierraonline",
    "ssi": "strategicsimulations", "cvs": "coktelvision", "core": "coredesign",
    "origin": "originsystems", "atari": "ataricorporation", "mastertronics": "mastertronic",
    "asl": "audiogenic", "audiogenicsoftwareltdasl": "audiogenic",
    "7screen": "screen7", "alternativ": "alternative", "accrosoft": "accrosoftedition",
    "ccd": "creativecomputerdesignccd", "ccs": "casescomputersimulations",
    "cinemaware": "cinemawarecorporation", "cobra": "cobrasoft", "english": "englishsoftwarecompany",
    "donglewareverlagsgmbh": "dongleware", "oxford": "oxfordsoftworks",
    "starsoftlabs": "starsoftdevelopmentlaboratories", "threesixty": "threesixtypacific",
    "hitec": "hitecpremier", "artwork": "artworx",
    "crlgroup": "crl", "theedge": "edge", "agc": "ariolasoft",
    "ariolasoftgermany": "ariolasoft", "arcadia": "arcadiasystems", "level9": "level9computing",
    "interstelcorp": "interstelcorporation", "turcanresearchsystems": "turcanresearch",
    "logicielsdenface": "logicielsdenfaceles", "1632editions": "1632edition", "millenium": "millennium",
    "bethasdasoftworks": "bethesdasoftworks", "simonandshuster": "simonandschuster",
    "internationalsoftwarekoeln": "internationalsoftwarekoln", "starsoft": "starsoftdevelopmentlaboratories",
    "fil": "franceimagelogicielfil", "lucasarts": "lucasfilm", "max": "maxdesign",
    "waltdisneycomputer": "disney",
}


def _title(value):
    # Keep numerals, '+' and subtitles. No substring or fuzzy title guesses.
    key = name_key(value.replace("&", "and"))
    return "".join(c for c in unicodedata.normalize("NFKD", key) if not unicodedata.combining(c))


def _publisher(value):
    key = _title(re.sub(r"\s*\((?:UK|USA|The)\)$", "", value))
    key = re.sub(r"(?:software|games|entertainment|inc|ltd|uk)+$", "", key) or key
    return PUBLISHERS.get(key, key)


def _aliases():
    result = {}
    with ALIASES.open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            source, target = _title(row["disk_title"]), _title(row["catalog_title"])
            if source in result and result[source] != target:
                raise ValueError(f"Conflicting Atari ST disk title {source}")
            result[source] = target
    return result


def _reviewed_sets(path):
    result = {}
    with path.open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            hashes = tuple(row["ordered_sha1"].split())
            if (not hashes or hashes in result or not row["record"] or not row["evidence"]
                    or not all(re.fullmatch("[a-f0-9]{40}", h) for h in hashes)):
                raise ValueError(f"Invalid reviewed Atari ST set in {path.name}")
            result[hashes] = row
    return result


def _reviews():
    return {hashes: row["record"] for hashes, row in _reviewed_sets(REVIEWS).items()}


def _repacks():
    result = {}
    with REPACKS.open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            digest = row["sha1"]
            if (not re.fullmatch("[a-f0-9]{40}", digest) or digest in result or row["sides"] != "2"
                    or not 8 <= int(row["sectors_per_track"]) <= 11 or int(row["used_side_two"]) <= 0):
                raise ValueError("Invalid ST repack evidence")
            result[digest] = row
    return result


@dataclass(frozen=True)
class Edition:
    game: str
    release: str
    market: str
    publisher: str
    distributors: frozenset
    year: str
    languages: frozenset
    disks: int | None
    version: str
    record: str
    credits: frozenset
    single_sided: bool
    default_market: bool = False


def _index(report):
    index = defaultdict(list)
    for game in report["software"]:
        for release in game["releases"]:
            for record in release["recordIds"]:
                page = report["records"][record]
                fields = page["fields"]
                def first(k, fields=fields):
                    return next(iter(fields.get(k, ())), "")

                count = re.match(r"^(\d+)\b", first("Number of Disks"))
                credits = frozenset(_publisher(v.split(" [")[0])
                                    for field in ("Developer", "Licensed from", "Game design")
                                    for v in fields.get(field, ()))
                edition = Edition(game["key"], release["key"], release["region"], _publisher(first("Publisher")),
                                  frozenset(map(_publisher, fields.get("Distributor", ()))),
                                  first("Year"), frozenset(fields.get("Software", ())),
                                  int(count[1]) if count else None, first("Version").lower().lstrip("v"), record,
                                  credits, "Single Sided" in first("Number of Disks"))
                # The record's own title matters for translated editions.
                index[_title(page["title"])].append(edition)
    return index


def _ipf_order(members):
    # No-Intro stores all disks of an edition together. Some have only role names.
    def key(member):
        name = member["member"]
        if m := re.search(r"\((?:Disk|Reel) (\d+|[A-Z])(?:\)| - | von )", name):
            return 1, int(m[1]) if m[1].isdigit() else ord(m[1]) - 64
        if re.search(r"\((?:startup|boot|install|program|game) disk\b", name, re.IGNORECASE):
            return 0, name
        return (0 if name[:-4] == member["archive"][:-4] else 2), name
    parts = [n for k, n in map(key, members) if k == 1]
    if sorted(parts) != list(range(1, len(parts) + 1)):
        raise ValueError("non-contiguous IPF disks")
    return sorted(members, key=key)


def _packages(rows, held, sources):
    for image, position, members in packages("atarist", rows, held, sources=sources):
        try:
            if image.fmt == "IPF":
                members = _ipf_order(members)
            for i, member in enumerate(members, position):
                yield image, i, member
        except ValueError as exc:
            held.append({"format": image.fmt, "archive": members[0]["archive"], "reason": str(exc)})


def _resolve(image, index, aliases, reviewed_record):
    key = _title(image.title)
    candidates = index.get(aliases.get(key, key), [])
    if not candidates:
        return [], "title"
    if image.market:
        candidates = [e for e in candidates if e.market == image.market]
        if not candidates:
            return [], "market"
    if image.fmt == "IPF":
        # A few No-Intro sets explicitly name the publisher to distinguish
        # homonyms such as the two European releases of Elf.
        credits = {_publisher(n) for n in image.notes} - {""}
        candidates = [e for e in candidates if e.publisher in credits] or candidates
    else:
        companies = {_publisher(p) for p in image.publisher.split(" - ")} - {""}
        # TOSEC sometimes credits the distributor, e.g. ERE on Captain Blood.
        # Require it to be listed on the same edition, never infer a global alias.
        credited = ([e for e in candidates if e.publisher in companies]
                    or [e for e in candidates if e.distributors & companies])
        # TOSEC also credits a studio (Probe for 1943), licensor or the
        # original game designer (Irem for R-Type II).
        # Check that credit on the actual dated edition.
        candidates = credited or [e for e in candidates if e.credits & companies and image.year and e.year.isdigit()]
        if not candidates:
            return [], "publisher"
    if reviewed_record:
        candidates = [e for e in candidates if e.record == reviewed_record]
        if not candidates:
            return [], "reviewed edition changed"
    if image.year:
        candidates = [e for e in candidates if not e.year.isdigit() or abs(int(image.year) - int(e.year)) <= 1]
        if not candidates:
            return [], "year"
    if image.languages or image.language_count:
        languages = set(image.languages)
        count = image.language_count or len(languages)
        matching = [e for e in candidates if (languages == e.languages if languages else len(e.languages) == count)]
        candidates = matching or [e for e in candidates if not e.languages or (
            languages and languages.issubset(e.languages))]
        if not candidates:
            return [], "language"
    if image.version:
        version = image.version.lower().lstrip("v").split()[0]
        matching = [e for e in candidates if e.version == version]
        # The catalogue groups revisions of one regional product. Keep the
        # actual IPF revision even if only an older revision is documented.
        if matching or image.fmt != "IPF" or len({e.release for e in candidates}) != 1:
            candidates = matching or [e for e in candidates if not e.version[:1].isdigit()]
        if not candidates:
            return [], "version"
    # A missing disk cannot break a tie between regions. Resolve the release first.
    if image.year and len({e.release for e in candidates}) > 1 and all(e.year.isdigit() for e in candidates):
        candidates = [e for e in candidates if e.year == image.year] or candidates
    candidates = tosec_default_language(image, candidates)
    if (len({e.release for e in candidates}) > 1 and len({e.game for e in candidates}) == 1
            and image.fmt in {"ST", "STX"} and not image.market and not image.language_count
            and image.languages in ((), ("English",)) and not any(f.startswith("tr") for f in image.flags)):
        # Market preference for otherwise equivalent English releases. Never
        # use it to identify a work or override a country, translation or version.
        europe = [replace(e, default_market=True) for e in candidates
                  if e.market == "Europe" and "English" in e.languages]
        if europe:
            candidates = europe
    if len({e.release for e in candidates}) != 1:
        return [], "ambiguous release"
    counts = {e.disks for e in candidates if e.disks}
    repack = image.fmt == "ST" and image.total == 1 and "one disk" in image.notes
    if counts and image.total not in counts and not repack:
        return candidates, "disk count"
    return candidates, ""


def _rank(item):
    # STX works with standard Hatari. IPF is preserved but needs CAPS.
    # An unmarked ST image has no guarantee of authenticity or playability.
    return (item["format"] == "ST" and "protected" in item["notes"],
            "hatari" not in item,
            ("unmarked", "cracked", "modified", "compilation").index(item["variant"]),
            ("STX", "IPF", "ST").index(item["format"]),
            any(f.startswith("a") for f in item["flags"]), bool(item["notes"]),
            item["disks"][0]["archive"].casefold(), item["key"])


def _menu_reviews():
    """Keep the original dump evidence separate from locally boot-tested compilations."""
    with MENUS.open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            if (not re.fullmatch("[a-f0-9]{40}", row["sha1"]) or not re.fullmatch("[a-f0-9]{128}", row["source_sha512"])
                    or not all(row[k].isdigit() for k in ("menu_set", "menu_disk", "content", "commercial_release"))):
                raise ValueError("Invalid ST menu disk evidence")
            yield row, (row["sha1"],)
    with INDEXED_MENUS.open(encoding="utf-8", newline="") as stream:
        seen = set()
        for row in csv.DictReader(stream):
            # Two games may use the very same menu, with different launch instructions.
            hashes = tuple(row["ordered_sha1"].split())
            if (not 1 <= len(hashes) <= 2 or len(set(hashes)) != len(hashes)
                    or not all(re.fullmatch("[a-f0-9]{40}", h) for h in hashes)
                    or not all(row[k].strip() for k in ("release", "record", "catalog_title", "market",
                                                       "menu", "title", "launch", "index", "hatari", "tos", "observed"))
                    or row["machine"] not in ("ST", "STE") or row["release"] in seen):
                raise ValueError("Invalid indexed ST menu evidence")
            seen.add(row["release"])
            yield row, hashes


def _menu_fallbacks(data, rows, index, links, held, matches):
    """Offer one identified menu set only when the game lacks any standalone set."""
    reviews = list(_menu_reviews())
    reviewed = {digest for _, hashes in reviews for digest in hashes}
    sources = {"ST": ("TOSEC", ST_MENU_FOLDER)}
    by_hash = {}
    for _, _, members in verified_archives(rows, sources, held):
        disk, = members
        digest = disk["sha1"]
        if digest in reviewed:
            by_hash[digest] = min(disk, by_hash.get(digest, disk), key=lambda d: d["archive"])
    games = {r["key"]: g for g in data["games"] for r in g["releases"]}
    for row, hashes in reviews:
        release = row["release"]
        game = games.get(release)
        if not game or any(links[r["key"]] for r in game["releases"]):
            continue
        if not all(h in by_hash for h in hashes):
            continue
        members = [by_hash[h] for h in hashes]
        company = _publisher(row["company"])
        editions = [e for e in index.get(_title(row["catalog_title"]), ())
                    if e.release == release and e.record == row["record"] and e.market == row["market"]
                    and e.year == row["year"]]
        menu = {"name": row["menu"], "title": row["title"]}
        if "index" in row:
            # Pin the edition even for a non-English program or an undated title.
            valid = any(e.publisher == company and e.languages == set(filter(None, row["software"].split("|")))
                        and e.version == row["catalog_version"] for e in editions)
            menu.update(index="ST Compile Index", launch=row["launch"])
        else:
            valid = any("English" in e.languages and company in (e.publisher, *e.distributors, *e.credits)
                        for e in editions)
            menu.update(source=int(row["menu_set"]), disk=int(row["menu_disk"]), requirements=row["requirements"])
        if not valid:
            held.append({"format": "ST", "archive": members[0]["archive"], "reason": "menu edition changed"})
            continue
        key = sha256(json.dumps([release, "ST", members], sort_keys=True).encode()).hexdigest()
        item = {
            "key": key, "format": "ST", "collection": "TOSEC", "variant": "compilation",
            "version": row.get("version", ""), "languages": [], "languageCount": 0, "flags": [], "notes": [],
            "menu": menu, "disks": members,
        }
        if "index" in row:
            item["hatari"] = {k: row[k] for k in ("hatari", "machine", "tos", "observed")}
        links[release][key] = item
        matches.append({"key": key, "release": release, "market": row["market"], "records": [row["record"]],
                        "format": "ST", "title": row["catalog_title"], "publisher": row["company"],
                        "archives": [d["archive"] for d in members], "menu": row})


def link_disks(data, report, rows, *, aliases=None, reviews=None, repacks=None, layouts=None):
    """Attach sets only to existing releases. Return a separate private audit."""
    if data["platform"] != "atarist" or report["platform"] != "atarist":
        raise ValueError("Expected the Atari ST catalogue")
    releases = {r["key"]: r for g in data["games"] for r in (*g["releases"], *g.get("addonReleases", ()))}
    if len(releases) != data["summary"]["releases"]:
        raise ValueError("Non-unique ST release keys")
    index = _index(report)
    aliases = _aliases() if aliases is None else aliases
    reviews = _reviews() if reviews is None else reviews
    repacks = _repacks() if repacks is None else repacks
    layouts = _reviewed_sets(LAYOUTS) if layouts is None else layouts
    dates = _reviewed_sets(DATES)
    credits = _reviewed_sets(CREDITS)
    with HATARI.open(encoding="utf-8", newline="") as stream:
        observations = {row["set_key"]: row for row in csv.DictReader(stream)}
    grouped = defaultdict(list)
    held, matches = [], []
    rows = list(rows)
    # Never build a multi-disk set across TOSEC categories.
    for category, sources in {"": FOLDERS, **ST_EXTRA_FOLDERS}.items():
        for image, position, member in _packages(rows, held, sources):
            grouped[category, image].append((position, member))
    links = defaultdict(dict)
    partial = defaultdict(dict)
    for (category, image), parts in grouped.items():
        parts.sort(key=lambda pair: pair[0])
        positions = [p for p, _ in parts]
        hashes = tuple(d["sha1"] for _, d in parts)
        reviewed = reviews.get(hashes)
        # A TOSEC credit can identify the original publisher even on a
        # localized release. Restrict any substitution to a reviewed set.
        credit = credits.get(hashes)
        if credit and not reviewed and image.fmt in {"ST", "STX"}:
            corrected = replace(image, publisher=credit["catalog_publisher"])
            editions, reason = _resolve(corrected, index, aliases, credit["record"])
            if (image.publisher != credit["archive_publisher"] or not image.version or not image.languages
                    or not editions or editions[0].publisher != _publisher(credit["catalog_publisher"])
                    or editions[0].version != image.version.lower().lstrip("v")
                    or editions[0].languages != set(image.languages)):
                editions, reason = [], "reviewed credit changed"
        else:
            editions, reason = _resolve(image, index, aliases, reviewed)
        date = None
        if (reason == "year" and not reviewed and image.fmt in {"ST", "STX"}
                and (proof := dates.get(hashes)) and image.year == proof["archive_year"]
                and proof["catalog_year"].isdigit()):
            # Some disks carry the original copyright year. Retry only the
            # reviewed edition, retaining all other metadata and layout checks.
            dated = replace(image, year=proof["catalog_year"])
            candidates, issue = _resolve(dated, index, aliases, proof["record"])
            if candidates and candidates[0].year == dated.year:
                editions, reason, date = candidates, issue, proof
        repack = None
        if (reason == "disk count" and image.fmt in {"ST", "STX"} and image.total == len(parts) == 1
                and hashes[0] in repacks):
            eligible = [e for e in editions if e.single_sided and e.disks == 2]
            if eligible:
                editions, reason, repack = eligible, "", repacks[hashes[0]]
        if reason == "disk count" and image.fmt in {"ST", "STX"} and hashes in layouts:
            layout = layouts[hashes]
            eligible = [e for e in editions if e.record == layout["record"] and e.single_sided
                        and e.disks and image.total < e.disks <= 2 * image.total]
            if eligible:
                editions, reason, repack = eligible, "", layout
        if INCOMPLETE.intersection(hashes):
            reason = "known incomplete image"
        if not reason and (positions != list(range(1, image.total + 1)) or len(set(hashes)) != image.total):
            reason = "incomplete" if len(set(positions)) < image.total else "conflicting disks"
        evidence = {"format": image.fmt, "title": image.title, "publisher": image.publisher,
                    "archives": sorted({d["archive"] for _, d in parts})}
        if category:
            evidence["stCategory"] = category
        if credit:
            evidence["creditReview"] = credit
        if editions:
            release = editions[0].release
            evidence.update(release=release, market=releases[release]["market"],
                            records=[e.record for e in editions])
            if editions[0].default_market:
                evidence["marketBasis"] = "English Europe default"
            if date:
                evidence["dateReview"] = date
            if repack:
                evidence["repack"] = repack
        if reason:
            if reason == "incomplete":
                note_partial(partial, release, image, positions)
            held.append(dict(evidence, reason=reason))
            continue
        members = [member for _, member in parts]
        version = image.version
        languages = image.languages
        if editions[0].default_market and all(e.languages == {"English"} for e in editions):
            languages = ("English",)
        if reviewed:
            version = "v" + editions[0].version if editions[0].version[:1].isdigit() else version
            languages = sorted(editions[0].languages)
        key = sha256(json.dumps([release, image.fmt, members], sort_keys=True).encode()).hexdigest()
        item = {"key": key, "format": image.fmt, "collection": FOLDERS[image.fmt][0],
                "variant": variant(image), "version": version, "languages": languages,
                "languageCount": image.language_count, "notes": image.notes, "flags": image.flags, "disks": members}
        if category:
            item["stCategory"] = category
        if repack:
            item["notes"] = (*image.notes, "single-disk repack" if image.total == 1 else "double-sided repack")
        if test := observations.get(key):
            item["hatari"] = {k: test[k] for k in ("hatari", "machine", "tos", "program", "observed")}
        links[release][key] = item
        matches.append(dict(evidence, key=key))
    _menu_fallbacks(data, rows, index, links, held, matches)
    attach_sets(releases, links, partial, _rank)
    for game in data["games"]:
        bases = {r["market"]: r for r in game["releases"] if r.get("diskSets")}
        for addon in game.get("addonReleases", ()):
            base = bases.get(addon["market"])
            if not base:
                continue
            for item in addon.get("diskSets", ()):
                for original in base["diskSets"]:
                    if original.get("menu"):
                        continue
                    if (item["languages"] and original["languages"]
                            and set(item["languages"]).isdisjoint(original["languages"])):
                        continue
                    item["base"] = {"release": base["key"], "set": original["key"], "format": original["format"]}
                    break
    stats = disk_summary(data, releases)
    return {"summary": stats, "matches": matches, "held": held}
