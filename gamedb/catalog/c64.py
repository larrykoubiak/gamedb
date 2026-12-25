"""Preserved Commodore 64 releases, physical media evidence and existing HVSC metadata."""

import csv
import gzip
import json
import re
from collections import defaultdict
from pathlib import Path
from urllib.parse import quote

from gamedb.config import PROJECT_ROOT
from gamedb.vgm.tags import sid_tags

from .computer_releases import (
    Roster,
    clean,
    dated,
    keys,
    name_key,
    title_first,
    unique,
    values,
)

ALIASES = PROJECT_ROOT / "reference/c64_software_aliases.csv"
ADDONS = {"195", "8173", "8179", "8185", "8191", "11493", "20880", "27829", "33777", "35614", "37977",
          "38879", "38889", "38903", "42477", "43834"}
OTHER = {"29418", "34623", "11044"}  # Compilation, construction kit, music software.
DISPLAY = {"38292": "Transylvania", "21520": "HES Games"}
DIST = "Retail, Budget or Compilation (with name)"
COMPANY = "Publisher and/or Developer"
EXCLUDE_MEDIUM = re.compile(
    r"\[BIOS\]|\((?:Program|Proto|Beta|[^)]*Compilation|Demo|Promo|Sample|Diskmag|Addon|C128|Aftermarket|Unl)\b", re.IGNORECASE
)
REGIONS = {"USA": "United States", "Europe": "Europe", "Germany": "Germany", "France": "France",
           "Spain": "Spain", "Japan": "Japan", "UK": "United Kingdom"}
YEAR = re.compile(r"(?:19|20)\d{2}(?![?\d])")
# Disambiguate sources with identical spelling but unrelated programs.
ALTERNATE = {"3872": ["James Bond 007: Licence to Kill"], "20607": ["IK+"],
             "14782": ["Last Ninja 2"], "17033": ["The Living Daylights"], "49920": ["Last Ninja Remix"]}
TYPES = {"tap": "Tape", "crt": "Cartridge"}
MEDIA = {"5.25 dsdd": "Disk", "cartridge": "Cartridge", "compact cassette": "Tape", "compact cassete": "Tape"}

# Reviewed D64 directory entries. Only the exact set in TOSEC filename order
# qualifies, since another dump of the same game may already be in play order.
SIDE_ORDER = {
    # Dragon Wars: DRAGON.WARS3, 4, 5, documentation, 1 (loader), 2.
    ("f2b1481e47c6651a76f7f660549efe1dd2b326bf", "fe5f8f8b9e6ff610f88424457839254a738fde64",
     "d09bb76dbfe0233fdc01490954ab385d7b8f9118", "14dd48ba84472873c00a7d4879a3ad2f96fc11eb",
     "02074d3027ef2d6d56feae97f0e890709963253b", "0f956e96a0d6bfd4c9de5c875bd3fcddcc83126c"): (5, 6, 1, 2, 3, 4),
    # Familienduell: only the second side has the game loader.
    ("517607e0bd13edf2fc9414fa13a09f2bf6211ca9", "7d60679cf3774eedbe6edcef27d30a02ffd70170"): (2, 1),
}


def _links(records, path):
    with path.open(encoding="utf-8", newline="") as stream:
        links = {}
        for row in csv.DictReader(stream):
            root, other = row["primary"], row["edition"]
            if root not in records or other not in records:
                continue
            if (root in links or other in links or records[root]["title"] != row["title"]
                    or records[other]["title"] != row["local_title"]):
                raise ValueError(f"Check Preservation64 grouping {root}/{other}")
            links[other] = root
    return links


def _year(raw):
    match = YEAR.search((raw or "").partition("(")[0])
    return match[0] if match else ""


def _release_copy(entry):
    label = entry[DIST]
    return not ("c64" not in entry["Platform"].casefold() or entry["kind"] not in {"Retail", "Budget"}
            or not re.match(r"^(?:retail|budget)\b", label, re.IGNORECASE) or "?" in label
            or re.search(r"preview|review copy|not for resale", label, re.IGNORECASE)
            or re.search(r"\b(demo|prototype|beta|preview|unreleased)\b", entry.get("Title", ""), re.IGNORECASE))


def credit_names(credits):
    """Split Preservation64's combined publisher and developer field."""
    return [s.strip() for s in re.split(r", | / ", credits)
            if s.strip(" .").casefold() not in ("inc", "ltd", "corp", "co", "gmbh", "llc")]


def game_languages(fields):
    """Keep box and manual languages out of the game's language list."""
    languages = set()
    for label in fields.get("Language", ()):
        for part in re.split(r"[,/;]", label.casefold()):
            if re.search(r"\b(?:manual|box|cover)\b", part):
                break
            language = re.sub(r"^game\b[:\s]*", "", part.strip())
            if language.isalpha():
                languages.add(language.capitalize())
    return languages


def _preserved_editions(page):
    # Identical dump contributions must not become separate release rows.
    unique_copies = {}
    for entry in page["entries"]:
        if _release_copy(entry):
            identity = tuple(entry.get(k, "") for k in ("kind", "market", "Year", COMPANY, "Language(s)", "Media Type",
                                                       "NTSC or PAL", "Disk(s)", "Title"))
            unique_copies.setdefault(identity, entry)
    slug = quote(page["title"].replace(" ", "_"), safe="")
    for number, item in enumerate(unique_copies.values(), 1):
        region = REGIONS.get(item["market"], item["market"])
        year = _year(item["Year"])
        title = clean(item.get("Title")) or page["title"]
        if str(page["id"]) == "5399" and title == "Mutants":
            title = page["title"]  # Mistitled table on the Mugsy's Revenge page.
        medium = MEDIA[item["Media Type"].casefold()]
        label = " · ".join(filter(None, (region, medium, item["kind"], year, title)))
        company = item[COMPANY].partition(", Programmed by")[0].partition(", <br>Portions")[0]
        if "<br>" in company:
            parts = company.split("<br>")
            prefix = {"United States": "US: ", "Europe": "EU: "}.get(region)
            company = next((p.removeprefix(prefix) for p in parts if prefix and p.startswith(prefix)), " / ".join(parts))
        fields = values(Country=region, Year=year, Publisher_or_developer=company, Distribution=item["kind"],
                        Language=item["Language(s)"], Medium=medium, Disks=item["Disk(s)"] if medium == "Disk" else "",
                        Video=item["NTSC or PAL"])
        yield {"record": f"preservation64-{page['id']}-{number}", "title": title, "fields": fields, "year": year,
               "markets": [region] if region else [], "publisher": clean(company), "label": label,
               "url": "https://preservation64.de/index.php?title=" + slug, "hardware": [medium], "artwork": []}


def _media_sets(directory, boxes):
    """Require a verified original medium plus a released game and an original front scan."""
    path = directory / "c64-originals.json"
    by_game = defaultdict(list)
    if not path.is_file():
        return by_game
    seen = set()
    for source in json.loads(path.read_bytes()):
        filename = source["file"]
        if source["kind"] not in TYPES or EXCLUDE_MEDIUM.search(filename):
            continue
        name, _, suffix = filename.partition(" (")
        regions = [REGIONS[k] for k in suffix.partition(")")[0].split(", ") if k in REGIONS]
        if not regions or source["region"] not in suffix.partition(")")[0].split(", "):
            continue
        box = boxes.match([name], set())
        if not box:
            continue
        game = boxes.rows[box]
        year = _year(dated(game))
        if (not year or not clean(game["Publisher"]) or not game["Genres"] or "Compilation" in game["Genres"]
                or not any(i["Type"] == "Box - Front" for i in game["images"])):
            continue
        medium = TYPES[source["kind"]]
        identity = (box, medium, tuple(regions), "Budget" in filename)
        if identity in seen:
            continue
        seen.add(identity)
        fields = values(Country=regions, Year=year, Publisher=game["Publisher"], Developer=game["Developer"],
                        Medium=medium, Distribution="Budget" if "Budget" in filename else None)
        by_game[box].append({"record": f"{source['kind']}-{source['crc']}", "title": title_first(name),
                            "fields": fields, "year": year, "publisher": game["Publisher"], "markets": regions,
                            "hardware": [medium], "label": " · ".join([", ".join(regions), medium, year]),
                            "url": "https://gamesdb.launchbox-app.com/games/dbid/" + box, "artwork": []})
    return by_game


def c64_roster(source, boxes, directory, aliases=ALIASES):
    result = Roster("c64")
    pages = source["preservation64"]
    groups = defaultdict(list)
    links = _links(pages, aliases)
    media = _media_sets(directory, boxes)
    for k, page in pages.items():
        if k != str(page["id"]) or not k.isdecimal():
            raise ValueError("Invalid Preservation64 ID")
        editions = list(_preserved_editions(page))
        if not editions or k in ADDONS or k in OTHER:
            reason = "Add-on" if k in ADDONS else "Compilation or utility" if k in OTHER else "No retail or budget game copy"
            result.hold(k, page["title"], reason)
            continue
        groups[links.get(k, k)].append((k, editions))
    entries, box_owners, name_owners = {}, defaultdict(list), defaultdict(list)
    for anchor, group in groups.items():
        group.sort(key=lambda pair: pair[0] != anchor)
        title = DISPLAY.get(anchor) or re.sub(r" \(PAL\)$", "", pages[anchor]["title"])
        editions = [e for _, records in group for e in records]
        names = unique([title, *ALTERNATE.get(anchor, ()), *(pages[k]["title"] for k, _ in group),
                        *(e["title"] for e in editions)])
        companies = [c for e in editions for c in credit_names(e["publisher"])]
        years = {e["year"] for e in editions}
        box = boxes.match(names, years, companies)
        if not box and (candidate := boxes.match(names, (), companies)):
            # Disk copyright dates and other releases can be a year apart. Require
            # an independent matching publisher or development credit as well.
            ref = boxes.rows[candidate]
            year = _year(dated(ref))
            if (year and any(y and abs(int(y) - int(year)) == 1 for y in years)
                    and any(_credit_matches(label, keys(companies))
                            for label in keys([ref["Publisher"], ref["Developer"]]))):
                box = candidate
        if box:
            box_owners[box].append(anchor)
        entries[anchor] = (title, names, editions, box)
        for key in keys(names):
            name_owners[key].append(anchor)

    for anchor, (title, names, editions, box) in entries.items():
        if box and len(box_owners[box]) > 1:
            box = None
        if box:
            years = {e["year"] for e in editions if e["year"]}
            for record in media.pop(box, []):
                # The verified file establishes medium and market. LaunchBox
                # sometimes dates the original game instead of this port.
                if years and record["year"] not in years:
                    record["fields"]["LaunchBox year"] = record["fields"].pop("Year")
                    record["label"] = record["label"].removesuffix(" · " + record["year"])
                    record["year"] = ""
                editions.append(record)
            data = boxes.rows[box]
            names.extend([data["Name"], *data["Aliases"]])
            for e in editions:
                e["fields"].update(values(Genre=data["Genres"].split("; ")))
        result.add("disk-" + anchor, title, names, editions, box=box)
    for box, editions in media.items():
        data = boxes.rows[box]
        names = unique([data["Name"], *data["Aliases"], *(e["title"] for e in editions)])
        if any(k in name_owners for k in keys(names)) or box in box_owners:
            result.hold(box, data["Name"], "Check identity against disk editions")
            continue
        for e in editions:
            e["fields"].update(values(Genre=data["Genres"].split("; ")))
        result.add("media-" + box, data["Name"], names, editions, box=box)
    return result.report()


def _sid_name(title):
    return name_key(re.sub(r"^the\s+", "", title_first(title), flags=re.IGNORECASE))


def _sid_credits(game, pages):
    labels = defaultdict(set)
    for record in game["recordIds"]:
        page = pages[record]
        if year := page["year"]:
            labels[year].update(keys([*credit_names(page["publisher"]), *page["fields"].get("Developer", ())]))
    return labels


def _credit_matches(label, companies):
    # The PSID copyright field only holds 32 bytes. Allow abbreviated company names.
    return any(c == label or (min(len(c), len(label)) >= 4 and (c.startswith(label) or label.startswith(c)))
               for c in companies)


def _lengths(directory):
    index = directory / "DOCUMENTS/Songlengths.md5"
    by_path = {}
    if not index.is_file():
        return by_path
    current = ""
    with index.open(encoding="utf-8", errors="replace") as stream:
        for line in stream:
            if line.startswith("; /"):
                current = line[3:].rstrip()
            elif current and "=" in line:
                durations = []
                for stamp in line.partition("=")[2].split():
                    match = re.fullmatch(r"(\d+):([0-5]\d)(?:\.(\d{1,3}))?", stamp)
                    if not match:
                        break
                    durations.append((60 * int(match[1]) + int(match[2])) * 1000
                                     + int((match[3] or "").ljust(3, "0")))
                else:
                    by_path[current] = durations
                current = ""
    return by_path


def _sid_asset(track, library, lengths):
    relative = Path(track["source_path"])
    if (relative.parts[:1] != ("C64Music",) or relative.suffix.lower() != ".sid"
            or ".." in relative.parts or track.get("member_name")):
        return None
    local = relative.relative_to("C64Music")
    path = (library / local).resolve()
    if not path.is_relative_to(library) or not path.is_file():
        return None
    info = path.stat()
    if info.st_size != track["size_bytes"] or info.st_mtime_ns != track["mtime_ns"]:
        return None
    with path.open("rb") as stream:
        header = stream.read(124)
    tags = sid_tags(header)
    if not tags or any(track[k] != value for k, value in tags.items()):
        return None
    start = int.from_bytes(header[16:18], "big")
    if not 1 <= start <= tags["subsongs"] <= 256:
        return None
    asset = {k: track[k] for k in ("key", "format", "name", "subsongs")}
    asset["defaultSubsong"] = start
    times = lengths.get(local.as_posix(), [])
    if len(times) == tags["subsongs"]:
        asset["subsongDurationsMs"] = times
    return asset


def add_sid(roster, inventory, root):
    """Reference existing local HVSC assets only after matching the title, year and company."""
    library = (root / "C64Music").resolve()
    lengths = _lengths(library)
    candidates, credits = defaultdict(list), {}
    for game in roster["software"]:
        for name in set(map(_sid_name, game["names"])) - {""}:
            candidates[name].append(game)
        credits[game["key"]] = _sid_credits(game, roster["records"])
    seen = set()
    with gzip.open(inventory, "rt", encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            track = row["detail"]
            if track.get("format") != "sid" or track["key"] in seen:
                continue
            games = candidates.get(_sid_name(track.get("album") or ""), [])
            copyright = re.fullmatch(r"(\d{4})\s+(.+)", track.get("copyright") or "")
            if not games or not copyright:
                continue
            label = name_key(copyright[2])
            owners = [g for g in games if _credit_matches(label, credits[g["key"]].get(copyright[1], ()))]
            if len(owners) != 1 or not (asset := _sid_asset(track, library, lengths)):
                continue
            seen.add(track["key"])
            owner = owners[0]
            owner.setdefault("soundtrackLinks", []).append({
                "key": row["albumKey"], "title": owner["title"], "collection": "C64Music",
                "formats": {"sid": 1}, "sourceEvidence": {"composer": track["artist"]}, "tracks": [asset],
            })
