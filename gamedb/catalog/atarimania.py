"""Read commercial Atari ST release metadata from public Atarimania listings."""

import csv
import re
from collections import defaultdict
from urllib.parse import parse_qsl, urljoin, urlsplit

from bs4 import BeautifulSoup

from gamedb.config import PROJECT_ROOT
from gamedb.launchbox.matching import title_key

from .references import read_index
from .retail_source import cell_text, known_credit

SITE = "https://www.atarimania.com"
LISTING = f"{SITE}/machines/atari-st"
MACHINES = {"atarist": "atari-st", "atari8": "atari-400-800-xl-xe"}
LICENSES = {4: "Commercial", 5: "On Commercial Compilation Only"}
PAGE_SIZE = 200
ST_MODELS = {"st", "ste", "ste only", "ste enhanced", "mega st", "mega ste"}
REISSUES = {"budget", "re-release"}
RELEASE_LABELS = REISSUES | {
    "licenceware", "falcon030", "tt030", "limited ed", "single sided", "doublesided", "soft pack",
    "steel box", "one disk", "different menu", "stand alone", "bundle", "registered", "cd-rom",
    "monochrome", "mono", "color", "512k version",
}
REVISION = re.compile(r"(?:[a-z]{3} )?(?:v[. ]?)?\d+(?:\.\d+)+", re.IGNORECASE)
UNRELEASED = re.compile(r"\b(advertised/mia|demo|preview|prototype|review copy|unreleased|wip)\b", re.IGNORECASE)
TITLE_LABEL = re.compile(r"\s+\[([^\[\]]+)\]$")
EXACT_YEAR = re.compile(r"\d{4}")
LOCAL_TITLES = PROJECT_ROOT / "reference/atarist_software_aliases.csv"


def _publisher(row):
    publisher = row["publisher"]
    return title_key(publisher) if known_credit(publisher) and not publisher.startswith("[") else ""


def _release_row(link, page_id, license_id, machine="atari-st"):
    row = link.find_parent("li")
    fields = defaultdict(list)
    for value in row.select(f'a[href^="/machines/{machine}?"]'):
        filters = dict(parse_qsl(urlsplit(value["href"]).query))
        if "country" in filters:
            flag = value.find("img", alt=True)
            if flag is not None and (name := flag["alt"].strip()) and name.casefold() != "[unknown]":
                fields["country"].append("United States" if name == "USA" else name)
        else:
            for name in ("publisher", "year", "genre", "stMachine"):
                if name in filters:
                    fields[name].append(cell_text(value))

    description = cell_text(link)
    label = TITLE_LABEL.search(description)
    qualifier = label[1].casefold() if label else ""
    title = description[:label.start()] if qualifier in RELEASE_LABELS or REVISION.fullmatch(qualifier) else description
    record = link["href"].rsplit("-", 1)[-1]
    if not record.isdecimal() or not title:
        raise ValueError(f"Invalid Atarimania record on {page_id}")
    return {
        "source": page_id, "record": record,
        "url": urljoin(SITE, link["href"]), "title": title,
        "sourceTitle": description, "publisher": next(iter(fields["publisher"]), ""),
        "year": next(iter(fields["year"]), ""), "genre": next(iter(fields["genre"]), ""),
        "regions": list(dict.fromkeys(fields["country"])), "hardware": fields["stMachine"],
        "distribution": "budget" if qualifier in REISSUES else LICENSES[license_id],
        "qualifiers": [label[1]] if label else [], "cloneOf": None, "alternateTitles": [],
    }


def _listing_page(directory, license_id, number, machine="atari-st"):
    name = f"license-{license_id}-page-{number}"
    url = f"{SITE}/machines/{machine}?license={license_id}&per={PAGE_SIZE}"
    if number > 1:
        url += f"&page={number}"
    source = read_index(directory / f"{name}.html", url)
    page = BeautifulSoup(source.content, "html.parser")
    heading = page.select_one("main h1")
    count = heading.find_previous_sibling("p") if heading else None
    total = re.fullmatch(r"([0-9,]+)\s+games?", cell_text(count), re.IGNORECASE) if count else None
    active_filter = page.select_one(f'a[aria-label="Remove filter License: {LICENSES[license_id]}"]')
    if total is None or active_filter is None:
        raise ValueError(f"Unexpected Atarimania listing at {url}")
    links = page.select(f'li a[title][href^="/games/{machine}-games-"]')
    page_id = f"atarimania-{name}"
    releases = [_release_row(link, page_id, license_id, machine) for link in links]
    return int(total[1].replace(",", "")), releases, {"id": page_id, "url": url, "sha256": source.digest}


def read_listings(directory, platform):
    machine = MACHINES[platform]
    sources, rows = [], []
    for license_id in LICENSES:
        total, first, source = _listing_page(directory, license_id, 1, machine)
        sources.append(source)
        records = list(first)
        for number in range(2, (total + PAGE_SIZE - 1) // PAGE_SIZE + 1):
            reported, releases, source = _listing_page(directory, license_id, number, machine)
            if reported != total:
                raise ValueError(f"Atarimania listing count changed between pages for license {license_id}")
            sources.append(source)
            records.extend(releases)
        if len(records) != total or len({row["record"] for row in records}) != total:
            raise ValueError(f"Incomplete or repeated Atarimania entries for license {license_id}")
        rows.extend(records)
    if len({row["record"] for row in rows}) != len(rows):
        raise ValueError("Atarimania commercial lists contain overlapping record IDs")
    return rows, sources


def read_st_listings(directory):
    return read_listings(directory, "atarist")


def _original_groups(originals):
    """Keep homonyms apart when publishers compete in the same edition market."""
    by_release = defaultdict(list)
    for row in originals:
        year, genre = row["year"], row["genre"]
        claim = (year, genre, "") if EXACT_YEAR.fullmatch(year) and genre else (year, genre, _publisher(row))
        by_release[claim].append(row)

    for releases in by_release.values():
        by_publisher, by_region = defaultdict(list), defaultdict(set)
        for row in releases:
            publisher = _publisher(row)
            by_publisher[publisher].append(row)
            for region in row["regions"]:
                by_region[region].add(publisher)
        if any(len({name for name in names if name}) > 1 for names in by_region.values()):
            yield from by_publisher.values()
        else:
            yield releases


def _release_groups(originals):
    """Consolidate later releases with the same title, publisher and genre."""
    groups = []
    for group in _original_groups(originals):
        credits = {(_publisher(row), row["genre"]) for row in group if _publisher(row) and row["genre"]}
        matches = [items for items in groups if any((_publisher(row), row["genre"]) in credits for row in items)]
        if matches:
            for other in matches:
                groups.remove(other)
                group.extend(other)
        groups.append(group)
    return groups


def st_works(rows):
    titles, excluded = defaultdict(list), []
    for row in rows:
        if any(UNRELEASED.search(label) for label in row["qualifiers"]):
            excluded.append({**row, "reason": "Preview or unreleased software"})
        elif any(label.casefold() in {"arcade cabinet", "coverdisk", "magazine"} for label in row["qualifiers"]):
            excluded.append({**row, "reason": "Arcade or magazine edition"})
        elif row["hardware"] and not ST_MODELS.intersection(name.casefold() for name in row["hardware"]):
            excluded.append({**row, "reason": "Listed for TT or Falcon without ST compatibility"})
        else:
            titles[title_key(row["title"].replace("+", " plus "))].append(row)

    works, identity_review = {}, []
    for editions in titles.values():
        originals = [row for row in editions if row["distribution"] != "budget"]
        groups = _release_groups(originals or editions)
        anchors = {min(group, key=lambda row: int(row["record"]))["record"]: group for group in groups}
        if originals:
            publishers, genres = defaultdict(set), defaultdict(set)
            for anchor, group in anchors.items():
                for row in group:
                    if publisher := _publisher(row):
                        publishers[publisher].add(anchor)
                    if row["genre"]:
                        genres[row["genre"]].add(anchor)
            for edition in editions:
                if edition["distribution"] != "budget":
                    continue
                candidates = genres.get(edition["genre"]) or anchors.keys()
                candidates = candidates & publishers[_publisher(edition)] or candidates
                if len(candidates) == 1:
                    anchors[next(iter(candidates))].append(edition)
                else:
                    identity_review.append({**edition, "candidateRecords": sorted(candidates)})
        works.update((("atarimania-st", record), group) for record, group in anchors.items())
    return works, identity_review, excluded


def detailed_st_works(rows, pages):
    """Use Atarimania's reciprocal edition links when all source pages are present."""
    groups = defaultdict(list)
    identities = {}
    for record, row in rows.items():
        page = pages[record]
        fields = page["fields"]
        title = " ".join(page["title"].split())
        # The listing concatenates the title and Version, including plain
        # numerals. Never strip a possible sequel number by pattern.
        edition = {**row, "title": title}
        if version := fields.get("Version"):
            edition["version"] = version[0]
            edition["qualifiers"] = list(dict.fromkeys([*row["qualifiers"], version[0].strip("[]")]))
        peers = {other for other in page.get("otherVersions", ())
                 if other in rows and record in pages[other].get("otherVersions", ())
                 and " ".join(pages[other]["title"].split()) == title}
        # The "different title" sections also point at sequels and add-ons.
        # A same-title group has the same complete peer set on every page.
        identity = frozenset({record, *peers})
        if not peers and _publisher(row) and EXACT_YEAR.fullmatch(row["year"]) and row["genre"]:
            # Some single- and double-sided releases are unlinked. Require
            # both developer and programmer credits as well as release facts.
            developer = tuple(sorted(fields.get("Developer", ())))
            coders = tuple(sorted(fields.get("Coder(s)", ())))
            if developer and coders:
                facts = (title, _publisher(row), row["year"], row["genre"], developer, coders)
                identity = identities.setdefault(facts, identity)
        groups[identity].append(edition)

    works = {}
    for group in groups.values():
        group.sort(key=lambda e: (e["distribution"] == "budget", int(e["record"])))
        works["atarimania-st", group[0]["record"]] = group
    return works


def join_local_titles(works, pages, path=LOCAL_TITLES):
    """Apply reviewed regional names only to mutually linked Atarimania groups."""
    owners = {e["record"]: work for work, group in works.items() for e in group}
    aliases = []
    with path.open(encoding="utf-8", newline="") as stream:
        for alias in csv.DictReader(stream):
            primary, local = alias["primary"], alias["edition"]
            if primary not in owners or local not in owners:
                continue
            target, source = owners[primary], owners[local]
            if target == source:
                continue
            if pages[primary]["title"] != alias["title"] or pages[local]["title"] != alias["local_title"]:
                raise ValueError(f"Changed Atarimania title for {primary} or {local}")
            if not any(b["record"] in pages[a["record"]].get("otherTitles", ())
                       and a["record"] in pages[b["record"]].get("otherTitles", ())
                       for a in works[target] for b in works[source]):
                raise ValueError(f"Missing Atarimania regional link between {primary} and {local}")
            works[target].extend(works.pop(source))
            aliases.append({**alias, "anchor": target[1]})
    return aliases
