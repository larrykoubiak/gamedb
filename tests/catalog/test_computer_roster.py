"""Cross-platform roster and release media invariants."""

from hashlib import sha1
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pytest
from bs4 import BeautifulSoup

from gamedb.catalog.computer_local import copy_match, local_matches
from gamedb.catalog.computer_platforms import ROSTER
from gamedb.catalog.computer_publication import catalog
from gamedb.catalog.computer_releases import BoxTitles
from gamedb.catalog.computer_roster import build_roster
from gamedb.catalog.computer_sets import FORMATS, apply_library, directory, releases
from gamedb.catalog.roster_media import resolve
from gamedb.catalog.ti99 import cartridge
from gamedb.explorer.computer_disks import package
from gamedb.explorer.server import ASSET_DIRECTORY, _library_home


def _box(title="Rainfall", **extra):
    return {"Name": title, "Aliases": [], "Platform": "Microsoft MSX2", "ReleaseType": "Released",
            "Publisher": "Storm Software", "Developer": "Storm", "ReleaseYear": "1987",
            "Overview": "A game.", "Genres": "Puzzle; Action", **extra}


def _row(title, name="drop", suffix="", year=1987, data=b"disk"):
    return f"""<software name="{name}"><description>{title}{suffix}</description>
    <year>{year}</year><publisher>Storm</publisher><part name="flop1">
    <dataarea name="flop"><rom name="a.dsk" size="{len(data)}" crc="11332244" sha1="{sha1(data).hexdigest()}"/>
    </dataarea></part></software>"""


def _roster(tmp_path, rows, boxes=None):
    (tmp_path / "msx2_flop.xml").write_text('<softwarelist name="msx2_flop">' + rows + '</softwarelist>')
    return build_roster("msx", tmp_path, BoxTitles(boxes or {"1": _box()}, "msx"))


def test_computer_cards_replace_only_published_archive_links():
    repo = Mock()
    repo.published_retail_platforms.return_value = [*ROSTER, "ibmpc", "exodos"]
    repo.locally_backed_retail_platforms.return_value = []
    repo.systems.return_value = []
    root = BeautifulSoup(_library_home((ASSET_DIRECTORY / "index.html").read_bytes(), repo), "html.parser")
    for p in [*ROSTER, "ibmpc", "exodos"]:
        assert len(root.select(f'a[href="/catalog/{p}"]')) == 1
    assert root.select_one('a[href="/catalog/pcjr"]').find_parent("details")
    assert len(root.select('a[href="/catalog/zx81"] img')) == 2
    assert not FORMATS.keys() & {"ibmpc", "exodos", "exowin9x", "exoscummvm"}


def test_catalog_first_and_region_grouping(tmp_path):
    roster = _roster(tmp_path, _row("Rainfall", suffix=" (Japan)") +
                     _row("Rainfall", name="alt", suffix=" (Japan, Alt)") +
                     _row("Rainfall", name="eu", suffix=" (Europe)") +
                     _row("Assembler", name="utility"), {
        "1": _box(), "2": _box("Demo", ReleaseType="Demo"), "3": _box("Community", ReleaseYear="2015"),
        "4": _box("Print", Publisher="CLOAD Magazine"), "5": _box("No publisher", Publisher=""),
    })
    game, = roster["software"]
    assert game["title"] == "Rainfall"
    assert game["description"]["id"] == "1"
    assert {r["region"] for r in game["releases"]} == {"Japan", "Europe"}
    assert sorted(len(rec["mediaReferences"]) for rec in roster["records"].values()) == [1, 2]
    assert roster["summary"]["review"] == 3
    assert not resolve(roster, [], [("isos/MESS/ROMs/msx2_flop/drop.zip", "a.dsk", 4, "11332244")])


def test_same_title_different_model_or_credit_cannot_claim_file(tmp_path):
    roster = _roster(tmp_path, _row("Different"))
    def disk(model, year="1987", publisher="Storm"):
        name = f"Rainfall ({year})({publisher})"
        return (f"/mnt/synology/isos/TOSEC/MSX/{model}/Games/{name}.zip", 1, name+".dsk", "a"*40, 100)
    assert not local_matches(roster, [disk("MSX"), disk("MSX2", publisher="Other")])
    _, different = next(iter(local_matches(roster, [disk("MSX2", year="1989")]).values()))
    assert different["dateReview"] == {"catalog": "1987", "archive": "1989"}
    _, exact = next(iter(local_matches(roster, [disk("MSX2", year="1989"), disk("MSX2")]).values()))
    assert "dateReview" not in exact
    assert len(local_matches(roster, [disk("MSX2", year="19xx")])) == 1
    assert roster["software"][0]["releases"][0]["region"] == "Unspecified"


def test_credit_alias_cannot_override_missing_media_or_a_remake(tmp_path):
    roster = _roster(tmp_path, _row("Different"))
    record = roster["records"]["lb-1"]
    record["publisher"] = "Kogado Studio"

    def row(flag=""):
        name = f"Rainfall, The (1988)(Kogado){flag}"
        return (f"/mnt/synology/isos/TOSEC/MSX/MSX2/Games/{name}.zip", 1, name+".dsk", "b"*40, 100)

    assert len(local_matches(roster, [row()])) == 1
    assert not local_matches(roster, [row("[remake]")])
    record["mediaReferences"] = [{"disks": [{}, {}]}]
    assert not local_matches(roster, [row()])


def test_release_hash_rechecked_before_writing_and_serving(tmp_path):
    report = _roster(tmp_path, _row("Rainfall"))
    report["summary"].update(artwork={"pending": 0})
    data = catalog(report)
    release, = releases(data)
    path = Path("isos/MESS/ROMs/msx2_flop/drop.zip")
    source = tmp_path / path
    source.parent.mkdir(parents=True)
    matches = resolve(report, [], [(str(path), "a.dsk", 4, "11332244")])
    folder = directory(tmp_path, "msx", create=True)
    with ZipFile(source, "w") as archive:
        archive.writestr("a.dsk", b"nope")
    with pytest.raises(ValueError, match="Changed source image"):
        copy_match(tmp_path, folder, "msx", release, matches[release["key"]])
    assert not list(folder.iterdir())
    with ZipFile(source, "w") as archive:
        archive.writestr("a.dsk", b"disk")
    entry = copy_match(tmp_path, folder, "msx", release, matches[release["key"]])
    apply_library(data, {release["key"]: entry})
    source.unlink()
    _, result = package(tmp_path, dict(release["diskSets"][0], title="Rainfall", market="Unspecified"), platform="msx")
    with ZipFile(result) as output:
        member, = output.namelist()
        assert output.read(member) == b"disk"


def test_ti99_banks_are_one_cartridge_and_never_a_disk_playlist():
    content = cartridge({"pcb": "paged", "chips": [["rom", 0], ["rom", 8192], ["grom", 0], ["grom", 8192]]},
                        [b"a"*8192, b"b"*8192, b"c"*6144, b"d"*6144])
    with ZipFile(BytesIO(content)) as archive:
        layout = ET.fromstring(archive.read("layout.xml"))
        assert layout.find("configuration/pcb").get("type") == "paged"
        assert {s.get("id") for s in layout.iter("socket")} == {"rom_socket", "rom2_socket", "grom_socket"}
        assert archive.read("grom.bin") == b"c"*6144 + bytes(2048) + b"d"*6144
        assert archive.read("rom2.bin") == b"b"*8192
