import gzip
from hashlib import sha1, sha256
from io import BytesIO
from unittest.mock import Mock
from zipfile import ZipFile

import pytest

from gamedb.catalog import atarimania_dumps as dumps
from gamedb.catalog.computer_local import local_matches, unique_additions
from gamedb.catalog.computer_set_builder import copy_primary, fill_missing, import_dump
from gamedb.catalog.computer_sets import (
    apply_library,
    directory,
    read_entry,
    scan,
    write_set,
)
from gamedb.explorer.computer_disks import package


def _release(key="1", market="Europe"):
    return {"key": key * 32, "market": market, "titles": ["Example / jeu"]}


def _data(platform, *releases):
    return {"platform": platform, "summary": {"releases": len(releases)}, "games": [{"releases": releases}]}


def _zip(members):
    output = BytesIO()
    with ZipFile(output, "w") as archive:
        for name, body in members:
            archive.writestr(name, body)
    return output.getvalue()


@pytest.mark.parametrize("platform,fmt", [("atarist", "STX"), ("amiga", "ADF"), ("atari8", "ATR"),
                                            ("pc98", "FDD"), ("c64", "D64")])
def test_one_verified_archive_per_release_survives_without_originals(tmp_path, platform, fmt):
    release = _release()
    folder = directory(tmp_path, platform, create=True)
    metadata = {"collection": "TOSEC", "format": fmt}
    first = write_set(folder, platform, release, metadata, [b"one", b"two"], {})
    assert write_set(folder, platform, release, metadata, [b"new"], {}) == first
    archive, = folder.iterdir()
    assert "/" not in archive.name and release["key"] in archive.name
    assert read_entry(archive, platform) == first
    data = _data(platform, release, _release("2", "France"))
    stats = apply_library(data, scan(folder, platform))
    assert stats["sets"] == stats["games"] == 1
    assert stats["releases"] == {"available": 1, "missing": 1}
    item, = release["diskSets"]
    item = dict(item, title="Example", market="Europe")
    with package(tmp_path, item, platform=platform)[1] as stream, ZipFile(stream) as z:
        a, b, m3u = z.namelist()
        assert z.read(a) == b"one" and z.read(b) == b"two"
        assert z.read(m3u).decode().splitlines() == [a, b]
    with pytest.raises(ValueError):
        package(tmp_path, dict(item, release="2" * 32), platform=platform)
    with ZipFile(archive) as source:
        members = [(n, source.read(n)) for n in source.namelist()]
        comment = source.comment
    with ZipFile(archive, "w") as z:
        for n, body in members:
            z.writestr(n, b"bad" if body == b"one" else body)
        z.comment = comment
    with pytest.raises(ValueError, match="Disk changed"):
        scan(folder, platform)
    with pytest.raises(ValueError, match="changed"):
        package(tmp_path, item, platform=platform)


def test_separate_addon_references_only_compatible_regional_base(tmp_path):
    base, addon = _release(), dict(_release("2"), addonKey="extra", titles=["Expansion"])
    data = _data("atarist", base)
    data["summary"]["releases"] += 1
    data["games"][0]["addonReleases"] = [addon]
    folder = directory(tmp_path, "atarist", create=True)
    for r in (base, addon):
        write_set(folder, "atarist", r, {"format": "ST", "collection": "TOSEC"}, [r["key"].encode()], {})
    apply_library(data, scan(folder, "atarist"))
    original = dict(base["diskSets"][0], title="Example", market="Europe")
    extra = dict(addon["diskSets"][0], title="Expansion", market="Europe")
    assert extra["base"]["set"] == original["key"]
    with package(tmp_path, extra, original)[1] as stream, ZipFile(stream) as z:
        first, second, playlist = z.namelist()
        assert z.read(first) == base["key"].encode()
        assert z.read(second) == addon["key"].encode()
        assert z.read(playlist).decode().splitlines() == [first, second]


def test_local_tosec_precedes_other_inventory_and_skips_download(tmp_path):
    release = _release()
    folder = directory(tmp_path, "atarist", create=True)
    source = tmp_path / "isos/TOSEC/Atari/ST/Games/[ST]"
    source.mkdir(parents=True)
    image = b"disk"
    (source / "Example.zip").write_bytes(_zip([("Example.st", image)]))
    release["diskSets"] = [{"collection": "No-Intro"}, {
        "format": "ST", "collection": "TOSEC", "key": "a" * 64, "disks": [{
            "archive": "Example.zip", "member": "Example.st", "sha1": sha1(image).hexdigest(), "size": len(image)
        }],
    }]
    entry = copy_primary(tmp_path, folder, "atarist", release)
    assert entry["set"]["collection"] == "TOSEC"
    client = Mock()
    assert fill_missing(_data("atarist", release), {"software": []}, tmp_path,
                        {release["key"]: entry}, client) == {}
    client.read.assert_not_called()


def test_no_cross_category_side_pairs_or_wrong_publisher():
    raw = {"platform": "atari8", "software": [{"names": ["Example"],
           "releases": [{"key": "1", "region": "United States", "recordIds": ["42"], "title": "Example"}]}],
           "records": {"42": {"record": "42", "hardware": ["Disk"], "title": "Example", "publisher": "Studio",
                              "fields": {}, "year": "1986"}}}

    def row(side, group="Games", publisher="Studio"):
        name = f"Example (1986)({publisher})(US)(Side {side})"
        return (f"/mnt/synology/isos/TOSEC/Atari/8bit/{group}/[ATR]/{name}.zip", 1,
                name + ".atr", sha1(name.encode()).hexdigest(), 200)

    assert not local_matches(raw, [row("A"), row("B", "Educational")])
    assert not local_matches(raw, [row("A"), row("B", publisher="Other")])
    matched = local_matches(raw, [row("B"), row("A")])
    assert [d["member"][-6] for d in matched["1"][1]["members"]] == ["A", "B"]


def _c64(*markets, publisher="Datasoft, Inc., IntelliCreations, Inc.", language="English", disks=1):
    records = {m: {"record": m, "hardware": ["Disk"], "title": "Example", "publisher": publisher,
                   "fields": {"Language": [language], "Disks": [str(disks)]}, "year": "1986"} for m in markets}
    releases = [{"key": m, "region": m, "workKey": "game", "recordIds": [m], "title": "Example"} for m in markets]
    return {"platform": "c64", "software": [{"names": ["Example"], "releases": releases}], "records": records}


def _c64_row(tags="", publisher="Datasoft", year="1986"):
    name = f"Example ({year})({publisher}){tags}"
    return (f"/mnt/synology/isos/TOSEC/Commodore/C64/Games/[D64]/{name}.zip", 1,
            name + ".d64", sha1(name.encode()).hexdigest(), 200)


def test_c64_matches_each_credit_but_still_checks_the_edition():
    raw = _c64("United States", language="Game: English, Manual: German")
    for publisher in ("Datasoft", "IntelliCreations"):
        assert local_matches(raw, [_c64_row("(en)", publisher)])
    for row in (_c64_row("(de)"), _c64_row("(GB)"), _c64_row("(M3)"),
                _c64_row(publisher="Inc."), _c64_row(publisher="Data"), _c64_row("[tr de]")):
        assert not local_matches(raw, [row])
    raw = _c64("Germany", publisher="Strategic Simulations, Inc.", language="German/English")
    assert local_matches(raw, [_c64_row("(de)", "SSI")])
    raw["records"]["Germany"]["fields"]["Video"] = ["PAL"]
    assert not local_matches(raw, [_c64_row("(NTSC)", "SSI")])


def test_c64_prefers_matching_year_but_permits_otherwise_identified_reissues():
    raw = _c64("Europe")
    one, two = _c64_row(year="1987"), _c64_row(year="1984")
    _, source = local_matches(raw, [two, one])["Europe"]
    assert source["dateReview"] == {"catalog": "1986", "archive": "1987"}
    assert source["members"][0]["member"] == one[2]
    exact = _c64_row("[cr Team]")
    _, source = local_matches(raw, [two, exact, one])["Europe"]
    assert source["members"][0]["member"] == exact[2]
    assert "dateReview" not in source
    raw = _c64("Europe", "United States")
    raw["records"]["United States"]["year"] = "1987"
    assert list(local_matches(raw, [one])) == ["United States"]
    raw["software"][0]["releases"][1]["workKey"] = "different"
    assert not local_matches(raw, [two])
    assert not local_matches(raw, [_c64_row("(de)", year="1985")])
    assert not local_matches(raw, [_c64_row(publisher="Other", year="1985")])


def test_c64_default_requires_one_work_and_an_english_european_edition():
    raw = _c64("United States", "Europe")
    assert list(local_matches(raw, [_c64_row()])) == ["Europe"]
    assert list(local_matches(raw, [_c64_row("(US)")])) == ["United States"]
    raw["records"]["Europe"]["fields"]["Language"] = ["German"]
    assert not local_matches(raw, [_c64_row()])
    assert list(local_matches(raw, [_c64_row("(de)")])) == ["Europe"]
    raw["records"]["Europe"]["fields"]["Language"] = ["English"]
    raw["software"][0]["releases"][0]["workKey"] = "other"
    assert not local_matches(raw, [_c64_row()])
    assert not local_matches(_c64("Australia", "United States"), [_c64_row()])


def test_c64_prefers_uk_only_after_europe_and_preserves_explicit_market():
    raw = _c64("United Kingdom", "United States")
    _, source = local_matches(raw, [_c64_row()])["United Kingdom"]
    assert source["marketBasis"] == "English United Kingdom default"
    matched = local_matches(raw, [_c64_row(), _c64_row("(GB)[cr Team]"), _c64_row("(US)")])
    assert set(matched) == {"United Kingdom", "United States"}
    assert all("marketBasis" not in source for _, source in matched.values())
    assert not local_matches(_c64("United Kingdom", "United States", language="German"), [_c64_row()])
    assert not local_matches(_c64("United Kingdom", "United States", language="German"), [_c64_row("(de)")])
    raw = _c64("United Kingdom", "United States", "Europe")
    assert list(local_matches(raw, [_c64_row()])) == ["Europe"]


def test_c64_work_aliases_are_shared_but_region_specific_names_are_not():
    raw = _c64("Europe", "United States")
    game = raw["software"][0]
    game["names"] = ["Example", "The Sample", "US Title"]
    game["releases"][1]["title"] = raw["records"]["United States"]["title"] = "US Title"

    def row(title):
        return tuple(v.replace("Example", title) if isinstance(v, str) else v for v in _c64_row())

    assert list(local_matches(raw, [row("Sample")])) == ["Europe"]
    assert list(local_matches(raw, [row("US Title")])) == ["United States"]
    assert not local_matches(raw, [row("Example 2")])


def test_c64_multidisk_sides_need_a_complete_consistent_set():
    raw = _c64("Europe", disks=2)
    rows = [_c64_row(f"(Disk {n} of 2 Side {side})[cr Group]") for n in (1, 2) for side in "AB"]
    info, source = local_matches(raw, reversed(rows))["Europe"]
    assert info["variant"] == "cracked"
    assert [m["member"] for m in source["members"]] == [row[2] for row in rows]
    assert not local_matches(raw, rows[:-1])
    assert not local_matches(raw, rows + rows[:1])
    assert not local_matches(raw, rows[:-1] + [_c64_row("(Disk 2 of 2 Side B)[cr Other]")])
    assert not local_matches(raw, rows[:-1] + [(*rows[-1][:3], rows[0][3], 200)])
    assert not local_matches(_c64("Europe", disks=4), rows)


def test_c64_reviewed_loader_order_requires_every_image(monkeypatch):
    from gamedb.catalog import c64

    raw = _c64("Europe")
    a, b = [_c64_row(f"(Side {s})") for s in "AB"]
    monkeypatch.setitem(c64.SIDE_ORDER, (a[3], b[3]), (2, 1))
    _, reviewed = local_matches(raw, [a, b])["Europe"]
    assert [m["sha1"] for m in reviewed["members"]] == [b[3], a[3]]
    _, other = local_matches(raw, [a, (*b[:3], "1" * 40, 200)])["Europe"]
    assert other["members"][0]["sha1"] == a[3]
    assert "orderBasis" not in other


def test_c64_rebuild_cannot_reuse_a_disk_set_across_regions():
    matches = local_matches(_c64("Europe"), [_c64_row()])
    entry = {"set": {"disks": matches["Europe"][1]["members"]}}
    assert unique_additions(matches, {}) == matches
    assert not unique_additions(matches, {"United States": entry})
    assert not unique_additions({**matches, "United States": matches["Europe"]}, {})


class _Ranges:
    def __init__(self, content):
        self.body = content
        self.bytes = 0

    def read(self, path, byte_range):
        assert path == "/st/dumps/example.zip"
        first, last = byte_range.split("-")
        start = int(first) if first else max(0, len(self.body) - int(last))
        chunk = self.body[start:int(last) + 1] if first else self.body[start:]
        self.bytes += len(chunk)
        return start, len(self.body), chunk


def test_remote_release_uses_only_cached_edition_and_extracts_no_flux_files(tmp_path):
    url = "https://www.atarimania.com/st/dumps/example.zip"
    html = f'<a href="{url}" target="_blank"><svg><path/></svg>Download</a>'.encode()
    file = dumps.page_path(tmp_path, "atarist", "123")
    file.parent.mkdir(parents=True)
    file.write_bytes(gzip.compress(html))
    release = _release()
    directory(tmp_path, "atarist", create=True)
    page = {"record": "123", "sha256": sha256(html).hexdigest(), "url": "https://www.atarimania.com/games/example-123",
            "fields": {"Number of Disks": ["2 / Single Sided"]}}
    report = {"software": [{"releases": [{"key": release["key"], "recordIds": ["123"]}]}], "records": {"123": page}}
    content = _zip([("Example (Disk 2 of 2).ST", b"b" * 368640), ("flux/track00.1.raw", b"z" * 2000000),
                    ("Example (Disk 1 of 2).ST", b"a" * 368640)])
    client = _Ranges(content)
    entries = {}
    assert fill_missing(_data("atarist", release), report, tmp_path, entries, client, cache=tmp_path) == {}
    entry, = entries.values()
    assert entry["source"]["record"] == "123"
    assert entry["set"]["disks"][0]["sha1"] == sha1(b"a" * 368640).hexdigest()
    assert client.bytes < len(content) // 2
    file.write_bytes(gzip.compress(b"different"))
    with pytest.raises(ValueError, match="changed"):
        dumps.download_url("atarist", page, tmp_path)


@pytest.mark.parametrize("url", ["http://www.atarimania.com/st/dumps/test.zip",
                                 "https://www.atarimania.com/8bit/dumps/test.zip",
                                 "https://www.atarimania.com/st/dumps/..%2ftest.zip",
                                 "https://other.invalid/st/dumps/test.zip"])
def test_atari_download_allowlist(url):
    with pytest.raises(ValueError):
        dumps.download_path("atarist", url)


def test_repacked_and_incomplete_images():
    record = {"fields": {"Number of Disks": ["2 / Single Sided"]}}
    a = bytes(range(256)) * 1440
    with pytest.raises(ValueError, match="count"):
        dumps.order_images("atarist", record, [("Example.st", a)])
    double = a + a
    assert dumps.order_images("atarist", record, [("Example.st", double)])[1] == ["single-disk repack"]
    with pytest.raises(ValueError, match="numbered"):
        dumps.order_images("atarist", record, [("Example (Disk 1 of 2).st", double)])
    record["fields"]["Number of Disks"] = ["2 / Double Sided"]
    with pytest.raises(ValueError, match="count"):
        dumps.order_images("atarist", record, [("Example.st", double)])
    with pytest.raises(ValueError, match="duplicate"):
        dumps.order_images("atarist", record, [("Disk 1.st", a), ("Disk 2.st", a)])


def test_disk_names_with_unlabelled_first_image():
    record = {"fields": {"Number of Disks": ["2 / Single Sided"]}}
    a, b = b"a" * 368640, b"b" * 368640
    pair = [("Title 2.st", a), ("Title 2 (B).st", b)]
    assert dumps.order_images("atarist", record, pair[::-1])[2] == pair
    pair = [("Title (2 disks) Disc-a.st", a), ("Title (2 disks) Disc-b.st", b)]
    assert dumps.order_images("atarist", record, pair[::-1])[2] == pair
    with pytest.raises(ValueError):
        dumps.order_images("atarist", record, [("Other.st", a), ("Title (B).st", b)])
    with pytest.raises(ValueError):
        dumps.order_images("atarist", record, [("Title.st", a), ("Title (C).st", b)])


def test_separate_disk_sides_need_a_complete_sequence():
    images = [(f"Game _ {label}.atr", b"\x96\x02\x01" + bytes(28) + bytes([i]))
              for i, label in enumerate(["1 _ side A", "1 _ side B", "2 _ side A", "2 _ side B", "3"])]
    assert dumps.order_images("atari8", {}, images[::-1])[2] == images
    with pytest.raises(ValueError, match="Incomplete disk sides"):
        dumps.order_images("atari8", {}, images[1:])
    with pytest.raises(ValueError, match="Missing numbered"):
        dumps.order_images("atari8", {}, images[2:])


def test_compatible_mixed_formats_keep_extensions_and_order(tmp_path):
    pair = [("Game _ side A.atx", b"AT8X" + bytes(32)), ("Game _ side B.atr", b"\x96\x02\x01" + bytes(29))]
    client = _Ranges(_zip(pair[::-1]))
    client.read = Mock(return_value=(0, len(client.body), client.body))
    url = "https://www.atarimania.com/8bit/dumps/example.zip"
    images = dumps.read_images(client, "atari8", url)
    record = {"record": "123", "url": "https://www.atarimania.com/games/example-123", "fields": {}}
    folder = directory(tmp_path, "atari8", create=True)
    release = _release()
    entry = import_dump(folder, "atari8", release, record, url, images)
    assert entry == scan(folder, "atari8")[release["key"]]
    apply_library(_data("atari8", release), {release["key"]: entry})
    assert release["diskFormats"] == ["ATX", "ATR"]
    item = dict(release["diskSets"][0], title="Game", market="Europe")
    with package(tmp_path, item, platform="atari8")[1] as stream, ZipFile(stream) as z:
        a, b, m3u = z.namelist()
        assert a.endswith(".atx") and b.endswith(".atr")
        assert z.read(a) == pair[0][1] and z.read(b) == pair[1][1]
        assert z.read(m3u).decode().splitlines() == [a, b]
    with pytest.raises(ValueError, match="Missing second side"):
        dumps.order_images("atari8", record, pair[:1])


def test_protected_first_disk_with_unprotected_second_disk():
    record = {"fields": {"Number of Disks": ["2 / Single Sided"]}}
    url = "https://www.atarimania.com/st/dumps/example.zip"
    pair = [("Example1.stx", b"first"), ("Example2.msa", b"second")]
    assert dumps.read_images(_Ranges(_zip(pair)), "atarist", url, record=record) == pair
    pair = [("Example.st", b"x" * 368640), ("Example (Utility Disk).st", b"b" * 368640)]
    assert dumps.order_images("atarist", record, pair[::-1])[2] == pair


def test_reviewed_selection_requires_every_hash_and_the_same_edition(monkeypatch):
    assert dumps._orders()
    files = [("Game.st", b"a" * 368640), ("Game alt.st", b"b" * 368640)]
    hashes = [sha1(data).hexdigest() for _, data in files]
    monkeypatch.setattr(dumps, "_orders", lambda: {("atarist", "42"): (set(hashes), hashes[:1], "Standard")})
    record = {"record": "42", "fields": {"Number of Disks": ["1 / Single Sided"]}}
    assert dumps.order_images("atarist", record, files[::-1])[2] == files[:1]
    with pytest.raises(ValueError, match="changed"):
        dumps.order_images("atarist", record, files[:1])
    with pytest.raises(ValueError, match="count"):
        dumps.order_images("atarist", dict(record, record="43"), files)


def test_nested_release_archives_keep_only_images():
    url = "https://www.atarimania.com/st/dumps/example.zip"
    disks = [("Title (B).st", b"b" * 368640), ("Title.st", b"a" * 368640)]
    archive = _zip([(str(i) + ".zip", _zip([disk, ("readme.txt", b"info")])) for i, disk in enumerate(disks)])
    images = dumps.read_images(_Ranges(archive), "atarist", url)
    record = {"fields": {"Number of Disks": ["2 / Single Sided"]}}
    assert dumps.order_images("atarist", record, images)[2] == disks[::-1]
