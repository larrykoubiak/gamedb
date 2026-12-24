"""Serial-based additions to international PlayStation releases."""

import json
import re
import unicodedata
from datetime import date
from hashlib import sha256

import yaml

from gamedb.config import PROJECT_ROOT

from .retail_media import libretro_asset
from .retail_source import known_credit

ARTWORK = PROJECT_ROOT / "reference/playstation_world_artwork.json"
DUCKSTATION = {
    "name": "DuckStation",
    "url": "https://github.com/stenzek/duckstation/blob/c5a0ba997fe9c3f2e58bf057d2f027f81c1bac32/data/resources/gamedb.yaml",
    "sha256": "65b503feec10879a6edda89301f2823703420455f298199fbd40b127ec54255d",
}


def _read_serials(path):
    data = path.read_bytes()
    if sha256(data).hexdigest() != DUCKSTATION["sha256"]:
        raise ValueError(f"Unexpected DuckStation database at {path}. Expected the snapshot from {DUCKSTATION['url']}")
    return yaml.load(data, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))


def _japanese_title(record):
    title = unicodedata.normalize("NFKC", record.get("localizedName", "")).strip()
    title = re.sub(r"\s*\(disc\s*\d+\)$", "", title, flags=re.IGNORECASE)
    if re.search(r"[ぁ-んァ-ヶ一-龯]", title):
        return title


def serial_metadata(market, serials, database):
    """Keep title and credit conflicts unresolved. Date grouped editions by their earliest known issue."""
    records = [database[code] for code in serials if code in database]
    records = [r for r in records if "DEMO" not in r.get("metadata", {}).get("genre", "").upper()]
    values = {}
    if market == "JP":
        names = {name for record in records if (name := _japanese_title(record))}
        if len(names) == 1:
            values["localizedTitle"] = names.pop()
    metadata = [r.get("metadata", {}) for r in records]
    for field in ("developer", "publisher", "genre"):
        options = {value.strip() for row in metadata if known_credit(value := row.get(field))}
        if len(options) == 1:
            values[field] = options.pop()
    years = []
    for row in metadata:
        if not (release_date := row.get("releaseDate")):
            continue
        try:
            year = date.fromisoformat(str(release_date)).year
        except ValueError:
            continue
        if 1994 <= year <= 2026:
            years.append(year)
    if years:
        values["date"] = str(min(years))
    return values


def reviewed_artwork(item, reviews):
    for serial in item["metadata"]["serials"]:
        review = reviews["releases"].get(serial)
        if not review or review["market"] != item["market"] or review["title"] != item["title"]:
            continue
        images = {}
        for kind, asset in review["images"].items():
            image = asset.copy()
            if "path" in image:
                revision = reviews["revisions"][image.pop("revision")]
                image.update(libretro_asset("Sony - PlayStation", revision, image.pop("path")))
            images[kind] = {"basis": "reviewed-image", "regions": [item["market"]], **image}
        return images
    return {}


def supplement_plan(plan, duckstation):
    reviews = json.loads(ARTWORK.read_text(encoding="utf-8"))
    database = _read_serials(duckstation) if duckstation else {}
    if duckstation:
        plan["sources"].append(DUCKSTATION)
    for item in plan["releases"]:
        meta = item["metadata"]
        if images := reviewed_artwork(item, reviews):
            meta["artwork"] = images
        extra = serial_metadata(item["market"], meta["serials"], database)
        review = meta.get("review", {})
        for field in ("developer", "publisher", "genre", "date"):
            current = meta.get("releaseyear" if field == "date" else field)
            if (current and known_credit(str(current))) or field in review:
                extra.pop(field, None)
        if extra:
            meta["supplement"] = extra


def apply_supplements(games, plan, unavailable):
    """Apply fallbacks after matching so they cannot influence identity, availability or LaunchBox selection."""
    metadata = {(item["market"], item["title"]): item["metadata"] for item in plan["releases"]}
    source = next((s for s in plan["sources"] if s["name"] == "DuckStation"), None)
    for game in games:
        for release in game["releases"]:
            meta = metadata[release["market"], release["titles"][0]]
            for kind, asset in meta.get("artwork", {}).items():
                if asset["url"] not in unavailable:
                    release.setdefault("artwork", {}).setdefault(kind, asset)
            extra = meta.get("supplement", {})
            review = meta.get("review", {})
            reviewed = {"name": "GameDB review", "url": review["url"]} if review else None
            title = extra.get("localizedTitle") or review.get("localizedTitle")
            if title and title not in release["titles"]:
                release["titles"].append(title)
                release["localizedTitleSource"] = source if "localizedTitle" in extra else reviewed
                game["aliases"].append({"title": title, "regions": [release["market"]]})
            for field in ("date", "genre", "developer", "publisher"):
                value = review.get(field) or extra.get(field)
                if not value or known_credit(release.get(field)):
                    continue
                release[field] = value
                citation = reviewed if field in review else source
                if field in ("developer", "publisher"):
                    release["creditSources"][field] = citation
                else:
                    release[field + "Source"] = citation
        for field in ("developer", "publisher"):
            if not known_credit(game[field]):
                credits = {r[field]: r["creditSources"][field] for r in game["releases"] if known_credit(r[field])}
                if len(credits) == 1:
                    game[field], game["creditSources"][field] = next(iter(credits.items()))
