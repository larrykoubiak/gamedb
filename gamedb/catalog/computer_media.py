"""Build offline computer metadata, artwork and soundtrack reports from the regional drafts."""

import json
import os
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path

from .computer_artwork import image_key, local_image, missing_images, primary_images
from .computer_cache import CACHE, REPORTS, page_targets
from .computer_metadata import read_details
from .computer_music import link_music, music_inventory
from .computer_platforms import ROSTER
from .computers import _key, refine_st_roster
from .retail import write_report

COUNTRIES = {"USA": "United States", "The Netherlands": "Netherlands", "Czech Republic": "Czechia"}
BROAD = {"Worldwide", "Rest of the World", "Rest of Europe"}


def territories(raw):
    labels = [" ".join(s.split()) for s in raw.split(",")]
    return list(dict.fromkeys(COUNTRIES.get(name, name) for name in labels
                              if name.casefold() not in {"", "unknown", "?", "-", "[unknown]", "n/a"}))


def _base(roster):
    games, software = {}, {}
    if roster["platform"] == "amiga":
        for game in roster["hallOfLight"]["games"]:
            if not game["formatReview"]:
                games[game["workKey"]] = {
                    "key": game["workKey"], "title": game["titleDisplay"], "names": set(game["titles"]),
                    "recordIds": [game["slug"]], "releases": [],
                }

    for row in roster["software"]:
        work = row["workKey"]
        game = games.setdefault(work, {"key": work, "title": row.get("workTitle", row["title"]), "names": set(),
                                       "recordIds": [], "releases": []})
        game["names"].update((game["title"], row["title"], *row["aliases"]))
        compact = {key: row[key] for key in ("key", "workKey", "title", "region", "year", "publisher", "aliases")}
        compact["sources"] = sorted({e["source"] for e in row["editions"]})
        if roster["platform"] == "amiga":
            compact["recordIds"] = [row["hallOfLightSlug"]]
        else:
            ids = list(dict.fromkeys(e["record"] for e in row["editions"]))
            compact["recordIds"] = ids
            game["recordIds"].extend(key for key in ids if key not in game["recordIds"])
        if (work, row["region"]) in software:
            raise ValueError(f"Duplicate regional entry for {row['title']}")
        software[work, row["region"]] = compact
        game["releases"].append(compact)
    # A missing country prevents a regional claim, but the game and its
    # edition are still identifiable. Attach those records without a market.
    if roster["platform"] == "atarist":
        for row in roster.get("regionReview", ()):
            work = row["workKey"]
            game = games.setdefault(work, {"key": work, "title": row.get("workTitle", row["title"]),
                                           "names": set(), "recordIds": [], "releases": []})
            game["names"].update((game["title"], row["title"]))
            if row["record"] not in game["recordIds"]:
                game["recordIds"].append(row["record"])
    return games, software


def _add_amiga(game, page, software):
    work = game["key"]
    game["title"] = page["title"]
    if not page["versions"]:
        game["scopeReview"] = True
        return
    game["names"].update(page["title"].split(" / "))
    by_region = defaultdict(list)
    for version in page["versions"]:
        for release in version["releases"]:
            if release.get("Name"):
                game["names"].add(release["Name"])
            for market in territories(release.get("Country", "")):
                by_region[market].append((version["id"], release))
    # A worldwide release is useful when it is the only market evidence.
    # Do not multiply a known national release by adding overlapping broad labels.
    if game["releases"] or by_region.keys() - BROAD:
        for name in BROAD:
            by_region.pop(name, None)
    elif "Worldwide" in by_region:
        by_region = {"Worldwide": by_region["Worldwide"]}
    for region, references in by_region.items():
        releases = [item for _, item in references]
        preferred = min(releases, key=lambda x: (x.get("Type") != "Full Price",
                                                 not x.get("Year", "").isdecimal(), x.get("Year"), x["id"]))
        if (work, region) not in software:
            key = _key("amiga", "hall-of-light", page["record"], region)
            row = {
                "key": key, "workKey": work, "title": preferred.get("Name") or page["title"].split(" / ")[0],
                "region": region, "year": "", "publisher": "", "aliases": [], "sources": [],
                "recordIds": [page["record"]],
            }
            game["releases"].append(row)
            software[work, region] = row
        row = software[work, region]
        row["sources"].append("hall-of-light")
        row["releaseIds"] = [item["id"] for item in releases]
        row["versionIds"] = list(dict.fromkeys(version for version, _ in references))
        if not row["year"] and preferred.get("Year", "").isdecimal():
            row["year"] = preferred["Year"]
        if not row["publisher"]:
            row["publisher"] = preferred.get("Publisher", "")
        aliases = {r["Name"] for r in releases if r.get("Name")}
        row["aliases"] = sorted((set(row["aliases"]) | aliases) - {row["title"]})
        if region in BROAD:
            row["broadMarket"] = True


def _artwork(pages, platform, cache):
    available, wanted, saved, missing = defaultdict(set), set(), set(), set()
    seen = {}
    for page in pages.values():
        unavailable = missing_images(cache, platform, page["artwork"])
        selected = {i["url"] for i in primary_images(page["artwork"], unavailable)}
        for asset in page["artwork"]:
            url = asset["url"]
            identity = image_key(platform, url)
            available[asset["kind"]].add(identity)
            if url in unavailable:
                asset["problem"] = "HTTP 404"
                missing.add(identity)
            if url in selected:
                asset["selected"] = True
                wanted.add(identity)
            if identity not in seen:
                seen[identity] = local_image(cache, platform, url)
            if seen[identity]:
                saved.add(identity)
                asset["local"] = seen[identity]
    return {"indexed": len(seen), "selected": len(wanted), "cached": len(saved),
            "pending": len(wanted - saved), "unavailable": len(missing),
            "bytes": sum(seen[identity]["bytes"] for identity in saved),
            "byKind": {k: {"indexed": len(v), "cached": len(v & saved)} for k, v in sorted(available.items())}}


def assemble(roster, cache, *, albums=None, vgm_root=None):
    platform = roster["platform"]
    pages, missing, review = {}, [], []
    for key, url in page_targets(roster):
        try:
            page = read_details(cache, platform, key, url)
        except (ValueError, OSError) as exc:
            review.append({"record": key, "url": url, "reason": str(exc)})
            continue
        if page is None:
            missing.append(key)
        else:
            pages[key] = page

    if platform == "atarist":
        if not missing and not review:
            roster = refine_st_roster(roster, pages)
        for field in ("identityReview", "regionReview"):
            for record in roster.get(field, ()):
                review.append({"record": record["record"], "url": record["url"], "reason": field})
    games, software = _base(roster)
    for game in games.values():
        if platform == "amiga" and (page := pages.get(game["recordIds"][0])):
            _add_amiga(game, page, software)
            if game.get("scopeReview"):
                review.append({"record": page["record"], "url": page["url"],
                               "reason": "No separate commercial OCS, ECS or AGA release identified"})
        game["names"] = sorted(game["names"])
    art = _artwork(pages, platform, cache)
    music, ambiguous = {}, []
    eligible = {key: game for key, game in games.items() if not game.get("scopeReview")}
    for game in games.values():
        game["releases"].sort(key=lambda row: row["region"])
    if albums is not None:
        music, ambiguous = link_music(platform, eligible, albums, pages, root=vgm_root)
    entries = [r for game in eligible.values() for r in game["releases"]]
    if len({r["key"] for r in entries}) != len(entries):
        raise ValueError("Duplicate regional release key")
    sets = [{i["kind"] for key in g["recordIds"] if key in pages for i in pages[key]["artwork"] if "local" in i}
            for g in eligible.values()]
    summary = {
        "software": len(eligible), "regionalReleases": len(entries),
        "additionalRegions": len(entries) - len(roster["software"]),
        "gamesWithMarket": sum(bool(g["releases"]) for g in eligible.values()),
        "broadMarkets": sum(bool(r.get("broadMarket")) for r in entries),
        "markets": dict(sorted(Counter(r["region"] for r in entries).items())),
        "requested": sum(1 for _ in page_targets(roster)), "pages": len(pages),
        "pendingPages": len(missing), "review": len(review),
        "gamesWithArtwork": sum(bool(kinds) for kinds in sets),
        "gamesWithScans": sum(bool(kinds & {"package", "box"}) for kinds in sets),
        "gamesWithScreens": sum("screen" in kinds for kinds in sets),
        "artwork": art, "soundtracks": music,
    }
    ordered = sorted(games.values(), key=lambda g: (g["title"].casefold(), g["key"]))
    return {"platform": platform, "summary": summary,
            "software": [g for g in ordered if not g.get("scopeReview")],
            "heldGames": [g for g in ordered if g.get("scopeReview")],
            "records": pages, "pending": missing, "review": review, "soundtrackReview": ambiguous}


def prepare_media(platform, *, roster=None, cache=CACHE, report=None, vgm_root=None):
    source = roster or REPORTS / f"{platform}.json"
    output = report or REPORTS / f"{platform}-media.json"
    if output.resolve() == source.resolve():
        raise ValueError("Keep the media report separate from the regional draft")
    content = source.read_bytes()
    base = json.loads(content)
    if base["platform"] != platform:
        raise ValueError("Roster platform does not match")
    if platform in {*ROSTER, "atari8", "pc98", "c64", "x1", "x68000"}:
        from .computer_library import assemble_collection
        data = assemble_collection(base, cache, vgm_root)
    else:
        albums = music_inventory(Path(vgm_root), platform) if vgm_root else None
        data = assemble(base, cache, albums=albums, vgm_root=vgm_root)
    data["input"] = {"file": source.name, "sha256": sha256(content).hexdigest()}
    data["cache"] = os.path.relpath(cache, output.parent)
    write_report(output, data)
    return data["summary"]
