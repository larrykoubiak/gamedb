"""Group commercial computer records into works, editions and regional releases."""

import json
import re
from collections import Counter, defaultdict
from hashlib import sha256
from xml.etree import ElementTree
from zipfile import ZipFile

from gamedb.config import PROJECT_ROOT

from . import atarimania
from .computer_platforms import ROSTER
from .computer_titles import name_key, title_first  # noqa: F401 - existing roster imports
from .computers import _key
from .retail import write_report

COLLECTIONS = {"x1": "Sharp X1", "x68000": "Sharp X68000",
               "pc98": "NEC PC-9801", "atari8": "Atari 800", "c64": "Commodore 64",
               "atarist": "Atari ST", "amiga": "Commodore Amiga"}
SURVEY = "pc98-c64-source-survey.json"
DEFAULT_BOX = PROJECT_ROOT / "data/launchbox/Metadata.zip"
UNKNOWN = {"", "?", "-", "—", "??", "[unknown]", "unknown", "n/a", "[n/a]", "<?>"}


def clean(value):
    s = " ".join((value or "").split())
    return "" if s.casefold() in UNKNOWN else s


def unique(items):
    return list(dict.fromkeys(x for x in items if x))


def keys(names):
    return {k for n in names if (k := name_key(n))}


def values(**kwargs):
    out = {}
    for key, raw in kwargs.items():
        parts = unique(clean(x) for x in (raw if isinstance(raw, (tuple, list)) else (raw,)))
        if parts:
            out[key.replace("_", " ")] = parts
    return out


def _year(s):
    return s[:4] if s and s[:4].isdigit() else ""


def dated(row):
    return row.get("ReleaseDate") or row.get("ReleaseYear") or ""


def box_index(directory, archive=None, *, overviews=False):
    """Cache the computer platforms and their attribution in a private directory."""
    cache = directory / "computer-box-v2.json"
    legacy = directory / "computer-box.json"
    if archive is None and not overviews and not cache.exists() and legacy.exists():
        return json.loads(legacy.read_bytes())
    if archive is None and cache.exists():
        return json.loads(cache.read_bytes())
    games = {}
    platforms = {*COLLECTIONS.values(), *(name for config in ROSTER.values() for name in config.box_names)}
    with ZipFile(archive or DEFAULT_BOX) as z, z.open("Metadata.xml") as source:
        events = ElementTree.iterparse(source, events=("start", "end"))
        _, root = next(events)
        depth = 1
        for event, node in events:
            if event == "start":
                depth += 1
                continue
            if depth == 2:
                ident = node.findtext("DatabaseID")
                if node.tag == "Game" and node.findtext("Platform") in platforms:
                    games[ident] = {k: node.findtext(k, "") for k in (
                        "Platform", "Name", "Publisher", "Developer", "ReleaseDate", "ReleaseYear",
                        "Genres", "ReleaseType", "MaxPlayers", "Overview",
                    )}
                    games[ident].update(Aliases=[], images=[])
                elif ident in games and node.tag == "GameAlternateName":
                    if name := node.findtext("AlternateName"):
                        games[ident]["Aliases"].append(name)
                elif ident in games and node.tag == "GameImage" and node.findtext("Type") in (
                    "Box - Front", "Screenshot - Gameplay", "Screenshot - Game Title", "Cart - Front", "Disc",
                ):
                    games[ident]["images"].append({t.tag: t.text or "" for t in node})
                root.remove(node)
            depth -= 1
    if not games:
        raise ValueError("No matching LaunchBox platforms in metadata")
    write_report(cache, games)
    return games


class BoxTitles:
    """A title/alias can find an image or a credit, never establish a release."""

    def __init__(self, games, platform):
        platforms = ROSTER[platform].box_names if platform in ROSTER else [COLLECTIONS[platform]]
        self.rows = {k: v for k, v in games.items() if v["Platform"] in platforms
                     and v["ReleaseType"] == "Released"}
        self.index = defaultdict(set)
        for k, v in self.rows.items():
            for n in [v["Name"], *v["Aliases"]]:
                self.index[name_key(n)].add(k)
                # LaunchBox appends a publisher to distinguish some homonyms.
                if (m := re.match(r"^(.+) \(([^()]+)\)$", n)) and name_key(m[2]) in keys(
                    [v["Developer"], v["Publisher"]]
                ):
                    self.index[name_key(m[1])].add(k)

    def match(self, names, years, credits=()):
        hits = {i for k in keys(names) for i in self.index.get(k, ())}
        allowed = {y for y in years if y}
        by_year = {i for i in hits if _year(dated(self.rows[i])) in allowed}
        if allowed:
            hits = by_year or {i for i in hits if not _year(dated(self.rows[i]))}
        if len(hits) > 1:
            labels = keys(credits)
            hits = {i for i in hits if labels & keys([self.rows[i]["Publisher"], self.rows[i]["Developer"]])}
        return next(iter(hits)) if len(hits) == 1 else None


class Roster:
    def __init__(self, platform):
        self.platform = platform
        self.games = []
        self.pages = {}
        self.held = []
        self.pending = []

    def hold(self, record, title, reason):
        self.held.append({"record": record, "title": title, "reason": reason})

    def add(self, anchor, title, names, editions, *, box=None, local=None):
        """Keep the editions for each market together. Never invent a market."""
        work = _key(self.platform, anchor)
        by_market = defaultdict(list)
        ids = []
        for edition in editions:
            record = edition["record"]
            if record in self.pages:
                raise ValueError(f"Duplicate {self.platform} source record {record}")
            self.pages[record] = edition
            ids.append(record)
            for region in edition.get("markets", ()):
                by_market[region].append(edition)
        if not title or not ids:
            raise ValueError("Missing title or commercial record")
        releases = []
        for region, rows in sorted(by_market.items()):
            ordered = sorted(rows, key=lambda x: x.get("year") or "9999")
            titles = unique(r["title"] for r in ordered)
            releases.append({
                "key": _key(self.platform, anchor, region), "workKey": work, "region": region,
                "title": titles[0], "aliases": titles[1:], "year": ordered[0].get("year", ""),
                "publisher": next((r["publisher"] for r in ordered if r.get("publisher")), ""),
                "recordIds": [r["record"] for r in ordered],
            })
        game = {"key": work, "title": title, "names": unique([title, *names]), "recordIds": ids,
                "year": min((e["year"] for e in editions if e.get("year")), default=""),
                "publisher": next((e["publisher"] for e in editions if e.get("publisher")), ""),
                "releases": releases, "boxId": box}
        if local:
            game["localEvidence"] = local
        self.games.append(game)
        return game

    def report(self):
        ordered = sorted(self.games, key=lambda g: (g["title"].casefold(), g["key"]))
        if len({g["key"] for g in ordered}) != len(ordered):
            raise ValueError("Duplicate work key")
        markets = Counter(r["region"] for game in ordered for r in game["releases"])
        summary = {
            "software": len(ordered), "regionalReleases": sum(markets.values()),
            "markets": dict(sorted(markets.items())), "pages": len(self.pages),
            "gamesWithMarket": sum(bool(g["releases"]) for g in ordered), "review": len(self.held),
            "pendingPages": len(self.pending), "boxMatches": sum(bool(g["boxId"]) for g in ordered),
        }
        return {"platform": self.platform, "summary": summary, "software": ordered, "records": self.pages,
                "pending": self.pending, "review": self.held}


def prepare_collection(platform, report, directory, launchbox):
    protected = (SURVEY, "computer-box.json", "computer-box-v2.json", "c64-originals.json", "sid.jsonl.gz")
    inputs = [directory / name for name in protected]
    inputs.append(launchbox or DEFAULT_BOX)
    if (report.resolve() in {file.resolve() for file in inputs}
            or report.resolve().is_relative_to((directory / "atarimania-8bit").resolve())):
        raise ValueError("Keep the report separate from the catalog sources")
    if platform in ROSTER:
        from .computer_roster import build_roster

        if report.resolve().is_relative_to((directory / "roster").resolve()):
            raise ValueError("Keep the report separate from the software lists")
        boxes = BoxTitles(box_index(directory, launchbox), platform)
        if ROSTER[platform].launchbox and not boxes.rows:
            boxes = BoxTitles(box_index(directory, launchbox or DEFAULT_BOX), platform)
        result = build_roster(platform, directory / "roster", boxes)
    elif platform in {"x1", "x68000"}:
        from .sharp import sharp_roster

        if report.resolve().is_relative_to((directory / "sharp").resolve()):
            raise ValueError("Keep the report separate from the Sharp sources")
        boxes = BoxTitles(box_index(directory, launchbox), platform)
        if not boxes.rows:
            boxes = BoxTitles(box_index(directory, launchbox or DEFAULT_BOX), platform)
        result = sharp_roster(platform, directory / "sharp", boxes)
    elif platform == "atari8":
        rows, sources = atarimania.read_listings(directory / "atarimania-8bit", platform)
        result = {"platform": platform, "listings": rows, "sources": sources, "summary": {"records": len(rows)}}
        if launchbox:
            box_index(directory, launchbox)
    else:
        snapshot = directory / SURVEY
        data = snapshot.read_bytes()
        survey = json.loads(data)[platform]
        boxes = BoxTitles(box_index(directory, launchbox), platform)
        if platform == "pc98":
            from .pc98 import pc98_roster
            result = pc98_roster(survey, boxes)
        else:
            from .c64 import c64_roster
            result = c64_roster(survey, boxes, directory)
        result["input"] = {"file": SURVEY, "sha256": sha256(data).hexdigest()}
    if platform in {"pc6001", "pc8001", "pc88", "pc98"}:
        from .nec_packages import add_commercial, add_packages
        add_packages(result)
        add_commercial(result)
    write_report(report, result)
    return result["summary"]
