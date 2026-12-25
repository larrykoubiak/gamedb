import json
from pathlib import Path
from zipfile import ZipFile

import pytest

from gamedb.catalog.computer_sets import directory
from gamedb.catalog.pc98_disks import (
    ROOT,
    candidates,
    copy_neo_kobe,
    read_set,
    selection,
)


def test_disk_order_and_inventory(tmp_path):
    rel = ROOT / "Publisher/Game"
    (tmp_path / rel).mkdir(parents=True)
    file = tmp_path / rel / "Game [FD].zip"
    with ZipFile(file, "w") as archive:
        for i, name in enumerate(("Data disk B", "Data disk A", "System disk")):
            archive.writestr(f"Game ({name}).hdm", bytes([i]) * 1261568)
    with ZipFile(file) as archive:
        inventory = [[m.file_size, f"{m.CRC:08x}"] for m in archive.infolist()]
    path = file.relative_to(tmp_path / ROOT)
    disks, images = read_set(tmp_path, path, "Game", inventory)
    assert [image[0] for image in images] == [2, 1, 0]
    assert disks[0][0] == "Game (System disk).hdm"
    with pytest.raises(ValueError, match="inventory changed"):
        read_set(tmp_path, path, "Game", inventory[:-1])


def test_select_complete_single_format_without_bad_or_alternate_images():
    disks = selection("Game", [
        ("Game (Disk A) [b].hdm", 1, "1"), ("Game (Disk A).d88", 1, "2"),
        ("Game (Disk A).nfd", 1, "3"), ("Game (Disk B).nfd", 1, "4"),
        ("alts/Game (Disk B) [Alt 1].d88", 1, "5")])
    assert [m[3] for m in disks] == ["3", "4"]


@pytest.mark.parametrize("suffix", ["(Disk C)", "(Disk B) [b]", "(Disk B) [installed]", "(demo)"])
def test_hold_gaps_or_unconfirmed_members(suffix):
    with pytest.raises(ValueError):
        selection("Game", [("Game (Disk A).hdm", 2, "1"), (f"Game {suffix}.hdm", 2, "2")])


def test_date_lead_requires_review_and_extras_do_not_qualify():
    path = "Publisher/Game"
    files = {"Game [FD].zip": [], "Game (demo) [FD].zip": [], "Game [HD].zip": [], "Game (Map) [FD].zip": []}
    folder = {"status": "Check date lead", "name": "Game", "fd": files}
    records = {"1": {"title": "Native", "price": 1200}}
    survey = {"gsdb": records, "neoKobe": {path: folder}}
    args = ({"localEvidence": [path]}, {"recordIds": ["1"]}, survey)
    assert not list(candidates(*args, {}, records))
    match, = candidates(*args, {"1": path}, records)
    assert match[1].name == "Game [FD].zip"


def test_builder_only_fills_approved_gaps_and_keeps_tosec(tmp_path):
    directory(tmp_path, "pc98", create=True)
    path = "Publisher/Game"
    archive = tmp_path / ROOT / path / "Game [FD].zip"
    archive.parent.mkdir(parents=True)
    with ZipFile(archive, "w") as out:
        out.writestr("Game.hdm", b"d" * 1261568)
    with ZipFile(archive) as source:
        disk, = source.infolist()
        inventory = [[disk.file_size, f"{disk.CRC:08x}"]]
    records = {"1": {"title": "Game", "folders": [path], "price": 1200, "date": "1994-01-01"}}
    folder = {"status": "Price + day", "name": "Game", "fd": {archive.name: inventory},
              "g": ["1"], "dates": ["19940101"]}
    survey = tmp_path / "survey.json"
    survey.write_text(json.dumps({"pc98": {"gsdb": records, "neoKobe": {path: folder}}}))
    releases = [{"key": k * 32, "market": "Japan", "titles": ["Game"]} for k in "123"]
    data = {"platform": "pc98", "games": [{"releases": releases}]}
    report = {"records": records, "software": [{"localEvidence": [path], "releases": [
        {"key": r["key"], "recordIds": ["1"]} for r in releases[:2]]}]}
    existing = {"set": {"collection": "TOSEC"}}
    entries = {"1" * 32: existing}
    held = copy_neo_kobe(data, report, tmp_path, entries, survey, 1)
    assert entries["1" * 32] is existing and entries["2" * 32]["set"]["collection"] == "Neo Kobe"
    assert held == {"3" * 32: [{"reason": "No confirmed local match"}]}
    assert copy_neo_kobe(data, report, tmp_path, entries, survey, 1) == held
    assert len(list(directory(tmp_path, "pc98").glob("*.zip"))) == 1


def test_reviewed_pc98_set_keeps_named_disks_in_launch_order(tmp_path):
    import csv
    from hashlib import sha1, sha256

    from gamedb.catalog.computer_sets import scan
    from gamedb.catalog.pc98_disks import copy_reviewed

    folder = directory(tmp_path, "pc98", create=True)
    file = tmp_path / ROOT / "Publisher/Game/Game [FD].zip"
    file.parent.mkdir(parents=True)
    labels = ["Game (Kifu Data disk).hdm", "Game (System disk).hdm"]
    images = [b"a" * 1261568, b"b" * 1261568]
    with ZipFile(file, "w") as archive:
        for name, image in zip(labels, images, strict=True):
            archive.writestr(name, image)
        inventory = [[m.file_size, f"{m.CRC:08x}"] for m in archive.infolist()]
    row = {"record": "42", "title": "Game", "archive": "Publisher/Game/Game [FD].zip",
           "sha256": sha256(file.read_bytes()).hexdigest(), "members": "|".join(reversed(labels)),
           "ordered_sha1": " ".join(sha1(x).hexdigest() for x in reversed(images))}
    ref = tmp_path / "review.csv"
    with ref.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=row)
        writer.writeheader()
        writer.writerow(row)
    records = {"42": {"title": "Game", "price": 4800}}
    survey = {"gsdb": records, "neoKobe": {"Publisher/Game": {"fd": {file.name: inventory}}}}
    key = "a" * 32
    release = {"key": key, "market": "Japan", "titles": ["Game"]}
    report = {"records": records, "software": [{"releases": [
        {"key": key, "recordIds": ["42"], "region": "Japan"}]}]}
    data = {"platform": "pc98", "games": [{"releases": [release]}]}
    entries = {}

    def install():
        return copy_reviewed(data, report, tmp_path, entries, survey, review=ref)

    release["market"] = "Europe"
    assert not install() and not entries
    release["market"] = "Japan"
    records["42"]["price"] = 0
    assert not install() and not entries
    records["42"]["price"] = 4800
    with pytest.raises(ValueError, match="order or contents"):
        read_set(tmp_path, Path(row["archive"]), None, inventory, review={**row, "members": "|".join(labels)})
    assert not install()
    assert entries[key]["source"]["members"] == labels[::-1]
    assert scan(folder, "pc98") == entries
    assert not install()
    entries.clear()
    with file.open("ab") as stream:
        stream.write(b"changed")
    assert "archive changed" in install()[key][0]["reason"]
    assert not entries


def test_copying_reviewed_mixed_format_set_keeps_each_extension(tmp_path):
    from gamedb.catalog.computer_sets import write_set

    release = {"key": "b" * 32, "market": "Japan", "titles": ["Mixed"]}
    (tmp_path / "source").mkdir()
    (tmp_path / "dest").mkdir()
    images = [b"a" * 1261568, b"b" * 1261568]
    info = {"collection": "Neo Kobe", "format": "HDM", "imageFormats": ["HDM", "D88"]}
    original = write_set(directory(tmp_path / "source", "pc98", create=True),
                         "pc98", release, info, images, {})
    copy = write_set(directory(tmp_path / "dest", "pc98", create=True),
                     "pc98", release, original["set"], images, {})
    assert copy == original
    assert copy["set"]["disks"][1]["member"].endswith(".d88")
