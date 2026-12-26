"""Reviewed CPC and Spectrum scores from the local CPC-ym and ProjectAY collections."""

import csv
from collections import defaultdict
from pathlib import Path
from struct import unpack_from

from gamedb.config import PROJECT_ROOT
from gamedb.vgm.inventory import scan
from gamedb.vgm.tags import tag_text

SOURCES = {
    "cpc": {"ProjectAY/CPC/Games": "ay", "CPC-ym": "ym"},
    "spectrum": {"ProjectAY/Spectrum/Games": "ay"},
}
REVIEW = PROJECT_ROOT / "reference/computer_ay_music.csv"


def ay_tags(data):
    """Read ZXAYEMUL relative pointers and expose one-based song numbers to Explorer."""
    if len(data) < 20 or not data.startswith(b"ZXAYEMUL"):
        return {}

    def pointer(offset):
        return offset + unpack_from(">h", data, offset)[0]

    def label(offset):
        start = pointer(offset)
        return tag_text(data[start:start + 256]) if 0 < start < len(data) else ""

    count, first = data[16] + 1, data[17] + 1
    table = pointer(18)
    if table < 20 or table + count * 4 > len(data):
        return {}
    titles, durations = [], []
    for offset in range(table, table + count * 4, 4):
        song = pointer(offset + 2)
        if song < 20 or song + 6 > len(data):
            return {}
        titles.append(label(offset))
        frames = unpack_from(">H", data, song + 4)[0]
        durations.append(frames * 20 or None)
    return {
        "artist": label(12), "subsongs": count, "defaultSubsong": first if first <= count else 1,
        "subsongTitles": titles, "subsongDurationsMs": durations,
    }


def add_ay_music(roster, root, review=REVIEW):
    """Resolve reviewed source paths to inventory keys, retaining one link per source."""
    games = defaultdict(list)
    for game in roster["software"]:
        games[game["title"]].append(game)
    sources = SOURCES[roster["platform"]]
    selected = {}
    with review.open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            path = Path(row["source"])
            if path.parent.as_posix() not in sources or row["title"] not in games:
                continue
            if row["source"] in selected or len(games[row["title"]]) > 1:
                raise ValueError(f"Ambiguous soundtrack link for {path.name}")
            selected[row["source"]] = row

    for folder, fmt in sources.items():
        if not (root / folder).is_dir():
            continue
        for album in scan(root, subdirectory=Path(folder), source_paths=set(selected)):
            for asset in album.assets:
                if asset["format"] != fmt:
                    continue
                row = selected[asset["source_path"]]
                track = dict(asset, title=row["track"] or row["title"])
                artist = row["composer"]
                if fmt == "ay":
                    tags = ay_tags((root / asset["source_path"]).read_bytes())
                    if not tags:
                        raise ValueError(f"Invalid ProjectAY file: {asset['name']}")
                    author = tags.pop("artist")
                    if not artist and author.casefold() != "unknown":
                        artist = author
                    track.update(tags)
                game, = games[row["title"]]
                game.setdefault("soundtrackLinks", []).append({
                    "key": album.key, "title": game["title"], "collection": album.collection,
                    "formats": {fmt: 1}, "sourceEvidence": {"composer": artist}, "tracks": [track],
                })
