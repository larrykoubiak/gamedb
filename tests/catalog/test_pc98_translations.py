import csv
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile

import pytest

from gamedb.catalog import pc98_translations as translations
from gamedb.catalog.computer_releases import BoxTitles
from gamedb.catalog.pc98 import pc98_roster


def fixture(tmp_path, names, records="123", folder="AI"):
    path = Path(folder, "Example [T-En by Example].zip")
    source = tmp_path / translations.SOURCE / path
    source.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(source, "w") as archive:
        for name in names:
            archive.writestr(name, name.encode())
    digest = sha256(source.read_bytes()).hexdigest()
    ref = tmp_path / "review.csv"
    with ref.open("w") as f:
        writer = csv.writer(f)
        writer.writerow(["records", "title", "credits", "version", "notes", "source", "sha256"])
        writer.writerow([records, "Example", "Test", "1.0", "Test notes", path, digest])
    return source, ref


def test_pretranslated_bundle_keeps_originals_and_targets_japan(tmp_path):
    source, ref = fixture(tmp_path, ["Episode 1.hdi", "Episode 2.hdi", "readme.txt"], "123 456")
    catalog = {"platform": "pc98", "summary": {"diskImages": {"sets": 1}}, "games": [
        {"editions": [{"record": "123"}], "releases": [
            {"key": "a", "market": "Japan", "diskSets": [{"format": "FDI"}], "preferredDiskSet": "keep"},
            {"key": "b", "market": "USA"}]},
        {"editions": [{"record": "456"}], "releases": [{"key": "c", "market": "Japan"}]},
    ]}
    list(translations.inventory(tmp_path, reference=ref, install=True))
    for _ in range(2):
        translations.apply_translations(catalog, tmp_path, reference=ref)
    assert catalog["summary"] == {"diskImages": {"sets": 1}, "translations": {
        "releases": 2, "archives": 1, "kinds": {"AI translation": 1}}}
    jp, us = catalog["games"][0]["releases"]
    assert jp["preferredDiskSet"] == "keep" and jp["diskSets"] == [{"format": "FDI"}]
    assert "hasTranslations" not in us
    other, = catalog["games"][1]["releases"]
    assert "diskSets" not in other and other["hasTranslations"]
    item, = jp["translations"]
    assert item["readme"] and not item["playlist"] and jp["translationTitles"] == ["Example"]
    assert item["kind"] == "AI translation" and other["translations"] == [item]
    metadata, stream = translations.package(tmp_path, item)
    assert metadata["archiveSize"] == source.stat().st_size
    assert stream.getvalue() == source.read_bytes()
    catalog["games"].pop()
    with pytest.raises(ValueError, match="target"):
        translations.apply_translations(catalog, tmp_path, reference=ref)


def test_disks_reordered_without_losing_documentation(tmp_path):
    disks = [f"Game (Disk {n} of 3).hdm" for n in range(1, 4)]
    _, ref = fixture(tmp_path, [disks[2], "Notes.txt", *disks[:2]], folder="Incomplete")
    (_, item), = translations.inventory(tmp_path, reference=ref, install=True)
    assert item["kind"] == "Incomplete"
    metadata, stream = translations.package(tmp_path, item)
    assert metadata["archiveSize"] == len(stream.getvalue())
    with ZipFile(stream) as archive:
        assert archive.read(archive.namelist()[-1]).decode().splitlines() == disks
        assert archive.read("Notes.txt") == b"Notes.txt"
    target = translations.library(tmp_path) / item["filename"]
    target.write_bytes(b"changed")
    for action in (lambda: translations.package(tmp_path, item),
                   lambda: list(translations.inventory(tmp_path, reference=ref, install=True))):
        with pytest.raises(ValueError, match="Changed"):
            action()
    assert target.read_bytes() == b"changed"


@pytest.mark.parametrize("names", [
    ["boot.fdi", "game.hdi"], ["game.hdi", "game.ccd", "game.img", "game.sub"],
])
def test_mixed_media_is_never_a_swap_playlist(tmp_path, names):
    _, ref = fixture(tmp_path, names)
    (_, item), = translations.inventory(tmp_path, reference=ref, install=True)
    assert not item["playlist"]


@pytest.mark.parametrize("names", [
    ["../game.hdi"], ["foo/game.hdi"], ["game.hdi", "extra.exe"], ["Game.hdi", "game.HDI"],
    ["game.ccd", "game.img"], ["readme.txt"], ["a (Disk 1).hdm", "a (Disk 3).hdm"],
])
def test_unsafe_or_incomplete_packages_are_never_installed(tmp_path, names):
    _, ref = fixture(tmp_path, names)
    with pytest.raises(ValueError):
        list(translations.inventory(tmp_path, reference=ref, install=True))
    assert not list(translations.library(tmp_path).iterdir())


def test_review_does_not_remove_price_or_title_checks():
    record = {"id": "25820", "title": "メックウォーリアー", "pub": "ビクター音楽産業", "price": 9800,
              "date": "1992-04-30", "kind": "Unclassified", "genre": "", "folders": [], "latin": "", "kana": ""}
    survey = {"gsdb": {"25820": record}, "mame": {}, "neoKobe": {}}
    boxes = BoxTitles({}, "pc98")
    assert pc98_roster(survey, boxes)["software"][0]["title"] == "MechWarrior"
    record["price"] = None
    assert not pc98_roster(survey, boxes)["software"]
    record["title"] = "Another game"
    with pytest.raises(ValueError, match="reviewed GSDB"):
        pc98_roster(survey, boxes)
