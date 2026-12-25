from hashlib import sha1
from pathlib import Path
from zipfile import ZipFile

import pytest

from gamedb.catalog.amiga_disks import link_disks
from gamedb.catalog.computer_disks import AMIGA_FOLDERS
from gamedb.catalog.computer_publication import catalog
from gamedb.explorer.computer_disks import package


def _report(*regions, count=2):
    releases, rows = [], []
    for i, market in enumerate(regions or ["Europe"], 1):
        releases.append({"key": str(i), "region": market, "title": "Game", "publisher": "Studio",
                         "year": "1994", "aliases": [], "recordIds": ["game"], "sources": ["hall-of-light"],
                         "releaseIds": [str(i)]})
        rows.append({"id": str(i), "Country": market, "Year": "1994", "Name": "Game",
                     "Disks": str(count), "Languages": "English", "Publisher": "Studio"})
    version = {"id": "42", "chipsets": ["AGA"], "info": {}, "credits": {}, "features": {}, "releases": rows}
    return {
        "platform": "amiga", "input": {"sha256": "draft"},
        "summary": {"markets": {}, "software": 1, "regionalReleases": len(releases), "pendingPages": 0,
                    "artwork": {"pending": 0}},
        "software": [{"key": "work", "title": "Game", "names": ["Game"], "recordIds": ["game"],
                      "releases": releases}],
        "records": {"game": {"title": "Game", "holId": "40", "url": "https://amiga.abime.net/games/view/game",
                             "year": "1994", "artwork": [], "genre": {}, "versions": [version]}},
    }


def _rows(fmt, name, *members):
    source, folder = AMIGA_FOLDERS[fmt]
    members = members or (name + "." + fmt.lower(),)
    return [{"id": name, "source_collection": source, "resolved_path": f"/mnt/synology/{folder}/{name}.zip",
             "member_path": disk, "size": len(disk), "sha1_hex": sha1(disk.encode()).hexdigest(),
             "staged_file_count": len(members), "sha1_verified": True} for disk in members]


def _refs(ipf=(), adf=()):
    def signature(rows):
        return [[row["sha1_hex"], row["size"]] for row in rows]
    return {"roster": "draft", "regional": [],
            "ipf": [{"id": "amigaaga_flop/game", "release": "1", "year": "1994", "publisher": "Studio",
                     "bad": False, "disks": signature(ipf), "chipset": "AGA"}] if ipf else [],
            "variants": [{"id": "variant", "hol": "42", "languages": "en", "disks": signature(adf)}] if adf else []}


def test_complete_variant_can_share_an_unmarked_data_disk_and_zip_is_ordered(tmp_path):
    report = _report()
    data = catalog(report)
    ipf = _rows("IPF", "Game (Europe) (AGA)", "Game (Disk 1).ipf", "Game (Disk 2).ipf")
    adf = (_rows("ADF", "Game (1994)(Studio)(AGA)(Disk 1 of 2)[cr PDY]")
           + _rows("ADF", "Game (1994)(Studio)(AGA)(Disk 2 of 2)"))
    refs = _refs(ipf, adf)
    audit = link_disks(data, report, reversed(ipf + adf), refs)
    release, = data["games"][0]["releases"]
    assert release["diskFormats"] == ["ADF", "IPF"] and len(audit["matches"]) == 2
    assert release["diskChipsets"] == {"ADF": ["AGA"], "IPF": ["AGA"]}
    assert release["diskSets"][0]["variant"] == "cracked"
    assert release["preferredDiskSet"] == release["diskSets"][0]["key"]
    for row in adf + ipf:
        path = tmp_path / Path(row["resolved_path"]).relative_to("/mnt/synology")
        path.parent.mkdir(parents=True, exist_ok=True)
        with ZipFile(path, "a") as z:
            z.writestr(row["member_path"], row["member_path"].encode())
    for item in release["diskSets"]:
        meta, stream = package(tmp_path, dict(item, title="Game", market="Europe"), platform="amiga")
        with ZipFile(stream) as z:
            a, b, m3u = z.namelist()
            assert "A1200" in meta["archiveName"] and m3u.endswith("(A1200).m3u")
            assert "Disk 1" in a and "Disk 2" in b and z.read(m3u).decode().splitlines() == [a, b]
    link_disks(data, report, adf, _refs())
    assert release["diskStatus"] == "partial" and "diskSets" not in release


def test_adf_disk_coverage_counts_unique_positions_and_ignores_bad_images():
    report = _report()
    data = catalog(report)
    release = data["games"][0]["releases"][0]
    boot = _rows("ADF", "Game (1994)(Studio)(AGA)(Disk 1 of 2)(Intro)")
    other = _rows("ADF", "Game (1994)(Studio)(AGA)(Disk 1 of 2)(Intro)[a]")
    name = "Game (1994)(Studio)(AGA)(Disk 2 of 2)(Program)"
    link_disks(data, report, boot + other + _rows("ADF", name + "[v Virus]"), _refs())
    assert release["diskCoverage"] == {"format": "ADF", "total": 2, "unmatched": [2]}
    link_disks(data, report, boot + other + _rows("ADF", name + "[bootable]"), _refs())
    assert "diskCoverage" not in release and len(release["diskSets"]) == 1


def test_adf_review_requires_ordered_hashes_and_independent_release_match():
    report = _report()
    data = catalog(report)
    rows = (_rows("ADF", "Game (1994)(Studio)(AGA)(Disk 1 of 2)[cr Test]")
            + _rows("ADF", "Game (1994)(Studio)(AGA)(Disk 2 of 2)"))
    hashes = tuple(row["sha1_hex"] for row in rows)
    review = {"release": "1", "volumes": "GAME1 / GAME2", "legacy_hol": ""}
    for rejected in ({hashes[::-1]: review}, {hashes: dict(review, release="2")}, {(hashes[0], "0" * 40): review}):
        assert not link_disks(data, report, rows, _refs(), reviews=rejected)["matches"]
    assert data["games"][0]["releases"][0]["diskCoverage"]["unmatched"] == []
    audit = link_disks(data, report, reversed(rows), _refs(), reviews={hashes: review})
    assert audit["matches"][0]["volumes"] == "GAME1 / GAME2"
    refs = _refs(adf=rows)
    refs["variants"][0]["hol"] = "900"
    assert not link_disks(data, report, rows, refs, reviews={hashes: review})["matches"]
    assert link_disks(data, report, rows, refs, reviews={hashes: dict(review, legacy_hol="900")})["matches"]


def test_tosec_default_language_preserves_explicit_market_and_shared_english_editions():
    report = _report("Europe", "France", count=1)
    rows = _rows("ADF", "Game (1994)(Studio)(AGA)") + _rows("ADF", "Game (1994)(Studio)(AGA)(FR)")
    audit = link_disks(catalog(report), report, rows, _refs())
    assert [m["market"] for m in audit["matches"]] == ["France"]
    assert audit["held"][0]["reason"] == "ambiguous release"
    report["records"]["game"]["versions"][0]["releases"][1]["Languages"] = "French"
    audit = link_disks(catalog(report), report, rows, _refs())
    assert sorted(m["market"] for m in audit["matches"]) == ["Europe", "France"]


def test_references_cannot_override_conflicting_market_bad_member_or_incomplete_archive():
    report = _report("Europe", "United States")
    data = catalog(report)
    ipf = _rows("IPF", "Game (USA)", "Disk A.ipf", "Disk B.ipf")
    boot = _rows("ADF", "Game (1994)(Studio)(AGA)(Disk 1 of 2)[cr PDY]")
    backup = _rows("ADF", "Game (1994)(Studio)(AGA)(Disk 2 of 2)")
    refs = _refs(ipf, boot + backup)
    audit = link_disks(data, report, ipf + boot + backup, refs)
    assert not audit["matches"]
    assert {"market", "ambiguous release"} <= {x["reason"] for x in audit["held"]}
    refs["ipf"][0]["release"] = "2"
    assert link_disks(data, report, ipf, refs)["matches"][0]["market"] == "United States"
    refs["ipf"][0]["bad"] = True
    assert not link_disks(data, report, ipf, refs)["matches"]
    assert not link_disks(data, report, ipf[:1], refs)["matches"]
    with pytest.raises(ValueError):
        link_disks(data, report, ipf, dict(refs, roster="old"))


def test_tosec_checks_edition_metadata_country_chipset_and_variant_flags():
    report = _report("Europe", "Germany", count=1)
    data = catalog(report)
    names = ["Game (1994)(Studio)(DE)(AGA)[cr PDY]", "Game (1994)(Studio)(DE)(AGA)[b2 dump]",
             "Game (1994)(Studio)(DE)(AGA)[v Saddam]", "Game (1994)(Other)(DE)(AGA)",
             "Game (1994)(Studio)(DE)(AGA)(beta)", "Game (1994)(Studio)(DE)(AGA)[HD, CD32 rip]",
             "Game (1994)(Studio)(DE)(AGA)[demo]", "Game (1994)(Studio)(AGA)",
             "Game (1994)(Studio)(FR)(AGA)", "Game (1990)(Studio)(DE)(AGA)"]
    rows = [r for n in names for r in _rows("ADF", n)]
    rows.append(dict(rows[0], id="missing", sha1_verified=False))
    rows.append(dict(rows[0], id="wrong", resolved_path="/mnt/synology/other/Game.zip"))
    audit = link_disks(data, report, rows, _refs())
    assert [m["release"] for m in audit["matches"]] == ["2"]
    assert {"market", "bad dump", "ambiguous release", "publisher", "year", "unverified member"} <= {
        h["reason"] for h in audit["held"]}
    assert data["games"][0]["releases"][0]["diskStatus"] == "missing"


def test_identical_sps_preservation_copy_does_not_duplicate_a_no_intro_release():
    report = _report()
    data = catalog(report)
    ipf = _rows("IPF", "Game (Europe)", "A.ipf", "B.ipf")
    sps = _rows("SPS", "Game (1994)(Studio)[0420]", "A.ipf", "B.ipf", "scan.jpg")
    refs = _refs(ipf)
    result = link_disks(data, report, sps + ipf, refs)
    assert [x["format"] for x in result["matches"]] == ["IPF"]
    assert [x["format"] for x in link_disks(data, report, sps, refs)["matches"]] == ["SPS"]
    refs["ipf"] = []
    refs["regional"] = [{"id": "first", "sha1": ipf[0]["sha1_hex"], "release": "1"}]
    assert not link_disks(data, report, ipf, refs)["matches"]  # no numbered disk order
