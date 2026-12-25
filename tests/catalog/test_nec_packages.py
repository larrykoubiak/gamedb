import csv
from copy import deepcopy

import pytest

from gamedb.catalog.computer_releases import Roster
from gamedb.catalog.nec_packages import GUIDES, PACKAGES, add_commercial, add_packages


def review(tmp_path, *rows):
    data = tmp_path / "packages.csv"
    with data.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    return data


@pytest.fixture
def package():
    with PACKAGES.open(encoding="utf-8") as stream:
        return next(r for r in csv.DictReader(stream) if r["platform"] == "pc6001" and r["anchor"] == "gps-" + r["gacn"])


def test_commercial_editions_share_one_work_and_market(tmp_path, package):
    report = Roster("pc6001").report()
    second = dict(package, gacn="8811999999991", price="", version="New box")
    held = dict(package, gacn="8811999999992", anchor="", hold="Periodical")
    add_packages(report, review(tmp_path, package, second, held))
    game, = report["software"]
    release, = game["releases"]
    assert release["region"] == "Japan"
    assert len(release["recordIds"]) == report["summary"]["gpsPackages"] == 2
    assert report["summary"]["review"] == 1
    assert report["records"][package["anchor"]]["fields"]["GACN"] == [package["gacn"]]
    assert report["records"][package["anchor"]]["artwork"] == []
    with pytest.raises(ValueError, match="Repeated"):
        add_packages(report, review(tmp_path, package))


def test_unpriced_or_unanchored_records_cannot_create_games(tmp_path, package):
    with pytest.raises(ValueError, match="commercial"):
        add_packages(Roster("pc6001").report(), review(tmp_path, dict(package, price="")))
    with pytest.raises(ValueError, match="association"):
        add_packages(Roster("pc6001").report(), review(tmp_path, dict(package, anchor="missing")))


def test_supporting_package_preserves_original_release(tmp_path, package):
    roster = Roster("pc6001")
    original = {"record": "pc6001_cart/abc", "title": package["display"], "year": "1982", "markets": ["Unspecified"]}
    game = roster.add("abc", package["display"], [], [original])
    releases = deepcopy(game["releases"])
    report = roster.report()
    add_packages(report, review(tmp_path, dict(package, anchor=game["key"])))
    assert report["software"] == [game] and game["releases"] == releases
    assert game["recordIds"] == [original["record"], package["anchor"]]


def test_real_reviewed_package_rosters_are_linked_to_preserved_keys():
    with PACKAGES.open(encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    for p in ("pc6001", "pc8001", "pc88", "pc98"):
        report = Roster(p).report()
        existing = {r["anchor"]: r["display"] for r in rows if r["platform"] == p and not r["hold"]
                    and not r["anchor"].startswith("gps-")}
        report["software"] = [{"key": k, "title": name, "recordIds": [], "names": [], "releases": []}
                              for k, name in existing.items()]
        add_packages(report)
        assert report["summary"]["gpsPackages"] == sum(1 for r in rows if r["platform"] == p and not r["hold"])
        assert report["summary"]["regionalReleases"] == {"pc6001": 202, "pc8001": 232}.get(p, 0)


@pytest.mark.parametrize(("platform", "new"), [("pc6001", 14), ("pc8001", 16)])
def test_guide_records_attach_to_reviewed_games_and_add_only_new_works(platform, new):
    with GUIDES.open(encoding="utf-8") as stream:
        rows = [r for r in csv.DictReader(stream) if r["platform"] == platform]
    report = Roster(platform).report()
    existing = {r["anchor"]: r["display"] for r in rows if r["anchor"] != r["record"]}
    report["software"] = [{"key": k, "title": name, "recordIds": [], "names": [], "releases": []}
                          for k, name in existing.items()]
    add_commercial(report)
    assert len(report["records"]) == len(rows) == report["summary"]["guideEditions"]
    assert report["summary"]["markets"] == {"Japan": new}
    assert len(report["software"]) == len(existing) + new


def test_guide_cannot_create_games_from_unpriced_listings_or_untrusted_pages(tmp_path):
    with GUIDES.open(encoding="utf-8") as stream:
        row = next(r for r in csv.DictReader(stream) if r["platform"] == "pc6001" and r["anchor"] == r["record"])
    for changed in [dict(row, price=""), dict(row, price="0"), dict(row, model="PC-6601"),
                    dict(row, url="https://invalid.example/"), dict(row, anchor="missing")]:
        with pytest.raises(ValueError):
            add_commercial(Roster("pc6001").report(), review(tmp_path, changed))


def test_pc98_scan_requires_exact_archive_member_and_digest(tmp_path, monkeypatch):
    from hashlib import sha256
    from zipfile import ZipFile

    from gamedb.catalog import computer_local
    from gamedb.catalog.computer_sources import _local_scan

    monkeypatch.setattr(computer_local, "BASE", tmp_path)
    path = "isos/Scene/NEC PC-98/Publisher/Title/Title [extras].zip"
    archive = tmp_path / path
    archive.parent.mkdir(parents=True)
    with ZipFile(archive, "w") as stream:
        stream.writestr("Title (package front).jpg", b"scan")
        stream.writestr("Title (package rear).jpg", b"back")
    row = {"record": "pc98:42", "image": path, "page": "Title (package front).jpg",
           "sha256": sha256(b"scan").hexdigest()}
    cache = tmp_path / "cache"
    with pytest.raises(ValueError, match="Changed"):
        _local_scan(cache, {**row, "page": "Title (package rear).jpg"})
    with pytest.raises(ValueError, match="path"):
        _local_scan(cache, {**row, "image": path.replace("Publisher", "..")})
    with pytest.raises(ValueError, match="path"):
        _local_scan(cache, {**row, "page": "../scan.jpg"})
    _local_scan(cache, row)
    assert cache.read_bytes() == b"scan"
    cache.write_bytes(b"edited")
    with pytest.raises(ValueError, match="changed"):
        _local_scan(cache, row)
