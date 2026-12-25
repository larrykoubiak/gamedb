import csv
from hashlib import sha1, sha256
from zipfile import ZipFile

import pytest
from libarchive import file_writer

from gamedb.catalog.computer_sets import apply_library, directory, scan
from gamedb.catalog.neo_kobe import ROOT, copy_neo_kobe, read_set


@pytest.fixture
def reviewed(tmp_path):
    archive = "Example (Studio)/Example [FD].7z"
    source = tmp_path / ROOT / archive
    source.parent.mkdir(parents=True)
    with file_writer(str(source), "7zip") as writer:
        for name, image in [("A.d88", b"data"), ("B.d88", b"boot"), ("alts/A.d88", b"alt")]:
            writer.add_file_from_memory(name, len(image), image)
    return {
        "record": "lb-99", "title": "Example", "archive": archive,
        "sha256": sha256(source.read_bytes()).hexdigest(),
        "members": "B.d88|A.d88",
        "ordered_sha1": " ".join(sha1(b).hexdigest() for b in (b"boot", b"data")),
    }


def test_pc88_archive_and_member_order_must_match(tmp_path, reviewed):
    info, images, source = read_set(tmp_path, reviewed)
    assert info == {"collection": "Neo Kobe", "format": "D88"}
    assert images == [b"boot", b"data"]
    assert source["members"] == ["B.d88", "A.d88"]
    for change in (
        {"archive": "../other.7z"}, {"sha256": "0" * 64}, {"members": "A.d88|B.d88"},
        {"members": "B.d88", "ordered_sha1": sha1(b"boot").hexdigest()},
        {"members": "B.d88|alts/A.d88"}, {"members": "B.d88|Missing.d88"},
    ):
        with pytest.raises(ValueError):
            read_set(tmp_path, reviewed | change)


def test_pc88_only_fills_unmatched_reviewed_release(tmp_path, reviewed):
    review = tmp_path / "review.csv"
    with review.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=reviewed)
        writer.writeheader()
        writer.writerow(reviewed)
    folder = directory(tmp_path, "pc88", create=True)
    release = {"key": "1" * 32, "market": "Unspecified", "titles": ["Example"]}
    game = {"title": "Example", "editions": [{"record": "lb-98"}], "releases": [release]}
    data = {"platform": "pc88", "games": [game], "summary": {"releases": 1}}
    entries = {}
    assert not copy_neo_kobe(data, tmp_path, entries, review=review)
    assert not entries
    game["editions"][0]["record"] = "lb-99"
    assert not copy_neo_kobe(data, tmp_path, entries, review=review)
    assert entries == scan(folder, "pc88")
    assert apply_library(data, entries)["sets"] == 1
    assert release["diskSets"][0]["imageLabels"] == ["B", "A"]
    archive, = folder.iterdir()
    with ZipFile(archive) as z:
        a, b, m3u = z.namelist()
        assert z.read(a) == b"boot" and z.read(b) == b"data"
        assert z.read(m3u).decode().splitlines() == [a, b]
    game["releases"] = [dict(release, key="2" * 32)]
    held = copy_neo_kobe(data, tmp_path, entries, review=review)
    assert "already linked" in held["2" * 32][0]["reason"]
    (tmp_path / ROOT / reviewed["archive"]).unlink()
    assert "2" * 32 in copy_neo_kobe(data, tmp_path, entries, review=review)
    game["releases"] = [release]
    assert not copy_neo_kobe(data, tmp_path, entries, review=review)
    assert entries == scan(folder, "pc88")
