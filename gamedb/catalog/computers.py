"""Prepare regional computer software rosters."""

import json
import re
from collections import Counter, defaultdict
from hashlib import sha256
from xml.etree import ElementTree

from gamedb.config import PROJECT_ROOT
from gamedb.launchbox.matching import title_key
from gamedb.rdb.importer import sha256_file
from gamedb.rdb.reader import RdbReader

from . import hall_of_light as hol
from .atarimania import (
    LOCAL_TITLES,
    detailed_st_works,
    join_local_titles,
    read_st_listings,
    st_works,
)
from .cartridges import LIBRETRO_DB
from .computer_platforms import ROSTER
from .references import MAME, MAME_RAW, read_index
from .retail import COMPUTER_CATALOGS, write_report
from .retail_source import known_credit

COMPUTER_PLATFORMS = tuple(COMPUTER_CATALOGS)
AMIGA_SOURCES = (("amigaocs_flop", "OCS"), ("amigaecs_flop", "ECS"), ("amigaaga_flop", "AGA"))
SOURCE_DIRECTORY = PROJECT_ROOT / "data/media/cache/computer-retail"
WORK_ALIASES = PROJECT_ROOT / "reference/computer_software_aliases.json"
HOL_STOCK = PROJECT_ROOT / "reference/hol_stock.csv"
HOL_LINKS = PROJECT_ROOT / "reference/amiga_hol_links.csv"
AMIGA_RDB = PROJECT_ROOT / "data/rdb/Commodore - Amiga.rdb"
REGIONS = {
    "europe": "Europe", "usa": "United States", "germany": "Germany",
    "france": "France", "italy": "Italy", "spain": "Spain",
    "denmark": "Denmark", "fin": "Finland", "sweden": "Sweden",
}
NON_RELEASES = {
    "cracked", "demo", "freeware", "hack", "preview", "prototype",
    "public domain", "shareware", "trainer", "unreleased",
}
EDITION_SUFFIX = re.compile(r"\s+\(([^()]*)\)$")
EXACT_YEAR = re.compile(r"\d{4}")
DISTRIBUTION = re.compile(r"(retail|budget|promo|coverdisk), (standalone|addon)", re.IGNORECASE)


def _key(platform, *parts):
    value = "\0".join(("gamedb:computer", platform, *parts))
    return sha256(value.encode()).hexdigest()[:32]


def _read_editions(name, chipset, source, hol_ids, known_disks):
    if chipset not in {model for _, model in AMIGA_SOURCES}:
        raise ValueError(f"Unsupported Amiga chipset: {chipset}")
    parser = ElementTree.XMLParser(target=ElementTree.TreeBuilder(insert_comments=True))
    try:
        catalog = ElementTree.fromstring(source.content, parser=parser)
    except ElementTree.ParseError as error:
        raise ValueError(f"Invalid computer software list {name}: {error}") from error
    if catalog.tag != "softwarelist" or catalog.get("name") != name:
        raise ValueError(f"Expected MAME software list {name}")

    editions = {}
    for row in catalog.findall("software"):
        record = row.get("name")
        description = row.findtext("description", "").strip()
        if not record or record in editions or not description:
            raise ValueError(f"Missing or duplicate MAME software record in {name}: {record!r}")

        suffix = EDITION_SUFFIX.search(description)
        qualifiers = [part.strip() for part in suffix[1].split(",")] if suffix else []
        regions = [REGIONS[part.casefold()] for part in qualifiers if part.casefold() in REGIONS]
        qualifiers = [part for part in qualifiers if part.casefold() not in REGIONS]
        distribution = next((comment for node in row if node.tag is ElementTree.Comment
                             if (comment := DISTRIBUTION.fullmatch(node.text.strip()))), None)
        publisher = row.findtext("publisher", "").strip()
        titles = [item.get("value", "") for item in row.findall("info") if item.get("name") == "alt_title"]
        editions[record] = {
            "source": name, "record": record, "cloneOf": row.get("cloneof"),
            "title": description[:suffix.start()] if suffix else description,
            "regions": list(dict.fromkeys(regions)), "qualifiers": qualifiers,
            "year": row.findtext("year", "").strip(),
            "publisher": publisher if known_credit(publisher.strip("<>")) else "",
            "chipset": chipset, "distribution": distribution[1].lower() if distribution else None,
            "addon": bool(distribution and distribution[2].lower() == "addon"),
            "alternateTitles": [title for title in titles if title],
        }
        disks = [item.attrib for item in row.findall("part/dataarea/rom")]
        known_disks.update(item["sha1"].lower() for item in disks if item.get("sha1"))
        if hol_ids and (match := hol_ids.get(hol.disk_set(disks))):
            hol_id, parent, title = match
            editions[record]["hallOfLight"] = {
                "url": f"{hol.SITE}/{hol_id}", "openRetroTitle": title,
                "via": f"https://openretro.org/game/{parent}/edit",
            }
    if not editions:
        raise ValueError(f"Empty MAME software list {name}")
    return editions


def _parent(editions, record):
    seen = set()
    while record in editions and record not in seen:
        seen.add(record)
        parent = editions[record]["cloneOf"]
        if parent is None:
            return record
        record = parent
    raise ValueError(f"Unknown or cyclic parent in MAME software list: {record}")


def _works(sources, aliases, separate, hol_ids, known_disks):
    """Use MAME parent links and corroborated names across Amiga chipset lists."""
    roots = {}
    editions_by_root = defaultdict(list)
    remaining = set(separate)
    for name, chipset, source in sources:
        editions = _read_editions(name, chipset, source, hol_ids, known_disks)
        parents = {record: _parent(editions, record) for record in editions}
        # MAME also uses cloneof for distinct expansions. Keep their regional
        # editions and reissues together, separate from the base software.
        expansions = {}
        for record, edition in editions.items():
            parent = parents[record]
            title = title_key(edition["title"])
            split = f"{name}/{record}" in separate
            if split:
                if parent == record:
                    raise ValueError(f"Expected a MAME clone in separate works: {name}/{record}")
                remaining.remove(f"{name}/{record}")
            if title != title_key(editions[parent]["title"]) and (edition["addon"] or split):
                expansions.setdefault((parent, title), record)
            elif split:
                parents[record] = record
        for record, edition in editions.items():
            parent = parents[record]
            identity = (name, expansions.get((parent, title_key(edition["title"])), parent))
            roots[identity] = editions[identity[1]]
            editions_by_root[identity].append(edition)
    if remaining:
        raise ValueError(f"Missing MAME clones in separate works: {sorted(remaining)}")

    by_credit = defaultdict(list)
    for identity, root in roots.items():
        if root["publisher"] and EXACT_YEAR.fullmatch(root["year"]):
            claim = (title_key(root["title"]), title_key(root["publisher"]), root["year"])
            by_credit[claim].append(identity)

    canonical = {}
    for identities in by_credit.values():
        if len(identities) == len({name for name, _ in identities}):
            for identity in identities:
                canonical[identity] = identities[0]

    reviewed = {}
    for alias in aliases:
        original, target = (tuple(alias[field].split("/")) for field in ("from", "to"))
        if original not in roots or target not in roots:
            raise ValueError(f"Unknown MAME root in computer software alias: {alias}")
        source_work = canonical.get(original, original)
        target_work = canonical.get(target, target)
        if source_work != target_work:
            if source_work in reviewed:
                raise ValueError(f"Repeated computer software alias: {alias}")
            reviewed[source_work] = target_work
    if reviewed.keys() & reviewed.values():
        raise ValueError("Computer software aliases must point directly to their canonical work")

    works = defaultdict(list)
    for identity, editions in editions_by_root.items():
        work = canonical.get(identity, identity)
        works[reviewed.get(work, work)].extend(editions)
    return works


def _regional_record(platform, identity, region, editions):
    preferred = min(editions, key=lambda row: (
        row["distribution"] == "budget" or "Budget" in row["qualifiers"],
        not EXACT_YEAR.fullmatch(row["year"]), (row["source"], row["record"]) != identity,
        row["cloneOf"] is not None, row["year"], row["record"],
    ))
    titles = {title for row in editions for title in (row["title"], *row["alternateTitles"])}
    return {
        "key": _key(platform, *identity, region),
        "workKey": _key(platform, *identity),
        **({"hallOfLightSlug": identity[1]} if identity[0] == "hall-of-light" else {}),
        "title": preferred["title"], "region": region,
        "publisher": preferred["publisher"], "year": preferred["year"],
        "aliases": sorted(titles - {preferred["title"]}, key=lambda title: (title.casefold(), title)),
        "editions": editions,
    }


def _roster(platform, sources, works, *, aliases=(), identity_review=(), excluded=(),
            stock=None, links=None, records=(), known_disks=()):
    software, region_review, release_review = [], [], []
    excluded = list(excluded)
    identity_review = list(identity_review)
    eligible = defaultdict(list)
    for identity, editions in works.items():
        for edition in editions:
            if platform == "amiga" and hol.OTHER_FORMATS.search(" ".join([edition["title"], *edition["qualifiers"]])):
                excluded.append({**edition, "reason": "Outside the Amiga floppy catalog"})
            elif (edition["distribution"] in {"promo", "coverdisk"}
                    or NON_RELEASES.intersection(value.casefold() for value in edition["qualifiers"])):
                excluded.append({**edition, "reason": "Non-retail edition or unreleased software"})
            elif platform == "amiga" and edition["distribution"] not in {"retail", "budget"}:
                release_review.append({"workKey": _key(platform, *identity), **edition})
            elif not edition["regions"]:
                region_review.append({"workKey": _key(platform, *identity), **edition})
            else:
                eligible[identity].append(edition)

    if stock is not None:
        index = hol.title_index(stock)
        eligible = hol.resolve_works(eligible, stock, index, links or {})
        for slug, edition in hol.regional_gaps(records, stock, index, eligible, known_disks):
            eligible[("hall-of-light", slug)].append(edition)
    for identity, editions in eligible.items():
        if stock is not None and identity[0] != "hall-of-light":
            identity_review.extend({"workKey": _key(platform, *identity), **row} for row in editions)
            continue
        by_region = defaultdict(list)
        for edition in editions:
            for region in edition["regions"]:
                by_region[region].append(edition)
        software.extend(_regional_record(platform, identity, region, items) for region, items in by_region.items())
    software.sort(key=lambda row: (row["title"].casefold(), row["region"], row["key"]))

    return {
        "platform": platform,
        "sources": sources,
        "workAliases": list(aliases),
        "summary": {
            "works": len({row["workKey"] for row in software}),
            "software": len(software),
            "regions": dict(sorted(Counter(row["region"] for row in software).items())),
            "regionReview": len(region_review),
            "releaseReview": len(release_review),
            "identityReview": len(identity_review),
            "excluded": len(excluded),
        },
        "software": software,
        "regionReview": region_review,
        "releaseReview": release_review,
        "identityReview": identity_review,
        "excluded": excluded,
    }


def regional_roster(platform, sources, *, aliases=(), separate=(), hol_ids=None, stock=None, links=None, rdb=None):
    sources = tuple(sources)
    evidence = [
        {"id": name, "url": f"{MAME}{name}.xml", "sha256": source.digest, "license": "CC0-1.0"}
        for name, _, source in sources
    ]
    records = ()
    if rdb is not None and rdb.is_file():
        records = RdbReader(rdb).records()
        evidence.append({"id": "libretro-amiga", "url": LIBRETRO_DB, "file": rdb.name, "sha256": sha256_file(rdb)})
    known_disks = set()
    works = _works(sources, aliases, separate, hol_ids, known_disks)
    roster = _roster(platform, evidence, works, aliases=aliases, stock=stock, links=links,
                     records=records, known_disks=known_disks)
    roster["separateWorks"] = dict(separate)
    if stock is not None:
        for slug, game in stock.items():
            game["workKey"] = _key(platform, "hall-of-light", slug)
        hol.attach_stock(roster, stock)
    return roster


def refine_st_roster(roster, pages):
    """Replace provisional listing groups only when every edition can be checked."""
    rows = {e["record"]: e for row in roster["software"] for e in row["editions"]}
    held = []
    for row in roster.get("regionReview", ()):
        rows[row["record"]] = {k: v for k, v in row.items() if k != "workKey"}
    for row in roster.get("identityReview", ()):
        record = row["record"]
        if record not in pages:
            return roster
        if any(record in pages.get(peer, {}).get("otherVersions", ())
               for peer in pages[record].get("otherVersions", ()) if peer in rows):
            rows[record] = {k: v for k, v in row.items() if k != "candidateRecords"}
        else:
            held.append(row)
    if not rows or rows.keys() - pages.keys():
        return roster
    works = detailed_st_works(rows, pages)
    aliases = join_local_titles(works, pages)
    result = _roster("atarist", roster["sources"], works, aliases=aliases, identity_review=held,
                     excluded=roster["excluded"])
    names = {_key("atarist", "atarimania-st", a["anchor"]): a["title"] for a in aliases}
    for row in result["software"]:
        if row["workKey"] in names:
            row["workTitle"] = names[row["workKey"]]
    result["editionGrouping"] = "atarimania-detail-pages"
    return result


def _cached_st_roster(roster, cache):
    from .computer_cache import page_path, page_targets
    from .computer_metadata import read_details

    targets = list(page_targets(roster))
    if not all(page_path(cache, "atarist", key).is_file() for key, _ in targets):
        return roster
    pages = {key: read_details(cache, "atarist", key, url) for key, url in targets}
    return refine_st_roster(roster, pages)


def prepare_computer(platform, report, *, sources=None, launchbox=None):
    directory = sources or SOURCE_DIRECTORY
    if platform in {*ROSTER, "pc98", "atari8", "c64", "x1", "x68000"}:
        from .computer_releases import prepare_collection
        return prepare_collection(platform, report, directory, launchbox)
    inputs = [HOL_STOCK, HOL_LINKS, WORK_ALIASES, LOCAL_TITLES, AMIGA_RDB,
              *(directory / f"{name}.xml" for name, _ in AMIGA_SOURCES),
              directory / AMIGA_RDB.name, directory / "openretro-amiga.json.gz"]
    if launchbox is not None:
        if platform != "amiga":
            raise ValueError("LaunchBox box label review applies to Amiga only")
        inputs.append(launchbox)
    if report.resolve() in {path.resolve() for path in inputs}:
        raise ValueError("The computer report must be separate from its sources")
    if platform == "atarist":
        rows, evidence = read_st_listings(directory / "atarimania-st")
        works, identity_review, excluded = st_works(rows)
        roster = _roster(platform, evidence, works, identity_review=identity_review, excluded=excluded)
        roster = _cached_st_roster(roster, directory / "details")
    elif platform == "amiga":
        stock, source = hol.read_stock(HOL_STOCK)
        links = hol.read_reviewed_links(HOL_LINKS)
        indexes = [
            (name, chipset, read_index(directory / f"{name}.xml", f"{MAME_RAW}{name}.xml"))
            for name, chipset in AMIGA_SOURCES
        ]
        reviews = json.loads(WORK_ALIASES.read_text(encoding="utf-8"))[platform]
        hol_ids, evidence = hol.read_openretro(directory)
        rdb = directory / AMIGA_RDB.name if sources else AMIGA_RDB
        roster = regional_roster(platform, indexes, aliases=reviews["aliases"],
                                 separate=reviews["separate"], hol_ids=hol_ids, stock=stock, links=links, rdb=rdb)
        roster["sources"].insert(0, source)
        roster["sources"].extend(evidence)
        if launchbox is not None:
            hol.add_box_leads(roster, stock, launchbox)
    else:
        raise ValueError(f"Unknown computer platform: {platform}")
    write_report(report, roster)
    return roster["summary"]
