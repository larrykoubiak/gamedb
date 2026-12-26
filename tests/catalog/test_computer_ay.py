from struct import pack_into

import pytest

from gamedb.catalog.computer_ay import add_ay_music, ay_tags
from gamedb.catalog.computer_library import assemble_collection
from gamedb.catalog.computer_publication import SOURCES, catalog


def ay_header():
    # A two-song header with relative pointers, a backwards reference and no music data.
    data = bytearray(80)
    data[:8] = b"ZXAYEMUL"
    pack_into(">hxxBBh", data, 12, 8, 1, 1, 22)
    data[20:35] = b"Artist\0One\0Two\0"
    pack_into(">hhhh", data, 40, 27 - 40, 50 - 42, 31 - 44, 64 - 46)
    pack_into(">H", data, 54, 100)
    return bytes(data)


def test_second_song_default_and_bad_ay_pointers():
    header = ay_header()
    assert ay_tags(header) == {
        "artist": "Artist", "subsongs": 2, "defaultSubsong": 2,
        "subsongTitles": ["One", "Two"], "subsongDurationsMs": [2000, None],
    }
    assert not ay_tags(b"")
    assert not ay_tags(header[:47])
    assert not ay_tags(header[:69])
    assert not ay_tags(header[:18] + b"\xff\x00" + header[20:])


def roster(platform):
    return {
        "platform": platform,
        "summary": {"markets": {}, "software": 1, "regionalReleases": 0, "pendingPages": 0},
        "software": [{"key": "1" * 32, "title": "Zynaps", "names": ["Zynaps"], "releases": [], "recordIds": ["1"]}],
        "records": {"1": {"title": "Zynaps", "url": SOURCES[platform]["url"], "fields": {}, "artwork": []}},
    }


def test_computer_media_uses_only_reviewed_machine_specific_tracks(tmp_path):
    (tmp_path / "computer-box.json").write_text("{}")
    root = tmp_path / "music"
    for folder in ("ProjectAY/CPC/Games", "ProjectAY/Spectrum/Games", "ProjectAY/Spectrum/Demos", "CPC-ym", "ST-ym"):
        (root / folder).mkdir(parents=True)
    (root / "ProjectAY/CPC/Games/Zynaps.ay").write_bytes(ay_header())
    (root / "ProjectAY/CPC/Games/Xenon.ay").write_bytes(b"game absent from this roster")
    (root / "ProjectAY/Spectrum/Games/Zynaps.AY").write_bytes(ay_header())
    (root / "ProjectAY/Spectrum/Demos/Zynaps.AY").write_bytes(b"demo")
    (root / "CPC-ym/Zynaps (1987)(Dave Rogers - Hewson).ym").write_bytes(b"YM5!LeOnArD!")
    (root / "CPC-ym/Zynaps v2 (19xx)(-).ym").write_bytes(b"\x1c\x00-lh5-")
    (root / "CPC-ym/Zynaps.ym").write_bytes(b"unreviewed")
    (root / "ST-ym/Zynaps.ym").write_bytes(b"another platform")
    cache = tmp_path / "details"
    assert catalog(assemble_collection(roster("cpc"), cache))["summary"]["gamesWithMusic"] == 0
    cpc = catalog(assemble_collection(roster("cpc"), cache, root))
    assert cpc["summary"]["gamesWithMusic"] == cpc["summary"]["gamesWithMultipleSubtunes"] == 1
    game, = cpc["games"]
    assert game["musicFormats"] == ["ay", "ym"]
    assert game["credits"] == ["Artist", "Dave Rogers"]
    albums = game["soundtrackLinks"]
    assert len({a["key"] for a in albums}) == 3
    ay, first, second = [a["assets"][0] for a in albums]
    assert ay["subsongTitles"] == ["One", "Two"]
    assert ay["defaultSubsong"] == 2 and ay["subsongDurationsMs"] == [2000, None]
    assert first["title"] == "Zynaps" and second["title"] == "Version 2"
    for track in (ay, first, second):
        assert track["url"].startswith("/related-media/vgm/")
        assert not {"source_path", "playbackUrl", "subsongUrls"} & track.keys()

    spectrum, = catalog(assemble_collection(roster("spectrum"), cache, root))["games"]
    assert spectrum["musicFormats"] == ["ay"]
    album, = spectrum["soundtrackLinks"]
    assert album["assets"][0]["url"] != ay["url"]


def test_reject_ambiguous_link_or_broken_ay_file(tmp_path):
    doc = roster("cpc")
    doc["software"].append(dict(doc["software"][0], key="2" * 32))
    with pytest.raises(ValueError, match="Ambiguous"):
        add_ay_music(doc, tmp_path)
    path = tmp_path / "ProjectAY/CPC/Games/Zynaps.ay"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"ZXAYEMUL")
    with pytest.raises(ValueError, match="Invalid ProjectAY"):
        add_ay_music(roster("cpc"), tmp_path)
