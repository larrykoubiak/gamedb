"""Match and publish retail catalogs against GameDB inventory."""

import csv
import json
import re
import unicodedata
from collections import Counter, defaultdict
from contextlib import contextmanager
from itertools import product
from pathlib import Path
from tempfile import NamedTemporaryFile

from sqlalchemy import text

from gamedb.catalog.retail_source import known_credit
from gamedb.catalog.software_identity import SOFTWARE_KEY_SQL
from gamedb.database import create_database_engine
from gamedb.launchbox.matching import title_key

from .computer_platforms import ROSTER

EARLY_DISC_PLATFORMS = {
    "pcfx": "PC-FX", "cd32": "Amiga CD32", "3do": "3DO", "playdia": "Bandai Playdia", "pippin": "Apple Bandai Pippin",
    "cdi": "Philips CD-i", "cdtv": "Commodore CDTV", "marty": "Fujitsu FM Towns Marty",
}
SIXTH_GENERATION_PLATFORMS = {
    "dreamcast": "Sega Dreamcast", "playstation2": "PlayStation 2 (US)", "gamecube": "GameCube (US)",
}
OPTICAL_RETAIL_PLATFORMS = {**EARLY_DISC_PLATFORMS, **SIXTH_GENERATION_PLATFORMS, "nuon": "VM Labs NUON"}
SECOND_GENERATION_PLATFORMS = {
    "channelf": "Fairchild Channel F", "atari2600": "Atari 2600", "atari5200": "Atari 5200",
    "odyssey2": "Magnavox Odyssey² / Philips Videopac", "intellivision": "Intellivision", "colecovision": "ColecoVision",
}
ADDITIONAL_CARTRIDGE_PLATFORMS = {
    "astrocade": "Bally Astrocade", "arcadia": "Emerson Arcadia 2001", "vc4000": "Interton VC 4000",
    "studio2": "RCA Studio II / Toshiba Visicom", "creativision": "VTech CreatiVision",
    "vectrex": "GCE Vectrex", "advision": "Entex Adventure Vision", "pv1000": "Casio PV-1000",
    "scv": "Epoch Super Cassette Vision", "myvision": "Nichibutsu My Vision", "superacan": "Funtech Super A’Can",
    "loopy": "Casio Loopy", "virtualboy": "Nintendo Virtual Boy",
    "pico": "Sega Pico", "copera": "Yamaha Copera", "picno": "Konami Picno", "vsmile": "VTech V.Smile",
    "gx4000": "Amstrad GX4000",
}
CLASSIC_CARTRIDGE_PLATFORMS = {
    **SECOND_GENERATION_PLATFORMS, "atari7800": "Atari 7800", "xegs": "Atari XEGS", **ADDITIONAL_CARTRIDGE_PLATFORMS,
}
HANDHELD_SYSTEMS = {
    "analoguepocket": ("Analogue", "Pocket", "Analogue Pocket"),
    "pece": ("Aquaplus", "P-ECE", "Aquaplus P-ECE"),
    "lynx": ("Atari", "Lynx", "Atari Lynx"),
    "designmaster": ("Bandai", "Design Master Denshi Mangajuku", "Bandai Design Master"),
    "wonderswan": ("Bandai", "WonderSwan", "Bandai WonderSwan"),
    "wonderswancolor": ("Bandai", "WonderSwan Color", "Bandai WonderSwan Color"),
    "pocketchallengev2": ("Benesse", "Pocket Challenge V2", "Benesse Pocket Challenge V2"),
    "pocketchallengew": ("Benesse", "Pocket Challenge W", "Benesse Pocket Challenge W"),
    "gamate": ("Bit Corporation", "Gamate", "Bit Corporation Gamate"),
    "cybiko": ("Cybiko", "Cybiko", "Cybiko"),
    "cybikoxtreme": ("Cybiko", "Xtreme", "Cybiko Xtreme"),
    "gamepock": ("Epoch", "Game Pocket Computer", "Epoch Game Pocket Computer"),
    "gp2x": ("GamePark", "GP2X", "GamePark GP2X"),
    "gp32": ("GamePark", "GP32", "GamePark GP32"),
    "gamemaster": ("Hartung", "Game Master", "Hartung Game Master"),
    "leapster": ("LeapFrog", "Leapster", "LeapFrog Leapster"),
    "gamewatch": ("Nintendo", "Game & Watch", "Nintendo Game & Watch"),
    "gb": ("Nintendo", "Game Boy", "Nintendo Game Boy"),
    "gbc": ("Nintendo", "Game Boy Color", "Nintendo Game Boy Color"),
    "gba": ("Nintendo", "Game Boy Advance", "Nintendo Game Boy Advance"),
    "nds": ("Nintendo", "Nintendo DS", "Nintendo DS"),
    "dsi": ("Nintendo", "Nintendo DSi", "Nintendo DSi"),
    "3ds": ("Nintendo", "3DS", "Nintendo 3DS"),
    "pokemini": ("Nintendo", "Pokemon Mini", "Pokémon Mini"),
    "ngage": ("Nokia", "N-Gage", "Nokia N-Gage"),
    "pandora": ("OpenPandora", "Pandora", "OpenPandora Pandora"),
    "playdate": ("Panic", "Playdate", "Panic Playdate"),
    "gamegear": ("Sega", "Game Gear", "Sega Game Gear"),
    "vmu": ("Sega", "Visual Memory System", "Sega Visual Memory Unit"),
    "ngp": ("SNK", "Neo Geo Pocket", "SNK Neo Geo Pocket"),
    "ngpc": ("SNK", "Neo Geo Pocket Color", "SNK Neo Geo Pocket Color"),
    "psp": ("Sony", "PlayStation Portable", "PlayStation Portable"),
    "psvita": ("Sony", "PlayStation Vita", "PlayStation Vita"),
    "pocketstation": ("Sony", "PocketStation", "Sony PocketStation"),
    "gamecom": ("Tiger Electronics", "Game.com", "Tiger Game.com"),
    "gameking": ("TimeTop", "GameKing", "TimeTop GameKing"),
    "gameking3": ("TimeTop", "GameKing 3", "TimeTop GameKing 3"),
    "supervision": ("Watara", "Supervision", "Watara Supervision"),
    "megaduck": ("Welback", "Mega Duck / Cougar Boy", "Mega Duck / Cougar Boy"),
}
HANDHELD_PLATFORMS = {key: label for key, (_, _, label) in HANDHELD_SYSTEMS.items()}
HANDHELD_CATALOG_PLATFORMS = (*HANDHELD_PLATFORMS, "virtualboy")
COMPUTER_CATALOGS = {
    **{p: config.label for p, config in ROSTER.items()},
    "amiga": "Amiga", "atarist": "Atari ST", "pc98": "NEC PC-98",
    "x1": "Sharp X1", "x68000": "Sharp X68000",
    "atari8": "Atari 8-bit", "c64": "Commodore 64",
}
ARCADE_CATALOGS = {"arcade": "Arcade"}
RETAIL_PLATFORMS = {"snes": "SNES", "megadrive": "Mega Drive", "nes": "NES / Famicom",
                    "playstation": "PlayStation", "neogeo": "Neo Geo", "mastersystem": "Master System",
                    "pcengine": "PC Engine / TurboGrafx-16", "n64": "Nintendo 64", "saturn": "Sega Saturn",
                    "jaguar": "Atari Jaguar", **OPTICAL_RETAIL_PLATFORMS, **CLASSIC_CARTRIDGE_PLATFORMS,
                    **HANDHELD_PLATFORMS}
RETAIL_GENERATIONS = {
    platform: generation
    for generation, platforms in {
        2: ("advision", "arcadia", "astrocade", "atari2600", "atari5200", "channelf", "colecovision", "creativision",
            "gamewatch", "intellivision", "odyssey2", "studio2", "vc4000", "vectrex"),
        3: ("atari7800", "gamepock", "gx4000", "mastersystem", "myvision", "nes", "pv1000", "scv", "xegs"),
        4: ("cdi", "cdtv", "copera", "gamate", "gamegear", "gamemaster", "gb", "lynx", "megadrive", "megaduck",
            "neogeo", "pcengine", "picno", "pico", "snes", "superacan", "supervision"),
        5: ("3do", "cd32", "designmaster", "gamecom", "gbc", "jaguar", "loopy", "marty", "n64", "ngp", "pcfx",
            "pippin", "playdia", "playstation", "pocketchallengew", "pocketstation", "saturn", "virtualboy"),
        6: ("cybiko", "cybikoxtreme", "dreamcast", "gamecube", "gameking", "gba", "gp32", "leapster", "ngage",
            "ngpc", "nuon", "pece", "playstation2", "pocketchallengev2", "pokemini", "vmu", "vsmile", "wonderswan",
            "wonderswancolor"),
        7: ("dsi", "gameking3", "gp2x", "nds", "pandora", "psp"),
        8: ("3ds", "psvita"),
        9: ("analoguepocket", "playdate"),
    }.items()
    for platform in platforms
}
V2_CATALOG_MAX_GENERATION = 7
V2_CATALOG_PLATFORMS = {
    platform: label for platform, label in RETAIL_PLATFORMS.items()
    if RETAIL_GENERATIONS[platform] <= V2_CATALOG_MAX_GENERATION
}
ARCHIVE_MARKETS = {
    "JP": {"JP"},
    "NA": {"US", "CA", "MX"},
    "PAL": {"EU", "AU", "NZ", "GB", "DE", "FR", "ES", "IT", "NL", "SE", "SCANDINAVIA"},
}
LONG_VOWELS = {"ā": ("a", "aa"), "ē": ("e", "ee", "ei"), "ī": ("i", "ii"),
               "ō": ("o", "ou", "oo"), "ū": ("u", "uu")}

def base_archives_query(manufacturer=":manufacturer", commercial_labels=":commercial_labels", *,
                        alternate_labels="'{}'", legacy_bad_dump_labels="'{}'",
                        promotional_labels="'{}'", distribution_channels="'{}'"):
    return text(f"""
    SELECT release.display_title AS title, signature.sha1_set_digest AS signature,
           software.id AS "softwareId", {SOFTWARE_KEY_SQL} AS "softwareKey",
           packages.names AS "archiveNames", facts.regions,
           facts.versions, facts.revisions,
           CASE WHEN system.system_name = :sufami THEN 'sufami-turbo'
                WHEN facts.nintendo_power THEN 'nintendo-power'
                ELSE 'cartridge' END AS channel
    FROM catalog.system system
    JOIN catalog.software software ON software.system_id = system.id
    JOIN catalog.title title ON title.id = software.preferred_title_id
    JOIN catalog.software_release membership ON membership.software_id = software.id
    JOIN catalog.release release ON release.id = membership.release_id
    JOIN catalog.release_content_signature signature ON signature.release_id = release.id
    JOIN LATERAL (
        SELECT array_agg(package.archive_name ORDER BY package.archive_name) AS names
        FROM catalog.release_package member
        JOIN catalog.package package ON package.id = member.package_id
        WHERE member.release_id = release.id
        HAVING count(*) > 0 AND bool_and(
            package.source_collection = 'No-Intro' AND package.resolved_path IS NOT NULL
            AND NOT EXISTS (
                SELECT FROM derived.tag_classification tag
                WHERE tag.archive_name_id = member.source_archive_name_id
                  AND tag.record_index = member.source_record_index
                  AND tag.classification_status <> 'classified'
                  AND (CAST(:verified_labels AS jsonb) ->> signature.sha1_set_digest)
                      IS DISTINCT FROM package.archive_name
            )
            AND NOT EXISTS (
                SELECT FROM catalog.package_file file
                WHERE file.package_id = package.id AND NOT file.sha1_verified
            )
        )
    ) packages ON true
    JOIN LATERAL (
        SELECT
            coalesce(array_agg(DISTINCT fact_value ORDER BY fact_value)
                FILTER (WHERE fact_key = 'region'), '{{}}') AS regions,
            coalesce(array_agg(DISTINCT fact_value ORDER BY fact_value)
                FILTER (WHERE fact_key = 'version'), '{{}}') AS versions,
            coalesce(array_agg(DISTINCT fact_value ORDER BY fact_value)
                FILTER (WHERE fact_key = 'revision'), '{{}}') AS revisions,
            bool_or(fact_key = 'special' AND fact_value = 'NP') AS nintendo_power
        FROM catalog.release_fact fact
        WHERE fact.release_id = release.id
        HAVING NOT bool_or(
            fact_key IN ('bios', 'demo', 'dump_modification')
            OR (fact_key = 'distribution_channel' AND fact_value <> ALL(CAST({distribution_channels} AS text[])))
            OR (fact_key = 'release_status' AND (
                fact_value IS DISTINCT FROM 'promotional' OR packages.names IS DISTINCT FROM
                    ARRAY[CAST({promotional_labels} AS jsonb) ->> signature.sha1_set_digest]))
            OR (fact_key = 'dump_status' AND packages.names IS DISTINCT FROM ARRAY[
                CASE fact_value
                    WHEN 'alternate' THEN CAST({alternate_labels} AS jsonb) ->> signature.sha1_set_digest
                    WHEN 'bad_or_hacked' THEN CAST({legacy_bad_dump_labels} AS jsonb) ->> signature.sha1_set_digest
                END])
            OR (fact_key = 'license' AND fact_value = 'unlicensed'
                AND packages.names IS DISTINCT FROM
                    ARRAY[CAST({commercial_labels} AS jsonb) ->> signature.sha1_set_digest])
        )
    ) facts ON true
    WHERE system.manufacturer_name = {manufacturer}
      AND system.system_name IN (:system, :sufami)
    ORDER BY release.display_title, packages.names, release.id
""")


BASE_ARCHIVES = base_archives_query(alternate_labels=":alternate_labels", legacy_bad_dump_labels=":legacy_bad_dump_labels",
                                   promotional_labels=":promotional_labels",
                                   distribution_channels=":distribution_channels")

PUBLICATION_SCHEMA = """
    CREATE SCHEMA IF NOT EXISTS app;
    CREATE TABLE IF NOT EXISTS {catalog} (
        singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
        published_at timestamptz NOT NULL DEFAULT current_timestamp,
        payload jsonb NOT NULL CHECK (jsonb_typeof(payload) = 'object')
    );
    CREATE TABLE IF NOT EXISTS {image} (
        path text PRIMARY KEY,
        filename text NOT NULL,
        crc32 bigint
    );
    CREATE TABLE IF NOT EXISTS {soundtrack} (
        soundtrack_key text PRIMARY KEY
    );
"""


def retail_tables(platform):
    if platform not in RETAIL_PLATFORMS and platform not in COMPUTER_CATALOGS and platform not in ARCADE_CATALOGS:
        raise ValueError(f"Unknown retail platform {platform!r}")
    prefix = {"3do": "threedo", "3ds": "threeds"}.get(platform, platform)
    return tuple(f"app.{prefix}_retail_{part}" for part in ("catalog", "image", "soundtrack"))


def published_platforms_sql(platforms=RETAIL_PLATFORMS):
    tables = ", ".join(f"('{platform}', '{retail_tables(platform)[0]}')" for platform in platforms)
    return f"""
        SELECT coalesce(jsonb_agg(platform ORDER BY platform), '[]'::jsonb)
        FROM (VALUES {tables}) AS retail(platform, relation)
        WHERE to_regclass(relation) IS NOT NULL
    """


@contextmanager
def catalog_transaction(publish_platform=None, *, engine=None):
    """Read a consistent snapshot or lock one platform for publication."""
    owns_engine = engine is None
    if owns_engine:
        engine = create_database_engine()
    try:
        with engine.connect().execution_options(isolation_level="REPEATABLE READ") as connection, connection.begin():
            if publish_platform is None:
                connection.exec_driver_sql("SET TRANSACTION READ ONLY")
            else:
                connection.execute(text("SELECT pg_advisory_xact_lock(hashtext(:catalog))"),
                                   {"catalog": f"gamedb.{publish_platform}-retail"})
            yield connection
    finally:
        if owns_engine:
            engine.dispose()


def read_archives(connection, manufacturer, system, verified_archives=(), *, secondary_system=None, distribution_channels=()):
    verified_labels = {record["signature"]: record["archiveName"] for record in verified_archives
                       if "archiveName" in record}
    commercial_labels = {record["signature"]: record["archiveName"] for record in verified_archives
                         if record.get("independentRetail")}
    alternate_labels = {record["signature"]: record["archiveName"] for record in verified_archives
                        if record.get("alternateDump")}
    legacy_bad_dump_labels = {record["signature"]: record["archiveName"] for record in verified_archives
                              if record.get("legacyBadDumpLabel")}
    promotional_labels = {record["signature"]: record["archiveName"] for record in verified_archives
                          if record.get("promotionalRetail")}
    return [dict(row) for row in connection.execute(
        BASE_ARCHIVES, {"manufacturer": manufacturer, "system": system, "sufami": secondary_system,
                        "verified_labels": json.dumps(verified_labels), "commercial_labels": json.dumps(commercial_labels),
                        "alternate_labels": json.dumps(alternate_labels),
                        "legacy_bad_dump_labels": json.dumps(legacy_bad_dump_labels),
                        "promotional_labels": json.dumps(promotional_labels),
                        "distribution_channels": list(distribution_channels)},
    ).mappings()]


def _title_key(name):
    name = re.sub(r"(?<=\d)×(?=\d)", "x", name)
    name = re.sub(r"^(.+?),\s*(the|an|a)(?=\s+-\s+|:)", r"\2 \1", name, flags=re.IGNORECASE)
    return title_key(name)


def _compact_title(name):
    return "".join(char for char in unicodedata.normalize("NFD", _title_key(name)) if char.isalnum())


def _spelling_keys(name):
    """Expand only explicit long vowels in the published spelling."""
    letters = _title_key(name).replace(" ", "")
    options = [LONG_VOWELS[char] if char in LONG_VOWELS else (_compact_title(char),) for char in letters]
    return {"".join(parts) for parts in product(*options)}


def read_aliases(path):
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def match_archives(catalog, archives, reviewed_aliases, verified_archives=(), *, markets=ARCHIVE_MARKETS):
    """Match title spellings and markets and surface overlapping claims for review."""
    releases = [release for game in catalog["games"] for release in game["releases"]]
    by_edition = {(release["edition"], release["market"]): release for release in releases}
    reviewed = defaultdict(dict)
    for alias in reviewed_aliases:
        release = by_edition.get((alias["edition"], alias["market"]))
        key = _title_key(alias["archiveTitle"])
        if release is None or not key or key in reviewed[release["key"]]:
            raise ValueError(f"Invalid retail archive alias {alias!r}")
        reviewed[release["key"]][key] = alias.get("evidence", "")
    verified = defaultdict(dict)
    for item in verified_archives:
        release = by_edition.get((item["edition"], item["market"]))
        signature = item["signature"]
        if (release is None or not re.fullmatch(r"[0-9a-f]{32}", signature)
                or not item["evidence"] or signature in verified[release["key"]]):
            raise ValueError(f"Invalid retail archive verification {item!r}")
        verified[release["key"]][signature] = item["evidence"]

    index = defaultdict(list)
    spellings = defaultdict(list)
    contents = defaultdict(list)
    independent = {item["signature"] for item in verified_archives if item.get("independentRetail")}
    for archive in archives:
        regions = set(archive["regions"])
        channel = archive["channel"]
        for market, countries in markets.items():
            if regions.intersection(countries) or ("WORLD" in regions and market in ARCHIVE_MARKETS):
                if archive["signature"] not in independent:
                    index[market, channel, _title_key(archive["title"])].append(archive)
                    spellings[market, channel, _compact_title(archive["title"])].append(archive)
                contents[market, channel, archive["signature"]].append(archive)

    claims = defaultdict(set)
    direct_claims = defaultdict(set)
    candidates = {}
    for release in releases:
        scope = release["market"], release["channel"]
        title_keys = {_title_key(title) for title in release["titles"]}
        aliases = reviewed[release["key"]]
        approved = verified[release["key"]]
        matches = []
        if approved:
            matches = [{**archive, "basis": "reviewed-content-and-region", "evidence": evidence}
                       for signature, evidence in approved.items() for archive in contents[(*scope, signature)]]
        else:
            for key in title_keys | aliases.keys():
                basis = "title-and-region" if key in title_keys else "reviewed-alias-and-region"
                for archive in index[(*scope, key)]:
                    matches.append({**archive, "basis": basis, "evidence": aliases.get(key)})
        for archive in matches:
            direct_claims[archive["signature"]].add(release["edition"])
        if not matches and not approved:
            spelling_keys = set().union(*(_spelling_keys(name) for name in release["titles"]))
            matches = [{**archive, "basis": "spelling-and-region"}
                       for key in spelling_keys for archive in spellings[(*scope, key)]]
        for archive in matches:
            claims[archive["signature"]].add(release["edition"])
        candidates[release["key"]] = sorted(matches, key=lambda item: (item["archiveNames"], item["signature"]))

    for release in releases:
        release.pop("archives", None)
        release.pop("candidates", None)
        matches = candidates[release["key"]]
        approved = verified[release["key"]]
        owners = claims if matches and matches[0]["basis"] == "spelling-and-region" else direct_claims
        overlapping = any(len(owners[match["signature"]]) > 1 for match in matches)
        same_software = len({match["softwareKey"] for match in matches}) == 1
        if matches and (same_software or approved) and not overlapping:
            release.update(status="matched", archives=matches)
        elif matches:
            release.update(status="ambiguous", candidates=matches)
        else:
            release.update(status="unmatched")
    summarize_matches(catalog, len(archives), markets)
    return catalog


def summarize_matches(catalog, archive_count, markets):
    releases = [release for game in catalog["games"] for release in game["releases"]]
    counts = Counter()
    by_market = {market: Counter() for market in markets}
    for release in releases:
        counts[release["status"]] += 1
        by_market[release["market"]][release["status"]] += 1

    def coverage(counter):
        return {status: counter[status] for status in ("matched", "ambiguous", "unmatched")}

    catalog["summary"] = {
        "games": len(catalog["games"]),
        "gamesWithMatches": sum(any(release["status"] == "matched" for release in game["releases"])
                                for game in catalog["games"]),
        "releases": len(releases),
        **coverage(counts),
        "byMarket": {market: coverage(counter) for market, counter in by_market.items()},
        "eligibleArchives": archive_count,
    }


def cartridge_group_matches(catalog, archives, fingerprints, records, *, markets=ARCHIVE_MARKETS):
    """Use hardware-source clone groups that identify one documented edition."""
    by_digest, by_name, by_group = defaultdict(list), defaultdict(set), defaultdict(list)
    for record in records:
        by_digest[record.digest].append(record)
        for name in record.names:
            by_name[_compact_title(name)].add(record.group)
    for archive in archives:
        for record in by_digest[fingerprints.get(archive["signature"])]:
            by_group[record.group].append((archive, record))

    releases = [release for game in catalog["games"] for release in game["releases"]]
    owners, wanted, seen = defaultdict(set), {}, {}
    for release in releases:
        edition = release["edition"]
        anchors = set()
        for archive in release.get("archives", ()):
            signature = archive["signature"]
            seen[signature] = edition
            anchors.update(record.group for record in by_digest[fingerprints.get(signature)])
        groups = anchors or set().union(*(by_name[_compact_title(name)] for name in (*release["titles"], edition)))
        wanted[release["key"]] = groups
        for group in groups:
            owners[group].add(edition)

    for release in releases:
        if release["status"] != "unmatched":
            continue
        edition, market = release["edition"], release["market"]
        groups = {group for group in wanted[release["key"]] if owners[group] == {edition}}
        if len(groups) != 1:
            continue
        (group,) = groups
        verified = {}
        for archive, record in by_group[group]:
            signature = archive["signature"]
            territories = set(archive["regions"])
            if seen.get(signature, edition) != edition:
                continue
            if territories & markets[market] or ("WORLD" in territories and market in record.markets):
                source = record.evidence["source"]
                verified[signature] = f"{source['url']} ({source['record']}, cartridge SHA-1)"
        for signature, evidence in sorted(verified.items()):
            yield {"edition": edition, "market": market, "signature": signature, "evidence": evidence}


def _published_artwork(catalog, platform):
    for game in catalog["games"]:
        if platform == "arcade":
            yield from game["gallery"]
        else:
            for release in game["releases"]:
                yield from release.get("artwork", {}).values()


def publish(connection, catalog, platform):
    catalog_table, image_table, soundtrack_table = retail_tables(platform)
    connection.exec_driver_sql(PUBLICATION_SCHEMA.format(
        catalog=catalog_table, image=image_table, soundtrack=soundtrack_table,
    ))
    images = {
        asset["path"]: {field: asset[field] for field in ("path", "filename", "crc32")}
        for asset in _published_artwork(catalog, platform) if "path" in asset
    }
    connection.exec_driver_sql(f"DELETE FROM {image_table}")
    connection.execute(text(f"""
        INSERT INTO {image_table} (path, filename, crc32)
        SELECT path, filename, crc32
        FROM jsonb_to_recordset(CAST(:images AS jsonb)) AS image(path text, filename text, crc32 bigint)
    """), {"images": json.dumps(list(images.values()))})
    soundtrack_keys = sorted({link["key"] for game in catalog["games"]
                              for link in game.get("soundtrackLinks", ())})
    connection.exec_driver_sql(f"DELETE FROM {soundtrack_table}")
    connection.execute(text(f"""
        INSERT INTO {soundtrack_table} (soundtrack_key)
        SELECT jsonb_array_elements_text(CAST(:keys AS jsonb))
    """), {"keys": json.dumps(soundtrack_keys)})
    connection.execute(text(f"""
        INSERT INTO {catalog_table} (singleton, payload)
        VALUES (true, CAST(:payload AS jsonb))
        ON CONFLICT (singleton) DO UPDATE
        SET payload = excluded.payload, published_at = current_timestamp
    """), {"payload": json.dumps(catalog, ensure_ascii=False)})


def write_report(path, catalog):
    path.parent.mkdir(parents=True, exist_ok=True)
    stream = NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False)
    temporary = Path(stream.name)
    try:
        with stream:
            json.dump(catalog, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def enrichment_coverage(catalog, markets=ARCHIVE_MARKETS):
    counts = {market: Counter() for market in markets}
    for game in catalog["games"]:
        for release in game["releases"]:
            bucket = counts[release["market"]]
            records = [*release.get("cartridgeScans", ()), *(record
                       for archive in release.get("archives", ()) for record in archive.get("cartridge", ()))]
            bucket.update({
                "serial": int(bool(release.get("productCodes")) or any(record.get("serials") for record in records)),
                "pcb": int(any(record.get("boards") for record in records)),
                "boxart": int("boxart" in release.get("artwork", {})),
                "titleScreen": int("title" in release.get("artwork", {})),
                "gameplay": int("snap" in release.get("artwork", {})),
                "logo": int("logo" in release.get("artwork", {})),
                "manual": int(bool(release.get("manuals"))),
            })
    return {
        "descriptions": sum(bool(game.get("description")) for game in catalog["games"]),
        "developers": sum(known_credit(game["developer"]) for game in catalog["games"]),
        "publishers": sum(known_credit(game["publisher"]) for game in catalog["games"]),
        "releases": {field: sum(bucket[field] for bucket in counts.values())
                     for field in ("serial", "pcb", "boxart", "titleScreen", "gameplay", "logo", "manual")},
        "byMarket": {market: dict(bucket) for market, bucket in counts.items()},
    }
