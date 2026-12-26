"""Artwork for arcade families, including cabinet and promotional material."""

import csv
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from urllib.parse import quote

from sqlalchemy import text

from gamedb.config import PROJECT_ROOT
from gamedb.launchbox.image_cache import valid_filename
from gamedb.launchbox.matching import match_candidates

from .launchbox_media import IMAGE_KINDS
from .retail_media import (
    LAUNCHBOX_GAME,
    LAUNCHBOX_GAMES_SQL,
    LAUNCHBOX_LINKS_SQL,
    launchbox_checksum_reviews,
)

ARCADE_KINDS = {
    "Advertisement Flyer - Front": "flyer", "Arcade - Cabinet": "cabinet",
    "Arcade - Marquee": "marquee", "Arcade - Control Panel": "panel",
}
KINDS = IMAGE_KINDS | ARCADE_KINDS
LABELS = {
    "flyer": "Flyer", "snap": "Gameplay", "cabinet": "Cabinet", "marquee": "Marquee",
    "boxart": "Box art", "panel": "Control panel", "title": "Title screen", "logo": "Logo",
}
SNAPS = "https://www.progettosnaps.net/snapshots/"
EXTRAS = "https://archive.org/download/mame_extras-0.279/mame_extras-0.279.tar/"
PACKS = {
    "snap": ("snap", "progetto-SNAPS", "0.289", SNAPS),
    "title": ("titles", "progetto-SNAPS", "0.289", SNAPS),
    "cabinet": ("cabinets", "progetto-SNAPS", "0.289", "https://www.progettosnaps.net/cabinets/"),
    "flyer": ("flyers", "MAME EXTRAs", "0.279", EXTRAS),
    "marquee": ("marquees", "MAME EXTRAs", "0.279", EXTRAS),
    "panel": ("cpanel", "MAME EXTRAs", "0.279", EXTRAS),
}
# Different subtitles in the arcade image database. Only use these names
# when matching artwork, never as evidence for merging games.
ART_TITLES = {
    "harley": "Harley-Davidson & L.A. Riders",
    "lamachin": "L.A. Machineguns: Rage of the Machines",
    "srally2": "Sega Rally 2 Championship",
}
# These files no longer match their imported checksums. Allow the next
# regional image to win until a fresh import supplies a new checksum.
UNAVAILABLE = {
    ("4ed4a424-3ea7-467f-8529-737904efb664.jpg", 799716078),
    ("e7f405c5-781e-4a73-a363-23d1f707411d.jpg", 2103594244),
    ("f5d46e89-6c7c-4c69-8eab-d7f790e6af37.jpg", 1342229963),
}
# Arcade photos and flyers often have no market tag. Prefer one worldwide
# or neutral image per kind, then a regional image when that is all we have.
IMAGES = text("""
    SELECT database_id, image_type, file_name, region, (raw_record->>'CRC32')::bigint AS crc32
    FROM staging.launchbox_image
    WHERE import_id = :snapshot AND database_id = ANY(CAST(:games AS bigint[]))
        AND image_type = ANY(CAST(:kinds AS text[]))
        AND lower(left(file_name, 3)) <> 'r2_' AND raw_record->>'CRC32' ~ '^[0-9]+$'
    ORDER BY database_id, image_type,
        array_position(ARRAY['World', '', 'North America', 'Japan', 'Europe'], region), region, file_name
""")


def _asset(kind, path):
    return {"label": LABELS[kind], "kind": kind, "url": "/media/" + quote(path),
            "preview": "/previews/320/" + quote(path)}


def archive_gallery(entries, maker):
    """Fill missing kinds from alternate editions, preferring the canonical parent."""
    # Generic Arcade matches for tables like Space Invaders point to the
    # video game. Baby Pac-Man is the verified hybrid in the archive.
    if maker == "pinball" and entries[0][0]["family"] != "babypac":
        return []
    media = {}
    for row, _ in reversed(entries):
        media.update(row["media"] or {})
    # This Libretro scan advertises the Mega-Tech cabinet.
    if media.get("boxart") == "MAME/Named_Boxarts/After Burner II.png":
        del media["boxart"]
    return [_asset(kind, media[kind]) for kind in LABELS if kind in media]


def _identity(record):
    return record["board"], record["family"], record["year"], record["title"]


def _reviewed_links(path=PROJECT_ROOT / "reference/arcade_launchbox.csv"):
    with path.open(encoding="utf-8", newline="") as stream:
        return {_identity(r): (int(r["database_id"]), r["platform"], r["launchbox_title"])
                for r in csv.DictReader(stream)}


def _matches(catalog, records, aliases, links):
    reviewed = _reviewed_links()
    candidates = []
    for game in catalog["games"]:
        maker = game["board"].partition("-")[0]
        if maker in catalog["summary"]["otherMachines"]:
            continue
        titles = {game["title"], *(item["title"] for item in game["aliases"])}
        titles.update(game["title"].split(" / "))
        if game["family"] in ART_TITLES:
            titles.add(ART_TITLES[game["family"]])
        # A timed console port has its own record, e.g. Out Run (Mega-Tech).
        if game["board"] in {"megatech", "megaplay", "playchoice"}:
            titles = {f"{title} ({game['hardware'][0]})" for title in titles}
        candidates.append({
            "id": game["key"], "manufacturer_name": "", "system_name": "Arcade", "titles": titles,
            "match_facts": {"release_date": {game["year"]}, "publisher": {game["manufacturer"]}},
        })
    matched = match_candidates(candidates, records, aliases, {("", "Arcade"): {"Arcade"}})
    inferred = {item["software_id"]: item["selected_database_id"] for item in matched}
    for game in catalog["games"]:
        if review := reviewed.get(_identity(game)):
            key, platform, title = review
            record = records.get(key, {})
            if (record.get("Platform"), record.get("Name")) == (platform, title):
                yield game, key
                continue
        if game["board"].startswith("pinball-"):
            continue
        known = {value for edition in game["editions"] for value in links.get(edition["softwareId"], ())}
        if known:
            if len(known) == 1:
                yield game, next(iter(known))
        elif key := inferred.get(game["key"]):
            # Reject same-name games from unrelated years.
            year = (records[key].get("ReleaseDate") or "")[:4]
            if year.isdigit() and game["year"].isdigit() and abs(int(year) - int(game["year"])) > 1:
                continue
            yield game, key


def _add_launchbox(connection, catalog):
    if not connection.execute(text("""
        SELECT to_regclass('staging.launchbox_record') IS NOT NULL
           AND to_regclass('staging.launchbox_image_import') IS NOT NULL
    """)).scalar_one():
        return
    snapshot = connection.execute(text("""
        SELECT id FROM staging.launchbox_import JOIN staging.launchbox_image_import ON import_id = id
        ORDER BY staging.launchbox_import.imported_at DESC, id DESC LIMIT 1
    """)).scalar()
    if not snapshot:
        return
    records, aliases, links = {}, defaultdict(set), defaultdict(set)
    for row in connection.execute(LAUNCHBOX_GAMES_SQL, {"snapshot": snapshot, "platforms": ["Arcade", "Pinball"]}):
        if row.record_type == "Game":
            records[row.database_id] = row.raw_record
        elif name := row.raw_record.get("AlternateName"):
            aliases[row.database_id].add(name)
    ids = [e["softwareId"] for g in catalog["games"] for e in g["editions"]]
    for row in connection.execute(LAUNCHBOX_LINKS_SQL, {"snapshot": snapshot, "software": ids}):
        if records.get(row.database_id, {}).get("Platform") == "Arcade":
            links[row.software_id].add(row.database_id)
    matches = list(_matches(catalog, records, aliases, links))
    images = defaultdict(dict)
    checksums = launchbox_checksum_reviews()
    params = {"snapshot": snapshot, "games": sorted({key for _, key in matches}), "kinds": sorted(KINDS)}
    for row in connection.execute(IMAGES, params):
        kind = KINDS[row.image_type]
        if (kind in images[row.database_id] or not valid_filename(row.file_name)
                or (row.file_name, row.crc32) in UNAVAILABLE):
            continue
        path = f"launchbox/{kind}/{row.file_name}"
        images[row.database_id][kind] = {
            **_asset(kind, path), "path": path, "filename": row.file_name,
            "crc32": checksums.get((row.file_name, row.crc32), row.crc32),
            "region": row.region, "source": {"name": "LaunchBox", "url": f"{LAUNCHBOX_GAME}{row.database_id}"},
        }
    for game, key in matches:
        # Keep the archive's selected art, including any reviewed matches.
        art = images[key] | {item["kind"]: item for item in game["gallery"]}
        game["gallery"] = [art[kind] for kind in LABELS if kind in art]


@dataclass(frozen=True)
class PackImage:
    set_name: str
    kind: str
    filename: str
    sha1: str

    @property
    def path(self):
        return f"catalog/arcade/{self.kind}/{self.sha1}.png"

    def asset(self):
        folder, name, revision, url = PACKS[self.kind]
        return {**_asset(self.kind, self.path), "setName": self.set_name,
                "source": {"name": name, "url": url, "revision": revision,
                           "record": f"{folder}/{self.filename}", "sha1": self.sha1}}


def pack_images(path=PROJECT_ROOT / "reference/arcade_artwork.csv"):
    """Keep the original filename separate from the catalog set across MAME renames."""
    images = defaultdict(dict)
    with path.open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            image = PackImage(row["set_name"], row["kind"], row["filename"], row["sha1"])
            family = images[_identity(row)]
            if (image.kind not in PACKS or image.kind in family
                    or not re.fullmatch(r"[a-z0-9_]+\.png", image.filename)
                    or not re.fullmatch(r"[0-9a-f]{40}", image.sha1)):
                raise ValueError(f"Invalid or duplicate Arcade artwork for {row['family']}: {image}")
            family[image.kind] = image
    return images


def _add_pack_images(catalog, images):
    for game in catalog["games"]:
        if not (choices := images.get(_identity(game))):
            continue
        sets = {r["setName"] for r in game["releases"] if "setName" in r
                and any(s["label"].startswith("MAME:") for s in r["sources"])}
        existing = {a["kind"] for a in game["gallery"]}
        game["gallery"].extend(choices[k].asset() for k in LABELS
                               if k not in existing and k in choices and choices[k].set_name in sets)


def add_artwork(connection, catalog):
    _add_launchbox(connection, catalog)
    _add_pack_images(catalog, pack_images())
    for game in catalog["games"]:
        gallery = game["gallery"]
        if not gallery:
            continue
        # The browse payload needs thumbnails, not the gallery's source metadata.
        cover = next((a for a in gallery if a["kind"] in {"flyer", "boxart"}), gallery[0])
        game["cover"] = {k: cover[k] for k in ("url", "preview")}
        if len(gallery) > 1:
            others = [a for a in gallery if a is not cover]
            alternate = next((a for a in others if a["kind"] == "boxart"), others[0])
            game["coverAlternative"] = {"preview": alternate["preview"]}
    catalog["summary"]["gamesWithArtwork"] = sum(bool(g["cover"]) for g in catalog["games"])
    catalog["summary"]["artwork"] = dict(Counter(a["kind"] for g in catalog["games"] for a in g["gallery"]))
