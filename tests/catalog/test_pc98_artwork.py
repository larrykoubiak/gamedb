import csv
from hashlib import sha256

import pytest

from gamedb.catalog import computer_library, computer_sources


def artwork_reference(tmp_path, monkeypatch, record, kind, source, image):
    reference = tmp_path / "reference"
    reference.mkdir()
    monkeypatch.setattr(computer_sources, "REFERENCE", reference)
    (reference / "computer_software_lists.sha256").write_text("")
    (tmp_path / "ql.html").write_text('id="Games"')
    digest = sha256(b"reviewed").hexdigest()
    with (reference / "computer_roster_artwork.csv").open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["record", "kind", "source", "page", "image", "sha256"])
        writer.writerow([record, kind, source, "https://example.org/game", image, digest])
    return tmp_path / "art" / digest


@pytest.mark.parametrize(("source", "url"), [
    ("Tokugawa Corp", "http://fullmotionvideo.free.fr/screen/a/example.png"),
    ("Refuge", "https://refuge.tokyo/pc9801/pc98/screenshot/00123.png"),
])
def test_screenshots_must_match_the_reviewed_digest(tmp_path, monkeypatch, source, url):
    cache = artwork_reference(tmp_path, monkeypatch, "pc98:123", "title", source, url)
    monkeypatch.setattr(computer_sources, "_get", lambda _: b"changed")
    with pytest.raises(ValueError, match="differs"):
        computer_sources.sources(tmp_path, art=True)
    assert not cache.exists()
    monkeypatch.setattr(computer_sources, "_get", lambda _: b"reviewed")
    computer_sources.sources(tmp_path, art=True)
    assert cache.read_bytes() == b"reviewed"
    cache.write_bytes(b"changed")
    with pytest.raises(ValueError, match="differs"):
        computer_sources.sources(tmp_path, art=True, offline=True)


@pytest.mark.parametrize(("record", "kind", "source", "image"), [
    ("pc98:123", "box", "Tokugawa Corp", "fullmotionvideo.free.fr/screen/a/example.png"),
    ("123", "title", "Tokugawa Corp", "fullmotionvideo.free.fr/screen/a/example.png"),
    ("pc98:123", "title", "Refuge", "fullmotionvideo.free.fr/screen/a/example.png"),
    ("pc98:123", "gameplay", "Tokugawa Corp", "fullmotionvideo.free.fr/other/a/example.png"),
    ("pc98:123", "title", "Tokugawa Corp", "example.org/screen/a/example.png"),
])
def test_plain_http_only_for_the_pc98_screenshot_archive(tmp_path, monkeypatch, record, kind, source, image):
    artwork_reference(tmp_path, monkeypatch, record, kind, source, "http://" + image)
    monkeypatch.setattr(computer_sources, "_get", lambda _: pytest.fail("Unexpected request"))
    with pytest.raises(ValueError, match="Invalid artwork URL"):
        computer_sources.sources(tmp_path, art=True)


@pytest.mark.parametrize(("tag", "caption"), [("box", "Front cover"), ("box-scan", "Box scan")])
def test_box_scan_label_and_edition(tmp_path, monkeypatch, tag, caption):
    cache = artwork_reference(tmp_path, monkeypatch, "pc98:123", tag, "Refuge", "https://refuge.tokyo/example.jpg")
    cache = tmp_path / "roster" / "art" / cache.name
    cache.parent.mkdir(parents=True)
    cache.write_bytes(b"reviewed")
    monkeypatch.setattr(computer_library, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(computer_library, "store_local", lambda *_: {})
    pages = {"123": {"artwork": []}, "456": {"artwork": []}}
    hits = list(computer_library._reviewed_pictures("pc98", tmp_path / "details", pages))
    assert hits == [("123", "box")]
    assert pages["123"]["artwork"][0]["caption"] == caption + " · Refuge"
    assert not pages["456"]["artwork"]
