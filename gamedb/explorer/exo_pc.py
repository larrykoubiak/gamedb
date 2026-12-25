"""Present the published eXo shelves in the V2 computer browser."""

import re

PLATFORM = "ibmpc"
ARCHIVES = {
    PLATFORM: "644bc48c4e455d7379b4f5f44e02e18a",
    "exodos": "397dfc6c575423f52f701e9c7d4b190c",
    "exowin9x": "1af52c10328e787e1ce584c7d085af09",
    "exoscummvm": "cebd3e9ce2ff2cccd6d413f745a1c698",
}
LABELS = {PLATFORM: "IBM PC · eXo", "exodos": "eXo MS-DOS",
          "exowin9x": "eXo Windows 9x", "exoscummvm": "eXo ScummVM"}
# Mirror the edition membership used by catalog.exo.compile_browse.
EDITIONS = {
    PLATFORM: "d.system_id=w.system_id",
    "exodos": "(e.source_list='MS-DOS' OR d.environment='MS-DOS')",
    "exowin9x": "e.source_list='Windows 9x'",
    "exoscummvm": "e.source_list IN ('ScummVM','ScummVM SVN')",
}
DETAILS = """,
    'label', d.label, 'runner', d.runner, 'players', e.facts->'player_count',
    'description', e.facts->'description'->>0, 'isMod', d.is_mod
"""
ARTWORK = {"boxart": ("box", "Box art"), "snap": ("screen", "Screenshot"),
           "title": ("screen", "Title screen"), "logo": ("logo", "Logo")}


def artwork(media):
    for key, (kind, label) in ARTWORK.items():
        path = media.get(key, {}).get("path", "")
        if re.fullmatch(r"exo/[0-9a-f]{64}/[0-9a-f]{64}", path):
            yield {"kind": kind, "label": label, "url": "/media/" + path, "preview": "/previews/320/" + path}


def edition(row, url):
    fields = {"Collection": [row["source"]], "Environment": [row["environment"]],
              "Runner": [row["runner"]], "Year": [row["year"]], "Genre": row["genre"],
              "Developer": row["developer"], "Publisher": row["publisher"], "Players": row["players"]}
    if row["isMod"]:
        fields["Modification"] = ["Yes"]
    return {"title": row["label"], "label": " · ".join((row["source"], row["environment"], row["label"]))
            if row["source"] != row["environment"] else f'{row["source"]} · {row["label"]}',
            "url": url, "fields": {k: v for k, v in fields.items() if v and v[0]}}


def game(row, browse):
    editions = row["editions"]
    gallery = list(artwork(row["media"]))
    primary = editions[0]
    game = {
        "key": row["work"][:32], "title": row["title"],
        "aliases": [{"title": name} for name in row["names"] if name != row["title"]],
        "genres": list(dict.fromkeys(g for e in editions for g in e["genre"] or ())),
        "hardware": sorted({e["environment"] for e in editions}),
        "collections": sorted({e["source"] for e in editions}),
        "credits": sorted({name for e in editions for field in ("developer", "publisher") for name in e[field] or ()}),
        "year": primary["year"], "publisher": " / ".join(primary["publisher"] or ()),
        "cover": gallery[0] if gallery else None, "editionCount": len(editions),
        "releases": [], "musicFormats": [], "multipleSubtunes": False,
    }
    if not browse:
        url = "/software/exo/" + row["work"]
        game.update(gallery=gallery, editions=[edition(e, url) for e in editions], sourceDetailKey=row["work"])
        if description := next((e["description"] for e in editions if e["description"]), None):
            game["description"] = {"text": description, "source": "eXo", "url": url}
    return game


def catalog(rows, *, single, browse, platform=PLATFORM):
    if not rows:
        return None
    source = {"name": "eXo", "url": "/archive?system=" + ARCHIVES[platform]}
    games = [game(row, browse) for row in rows]
    if len({g["key"] for g in games}) != len(games):
        raise ValueError("Ambiguous eXo work key")
    if single:
        return {"source": source, "game": games[0], "soundtracks": []}
    return {"platform": platform, "source": source, "games": games,
            "summary": {"games": len(games), "editions": sum(g["editionCount"] for g in games),
                        "markets": {}, "gamesWithArtwork": sum(bool(g["cover"]) for g in games)}}
