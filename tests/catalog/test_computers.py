import csv
import gzip
import json
from zipfile import ZipFile

import msgpack
import pytest

from gamedb.catalog.atarimania import read_st_listings, st_works
from gamedb.catalog.computers import (
    HOL_LINKS,
    HOL_STOCK,
    _roster,
    prepare_computer,
    regional_roster,
)
from gamedb.catalog.hall_of_light import (
    add_box_leads,
    disk_set,
    read_openretro,
    read_reviewed_links,
    read_stock,
)
from gamedb.catalog.references import SourceIndex
from gamedb.rdb.reader import HEADER, RDB_MAGIC


def _source(name, chipset, items):
    source = SourceIndex(f"https://example.test/{name}.xml", (
        f'<softwarelist name="{name}">{items}</softwarelist>'
    ).encode())
    return name, chipset, source


def test_regions_split_and_reviewed_chipset_editions_group():
    ocs = _source("ocs", "OCS", """
        <software name="clue">
          <description>The Clue! (Europe)</description>
          <!-- retail, standalone -->
          <publisher>Max Design</publisher><year>1994</year>
        </software>
        <software name="cluede" cloneof="clue">
          <description>Der Clou! (Germany)</description>
          <!-- retail, standalone -->
          <publisher>Max Design</publisher><year>1994</year>
        </software>
        <software name="cluedemo" cloneof="clue">
          <description>The Clue! (France)</description>
          <!-- promo, standalone -->
        </software>
        <software name="other">
          <description>The Clue! (Europe)</description>
          <!-- retail, standalone -->
          <publisher>Another Publisher</publisher><year>1989</year>
        </software>
        <software name="undated">
          <description>Unknown Market (Germany?)</description>
          <!-- retail, standalone -->
        </software>
    """)
    aga = _source("aga", "AGA", """
        <software name="clueaga">
          <description>Der Clou! (Germany, AGA)</description>
          <!-- retail, standalone -->
          <publisher>Max Design</publisher><year>1994</year>
        </software>
    """)
    catalog = regional_roster("amiga", (ocs, aga), aliases=(
        {"from": "aga/clueaga", "to": "ocs/clue", "source": "https://example.test/clue"},
    ))

    assert catalog["summary"]["regions"] == {"Europe": 2, "Germany": 1}
    assert catalog["summary"]["works"] == 2
    german = next(row for row in catalog["software"] if row["region"] == "Germany")
    european = next(row for row in catalog["software"]
                    if row["region"] == "Europe" and row["workKey"] == german["workKey"])
    assert german["title"] == "Der Clou!"
    assert european["title"] == "The Clue!"
    assert german["key"] != european["key"]
    assert {row["chipset"] for row in german["editions"]} == {"AGA", "OCS"}
    assert [row["record"] for row in catalog["regionReview"]] == ["undated"]
    assert [row["record"] for row in catalog["excluded"]] == ["cluedemo"]


def test_amiga_retail_scope_and_expansions():
    source = _source("ocs", "OCS", """
        <software name="base"><description>Game (Europe)</description><!-- retail, standalone --></software>
        <software name="bonus" cloneof="base">
          <description>Game Extra Levels (Europe)</description><!-- retail, addon -->
        </software>
        <software name="reissue" cloneof="base">
          <description>Game Extra Levels (Europe, Budget)</description><!-- budget, addon -->
        </software>
        <software name="cd32"><description>Game (USA, CD32)</description><!-- retail, standalone --></software>
        <software name="cdtv"><description>Game (USA, CDTV)</description><!-- retail, standalone --></software>
        <software name="proto"><description>Game (France, prototype)</description></software>
        <software name="unknown"><description>Game (France)</description></software>
    """)
    roster = regional_roster("amiga", [source])
    assert [(row["title"], len(row["editions"])) for row in roster["software"]] == [
        ("Game", 1), ("Game Extra Levels", 2),
    ]
    assert [row["record"] for row in roster["releaseReview"]] == ["unknown"]
    assert {row["record"] for row in roster["excluded"]} == {"cd32", "cdtv", "proto"}
    with pytest.raises(ValueError, match="Unsupported Amiga chipset"):
        regional_roster("amiga", [_source("cd32", "CD32", "")])


def test_reviewed_amiga_splits_and_canonical_title_survive_source_order():
    ocs = _source("ocs", "OCS", """
        <software name="first">
          <description>Game (Europe)</description><!-- retail, standalone -->
        </software>
        <software name="other" cloneof="first">
          <description>Game (USA)</description><!-- retail, standalone -->
        </software>
    """)
    aga = _source("aga", "AGA", """
        <software name="deluxe">
          <description>Game Deluxe (Europe)</description><!-- retail, standalone -->
        </software>
    """)
    page = "https://amiga.abime.net/games/view/game-usa"
    catalog = regional_roster("amiga", [aga, ocs], separate={"ocs/other": page},
                              aliases=[{"from": "aga/deluxe", "to": "ocs/first"}])
    europe, usa = catalog["software"]
    assert europe["title"] == "Game"
    assert europe["aliases"] == ["Game Deluxe"]
    assert catalog["separateWorks"]["ocs/other"] == page
    assert europe["workKey"] != usa["workKey"]
    with pytest.raises(ValueError, match="Missing MAME clones"):
        regional_roster("amiga", [ocs], separate={"ocs/obsolete": page})


def test_openretro_references_require_complete_floppy_matches(tmp_path):
    disks = [{"name": "a.ipf", "sha1": "a", "size": 20}, {"name": "b.ipf", "sha1": "b", "size": 10}]
    parent = {"game_name": "Epic", "platform": "Amiga", "publish": "1", "hol_url": "http://hol.abime.net/2861"}
    variant = {"parent_uuid": "epic", "file_list": json.dumps(disks), "platform": "Amiga"}
    with gzip.open(tmp_path / "openretro-amiga.json.gz", "wt") as stream:
        json.dump({"epic": parent, "variant": variant,
                   "cd32": {**variant, "variant_name": "CD32", "file_list": json.dumps(disks[:1])}}, stream)
    ids, sources = read_openretro(tmp_path)
    assert [s["id"] for s in sources] == ["openretro-amiga"]
    assert disk_set(disks[:1]) not in ids
    assert disk_set([*disks, *disks]) not in ids
    assert disk_set(disks[::-1]) in ids
    ecs = _source("ecs", "ECS", """
        <software name="epic">
          <description>Epic (Europe)</description><!-- retail, standalone -->
          <part><dataarea><rom name="1.ipf" sha1="b" size="10"/></dataarea></part>
          <part><dataarea><rom name="2.ipf" sha1="a" size="20"/></dataarea></part>
        </software>
        <software name="other">
          <description>Other Game (Germany)</description><!-- retail, standalone -->
        </software>
    """)
    catalog = regional_roster("amiga", [ecs], hol_ids=ids)
    epic, other = catalog["software"]
    assert epic["editions"][0]["hallOfLight"]["url"] == "https://amiga.abime.net/2861"
    assert "hallOfLight" not in other["editions"][0]


def _game(slug, title, **fields):
    return {
        "slug": slug, "title_display": title, "year": "1992", "hardware_display": "OCS, ECS, AGA",
        "matched_hardware": "OCS, ECS, AGA", "licence": "Commercial", "released": "yes",
        "title_truncated": "False", "url": f"https://amiga.abime.net/games/view/{slug}", "page": "1",
        **fields,
    }


def _stock(tmp_path, *rows):
    path = tmp_path / "hol_stock.csv"
    with path.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    return read_stock(path)


def test_hol_stock_filters_and_validates_supplied_list(tmp_path):
    mixed = _game("mixed", "MIXED", hardware_display="AGA, CD32", matched_hardware="AGA",
                  licence="Commercial, Coverdisk")
    games, source = _stock(tmp_path, mixed, _game("free", "FREE", licence="Non-Commercial"),
                           _game("cd", "OTHER", hardware_display="CDTV", matched_hardware="CDTV"),
                           _game("proto", "PROTO", released="no"))
    assert source["records"] == 4 and source["inScope"] == 1
    assert list(games) == ["mixed"]
    assert games["mixed"]["chipsets"] == ["AGA"]
    assert games["mixed"]["licences"] == ["Commercial", "Coverdisk"]
    with pytest.raises(ValueError, match="duplicate"):
        _stock(tmp_path, mixed, mixed)
    with pytest.raises(ValueError, match="Invalid"):
        _stock(tmp_path, _game("wrong", "WRONG", url=mixed["url"]))
    (tmp_path / "broken.csv").write_text("<html>Access denied</html>")
    with pytest.raises(ValueError, match="columns"):
        read_stock(tmp_path / "broken.csv")


def test_hol_joins_titles_across_regions_and_keeps_unplaced_games(tmp_path):
    games, _ = _stock(tmp_path,
                      _game("space-station", "DRILLER / SPACE STATION OBLIVION", year="1988-1990",
                            matched_hardware="OCS"),
                      _game("unplaced", "UNPLACED", year=""),
                      _game("disc", "SUPER CD ROM VERSION"))
    ocs = _source("ocs", "OCS", """
        <software name="drill"><description>Driller (Europe)</description>
          <year>1988</year><!-- retail, standalone --></software>
        <software name="space"><description>Space Station Oblivion (USA)</description>
          <year>1990</year><!-- retail, standalone --></software>
        <software name="disc"><description>Super CD ROM Version (USA)</description>
          <year>1992</year><!-- retail, standalone --></software>
    """)
    aga = _source("aga", "AGA", """
        <software name="drill"><description>Driller Enhanced (Europe)</description>
          <year>1990</year><!-- retail, standalone --></software>
    """)
    roster = regional_roster("amiga", [ocs, aga], stock=games, links={"aga/drill": "space-station"})
    europe, usa = roster["software"]
    assert europe["workKey"] == usa["workKey"] == games["space-station"]["workKey"]
    assert europe["region"] == "Europe" and usa["region"] == "United States"
    assert len(europe["editions"]) == 2
    assert europe["sourceChecks"] == ["chipsetMismatch"]
    assert europe["editions"][1]["reviewedWork"] == "aga/drill"
    assert usa["hallOfLightUrl"] == games["space-station"]["url"]
    assert games["space-station"]["softwareKeys"] == [europe["key"], usa["key"]]
    assert games["unplaced"]["status"] == "needsRegion" and not games["unplaced"]["regions"]
    assert games["disc"]["status"] == "formatReview"
    assert roster["summary"]["hallOfLight"]["regionalized"] == 1
    assert roster["excluded"][0]["record"] == "disc"
    with pytest.raises(ValueError, match="Invalid reviewed"):
        regional_roster("amiga", [ocs], stock=games, links={"ocs/drill": "disc"})
    with pytest.raises(ValueError, match="Unknown MAME"):
        regional_roster("amiga", [ocs], stock=games, links={"ocs/deleted": "space-station"})


def test_hol_does_not_infer_from_truncations_homonyms_or_stale_urls(tmp_path):
    games, _ = _stock(tmp_path,
                      _game("old-url", "OTHER GAME"),
                      _game("full-title", "COMPLETE / LONG ...", title_truncated="True"),
                      _game("one", "DUEL"), _game("two", "DUEL"), _game("different", "PLUS+"),
                      _game("wrong-hardware", "HARDWARE", matched_hardware="AGA"),
                      _game("too-early", "EARLY", year="1993"))
    items = "".join(f"""
        <software name="r{i}"><description>{name} (Europe)</description>
          <year>1992</year><!-- retail, standalone --></software>"""
                    for i, name in enumerate(("Old URL", "Long", "Duel", "Plus", "Hardware", "Early", "Complete")))
    roster = regional_roster("amiga", [_source("ocs", "OCS", items)], stock=games)
    assert [row["title"] for row in roster["software"]] == ["Complete"]
    assert len(roster["identityReview"]) == 6
    assert roster["identityReview"][2]["candidateSlugs"] == ["one", "two"]


def test_hol_libretro_requires_new_floppy_evidence_and_an_explicit_market(tmp_path):
    games, _ = _stock(tmp_path, _game("test", "TEST"), _game("other", "OTHER", matched_hardware="OCS"))
    ocs = _source("ocs", "OCS", """
        <software name="test"><description>Test (Europe)</description>
          <year>1992</year><!-- retail, standalone -->
          <part><dataarea><rom name="1.ipf" sha1="aa" size="10"/></dataarea></part>
        </software>
    """)
    rdb = tmp_path / "test.rdb"
    rows = [
        ("Test (Europe)", "Europe", "Test (Europe).ipf", 1992, b"e"),
        ("Test (USA)", "USA", "Test (USA).adf", 1992, b"a"),
        ("Test (USA)", "USA", "Test (USA).ipf", 1992, b"i"),
        ("Test (Germany)", "Germany", "Test (Germany).ipf", 1992, bytes.fromhex("aa")),
        ("Test (French)", "", "Test (French).adf", 1992, b"f"),
        ("Test (Italy)", "Italy", "Test (Italy) (Disk 2).ipf", 1992, b"b"),
        ("Test (Poland)", "Poland", "Test (Poland)[cr].adf", 1992, b"c"),
        ("Test (Spain)", "Spain", "Test (Spain) (Demo).adf", 1992, b"d"),
        ("Test (France)", "France", "Test (France).iso", 1992, b"h"),
        ("Other (AGA) (Germany)", "Germany", "Other (AGA) (Germany).ipf", 1992, b"g"),
        ("Other (USA)", "USA", "Other (USA).ipf", 1987, b"u"),
    ]
    stream = b"".join(msgpack.packb({"name": name, "region": region, "rom_name": filename,
                                     "releaseyear": year, "sha1": digest})
                      for name, region, filename, year, digest in rows)
    rdb.write_bytes(HEADER.pack(RDB_MAGIC, 0) + stream)
    roster = regional_roster("amiga", [ocs], stock=games, rdb=rdb)
    assert roster["summary"]["hallOfLight"]["libretroRegions"] == 1
    assert games["other"]["status"] == "needsRegion"
    europe, usa = roster["software"]
    assert europe["editions"][0]["source"] == "ocs"
    assert usa["region"] == "United States"
    assert usa["editions"][0]["regionEvidenceOnly"] and usa["editions"][0]["record"] == "3"


def test_amiga_snapshot_and_reviewed_links_are_consistent():
    games, source = read_stock(HOL_STOCK)
    assert source["records"] == len(games) == 4566
    assert {g["page"] for g in games.values()} == set(range(1, 170))
    assert {model for g in games.values() for model in g["chipsets"]} == {"OCS", "ECS", "AGA"}
    assert sum(g["formatReview"] for g in games.values()) == 4
    assert all(not games[slug]["formatReview"] for slug in read_reviewed_links(HOL_LINKS).values())
    with pytest.raises(ValueError, match="separate"):
        prepare_computer("amiga", HOL_STOCK)


def test_amiga_box_labels_only_suggest_regions_for_review(tmp_path):
    games, _ = _stock(tmp_path, _game("test", "TEST"), _game("unknown", "UNKNOWN"))
    roster = regional_roster("amiga", [], stock=games)
    path = tmp_path / "Metadata.zip"
    with ZipFile(path, "w") as archive:
        archive.writestr("Metadata.xml", """<LaunchBox>
            <Game><Name>Test</Name><Platform>Commodore Amiga</Platform><DatabaseID>20</DatabaseID>
              <ReleaseType>Released</ReleaseType><ReleaseYear>1992</ReleaseYear></Game>
            <GameImage><DatabaseID>20</DatabaseID><Type>Box - Front</Type><Region>Europe</Region></GameImage>
            <GameImage><DatabaseID>20</DatabaseID><Type>Box - Back</Type><Region>Europe</Region></GameImage>
            <GameImage><DatabaseID>20</DatabaseID><Type>Box - Back</Type><Region>Germany</Region></GameImage>
            <Game><Name>Unknown</Name><Platform>Commodore Amiga CD32</Platform><DatabaseID>21</DatabaseID>
              <ReleaseType>Released</ReleaseType><ReleaseYear>1992</ReleaseYear></Game>
            <GameImage><DatabaseID>21</DatabaseID><Type>Box - Front</Type><Region>Europe</Region></GameImage>
            <GameImage><DatabaseID>21</DatabaseID><Type>Box - Back</Type><Region>Europe</Region></GameImage>
        </LaunchBox>""")
    add_box_leads(roster, games, path)
    assert games["test"]["boxReview"]["labels"] == ["Europe"]
    assert games["test"]["status"] == "needsRegion" and not games["test"]["regions"]
    assert "boxReview" not in games["unknown"]
    assert roster["summary"]["hallOfLight"]["boxReview"] == 1
    assert roster["software"] == []


def _st_row(record, title, year, publisher, country, model="ST"):
    return f"""
      <li><a href="/games/atari-st-games-example-{record}" title="{title}">{title}</a>
        <a href="/machines/atari-st?per=200&amp;publisher=1">{publisher}</a>
        <a href="/machines/atari-st?per=200&amp;year={year}">{year}</a>
        <a href="/machines/atari-st?per=200&amp;country=6"><img alt="{country}"></a>
        <a href="/machines/atari-st?per=200&amp;genre=135">Sports</a>
        <a href="/machines/atari-st?per=200&amp;stMachine=st">{model}</a>
      </li>"""


def _st_page(path, license_text, releases):
    path.write_text(f"""
        <main><p>{len(releases)} games</p><h1>Atari ST</h1>
        <a aria-label="Remove filter License: {license_text}"></a>
        <ul>{''.join(releases)}</ul></main>
    """)


def test_atarimania_country_flags_reissues_and_homonyms(tmp_path):
    commercial = tmp_path / "license-4-page-1.html"
    _st_page(commercial, "Commercial", [
        _st_row(10945, "10th Frame", "1987", "Access Software", "USA"),
        _st_row(21183, "10th Frame", "1987", "US Gold", "Europe"),
        _st_row(1, "10th Frame [Re-release]", "1991", "Another Label", "Europe"),
        _st_row(9285, "Face Off", "1989", "Anco Software", "Europe"),
        _st_row(21222, "Face Off", "1991", "Krisalis", "Europe"),
        _st_row(43688, "Face Off", "1989", "System 4", "Spain"),
        _st_row(2, "Face Off [Budget]", "1994", "Another Label", "Europe"),
        _st_row(3, "Falcon edition", "1994", "Publisher", "France", "Falcon030"),
    ])
    _st_page(tmp_path / "license-5-page-1.html", "On Commercial Compilation Only", [
        _st_row(4, "Unknown territory", "1991", "Publisher", "[unknown]", "STe Only"),
    ])
    rows, evidence = read_st_listings(tmp_path)
    works, review, excluded = st_works(rows)
    catalog = _roster("atarist", evidence, works, identity_review=review, excluded=excluded)
    assert catalog["summary"]["works"] == 3
    assert catalog["summary"]["regions"] == {"Europe": 3, "Spain": 1, "United States": 1}
    europe, usa = [r for r in catalog["software"] if r["title"] == "10th Frame"]
    assert europe["workKey"] == usa["workKey"]
    assert europe["key"] != usa["key"]
    assert len(europe["editions"]) == 2
    assert catalog["identityReview"][0]["candidateRecords"] == ["21222", "9285"]
    assert [row["record"] for row in catalog["excluded"]] == ["3"]
    assert [row["record"] for row in catalog["regionReview"]] == ["4"]
    commercial.write_text(commercial.read_text().replace("8 games", "9 games"))
    with pytest.raises(ValueError, match="Incomplete"):
        read_st_listings(tmp_path)
