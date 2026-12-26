import csv
import hashlib

import pytest

from gamedb.catalog.arcade import board_rules, build_catalog, classify
from gamedb.catalog.arcade_artwork import _add_pack_images, _matches, pack_images
from gamedb.config import PROJECT_ROOT
from scripts.install_arcade_artwork import install


def machine(id=1, **values):
    return {
        "id": id, "key": f"{id:032x}", "system": "Various/Arcade", "source_key": "MAME:0.285",
        "title": "Out Run (Rev B)", "family": "outrun", "manufacturer": "Sega", "year": "1986",
        "driver": "", "cpu": "", "bios": "", "mechanical": False, "media": {}, "genres": [], **values,
    }


@pytest.mark.parametrize("driver, expected", [
    ("segahang", "superscaler"), ("segaorun", "superscaler"), ("segaxbd", "superscaler"),
    ("segaybd", "superscaler"), ("system1", "system1"), ("segas16b", "system16"),
    ("segas18", "system18"), ("segasp", "segasp"), ("segac2", "systemc"),
    ("model2", "model2"), ("model3", "model3"), ("dc_atomiswave", "atomiswave"),
])
def test_sega_hardware_families(driver, expected):
    board, basis = classify(machine(driver=f"sega/{driver}.cpp"), board_rules())
    assert (board.id, basis) == (expected, "drivers")


def test_board_precedes_publisher_cpu_and_date_and_bios_refines_shared_drivers():
    rules = board_rules()
    board, basis = classify(machine(driver="sega/naomi.cpp", bios="naomi2", manufacturer="Capcom"), rules)
    assert (board.maker, board.id, board.generation, basis) == ("sega", "naomi2", "modern", "bios")
    board, _ = classify(machine(driver="capcom/cps2.cpp", manufacturer="Cave", year="2001"), rules)
    assert (board.maker, board.id, board.generation) == ("capcom", "cps2", "16bit")
    board, _ = classify(machine(bios="neogeo", manufacturer="Nazca", year="1996"), rules)
    assert (board.maker, board.generation) == ("snk", "16bit")
    board, _ = classify(machine(driver="sony/taitogn.cpp", cpu="cxd8661r"), rules)
    assert (board.maker, board.id) == ("taito", "taitogn")


def test_group_by_graphics_capabilities_before_storage_and_main_cpu():
    rules = board_rules()

    def generation(driver, **values):
        return classify(machine(driver=driver + ".cpp", **values), rules)[0].generation

    assert generation("sega/vicdual") == generation("sega/system1") == "8bit"
    assert generation("sega/segas16b") == generation("sega/segas18") == "16bit"
    assert generation("sega/segaorun", cpu="m68000") == generation("sega/segas32") == "advanced"
    assert generation("capcom/cps3", storage=["cdrom"]) == generation("cave/cv1k") == "advanced"
    assert generation("sega/model1") == generation("sega/model3") == "3d"
    assert generation("atari/harddriv", cpu="m68000") == generation("namco/namcos21") == "3d"
    assert generation("konami/ksys573") == generation("sega/naomi") == "modern"
    assert generation("sega/naomi", bios="naomi2", storage=["gdrom"]) == "modern"
    assert generation("misc/test", storage=["hdd"], cpu="m68000") == "modern"
    catalog = build_catalog([machine(storage=["cdrom", "hdd"])])
    assert catalog["games"][0]["editions"][0]["fields"]["Storage"] == ["CD-ROM / Hard drive"]


def test_reviewed_title_variant_shares_the_parent_and_keeps_each_source():
    mame = machine(family="gunforc2", title="Gun Force II (US)", year="1994", manufacturer="Irem", driver="irem/m92.cpp")
    fbneo = machine(2, family="gunforc2", title="Gunforce 2 (US)", year="1994", manufacturer="Irem", source_key="FBNeo:1")
    games = build_catalog([mame, fbneo])["games"]
    assert [g["board"] for g in games] == ["m92"]
    assert games[0]["editions"][1]["grouping"] == "mame"
    assert games[0]["formerKeys"] == [fbneo["key"]]
    assert len(build_catalog([mame, dict(fbneo, year="1996")])["games"]) == 2


def test_all_dedicated_arcade_systems_have_board_assignments():
    rules = board_rules()
    with (PROJECT_ROOT / "reference/canonical_systems.csv").open(encoding="utf-8-sig") as stream:
        for row in csv.DictReader(stream):
            system = row["canonical_manufacturer_name"] + "/" + row["canonical_system_name"]
            if row["category"] == "arcade" and system != "Various/Arcade":
                assert ("systems", system) in rules
    assert classify(machine(system="Sega/NAOMI 2"), rules)[0] == rules["bios", "naomi2"]


def test_non_video_machines_have_their_own_sections():
    rules = board_rules()
    assert classify(machine(driver="pinball/s11.cpp", mechanical=True), rules)[0].maker == "pinball"
    assert classify(machine(driver="barcrest/mpu4.cpp", mechanical=True), rules)[0].maker == "slots"
    assert classify(machine(driver="sega/segaufo.cpp", mechanical=True), rules)[0].maker == "mechanical"


@pytest.mark.parametrize("cpu,year,era,basis", [
    ("netlist_cpu", "????", "8bit", "cpu"), ("z80", "2005", "8bit", "cpu"),
    ("m68000", "2005", "16bit", "cpu"), ("m68020", "1985", "advanced", "cpu"),
    ("sh7091", "1998", "modern", "cpu"), ("", "1992?", "16bit", "year"),
    ("", "198?", "8bit", "decade"), ("", "19??", "unknown", "unknown"),
])
def test_generation_falls_back_to_year(cpu, year, era, basis):
    board, evidence = classify(machine(cpu=cpu, year=year, manufacturer="Unknown"), board_rules())
    assert (board.maker, board.generation, evidence) == ("others", era, basis)


def test_board_hint_keeps_fbneo_identity_and_does_not_match_an_unrelated_title():
    rows = [
        machine(1, source_key="FBNeo:1", title="Out Run (US)"),
        machine(2, driver="sega/segaorun.cpp", media={"snap": "MAME/Named_Snaps/Out Run.png"}),
        machine(3, source_key="FBNeo:1", title="Different game"),
    ]
    catalog = build_catalog(rows)
    unrelated, combined = catalog["games"]
    assert combined["board"] == "superscaler" and combined["key"] == rows[1]["key"]
    assert combined["editions"][1]["grouping"] == "mame" and unrelated["grouping"] == "year"
    assert combined["editions"][1]["url"] == "/software/1-" + rows[0]["key"]
    assert combined["cover"]["url"] == "/media/MAME/Named_Snaps/Out%20Run.png"
    assert catalog["summary"]["games"] == sum(b["games"] for b in catalog["summary"]["boards"]) == 2
    assert catalog["summary"]["editions"] == 3
    assert build_catalog([dict(rows[0], year="1985"), rows[1]])["summary"]["games"] == 2
    assert build_catalog([dict(rows[0], bios="neogeo"), rows[1]])["summary"]["games"] == 2
    with pytest.raises(ValueError, match="duplicate"):
        build_catalog([rows[0], rows[0]])


def release(name, title, *, software_id=1, family="outrun", source="MAME:1", signature=None, **facts):
    return {
        "software_id": software_id, "family": family, "shortname": name, "source_key": source,
        "title": title, "facts": facts, "install_signature": signature,
    }


def test_arcade_sets_coalesce_shared_emulator_rows_and_keep_clone_names():
    catalog = build_catalog([machine(driver="sega/segaorun.cpp")], [
        release("outrun", "Out Run (Rev B)", signature="a" * 32, install_status="complete"),
        release("outrunj", "Out Run (Japan)", region="JP", signature="b" * 32, install_status="incomplete"),
        release("outrunj", "Out Run (Japan, Rev A)", source="FBNeo:1"),
        release("outrunb", "Bootleg Name (910228 USA)"),
    ])
    game, = catalog["games"]
    assert game["title"] == "Out Run"
    assert game["setNames"] == ["outrun", "outrunj", "outrunb"]
    assert game["aliases"] == [{"title": "Bootleg Name"}]
    assert game["releaseCount"] == catalog["summary"]["releases"] == 3
    assert catalog["summary"]["sourceReleases"] == 4
    parent, jp, us = game["releases"]
    assert parent["parent"] and not jp["parent"] and not us["parent"]
    assert parent["sources"][0]["installSignature"] == "a" * 32
    assert [s["label"] for s in jp["sources"]] == ["MAME:1", "FBNeo:1"]
    assert "installSignature" not in jp["sources"][0]
    assert jp["titles"] == ["Out Run (Japan)", "Out Run (Japan, Rev A)"]
    assert [r["market"] for r in game["releases"]] == ["", "Japan", "USA"]


def test_regional_parents_and_disc_editions_keep_links_and_share_artwork():
    japan = machine(family="initd", bios="naomi2", title="Initial D Arcade Stage (Japan)", year="2002")
    export = dict(machine(2), family="initdexp", bios="naomi2", title="Initial D Arcade Stage (Export)",
                  year="2002", media={"snap": "MAME/Initial D.png"})
    disc = machine(3, source_key=None, family=None, system="Sega/NAOMI 2", title="Initial D", year="2002",
                   media={"logo": "Sega - Naomi 2/Initial D.png"})
    catalog = build_catalog([disc, export, japan], [
        release("initd", japan["title"], family="initd"),
        release("initdexp", export["title"], family="initdexp", software_id=2),
        release(None, disc["title"], family=None, software_id=3, source=None, region="JP", revision="B"),
    ])
    game, = catalog["games"]
    assert game["key"] == japan["key"]
    assert set(game["formerKeys"]) == {export["key"], disc["key"]}
    assert game["editionCount"] == game["releaseCount"] == 3
    assert game["title"] == "Initial D Arcade Stage"
    assert [a["kind"] for a in game["gallery"]] == ["snap", "logo"]
    assert game["releases"][2]["titles"] == ["Initial D (Rev B)"]
    source = game["releases"][2]["sources"][0]
    assert source["url"] == "/software/3-" + disc["key"]
    assert catalog["summary"]["boards"][0]["games"] == catalog["summary"]["gamesWithArtwork"] == 1


def test_disc_title_needs_a_unique_match_on_its_own_board():
    title = "Example"
    disc = machine(1, source_key=None, family=None, system="Sega/NAOMI", title=title)
    mame = machine(2, family="example", bios="naomi", title=title + " (Japan)")
    assert build_catalog([disc, mame])["summary"]["games"] == 1
    assert build_catalog([dict(disc, system="Sega/NAOMI 2"), mame])["summary"]["games"] == 2
    other = machine(3, family="another", bios="naomi", title=title + " (prototype)")
    assert build_catalog([disc, mame, other])["summary"]["games"] == 3


def test_fbneo_clone_can_be_a_distinct_mame_game_without_losing_its_original_link():
    first = machine(family="aburner", title="After Burner", year="1987", driver="sega/segaxbd.cpp")
    second = machine(2, family="aburner2", title="After Burner II", year="1987", driver="sega/segaxbd.cpp")
    releases = [
        release("aburner", "After Burner", family="aburner", release_date="1987"),
        release("aburner2", "After Burner II", family="aburner2", software_id=2, release_date="1987"),
        release("aburner", "After Burner", family="aburner2", software_id=2, source="FBNeo:1", release_date="1987"),
    ]
    one, two = build_catalog([first, second], releases)["games"]
    assert one["setNames"] == ["aburner"] and two["setNames"] == ["aburner2"]
    assert one["releases"][0]["sources"][1]["url"] == "/software/2-" + second["key"]


def test_mame_is_authoritative_when_fbneo_promotes_a_clone_to_parent():
    rows = [machine(family="nbahangt", title="NBA Hangtime")]
    data = [
        release("nbamht", "NBA Maximum Hangtime (USA)", family="nbamht", source="FBNeo:1"),
        release("nbamht", "NBA Maximum Hangtime (rev L)", family="nbahangt", region="US"),
        release("nbahangt", "NBA Hangtime", family="nbahangt"),
    ]
    for order in (data, reversed(data)):
        game, = build_catalog(rows, order)["games"]
        parent, clone = game["releases"]
        assert parent["parent"] and not clone["parent"]
        assert clone["titles"][0] == "NBA Maximum Hangtime (rev L)"
        assert clone["sources"][0]["label"] == "MAME:1"
        assert clone["sources"][1]["title"] == "NBA Maximum Hangtime (USA)"


def test_artwork_distinguishes_the_arcade_original_from_the_mega_tech_port():
    rows = [machine(driver="sega/segaorun.cpp"),
            machine(2, family="mt_orun", title="Out Run (Mega-Tech, SMS based)", bios="megatech", year="1989")]
    catalog = build_catalog(rows)
    records = {1: {"Platform": "Arcade", "Name": "Out Run", "ReleaseDate": "1986"},
               2: {"Platform": "Arcade", "Name": "Out Run (Mega-Tech)", "ReleaseDate": "1989"}}
    assert {g["family"]: key for g, key in _matches(catalog, records, {}, {})} == {"outrun": 1, "mt_orun": 2}
    records[1]["ReleaseDate"] = "2001"
    assert [g["family"] for g, _ in _matches(catalog, records, {}, {})] == ["mt_orun"]


def test_pinball_requires_the_reviewed_table_even_when_the_archive_links_the_video_game():
    table = machine(family="spaceinv", title="Space Invaders", year="1980", driver="pinball/by35.cpp",
                    mechanical=True, manufacturer="Bally", media={"snap": "MAME/Named_Snaps/Space Invaders.png"})
    catalog = build_catalog([table])
    game, = catalog["games"]
    assert not game["gallery"]
    arcade = {"Platform": "Arcade", "Name": "Space Invaders"}
    pinball = {"Platform": "Pinball", "Name": "Space Invaders ...the pinball"}
    records = {1: arcade, 194386: pinball}
    assert list(_matches(catalog, records, {}, {1: {1}})) == [(game, 194386)]
    for changed in ({"Platform": "Arcade"}, {"Name": "Another table"}):
        records[194386] = pinball | changed
        assert not list(_matches(catalog, records, {}, {1: {1}}))


def test_arcade_pack_only_adds_missing_kinds_from_a_verified_mame_set(tmp_path):
    source = tmp_path / "arcade.csv"
    source.write_text(
        "board,family,year,title,set_name,kind,filename,sha1\n"
        f"superscaler,outrun,1986,Out Run,outrun,snap,outrun.png,{'1' * 40}\n"
        f"superscaler,outrun,1986,Out Run,outrunj,title,outrunj.png,{'2' * 40}\n"
        f"superscaler,outrun,1986,Out Run,absent,flyer,absent.png,{'3' * 40}\n"
        f"superscaler,outrun,1986,Out Run,fb,marquee,fb.png,{'4' * 40}\n"
        f"superscaler,outrun,1987,Out Run,outrun,panel,outrun.png,{'5' * 40}\n"
    )
    catalog = build_catalog([machine(driver="sega/segaorun.cpp", media={"snap": "MAME/Out Run.png"})], [
        release("outrun", "Out Run"), release("outrunj", "Out Run (Japan)"),
        release("fb", "Out Run", source="FBNeo:1"),
    ])
    _add_pack_images(catalog, pack_images(source))
    snap, title = catalog["games"][0]["gallery"]
    assert snap["url"] == "/media/MAME/Out%20Run.png"
    assert title["kind"] == "title" and title["setName"] == "outrunj"
    assert title["source"]["record"] == "titles/outrunj.png"
    assert title["preview"] == "/previews/320/catalog/arcade/title/" + "2" * 40 + ".png"
    assert "path" not in title  # Reserved for the LaunchBox cache.


def test_arcade_pack_install_verifies_original_and_installed_bytes(tmp_path):
    original = tmp_path / "snap/test.png"
    original.parent.mkdir()
    original.write_bytes(b"original")
    digest = hashlib.sha1(original.read_bytes()).hexdigest()
    manifest = tmp_path / "art.csv"
    manifest.write_text("board,family,year,title,set_name,kind,filename,sha1\n"
                        f"test,test,1990,Test,test,snap,test.png,{digest}\n")
    images = pack_images(manifest)
    root = tmp_path / "library"
    assert install(images, root, tmp_path) == install(images, root) == 1
    (root / f"catalog/arcade/snap/{digest}.png").write_bytes(b"broken")
    with pytest.raises(ValueError, match="incorrect"):
        install(images, root)
    original.write_bytes(b"wrong file")
    with pytest.raises(ValueError, match="checksum"):
        install(images, root, tmp_path)
