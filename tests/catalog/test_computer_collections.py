import gzip
import json

import pytest

from gamedb.catalog import atari8, c64, pc98
from gamedb.catalog.computer_library import assemble_collection
from gamedb.catalog.computer_publication import catalog
from gamedb.catalog.computer_releases import BoxTitles, prepare_collection
from gamedb.vgm.tags import sid_tags


def _index(root, platform, entries=None):
    raw = entries or {}
    (root / "computer-box.json").write_text(json.dumps(raw))
    return BoxTitles(raw, platform)


def test_pc98_requires_commercial_evidence_and_keeps_native_editions(tmp_path):
    base = {"kind": "Game genre", "genre": "アクション", "pub": "Publisher", "date": "1991-04---",
                "price": 6400, "folders": [], "kana": "ゲーム", "latin": "", "title": "ゲーム"}
    rows = {
        "1": dict(base, id="1", suggestions=["Label/Game"]),
        "2": dict(base, id="2", title="ゲーム NOTE", date="1992------"),
        "3": dict(base, id="3", price=0),
        "4": dict(base, id="4", title="ゲーム 2", price=6700),
        "5": dict(base, id="5", date="----------"),
        "6": dict(base, id="6", kind="Compilation"),
    }
    source = {"gsdb": rows, "mame": {}, "neoKobe": {"Label/Game": {"name": "Game", "status": "Check date lead"}}}
    aliases = tmp_path / "links.csv"
    aliases.write_text("record,title,neo_kobe_title\n1,ゲーム,Game\n")
    boxes = _index(tmp_path, "pc98")
    doc = pc98.pc98_roster(source, boxes, aliases)
    assert doc["summary"]["review"] == 3
    assert doc["summary"]["regionalReleases"] == doc["summary"]["software"] == 2
    game, = [g for g in doc["software"] if g["title"] == "Game"]
    assert "ゲーム" in game["names"] and game["recordIds"] == ["1", "2"]
    assert doc["records"]["1"]["fields"]["Release date"] == ["1991-04"]
    assert doc["records"]["2"]["fields"]["List price"] == ["¥6,400"]
    public = catalog(assemble_collection(doc, tmp_path / "details"))
    assert "Label/Game" not in json.dumps(public)
    assert len(public["games"][0]["editions"]) == 2
    rows["1"]["title"] = "Changed"
    with pytest.raises(ValueError, match="alias"):
        pc98.pc98_roster(source, boxes, aliases)


def _entry(name, market, medium="5.25 DSDD"):
    return {"Title": name, "Year": "1987", c64.COMPANY: "Fictional Software Ltd.", "Platform": "C64",
            "kind": "Retail", c64.DIST: "Retail", "market": market, "Language(s)": "English",
            "Disk(s)": "1", "NTSC or PAL": "PAL", "Media Type": medium}


def _c64(tmp_path):
    disk = _entry("Example", "UK")
    source = {"preservation64": {
        "1": {"id": 1, "title": "Example", "entries": [disk, disk, _entry("Example", "UK", "Compact Cassette")]},
        "2": {"id": 2, "title": "Beispiel", "entries": [_entry("Beispiel", "Germany", "Cartridge")]},
        "3": {"id": 3, "title": "Extra", "entries": [{**disk, c64.DIST: "Retail?"}]},
        "4": {"id": 4, "title": "Other", "entries": [{**disk, "Title": "Other", "market": ""}]},
    }}
    aliases = tmp_path / "alias.csv"
    aliases.write_text("primary,edition,title,local_title\n1,2,Example,Beispiel\n")
    return c64.c64_roster(source, _index(tmp_path, "c64"), tmp_path, aliases)


def test_c64_groups_copies_and_regions_but_retains_per_market_formats(tmp_path):
    draft = _c64(tmp_path)
    assert len(draft["review"]) == 1
    doc = assemble_collection(draft, tmp_path / "details")
    game, other = catalog(doc)["games"]
    assert game["title"] == "Example" and len(game["editions"]) == 3
    assert {r["market"]: r["hardware"] for r in game["releases"]} == {
        "United Kingdom": ["Disk", "Tape"], "Germany": ["Cartridge"],
    }
    assert not other["releases"] and other["year"] == "1987"
    doc["records"]["preservation64-1-1"]["url"] = "https://unrelated.invalid/"
    with pytest.raises(ValueError, match="invalid edition"):
        catalog(doc)


def test_cartridge_year_cannot_predate_a_conflicting_retail_copy(tmp_path):
    source = {"preservation64": {"1": {"id": 1, "title": "Example", "entries": [_entry("Example", "UK")]}}}
    boxes = _index(tmp_path, "c64", {"71": {
        "Platform": "Commodore 64", "ReleaseType": "Released", "Name": "Example", "Aliases": [],
        "ReleaseYear": "1986", "Genres": "Action", "Publisher": "Fictional Software", "Developer": "",
        "images": [{"Type": "Box - Front"}],
    }})
    proof = {"kind": "crt", "region": "UK", "file": "Example (UK)", "crc": "1a2b3c4d"}
    (tmp_path / "c64-originals.json").write_text(json.dumps([proof, {**proof, "file": "Example (UK) (Proto)"}]))
    report = c64.c64_roster(source, boxes, tmp_path)
    game, = report["software"]
    assert game["year"] == "1987" and len(game["recordIds"]) == 2
    release, = game["releases"]
    assert release["year"] == "1987"
    assert report["records"]["crt-1a2b3c4d"]["fields"]["LaunchBox year"] == ["1986"]


def test_local_sid_needs_matching_title_credit_year_and_unchanged_file(tmp_path):
    doc = _c64(tmp_path)
    root = tmp_path / "C64Music"
    (root / "DOCUMENTS").mkdir(parents=True)
    (root / "DOCUMENTS/Songlengths.md5").write_text("; /Example.sid\nkey=1:00 0:33.5\n")
    # Metadata-only PSID header, with no executable or audio content.
    header = bytearray(124)
    header[:8] = b"PSID\0\x02\0|"
    header[14:18] = b"\0\x02\0\x02"
    header[22:29] = b"Example"
    header[86:100] = b"1987 Fictional"
    path = root / "Example.sid"
    path.write_bytes(header)
    track = {**sid_tags(header), "format": "sid", "name": path.name, "key": "a" * 64, "size_bytes": 124,
             "source_path": "C64Music/Example.sid", "mtime_ns": path.stat().st_mtime_ns}
    inventory = tmp_path / "sid.jsonl.gz"
    items = [dict(track, copyright="1989 Fictional"), dict(track, copyright="1987 Unrelated"),
             dict(track, source_path="../Example.sid"), dict(track, size_bytes=123), track, track]
    inventory.write_bytes(gzip.compress("".join(json.dumps({"albumKey": "b" * 64, "detail": item}) + "\n"
                                               for item in items).encode()))
    report = assemble_collection(doc, tmp_path / "details", tmp_path)
    game = catalog(report)["games"][0]
    album, = game["soundtrackLinks"]
    asset, = album["assets"]
    assert game["multipleSubtunes"] and asset["defaultSubsong"] == 2
    assert asset["subsongDurationsMs"] == [60000, 33500]
    assert asset["url"] == "/related-media/vgm/" + "a" * 64
    assert "subsongUrls" not in asset and "source_path" not in json.dumps(album)
    track["mtime_ns"] = 0
    assert c64._sid_asset(track, root, {}) is None


def test_atari8_uses_reciprocal_editions_only_and_blocks_partial_publication(tmp_path, monkeypatch):
    def page(k, peers, title="Example (The)", country="USA"):
        url = f"https://www.atarimania.com/games/atari-400-800-xl-xe-games-example-{k}"
        return {"record": k, "url": url, "title": title, "otherVersions": peers, "artwork": [],
                "fields": {"Year": ["1984"], "Country": [country], "Medium": ["Tape"],
                           "Genre": ["Action"], "Publisher": ["Example"]}}

    pages = {"1": page("1", ["2"]), "2": page("2", ["1"], country="France"),
             "3": page("3", ["2"]), "4": page("4", [], title="[COMP] Collection"),
             "5": page("5", [], title="Simulator Data Disk")}
    monkeypatch.setattr(atari8, "read_details", lambda cache, platform, k, url: pages.get(k))
    _index(tmp_path, "atari8")
    roster = {"platform": "atari8", "listings": list(pages.values())}
    result = assemble_collection(roster, tmp_path / "details")
    first, second = sorted(catalog(result)["games"], key=lambda g: -len(g["editions"]))
    assert first["title"] == second["title"] == "The Example" and first["key"] != second["key"]
    assert {r["market"] for r in first["releases"]} == {"France", "United States"}
    assert len(result["review"]) == 2
    roster["listings"].append(page("6", []))
    with pytest.raises(ValueError, match="Finish collecting"):
        catalog(assemble_collection(roster, tmp_path / "details"))


def test_preserve_sources(tmp_path):
    for source in ("pc98-c64-source-survey.json", "computer-box.json", "input.zip"):
        with pytest.raises(ValueError, match="separate"):
            prepare_collection("pc98", tmp_path / source, tmp_path, tmp_path / "input.zip")


def test_launchbox_enrichment_keeps_editions_and_refuses_ambiguous_names(tmp_path):
    from gamedb.catalog.computer_enrichment import enrich

    def work(key, name):
        return {"key": key, "title": name, "names": [name], "year": "1991", "publisher": "Thalion",
                "releases": [], "recordIds": [key]}

    def row(title):
        return {"Platform": "Atari ST", "Name": title, "ReleaseType": "Released", "Aliases": [],
                "ReleaseYear": "1990", "Developer": "", "Publisher": "Thalion Software",
                "Overview": "A game.\n\nTwo paragraphs.", "images": []}

    games = [work("a", "Prehistoric Tale (A)"), work("b", "Same"), work("c", "Same"), work("d", "Plus+")]
    pages = {g["key"]: {"artwork": [], "fields": {}} for g in games}
    pages["a"]["artwork"].append({"kind": "screen", "local": {"sha256": "test"}})
    report = {"platform": "atarist", "records": pages, "software": games, "summary": {}}
    boxes = {"1": row("A Prehistoric Tale"), "2": row("Same"), "3": row("Plus"),
             "4": dict(row("Plus+"), Platform="Commodore Amiga")}
    before = json.dumps(pages)
    enrich(report, boxes, tmp_path / "details")
    assert report["summary"]["descriptions"] == {"LaunchBox": 1}
    assert games[0]["description"] == {"text": "A game.\n\nTwo paragraphs.", "source": "LaunchBox", "id": "1"}
    assert all("description" not in g for g in games[1:])
    assert json.dumps(pages) == before
    once = json.dumps(report)
    enrich(report, boxes, tmp_path / "details")
    assert json.dumps(report) == once


def test_launchbox_shortened_titles_require_company_year_and_no_conflicting_subtitles():
    from gamedb.catalog.computer_enrichment import matches

    game = {"key": "game", "names": ["Mystery - The First Case"], "year": "1991", "publisher": "Example",
            "releases": [], "recordIds": []}
    report = {"records": {}, "software": [game]}
    row = {"Name": "Mystery", "Developer": "Example", "Publisher": "", "ReleaseYear": "1991", "Aliases": []}
    assert matches(report, {"1": row}) == {"game": "1"}
    assert not matches(report, {"1": dict(row, Developer="Other")})
    assert not matches(report, {"1": dict(row, ReleaseYear="1992")})
    assert not matches(report, {"1": dict(row, Name="Mystery: The Final Case")})
    game["names"] = ["Mystery - Part II"]
    assert not matches(report, {"1": row})
