from hashlib import sha1
from zipfile import ZipFile
from zlib import crc32

import pytest

from gamedb.catalog.computer_local import BASE, copy_match
from gamedb.catalog.computer_publication import catalog
from gamedb.catalog.computer_releases import BoxTitles
from gamedb.catalog.computer_sets import (
    MAX_IMAGE,
    apply_library,
    directory,
    image_limit,
    scan,
)
from gamedb.catalog.sharp import sharp_roster
from gamedb.catalog.sharp_disks import mess_inventory, sharp_matches
from gamedb.explorer.computer_disks import package


def _rom(name, data, status="good"):
    return {"member": name, "size": len(data), "crc": f"{crc32(data):08x}", "status": status,
            "sha1": sha1(data).hexdigest(), "label": name.split(".")[0]}


def _release(*editions):
    return {"platform": "x68000", "records": {"game": {"mediaReferences": list(editions)}},
            "software": [{"releases": [{"key": "1" * 32, "recordIds": ["game"]}]}]}


def _row(disk):
    return (str(BASE / "isos/TOSEC/Sharp/X68000/Games" / (disk["member"] + ".zip")), 1, disk["member"],
            disk["sha1"], disk["size"], disk["crc"])


def test_tape_and_disk_grouping_aliases_and_arcade_filter(tmp_path):
    floppy = """<software name="galaxian">
        <description>Galaxian X-1</description><year>1984</year><publisher>Dempa</publisher>
        <info name="alt_title" value="ギャラクシアン"/><info name="usage" value="x1turbo only"/>
        <part name="f"><dataarea><rom name="game.d88" size="1"/></dataarea></part>
    </software>"""
    tape = floppy.replace("Galaxian X-1", "Galaxian").replace("game.d88", "game.tap").replace("x1turbo only", "RUN")
    (tmp_path / "x1_flop.xml").write_text(
        f'<softwarelist name="x1_flop">\n{floppy}\n<software name="x1demo"/></softwarelist>')
    (tmp_path / "x1_cass.xml").write_text(f'<softwarelist name="x1_cass">\n{tape}\n</softwarelist>')
    result = sharp_roster("x1", tmp_path, BoxTitles({}, "x1"))
    result["summary"]["artwork"] = {"pending": 0}
    game, = catalog(result)["games"]
    assert game["arcadePort"] and game["genres"] == ["Shoot 'em Up"]
    assert game["title"] == "Galaxian" and game["hardware"] == ["X1", "X1 turbo"]
    assert {"ギャラクシアン", "Galaxian X-1"} <= {a["title"] for a in game["aliases"]}
    assert [e["fields"]["Medium"] for e in game["editions"]] == [["Cassette"], ["Floppy"]]
    assert game["editions"][0]["fields"]["Usage"] == ["RUN"]
    assert len(game["releases"]) == 1 and game["releases"][0]["market"] == "Japan"
    assert all("mediaReferences" not in e for e in game["editions"])


def test_reviewed_title_and_section_guards(tmp_path):
    path = tmp_path / "x68k_flop.xml"
    path.write_text('<softwarelist name="x68k_flop"></softwarelist>')
    with pytest.raises(ValueError, match="section boundary"):
        sharp_roster("x68000", tmp_path, BoxTitles({}, "x68000"))
    path.write_text("""<softwarelist name="x68k_flop">
        <software name="gradius"><description>Different game</description><year>1987</year></software>
        <!-- OS --></softwarelist>""")
    with pytest.raises(ValueError, match="Check Sharp record"):
        sharp_roster("x68000", tmp_path, BoxTitles({}, "x68000"))


def test_alternate_disks_cannot_fill_incomplete_sets():
    a, b = _rom("a.dim", b"one"), _rom("b.dim", b"two")
    alt = _rom("alt.dim", b"other")
    report = _release({"record": "x68k_flop/game", "disks": [a, b]},
                      {"record": "x68k_flop/alt", "disks": [a, alt], "variant": "Modified dump"})
    assert not sharp_matches(report, [_row(a)], [])
    assert not sharp_matches(report, [_row(b), _row(alt)], [])
    assert not sharp_matches(report, [_row(a)], [("game.zip", "b.dim", b["size"], b["crc"])])
    item, chosen = sharp_matches(report, [_row(a), _row(alt)], [])["1" * 32]
    assert chosen["record"] == "x68k_flop/alt" and item["variant"] == "modified"
    item, chosen = sharp_matches(report, [_row(b), _row(a), _row(alt)], [])["1" * 32]
    assert chosen["record"] == "x68k_flop/game" and "variant" not in item
    assert [d["member"] for d in chosen["members"]] == ["a.dim", "b.dim"]


def test_tosec_preferred_and_mess_set_rechecked_in_list_order(tmp_path):
    a, b = _rom("system.dim", b"aaa"), _rom("play.dim", b"bbb")
    report = _release({"record": "x68k_flop/game", "disks": [a, b]})
    zip_path = tmp_path / "isos/MESS/ROMs/x68k_flop/game.zip"
    zip_path.parent.mkdir(parents=True)
    with ZipFile(zip_path, "w") as archive:
        archive.writestr("play.dim", b"bbb")
        archive.writestr("system.dim", b"aaa")
        archive.writestr("unrelated.dim", b"ccc")
    mess = list(mess_inventory(tmp_path, "x68000", 1))
    key = "1" * 32
    assert sharp_matches(report, [_row(a), _row(b)], mess)[key][0]["collection"] == "TOSEC"
    match = sharp_matches(report, [_row(a)], mess)[key]
    assert match[0]["collection"] == "MESS"
    folder = directory(tmp_path, "x68000", create=True)
    release = {"key": key, "titles": ["Example"], "market": "Japan"}
    copy_match(tmp_path, folder, "x68000", release, match)
    data = {"platform": "x68000", "summary": {"releases": 1}, "games": [{"releases": [release]}]}
    assert apply_library(data, scan(folder, "x68000"))["sets"] == 1
    item, = release["diskSets"]
    assert item["imageLabels"] == ["system", "play"]
    _, output = package(tmp_path, dict(item, title="Example", market="Japan"), platform="x68000")
    with output, ZipFile(output) as archive:
        x, y, playlist = archive.namelist()
        assert [archive.read(x), archive.read(y)] == [b"aaa", b"bbb"]
        assert archive.read(playlist).decode().splitlines() == [x, y]
    with ZipFile(zip_path, "w") as archive:
        archive.writestr("system.dim", b"bad")
    with pytest.raises(ValueError, match="Changed source image"):
        copy_match(tmp_path, folder, "x68000", release, match)


def test_bad_dumps_and_tape_size_are_checked():
    disk = _rom("game.dim", b"abc", status="baddump")
    report = _release({"record": "x68k_flop/game", "disks": [disk]})
    assert not sharp_matches(report, [_row(disk)], [])
    tape = dict(_rom("game.wav", b"xyz"), size=MAX_IMAGE + 1)
    report = _release({"record": "x1_cass/game", "disks": [tape]})
    assert not sharp_matches(report, [_row(tape)], [])
    report["platform"] = "x1"
    assert sharp_matches(report, [_row(tape)], [])["1" * 32][0]["format"] == "WAV"
    assert image_limit("DIM") == image_limit("TAP") == MAX_IMAGE
    tape["size"] = image_limit("WAV") + 1
    assert not sharp_matches(report, [_row(tape)], [])
