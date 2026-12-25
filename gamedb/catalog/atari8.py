"""Atarimania's commercial Atari 400/800/XL/XE games and their regional editions."""

import csv
import re
from collections import defaultdict

from gamedb.config import PROJECT_ROOT

from .computer_artwork import image_key, local_image, missing_images, primary_images
from .computer_cache import page_targets
from .computer_metadata import read_details
from .computer_releases import Roster, name_key, title_first, unique, values

# Atarimania also uses "different title" links for related programs. Only
# follow reviewed changes of name, and only with a reciprocal edition link.
RENAMED = {("30", "37785"), ("3655", "5671"), ("3013", "42976")}
ALIASES = PROJECT_ROOT / "reference/atari8_software_aliases.csv"
EXTRA = re.compile(
    r"^\[(?:PREV|COMP)\]|\bSampler\b|\bSource Code\b|\bScenario Editor\b|^Sample Cassette$"
    r"|\b(?:Data|Scenery|Demo|Demonstration|Utility|Scenario|Shipyard|Accessory) (?:Disk|Tape)s?\b"
    r"|^Micro League Baseball - |^(?:Double|Triple|Value|Introductory Three)[ -]Pack\b"
    r"|^Educational System Master Cartridge$|^Basic Scientific Subroutines|^Programmer Aids",
    re.IGNORECASE,
)


def _members(pages):
    adjacency = defaultdict(set)
    for k, page in pages.items():
        for other in page.get("otherVersions", []):
            if (other in pages and k in pages[other].get("otherVersions", [])
                    and name_key(page["title"]) == name_key(pages[other]["title"])):
                adjacency[k].add(other)
    for k, other in RENAMED:
        if (other in pages.get(k, {}).get("otherTitles", []) and k in pages.get(other, {}).get("otherTitles", [])):
            adjacency[k].add(other)
            adjacency[other].add(k)
    # A few reissues and UK/US pairs have no links. Require the exact reviewed
    # title on both pages. Other same-name games can have unrelated authors.
    with ALIASES.open(encoding="utf-8", newline="") as stream:
        for link in csv.DictReader(stream):
            k, other = link["primary"], link["edition"]
            if k not in pages or other not in pages:
                continue
            if not pages[k]["title"] == pages[other]["title"] == link["title"]:
                raise ValueError(f"Check Atari 8-bit editions {k} and {other}")
            adjacency[k].add(other)
            adjacency[other].add(k)
    seen = set()
    for k in sorted(pages, key=int):
        if k in seen:
            continue
        members = {k}
        stack = [k]
        while stack:
            found = adjacency[stack.pop()] - members
            members.update(found)
            stack.extend(found)
        seen.update(members)
        yield sorted(members, key=int)


def _edition(page):
    fields = values(**page["fields"])
    if "Language" in fields:
        fields["Programming language"] = fields.pop("Language")
    markets = unique("United States" if name == "USA" else name for name in fields.get("Country", ()))
    if markets:
        fields["Country"] = markets
    publisher = ", ".join(fields.get("Publisher", ()))
    year = next(iter(fields.get("Year", ())), "")
    title = title_first(" ".join(page["title"].split()))
    label = " · ".join(filter(None, (", ".join(markets), year, publisher)))
    return {**page, "title": title, "publisher": publisher, "year": year,
            "hardware": fields.get("Medium", []), "fields": fields, "label": label, "markets": markets}


def atari8_roster(roster, cache, boxes):
    result = Roster("atari8")
    pages = {}
    targets = dict(page_targets(roster))
    if len(targets) != len(roster["listings"]):
        raise ValueError("Duplicate Atari 8-bit source record")
    for k, url in targets.items():
        page = read_details(cache, "atari8", k, url)
        if not page:
            result.pending.append({"record": k, "url": url})
        elif EXTRA.search(page["title"]):
            result.hold(k, page["title"], "Compilation, preview or extra")
        else:
            pages[k] = _edition(page)
    for ids in _members(pages):
        editions = sorted((pages[k] for k in ids), key=lambda p: (p["year"] or "9999", int(p["record"])))
        genres = {g for e in editions for g in e["fields"].get("Genre", ())}
        if not genres or all(g in {"Various", "Education - Computing"} or g.startswith("Miscellaneous") for g in genres):
            for page in editions:
                result.hold(page["record"], page["title"], "Check game category or compilation")
            continue
        names = unique(e["title"] for e in editions)
        years = {e["year"] for e in editions}
        labels = [c for e in editions for key in ("Publisher", "Developer") for c in e["fields"].get(key, ())]
        box = boxes.match(names, years, labels)
        if box and name_key(boxes.rows[box]["Name"]) == name_key(names[0]):
            names.append(boxes.rows[box]["Name"])
        result.add(ids[0], "M.U.L.E." if "3588" in ids else names[0], names, editions, box=box)
    return result.report()


def add_atari_art(roster, cache, group):
    for game in roster["software"]:
        for record in game["recordIds"]:
            for item in roster["records"][record]["artwork"]:
                if "url" in item and (local := local_image(cache, "atari8", item["url"])):
                    item["local"] = local
                    group[game["key"]].add(item["kind"])


def gallery_gaps(roster, cache, installed):
    """Fill at most one scan and one screenshot per game from the original edition galleries."""
    seen = set()
    for game in sorted(roster["software"], key=lambda g: len(installed[g["key"]])):
        present = installed[game["key"]]
        for record in game["recordIds"]:
            page = roster["records"][record]
            for item in primary_images(page["artwork"], missing_images(cache, "atari8", page["artwork"])):
                url = item["url"]
                kind = item["kind"]
                if kind in present:
                    continue
                identity = image_key("atari8", url)
                if identity not in seen and not local_image(cache, "atari8", url):
                    seen.add(identity)
                    yield page["url"], url
                if local_image(cache, "atari8", url):
                    present.add(kind)
