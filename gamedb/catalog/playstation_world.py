"""Reconcile a prepared Redump roster with verified GameDB packages."""

from collections import Counter, defaultdict
from hashlib import sha256

from gamedb.launchbox.matching import title_key

from .cartridges import COUNTRY_MARKETS
from .disc_catalog import DISC_SYSTEMS, REDUMP_FILES, disc_bundle, redump_archives
from .playstation_dat import REGIONS, member_digest
from .playstation_source import _key
from .playstation_supplement import apply_supplements
from .retail_media import LAUNCHBOX_GAME, add_descriptions_and_art

COUNTRIES = {**COUNTRY_MARKETS, **{region: market for market, regions in REGIONS.items() for region in regions}}


def verified_discs(plan, archives, files):
    """Match by exact package membership, never by title, serial or first track alone."""
    members = defaultdict(list)
    for row in files:
        members[row["signature"], row["archive"]].append(row)
    candidates = defaultdict(list)
    problems = {}
    for archive in archives:
        for part in archive["discs"]:
            name = part["name"]
            expected = plan["discs"].get(name)
            if not expected:
                continue
            rows = members[archive["signature"], name]
            if (set(archive["regions"]) != set(expected["regions"]) or not rows
                    or any(not row["verified"] or not row["sha1"] or not row["size"] for row in rows)
                    or member_digest((row["name"], row["size"], row["sha1"]) for row in rows) != expected["members"]):
                problems[name] = "DAT or region mismatch"
                continue
            candidates[name].append((archive, part))
    for name, choices in candidates.items():
        if len(choices) > 1:
            problems[name] = "Ambiguous archive"
    return {name: choices[0] for name, choices in candidates.items() if name not in problems}, problems


def verified_sets(plan, matched):
    """Require every disc of one pressing and reject partial or cross-edition donors."""
    for names in plan["sets"]:
        if not all(name in matched for name in names):
            continue
        entries = [matched[name] for name in names]
        if any(not set(item["archiveNames"]).issubset(names) for item, _ in entries):
            continue
        original = entries[0][0]
        if original["archiveNames"] == names and all(item is original for item, _ in entries):
            archive = original
        else:
            archive = disc_bundle(plan["title"], entries, platform="playstation")
        yield {**archive, "basis": "redump-disc-set"}


def _release(item, plan, matched):
    meta, title, market = item["metadata"], item["title"], item["market"]
    redump, libretro = plan["sources"][:2]
    archives = list(verified_sets(item, matched))
    artwork = [{"archiveNames": [name], "title": title, "regions": disc["regions"],
                "versions": disc["versions"], "revisions": disc["revisions"]}
               for name in item["discs"] for disc in [plan["discs"][name]]]
    release = {
        "key": _key("redump-release", market, title), "source": redump, "market": market,
        "titles": [title], "edition": title, "channel": "optical-disc", "date": str(meta.get("releaseyear", "")),
        "dateSource": libretro, "productCodes": meta["serials"], "artworkArchives": artwork,
        "developer": meta.get("developer", ""), "publisher": meta.get("publisher", ""),
        "creditSources": dict.fromkeys(("developer", "publisher"), libretro),
        "status": "matched" if archives else "unmatched",
    }
    if archives:
        release["archives"] = archives
    if source := meta.get("serialSource"):
        release["serialSource"] = {"name": "Reviewed serial", "url": source}
    if any("en" in plan["discs"][name]["languages"] for name in item["discs"]):
        release["englishTagged"] = True
    if genre := meta.get("genre"):
        release["genre"] = genre
    if review := meta.get("review"):
        source = {"name": "GameDB review", "url": review["url"]}
        release["description"] = {"text": review["description"], "source": source}
        if review.get("year") == meta.get("releaseyear"):
            release["dateSource"] = source
    elif description := meta.get("description"):
        release["description"] = {"text": description, "source": libretro}
    elif overview := meta.get("overview"):
        release["description"] = {"text": overview, "source": {
            "name": "LaunchBox", "url": f"{LAUNCHBOX_GAME}{meta['launchbox']}",
        }}
    return release


def _identity(names, ids):
    candidates = {ids[key] for name in names if (key := title_key(name)) in ids}
    if len(candidates) == 1:
        return "launchbox", next(iter(candidates))
    if not candidates and title_key(names[0]):
        return "title", title_key(names[0])
    return None


def regional_games(plan, matched):
    """Keep distinct releases for each regional title, including localizations and budget editions."""
    games, known = [], {}
    counts = Counter((item["market"], _identity([item["title"]], plan["titleIds"])) for item in plan["releases"])
    index = {}
    for item in sorted(plan["releases"], key=lambda r: (list(REGIONS).index(r["market"]), r["title"])):
        title, market = item["title"], item["market"]
        release = _release(item, plan, matched)
        identity = _identity([title], plan["titleIds"])
        unique = identity and (identity[0] == "launchbox" or counts[market, identity] == 1)
        game = index.get(identity) if unique else None
        if not game:
            game = {"key": _key("redump-game", market, title), "title": title, "source": release["source"],
                    "developer": release["developer"], "publisher": release["publisher"],
                    "creditSources": release["creditSources"].copy(), "aliases": [], "releases": []}
            games.append(game)
            if unique:
                index[identity] = game
                if identity[0] == "launchbox":
                    known[game["key"]] = identity[1]
        if "description" in release:
            game.setdefault("description", release["description"])
        if title != game["title"]:
            game["aliases"].append({"title": title, "regions": [market]})
        game["releases"].append(release)
    return games, known, index


def merge_games(catalog, games, index, ids):
    owners = defaultdict(list)
    for game in catalog["games"]:
        identity = _identity(game["releases"][0]["titles"], ids)
        if identity:
            owners[identity].append(game)
    attached = set()
    for identity, local in index.items():
        if len(owners[identity]) != 1:
            continue
        original, = owners[identity]
        attached.add(local["key"])
        for release in local["releases"]:
            release["edition"] = original["releases"][0]["edition"]
            for name in release["titles"]:
                if name != original["title"]:
                    original["aliases"].append({"title": name, "regions": [release["market"]]})
            original["releases"].append(release)
            release["linkBasis"] = identity[0]
    catalog["games"].extend(game for game in games if game["key"] not in attached)
    catalog["games"].sort(key=lambda game: (game["title"].casefold(), game["key"]))
    return len(attached)


def add_world(connection, catalog, plan, thumbs, thumbnails, reference):
    archives = redump_archives(connection, *DISC_SYSTEMS["playstation"], set().union(*REGIONS.values()))
    signatures = {a["signature"] for a in archives if any(name in plan["discs"] for name in a["archiveNames"])}
    files = connection.execute(REDUMP_FILES, {"signatures": sorted(signatures)}).mappings() if signatures else ()
    matched, problems = verified_discs(plan, archives, files)
    games, known, index = regional_games(plan, matched)
    add_descriptions_and_art(connection, {"games": games}, {"thumbs-playstation.json": thumbs},
                             {"unavailableImages": reference.get("unavailableImages", [])},
                             platforms={"Sony Playstation"}, thumbnails=thumbnails, thumbnail_key="playstation",
                             country_markets=COUNTRIES, include_unmatched=True, known_launchbox=known)
    apply_supplements(games, plan, set(reference.get("unavailableImages", [])))
    for game in games:
        game["genres"] = sorted({r["genre"] for r in game["releases"] if r.get("genre")})
    linked = merge_games(catalog, games, index, plan["titleIds"])
    catalog["releaseSources"] = plan["sources"]
    catalog["source"]["revision"] = sha256(
        (catalog["source"]["sha256"] + plan["digest"]).encode()
    ).hexdigest()[:12]
    used = {name for game in games for release in game["releases"]
            for archive in release.get("archives", ()) for name in archive["archiveNames"]}
    return {
        "plannedDiscs": len(plan["discs"]), "eligibleArchives": len(signatures), "verifiedDiscs": len(matched),
        "linkedDiscs": len(used), "linkedUS": linked, "held": plan["held"], "rejected": problems,
        "unavailable": sorted(set(plan["discs"]) - matched.keys() - problems.keys()),
        "incomplete": sorted(set(matched) - used),
    }
