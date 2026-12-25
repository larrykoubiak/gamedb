"""Reviewed Japanese package records and hardware-specific game catalogs."""

import csv
import re
from collections import Counter, defaultdict
from urllib.parse import urlsplit

from gamedb.config import PROJECT_ROOT

from .computer_releases import Roster, unique, values

PACKAGES = PROJECT_ROOT / "reference/nec_gamepres.csv"
PLATFORMS = {"pc6001": "PC-6001", "pc8001": "PC-8001", "pc88": "PC-88", "pc98": "PC-98"}
SOURCE = {"name": "Game Preservation Society", "url": "https://github.com/gamepres/gacn"}
GUIDES = PROJECT_ROOT / "reference/nec_commercial.csv"
GUIDE_SOURCES = {
    "pc6001": {"name": "PC-6001 Game Library", "url": "https://pc6001.wixsite.com/game"},
    "pc8001": {"name": "80mkII愛友会", "url": "https://www5f.biglobe.ne.jp/~apaslothy/product/index.html"},
}
GUIDE_HOSTS = {
    "pc6001": {"pc6001.wixsite.com": "PC-6001 Game Library"},
    "pc8001": {"www5f.biglobe.ne.jp": "80mkII愛友会", "www.gamepres.org": "I/O advertisement",
               "scottmetoyer.com": "Sierra timeline"},
}


def _edition(row):
    number = row["gacn"]
    models = row["model"].split("|")
    if (not re.fullmatch(r"[0-9]{13}", number) or not row["title"] or not row["publisher"]
            or not all(s.startswith(PLATFORMS[row["platform"]]) for s in models)):
        raise ValueError(f"Invalid GPS package {number}")
    price = row["price"]
    cost = f"¥{int(price):,}" if price else ""
    if price and int(price) <= 0:
        raise ValueError(f"Invalid GPS price for {number}")
    publisher = row["publisher"]
    year = row["year"]
    medium = row["medium"]
    fields = values(Year=year, Publisher=publisher, Brand=row["brand"], Japanese_title=row["title"],
                    Reading=row["reading"], Latin_title=row["latin"].split("|"), Format=medium,
                    Product_code=row["product"], Version=row["version"], Price=cost, Country="Japan",
                    GACN=number)
    return {
        "record": "gps-" + number, "url": "https://gacn.jp/" + number, "title": row["display"],
        "year": year, "publisher": publisher, "fields": fields, "models": models, "hardware": models,
        "label": " · ".join(filter(None, ("GPS", year, medium, row["product"] or number))),
        "markets": ["Japan"], "artwork": [], "mediaReferences": [],
    }


def add_packages(report, path=PACKAGES):
    """Attach physical editions to reviewed works without duplicating regions or changing prior keys."""
    platform = report["platform"]
    by_key = {g["key"]: g for g in report["software"]}
    pages = report["records"]
    groups = defaultdict(list)
    seen = set()
    with path.open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            if row["platform"] != platform:
                continue
            record = "gps-" + row["gacn"]
            if record in seen or record in pages:
                raise ValueError(f"Repeated package {record} on {platform}")
            seen.add(record)
            if row["hold"]:
                report["review"].append({"record": record, "title": row["title"], "reason": row["hold"]})
                continue
            groups[row["anchor"]].append(row)

    added = Roster(platform)
    for anchor, packages in groups.items():
        display, = {r["display"] for r in packages}
        editions = [_edition(r) for r in packages]
        names = unique(t for r in packages for t in (r["title"], r["reading"], *r["latin"].split("|"))
                       if t.casefold() != display.casefold())
        if anchor.startswith("gps-"):
            if (anchor not in {e["record"] for e in editions} or not any(r["price"] for r in packages)
                    or platform not in {"pc6001", "pc8001"}):
                raise ValueError(f"Missing commercial work evidence for {anchor}")
            added.add(anchor, display, names, editions)
        else:
            game = by_key.get(anchor)
            if not game or game["title"] != display:
                raise ValueError(f"Review GPS association for {display}")
            # Existing release IDs belong to the primary catalog and disk inventory.
            # A package scan cannot establish the market of a previously linked dump.
            game["names"] = unique([*game["names"], *names])
            for edition in editions:
                pages[edition["record"]] = edition
                game["recordIds"].append(edition["record"])

    _merge(report, added)
    report["summary"]["gpsPackages"] = sum(map(len, groups.values()))


def _merge(report, added):
    pages = report["records"]
    if {g["key"] for g in report["software"]} & {g["key"] for g in added.games}:
        raise ValueError("Duplicate NEC software")
    pages.update(added.pages)
    games = report["software"]
    games.extend(added.games)
    games.sort(key=lambda g: (g["title"].casefold(), g["key"]))
    markets = Counter(r["region"] for game in games for r in game["releases"])
    report["summary"].update(software=len(games), regionalReleases=sum(markets.values()),
                             gamesWithMarket=sum(bool(g["releases"]) for g in games),
                             markets=dict(sorted(markets.items())), pages=len(pages), review=len(report["review"]))


def _guide_edition(row, platform, new_game):
    url = urlsplit(row["url"])
    source = GUIDE_HOSTS[platform].get(url.netloc)
    model, medium, year = row["model"], row["medium"], row["year"]
    prices = row["price"].split("/") if row["price"] else []
    if (url.scheme != "https" or not source or not row["japanese"] or not row["publisher"]
            or model not in {PLATFORMS[platform] + suffix for suffix in ("", "mkII", "mkIISR")}
            or (year and not re.fullmatch(r"[0-9]{4}", year))
            or any(not re.fullmatch(r"[1-9][0-9]*", p) for p in prices)):
        raise ValueError(f"Invalid NEC guide record {row['record']}")
    # The PC-6001 site also indexes magazine listings and freeware. An unpriced
    # entry can support a known edition but cannot establish a retail release.
    if new_game and (not medium or (platform == "pc6001" and not prices)):
        raise ValueError(f"Missing commercial evidence for {row['display']}")
    fields = values(Year=year, Publisher=row["publisher"], Japanese_title=row["japanese"],
                    Format=medium, Price=[f"¥{int(p):,}" for p in prices], Country="Japan",
                    Genre=row["genre"], Edition=row["note"])
    return {
        "record": row["record"], "url": row["url"], "title": row["display"],
        "year": year, "publisher": row["publisher"], "fields": fields, "models": [model], "hardware": [model],
        "label": " · ".join(filter(None, (source, model, medium))), "markets": ["Japan"],
        "artwork": [], "mediaReferences": [],
    }


def add_commercial(report, path=GUIDES):
    """Attach reviewed editions by stable work ID, preserving every existing regional release."""
    platform = report["platform"]
    if platform not in GUIDE_SOURCES:
        return
    games = {g["key"]: g for g in report["software"]}
    pages = report["records"]
    added = Roster(platform)
    seen = set()
    with path.open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            if row["platform"] != platform:
                continue
            record, anchor = row["record"], row["anchor"]
            if not record or record in pages or record in seen:
                raise ValueError(f"Repeated guide record {record}")
            seen.add(record)
            edition = _guide_edition(row, platform, anchor == record)
            names = [row["japanese"], *row["aliases"].split("|")]
            if anchor == record:
                added.add(anchor, row["display"], names, [edition])
                continue
            game = games.get(anchor)
            if not game or game["title"] != row["display"]:
                raise ValueError(f"Review guide association for {row['display']}")
            game["names"] = unique([*game["names"], *names])
            pages[record] = edition
            game["recordIds"].append(record)
    _merge(report, added)
    report["summary"]["guideEditions"] = len(seen)
