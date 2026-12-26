"""Group the existing arcade software identities by board family and hardware era."""

import csv
import re
from collections import Counter, defaultdict
from dataclasses import dataclass

from sqlalchemy import text

from gamedb.config import PROJECT_ROOT
from gamedb.launchbox.matching import title_key

from . import retail
from .arcade_artwork import add_artwork, archive_gallery
from .software_identity import SOFTWARE_KEY_SQL

GENERATIONS = {
    "8bit": "Early & 8-bit", "16bit": "16-bit 2D", "advanced": "Scaling & late 2D",
    "3d": "Polygon 3D", "modern": "Disc & PC era", "unknown": "Unclassified",
}
MAKERS = {
    "atari": "Atari", "capcom": "Capcom", "cave": "Cave", "dataeast": "Data East",
    "igs": "IGS", "irem": "Irem", "jaleco": "Jaleco", "konami": "Konami",
    "midway": "Midway / Williams", "namco": "Namco", "nintendo": "Nintendo",
    "sega": "Sega", "snk": "SNK", "taito": "Taito", "others": "Others",
    "pinball": "Pinball", "mechanical": "Mechanical", "slots": "Fruit & slot machines",
}
OTHER_MACHINES = ("pinball", "mechanical", "slots")
STORAGE = {
    "gdrom": "GD-ROM", "dvd": "DVD", "hdd": "Hard drive", "harddisk": "Hard drive",
    "cfcard": "CompactFlash", "cflash": "CompactFlash", "cdrom": "CD-ROM", "cdimage": "CD-ROM",
}

# Only board evidence puts a game in the polygon group. A faster CPU alone
# tells us little about the graphics hardware.
CPU_ERAS = {
    "8bit": ("netlist_cpu", "i8080", "ccpu", "pps4", "i4004", "i4040",
             "z80", "z8s180", "m650", "w65c", "r65c", "g65sc", "m6809", "mc6809", "hd63",
             "hd64180", "hd647180", "i8085", "i80c3", "i80c5", "s2650", "rp2a03", "deco222",
             "konami", "h6280", "mc8123", "sega_315_", "tmpz84", "kl5c80", "cdp1802", "ky80",
             "mc68hc11", "st0016", "tc009", "st6228", "upd78", "i803", "i805"),
    "16bit": ("m68000", "m68010", "fd10", "tmp6830", "5a22", "v2", "v3", "i8018", "i8086",
              "i8088", "t11", "tms99", "tms34010", "scc68070", "h83", "h8s", "tmp90"),
    "advanced": ("m68ec020", "m68020", "m68040", "mc683", "mcf52", "v60", "v70", "sh2", "ppc",
                 "cxd85", "cxd86", "r3", "r4", "r5000", "vr4", "arm_cpu", "arm7", "igs027a",
                 "i80960", "i386", "i486", "tms3", "e116", "e132", "se3208"),
    "modern": ("sh7", "pentium", "r5900", "mpc8240", "arm9", "igs036", "mediagx"),
}


@dataclass(frozen=True)
class Board:
    id: str
    maker: str
    generation: str
    label: str


def board_rules(path=PROJECT_ROOT / "reference/arcade_boards.csv"):
    rules = {}
    ids = set()
    with path.open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            board = Board(row["id"], row["maker"], row["generation"], row["label"])
            if board.id in ids or not re.fullmatch("[a-z0-9]+", board.id):
                raise ValueError(f"Duplicate or invalid arcade board ID: {board.id}")
            ids.add(board.id)
            if board.maker not in MAKERS or board.generation not in GENERATIONS:
                raise ValueError(f"Unknown arcade group for {board.id}")
            for field in ("systems", "bios", "drivers"):
                for value in filter(None, row[field].split("|")):
                    if (field, value) in rules:
                        raise ValueError(f"Duplicate arcade {field} match: {value}")
                    rules[field, value] = board
    return rules


def _maker(driver, manufacturer, mechanical):
    directory = driver.partition("/")[0]
    if directory == "pinball":
        return "pinball"
    if directory in {"barcrest", "bfm", "jpm", "maygay", "aristocrat", "igt"} or driver in {
        "acorn/aristmk5", "konami/konendev", "sega/segafruit",
    }:
        return "slots"
    if mechanical:
        return "mechanical"
    if directory in MAKERS:
        return directory
    name = re.sub(r"[^a-z0-9]", "", manufacturer.lower())
    if name.startswith(("williams", "ballymidway")):
        return "midway"
    return next((key for key in MAKERS if name.startswith(key)), "others")


def _generation(cpu, year):
    if cpu in {"m6800", "m6802", "m6803", "m6808"}:
        return "8bit", "cpu"
    for generation, prefixes in CPU_ERAS.items():
        if cpu.startswith(prefixes):
            return generation, "cpu"
    if len(year) >= 4 and year[:4].isdigit():
        date = int(year[:4])
        for start, generation in ((1999, "modern"), (1993, "advanced"), (1987, "16bit"), (1970, "8bit")):
            if date >= start:
                return generation, "year"
    if era := {"197": "8bit", "198": "8bit", "199": "16bit", "200": "modern", "201": "modern"}.get(year[:3]):
        return era, "decade"
    return "unknown", "unknown"


def classify(row, rules):
    driver = row["driver"].removesuffix(".cpp")
    # A BIOS can be more specific than the driver (NAOMI and NAOMI 2, for example).
    for field, value in (("systems", row["system"]), ("bios", row["bios"]), ("drivers", driver)):
        if board := rules.get((field, value)):
            return board, field
    maker = _maker(driver, row["manufacturer"], row["mechanical"])
    if row.get("storage"):
        era, basis = "modern", "disk"
    else:
        era, basis = _generation(row["cpu"], row["year"])
    return Board(f"{maker}-{era}", maker, era, GENERATIONS[era]), basis


# Use the versioned parent, independent of which clone/core currently ranks first.
# Dedicated arcade systems can have ordinary releases with no machine definition.
ROSTER = text(f"""
    SELECT software.id, {SOFTWARE_KEY_SQL} AS key,
           coalesce(machine.definition->>'description', software.display_name) AS title,
           system.manufacturer_name || '/' || system.system_name AS system,
           coalesce(machine.definition->>'manufacturer', system.manufacturer_name) AS manufacturer,
           coalesce(machine.definition->>'sourcefile', '') AS driver,
           coalesce(machine.definition->>'romof', '') AS bios,
           coalesce(machine.definition->>'ismechanical' = 'yes', false) AS mechanical,
           ARRAY(SELECT DISTINCT medium[1] FROM jsonb_array_elements(machine.definition->'disk') AS disk
                 CROSS JOIN LATERAL regexp_matches(lower(disk->>'region'), '({"|".join(STORAGE)})') AS medium
                 ORDER BY 1) AS storage,
           coalesce(jsonb_path_query_first(machine.definition,
               '$.device_ref[*] ? (@.tag == "\\:maincpu").name') #>> '{{}}', '') AS cpu,
           machine.source_key, machine.name AS family,
           coalesce(machine.definition->>'year', (
               SELECT min(left(f.fact_value, 4))
               FROM catalog.software_release sr JOIN catalog.release_fact f ON f.release_id = sr.release_id
               WHERE sr.software_id = software.id AND f.fact_key = 'release_date'
           ), '') AS year,
           ARRAY(SELECT fact_value FROM catalog.software_fact
                 WHERE software_id = software.id AND is_selected AND fact_key = 'genre'
                 ORDER BY fact_value) AS genres,
           (SELECT jsonb_object_agg(selected.media_kind, asset.relative_path)
            FROM catalog.software_media selected JOIN catalog.media asset ON asset.id = selected.media_id
            WHERE selected.software_id = software.id) AS media
    FROM catalog.system system
    JOIN catalog.software software ON software.system_id = system.id
    JOIN catalog.title title ON title.id = software.preferred_title_id
    LEFT JOIN staging.arcade_machine machine ON machine.source_key = software.source_snapshot_key
        AND machine.name = software.source_group_key AND software.identity_basis = 'parent_clone'
    WHERE system.category = 'arcade'
    ORDER BY lower(software.display_name), software.display_name, key
""")


def _archive_url(row):
    return f"/software/{row['id']}-{row['key']}"


def _edition(row, basis):
    media = dict.fromkeys(STORAGE[region] for region in row.get("storage", ()))
    fields = {"Manufacturer": row["manufacturer"], "Archive system": row["system"].replace("/", " · "),
              "Driver": row["driver"], "Main CPU": row["cpu"], "ROM parent": row["bios"],
              "Storage": " / ".join(media)}
    if basis == "mame":
        fields["Hardware reference"] = f"MAME · {row['family']}"
    return {
        "softwareId": row["id"], "title": row["title"],
        "label": " · ".join(filter(None, (row["source_key"], row["family"]))) or fields["Archive system"],
        "grouping": basis,
        "url": _archive_url(row),
        "fields": {k: [v] for k, v in fields.items() if v},
    }


# Include the actual release memberships. A MAME identity can already own
# FBNeo releases, even when there is no separate FBNeo software record.
RELEASES = text("""
    SELECT member.software_id, release.display_title AS title,
           machine.source_key, machine.shortname, machine.family,
           machine.install_signature,
           (SELECT jsonb_object_agg(fact_key, fact_value ORDER BY fact_value)
            FROM catalog.release_fact WHERE release_id = release.id
              AND fact_key IN ('region', 'release_date', 'version', 'revision', 'install_status')) AS facts
    FROM catalog.system system
    JOIN catalog.software software ON software.system_id = system.id
    JOIN catalog.software_release member ON member.software_id = software.id
    JOIN catalog.release release ON release.id = member.release_id
    LEFT JOIN catalog.arcade_release machine ON machine.release_id = release.id
    WHERE system.category = 'arcade'
    ORDER BY machine.shortname, release.id
""")

REGIONS = {
    "JP": "Japan", "US": "USA", "EU": "Europe", "AS": "Asia", "WORLD": "World",
    "UK": "UK", "KR": "Korea", "TW": "Taiwan", "CN": "China", "BR": "Brazil",
}
REGION_LABEL = re.compile(
    r"\b(World|Japan|USA|US|Europe|Euro|Asia|Korea|Taiwan|China|Brazil|Hong Kong|Australia|Export|UK)\b"
)


def _market(title, region):
    if region:
        return REGIONS.get(region, region)
    # DATs sometimes put a date before the market, e.g. (910228 USA).
    for group in re.findall(r"\(([^()]*)\)", title):
        if match := REGION_LABEL.search(group):
            return {"US": "USA", "Euro": "Europe"}.get(match[1], match[1])
    return ""


def _release_index(rows, release_rows):
    """Use MAME's parent for shared sets, retaining the actual archive owner on each link."""
    records = list(release_rows)
    mame = {r["shortname"]: r for r in records if (r["source_key"] or "").startswith("MAME:")}
    software = {r["id"]: r for r in rows}
    releases = defaultdict(list)
    for record in records:
        owner = record["software_id"]
        match = mame.get(record["shortname"])
        if (match and (record["source_key"] or "").startswith("FBNeo:")
                and match["family"] != record["family"]):
            # The DATs disagree on a few families, e.g. After Burner and After Burner II.
            # A reused shortname alone is insufficient evidence to move an archive.
            year = (record["facts"] or {}).get("release_date")
            same = title_key(_name(match["title"])) == title_key(_name(record["title"]))
            versus = (match["family"], record["family"]) == ("kchampvs", "kchamp")
            if year and year == (match["facts"] or {}).get("release_date") and (same or versus):
                owner = match["software_id"]
        releases[owner].append((record, software[record["software_id"]]))
    return releases


def _releases(entries, by_software):
    # Both emulators often describe the same set. Keep their individual
    # names, archive links and installation targets on a single row.
    sets = {}
    ordinary = []
    records = [item for row, _ in entries for item in by_software[row["id"]]]
    # MAME supplies the displayed title, year and parent flag even when the
    # inventory's preferred emulator or input order differs.
    records.sort(key=lambda item: not (item[0]["source_key"] or "").startswith("MAME:"))
    for record, row in records:
        facts = record["facts"] or {}
        name, title = record["shortname"], record["title"]
        market = _market(title, facts.get("region"))
        year = facts.get("release_date", "")[:4]
        source = {"url": _archive_url(row), "label": record["source_key"] or row["system"].split("/")[-1]}
        if name:
            item = sets.setdefault(name, {
                "setName": name, "parent": name == record["family"], "market": market, "year": year,
                "titles": [], "sources": [],
            })
            item["market"] = item["market"] or market
            if facts.get("install_status") == "complete" and record.get("install_signature"):
                source["installSignature"] = record["install_signature"]
        else:
            version = [f"{label} {facts[key]}" for key, label in (("version", "v"), ("revision", "Rev"))
                       if facts.get(key)]
            if version:
                title += " (" + ", ".join(version) + ")"
            item = {"market": market, "year": year, "titles": [], "sources": []}
            ordinary.append(item)
        if item["titles"] and title != item["titles"][0]:
            source["title"] = title
        if title not in item["titles"]:
            item["titles"].append(title)
        item["sources"].append(source)
    return sorted([*sets.values(), *ordinary], key=lambda r: (
        not r.get("parent"), r.get("setName") != entries[0][0]["family"], not r["market"],
        r["market"], r.get("setName", ""), r["titles"][0],
    ))


def _name(title):
    """Keep the original DAT qualifiers on releases and use the work name for browsing."""
    return re.split(r" [(\[]", title, maxsplit=1)[0].strip() or title


def _names(title):
    name = _name(title)
    return {name, *name.split(" / ")}


def _game(board, entries, releases, key):
    # Keep the canonical MAME permalink even when an alternate title sorts first.
    entries.sort(key=lambda entry: (entry[0]["key"] != key, not entry[0]["family"], entry[0]["key"]))
    row, basis = entries[0]
    gallery = archive_gallery(entries, board.maker)
    variants = _releases(entries, releases)
    title = _name(row["title"]) if row["family"] and board.maker not in OTHER_MACHINES else row["title"]
    aliases = {_name(r["title"]) for r, _ in entries}
    aliases.update(_name(t) for release in variants for t in release["titles"])
    return {
        "key": key, "formerKeys": [r["key"] for r, _ in entries[1:]],
        "title": title, "year": row["year"], "manufacturer": row["manufacturer"],
        "board": board.id, "hardware": [board.label], "grouping": basis, "family": row["family"],
        "genres": sorted({genre for r, _ in entries for genre in r["genres"]}),
        "aliases": [{"title": name} for name in sorted(aliases - {title})],
        "releases": variants, "setNames": [r["setName"] for r in variants if "setName" in r],
        "releaseCount": len(variants), "editionCount": len(entries),
        "editions": [_edition(*entry) for entry in entries],
        "cover": gallery[0] if gallery else None, "gallery": gallery,
    }


def _family_index(rows, releases, rules, path=PROJECT_ROOT / "reference/arcade_families.csv"):
    """Resolve reviewed parent links and unambiguous archive titles within one board."""
    mame = {row["family"]: row for row in rows if (row["source_key"] or "").startswith("MAME:")}
    parents = dict(mame)
    reviewed = {}
    with path.open(encoding="utf-8", newline="") as stream:
        for record in csv.DictReader(stream):
            board = record["board"]
            parent = mame.get(record["parent"])
            if not parent or classify(parent, rules)[0].id != board:
                continue
            for other in filter(None, record["other_parents"].split("|")):
                if other in mame and classify(mame[other], rules)[0].id == board:
                    parents[other] = parent
            for title in filter(None, record["archive_titles"].split("|")):
                reviewed[board, title_key(title)] = parent
    titles = {}
    for family, row in mame.items():
        parent = parents[family]
        board = classify(row, rules)[0].id
        names = _names(row["title"])
        for release, _ in releases[row["id"]]:
            names.update(_names(release["title"]))
        for name in names:
            key = board, title_key(name)
            if titles.setdefault(key, parent) is not parent:
                titles[key] = None
    return mame, parents, titles | reviewed


def _fbneo_reviews(path=PROJECT_ROOT / "reference/arcade_fbneo.csv"):
    """Only apply spelling and date exceptions to the specific reviewed pair."""
    with path.open(encoding="utf-8", newline="") as stream:
        return {(r["set"], r["mame_title"], r["mame_year"], r["fbneo_title"], r["fbneo_year"])
                for r in csv.DictReader(stream)}


def _cards(rows, releases, rules):
    mame, parents, titles = _family_index(rows, releases, rules)
    reviews = _fbneo_reviews()
    cards = defaultdict(list)
    for row in rows:
        board, basis = classify(row, rules)
        family = row["family"]
        source = row["source_key"] or ""
        parent = None
        if source.startswith("MAME:"):
            parent = parents[family]
        elif source.startswith("FBNeo:") and (match := mame.get(family)):
            hint, evidence = classify(match, rules)
            reviewed = (family, _name(match["title"]), match["year"], _name(row["title"]), row["year"]) in reviews
            same = {title_key(n) for n in _names(row["title"])} & {title_key(n) for n in _names(match["title"])}
            if same or reviewed:
                if basis in {"year", "decade", "unknown"} and evidence in {"drivers", "bios", "disk", "cpu"}:
                    board, basis = hint, "mame"
                if board == hint and (row["year"] == match["year"] or reviewed):
                    parent = parents[family]
        elif not family:
            parent = titles.get((board.id, title_key(row["title"])))
        key = parent["key"] if parent else row["key"]
        cards[board, key].append((row, basis))
    return cards


def build_catalog(rows, release_rows=()):
    rules = board_rules()
    rows = list(rows)
    if not rows or len({row["key"] for row in rows}) != len(rows):
        raise ValueError("Empty arcade catalog or duplicate software keys")
    releases = _release_index(rows, release_rows)
    cards = _cards(rows, releases, rules)
    games = [_game(board, entries, releases, key) for (board, key), entries in cards.items()]
    # Keep qualifiers when unrelated games would otherwise look identical.
    names = Counter((g["board"], g["title"]) for g in games)
    for game in games:
        if names[game["board"], game["title"]] > 1:
            game["title"] = game["editions"][0]["title"]
    games.sort(key=lambda g: (g["title"].casefold(), g["key"]))
    counts = Counter(board for board, _ in cards)
    examples = defaultdict(Counter)
    for (board, _), entries in cards.items():
        row, basis = entries[0]
        if basis == "disk":
            examples[board].update(STORAGE[region] for region in row["storage"])
        elif row["cpu"]:
            cpu = row["cpu"]
            label = {"pentium3": "Pentium III", "mediagx": "MediaGX", "m68000": "68000"}.get(cpu, cpu.upper())
            examples[board][label] += 1
    # Keep the reviewed order and put each CPU/year fallback after the named boards.
    boards = dict.fromkeys([*rules.values(), *counts])
    groups = [
        {"id": b.id, "label": b.label, "maker": b.maker, "generation": b.generation, "games": counts[b],
         "example": max(examples[b], key=examples[b].get, default=None)}
        for b in boards if counts[b]
    ]
    makers, eras = list(MAKERS), list(GENERATIONS)
    groups.sort(key=lambda g: (makers.index(g["maker"]), eras.index(g["generation"])))
    return {
        "platform": "arcade", "source": {"name": "GameDB arcade inventory", "url": "/archive?system=e5f843b3b9d435040dfa09f8ce3072d3"},
        "games": games,
        "summary": {
            "games": len(games), "editions": len(rows), "gamesWithArtwork": sum(bool(g["cover"]) for g in games),
            "releases": sum(g["releaseCount"] for g in games),
            "sourceReleases": sum(len(r["sources"]) for g in games for r in g["releases"]),
            "grouping": dict(Counter(e["grouping"] for g in games for e in g["editions"])),
            "boards": groups, "makers": MAKERS, "generations": GENERATIONS, "otherMachines": OTHER_MACHINES,
        },
    }


def technology_groups(boards):
    """One matrix cell per maker and technology. Other machines have their own links."""
    groups = defaultdict(list)
    for board in boards:
        maker, era = board["maker"], board["generation"]
        if maker not in OTHER_MACHINES and era != "unknown":
            groups[maker, era].append(board)
    return groups


def seed_arcade(report=None, *, publish_catalog=False):
    with retail.catalog_transaction("arcade" if publish_catalog else None) as connection:
        catalog = build_catalog(connection.execute(ROSTER).mappings(), connection.execute(RELEASES).mappings())
        add_artwork(connection, catalog)
        if publish_catalog:
            retail.publish(connection, catalog, "arcade")
    if report:
        retail.write_report(report, catalog)
    summary = catalog["summary"]
    return {"published": publish_catalog, "games": summary["games"], "editions": summary["editions"],
            "releases": summary["releases"], "gamesWithArtwork": summary["gamesWithArtwork"],
            "groups": len(technology_groups(summary["boards"])), "boardFilters": len(summary["boards"]),
            "grouping": summary["grouping"]}
