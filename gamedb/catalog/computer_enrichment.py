"""Fill gaps in existing computer media reports without creating games or editions."""

import argparse
import gzip
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from gamedb.exo.works import credit
from gamedb.launchbox.image_cache import LaunchBoxImageCache, valid_filename

from .computer_cache import CACHE, REPORTS
from .computer_library import CAPTIONS, KINDS, THUMBNAILS, fetch_launchbox, store_local
from .computer_music import _music_name
from .computer_releases import BoxTitles, box_index, dated, title_first
from .hall_of_light import LEGACY_ID
from .retail import write_report


def _company(value):
    name = credit(value)
    return re.sub(r"^(.{3,}) (?:software|games|entertainment|interactive|studios)$", r"\1", name)


def _facts(game, pages):
    years = {row["year"] for row in game["releases"]}
    companies = {row["publisher"] for row in game["releases"]}
    years.add(game.get("year", ""))
    companies.add(game.get("publisher", ""))
    for record in game["recordIds"]:
        page = pages[record]
        fields = page.get("fields", {})
        years.add(page.get("year", ""))
        years.update(fields.get("Year", ()))
        for key in ("Publisher", "Developer", "Publisher or developer"):
            companies.update(fields.get(key, ()))
        for version in page.get("versions", ()):
            for release in version["releases"]:
                years.add(release.get("Year", ""))
                companies.add(release.get("Publisher", ""))
            companies.update(version["info"].get("Developer", ()))
    return {y for y in years if y and y.isdecimal()}, {_company(s) for s in companies if s} - {""}


def _titles(names, companies):
    for name in names:
        if key := _music_name(name):
            yield key
        m = re.fullmatch(r"(.+) \(([^()]+)\)", name)
        if m and _company(m[2]) in companies:
            yield _music_name(m[1])


def _short_titles(names):
    for name in names:
        name = re.sub(r"^(?:a|an|the) ", "", title_first(name), flags=re.IGNORECASE)
        main, *suffix = re.split(r" - |: ", name, maxsplit=1)
        # Compare a complete name to a longer title, never two conflicting subtitles.
        # Avoid dropping an installment number or edition qualifier.
        if suffix and re.search(r"\d|\b(?:I+|IV|VI*|volume|vol|part|edition|disk|data|plus)\b|\+",
                                suffix[0], re.IGNORECASE):
            continue
        if len(key := _music_name(main)) >= 5:
            yield key, bool(suffix)


def matches(report, rows):
    """Use existing IDs first. For new links, require a unique two-way match."""
    by_name, shortened = defaultdict(set), defaultdict(set)
    credits = {}
    for key, row in rows.items():
        credits[key] = {_company(row[k]) for k in ("Developer", "Publisher")} - {""}
        for name in _titles([row["Name"], *row["Aliases"]], credits[key]):
            by_name[name].add(key)
        for variant in _short_titles([row["Name"], *row["Aliases"]]):
            shortened[variant].add(key)
    proposed, secondary = {}, {}
    reserved = Counter(g.get("boxId") for g in report["software"])
    for game in report["software"]:
        current = game.get("boxId")
        if current:
            if current in rows and reserved[current] == 1:
                proposed[game["key"]] = current
            continue
        years, companies = _facts(game, report["records"])
        candidates = set().union(*(by_name[n] for n in _titles(game["names"], companies)))
        same_year = {i for i in candidates if dated(rows[i])[:4] in years}
        same_company = {i for i in candidates if credits[i] & companies}
        if same_year:
            hits = same_company & same_year or (set() if same_company else same_year)
        else:
            hits = {i for i in same_company if not years or not dated(rows[i]) or any(
                abs(int(y) - int(dated(rows[i])[:4])) <= 2 for y in years)}
        if not candidates and years and companies:
            possible = set()
            for title, qualified in _short_titles(game["names"]):
                possible.update(shortened[title, False])
                if not qualified:
                    possible.update(shortened[title, True])
            possible = {k for k in possible if companies & credits[k] and dated(rows[k])[:4] in years}
            if len(possible) == 1:
                secondary[game["key"]] = next(iter(possible))
        if len(hits) == 1:
            key, = hits
            if key not in reserved:
                proposed[game["key"]] = key
    claimed = set(proposed.values()) | set(reserved)
    proposed.update({k: v for k, v in secondary.items() if v not in claimed})
    uses = Counter(proposed.values())
    return {k: v for k, v in proposed.items() if uses[v] == 1}


def _gaps(game, pages):
    tags = {i["kind"] for k in game["recordIds"] for i in pages[k]["artwork"] if "local" in i}
    if not tags.intersection({"box", "package"}):
        yield "cover"
    if "screen" not in tags:
        yield "screen"


def _images(row, gap, platform):
    types = ("Box - Front", "Cart - Front", "Disc") if gap == "cover" else ("Screenshot - Game Title",)
    if gap == "screen" and platform != "pc98":
        types += ("Screenshot - Gameplay",)
    for kind in types:
        for image in row.get("images", ()):
            if image["Type"] == kind and valid_filename(image["FileName"]):
                yield image


def _thumb_index(paths):
    result = defaultdict(list)
    for path in paths:
        if path.parent.name not in KINDS or path.suffix != ".png":
            continue
        title, _, attrs = path.stem.partition(" (")
        if re.search(r"\b(demo|beta|promo|preview|proto|compilation|unreleased)\b", attrs, re.IGNORECASE):
            continue
        year = re.match(r"[12]\d{3}\)", attrs)
        key = _music_name(title)
        if key:
            result[key].append((KINDS[path.parent.name], year[0][:4] if year else "", path))
    return result


def thumbnails(report, paths):
    platform = report["platform"]
    by_title = _thumb_index(paths)
    games, pages = report["software"], report["records"]
    owners = Counter(key for g in games for key in set(map(_music_name, g["names"])))
    for game in games:
        years, _ = _facts(game, pages)
        needs = set(_gaps(game, pages))
        options = defaultdict(list)
        for key in map(_music_name, game["names"]):
            if owners[key] != 1:
                continue
            for kind, year, path in by_title.get(key, ()):
                if year and years and year not in years or platform == "pc98" and kind == "Screenshot - Gameplay":
                    continue
                gap = "cover" if kind == "Box - Front" else "screen"
                if gap in needs:
                    options[gap].append((year not in years, "[" in path.name, len(path.name), path, kind))
        for gap, choices in options.items():
            *_, path, kind = min(choices)
            yield game, gap, path, kind


def _openretro(path):
    if not path.is_file():
        return {}
    with gzip.open(path) as source:
        games = json.load(source)
    result = defaultdict(list)
    for key, row in games.items():
        hol = LEGACY_ID.fullmatch(row.get("hol_url", ""))
        if row.get("platform") != "Amiga" or row.get("publish") != "1" or not hol:
            continue
        description = row.get("__long_description") or row.get("description")
        if description:
            result[hol[1]].append((key, description))
    return {k: v[0] for k, v in result.items() if len(v) == 1}


def _description(text, source, key):
    paragraphs = [" ".join(p.split()) for p in text.splitlines() if p.strip()]
    return {"text": "\n\n".join(paragraphs), "source": source, "id": key}


def enrich(report, boxes, cache=CACHE, *, fetch=False):
    """Retain the primary galleries. Add at most one missing cover and screen per game."""
    platform = report["platform"]
    games, pages = report["software"], report["records"]
    rows = BoxTitles(boxes, platform).rows
    ids = matches(report, rows)
    extras = _openretro(cache.parent / "openretro-amiga.json.gz") if platform == "amiga" else {}
    directory = cache.parent / "thumbnail-source" / THUMBNAILS[platform]
    local = {(g["key"], gap): (path, kind) for g, gap, path, kind in thumbnails(report, directory.glob("*/*.png"))}
    library = LaunchBoxImageCache(cache.parent / "computer-launchbox")
    pending, requests = {}, []
    for game in games:
        key = game["key"]
        box = ids.get(key)
        row = rows.get(box, {})
        if not game.get("description"):
            if text := row.get("Overview", "").strip():
                game["description"] = _description(text, "LaunchBox", box)
            elif extra := extras.get(pages[game["recordIds"][0]].get("holId")):
                game["description"] = _description(extra[1], "OpenRetro", extra[0])
        for gap in _gaps(game, pages):
            choices = []
            if thumb := local.get((key, gap)):
                choices.append((*thumb, None))
            disk = any(image["kind"] == "disk" and "local" in image
                       for k in game["recordIds"] for image in pages[k]["artwork"])
            for image in _images(row, gap, platform):
                if disk and image["Type"] in {"Disc", "Cart - Front"}:
                    continue
                path = library.root / image["FileName"]
                if not choices and not path.is_file():
                    pending[path.name] = image.get("CRC32")
                choices.append((path, image["Type"], image))
            if choices:
                requests.append((game, choices))
    if fetch and pending:
        fetch_launchbox(library, pending)
        # Try an independent scan if the primary file has changed since the XML snapshot.
        alternatives = {path.name: image.get("CRC32") for _, choices in requests
                        if len(choices) > 1 and not choices[0][0].is_file()
                        for path, _, image in choices[1:2] if image and not path.is_file()}
        if alternatives:
            fetch_launchbox(library, alternatives)

    for game, choices in requests:
        for path, kind, image in choices:
            try:
                facts = store_local(cache, platform, path, image.get("CRC32") if image else None)
            except (OSError, ValueError):
                continue
            tag, caption = CAPTIONS[kind]
            source = "LaunchBox" if image else "Libretro"
            picture = {"kind": tag, "caption": caption + " · " + source, "local": facts, "source": source,
                       "original": path.name, "supplement": True}
            pages[game["recordIds"][0]]["artwork"].append(picture)
            break
    tags = [{i["kind"] for k in g["recordIds"] for i in pages[k]["artwork"] if "local" in i} for g in games]
    extra = {i["local"]["sha256"]: i["local"] for page in pages.values()
             for i in page["artwork"] if i.get("supplement")}
    descriptions = Counter(g["description"]["source"] for g in games if g.get("description"))
    report["summary"].update(
        gamesWithArtwork=sum(bool(t) for t in tags), gamesWithScreens=sum("screen" in t for t in tags),
        gamesWithScans=sum(bool(t & {"box", "disk", "package"}) for t in tags),
        descriptions=dict(descriptions),
        supplementalArtwork={"images": len(extra), "bytes": sum(i["bytes"] for i in extra.values())},
    )
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reports", type=Path, default=REPORTS)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--cache", type=Path, default=CACHE)
    parser.add_argument("--launchbox", type=Path, help="Refresh metadata from a local Metadata.zip")
    parser.add_argument("--fetch", action="store_true", help="Request missing scans from the LaunchBox image cache")
    parser.add_argument("--platform", action="append", choices=THUMBNAILS)
    args = parser.parse_args()
    boxes = box_index(args.cache.parent, args.launchbox, overviews=True)
    for platform in args.platform or THUMBNAILS:
        filename = f"{platform}-media.json"
        report = json.loads((args.reports / filename).read_bytes())
        if report["platform"] != platform:
            parser.error("Incorrect platform")
        enrich(report, boxes, args.cache, fetch=args.fetch)
        write_report(args.output / filename, report)
        print(platform, report["summary"]["descriptions"], report["summary"]["supplementalArtwork"], flush=True)


if __name__ == "__main__":
    main()
