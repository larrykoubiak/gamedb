"""Freeze the Amiga roster's floppy references for offline publication."""

import argparse
import gzip
import json
from hashlib import sha256
from pathlib import Path
from xml.etree import ElementTree

from gamedb.rdb.reader import RdbReader

from . import hall_of_light as hol
from .computers import AMIGA_RDB, AMIGA_SOURCES, SOURCE_DIRECTORY
from .retail import write_report


def _check(content, digest, name):
    if sha256(content).hexdigest() != digest:
        raise ValueError(f"{name} differs from the Amiga roster's snapshot")
    return content


def _variants(records):
    """OpenRetro supplies membership, including sets with a crack on the boot disk only."""
    for uuid, variant in records.items():
        parent = records.get(variant.get("parent_uuid"), {})
        if (variant.get("platform") != "Amiga" or parent.get("platform") != "Amiga"
                or parent.get("publish") != "1" or variant.get("publish") == "0"
                or hol.OTHER_FORMATS.search(variant.get("variant_name", ""))
                or not variant.get("file_list")):
            continue
        match = hol.LEGACY_ID.fullmatch(parent.get("hol_url", ""))
        files = json.loads(variant["file_list"])
        if not match or not hol.disk_set(files) or not all(f["name"].lower().endswith(".adf") for f in files):
            continue
        yield {"id": uuid, "hol": match[1], "languages": variant.get("languages", ""),
               "disks": [[d["sha1"].lower(), int(d["size"])] for d in files]}


def references(roster_path, directory=SOURCE_DIRECTORY, rdb=AMIGA_RDB):
    content = roster_path.read_bytes()
    roster = json.loads(content)
    if roster["platform"] != "amiga":
        raise ValueError("Expected the Amiga regional draft")
    sources = {s["id"]: s for s in roster["sources"]}
    editions = {(e["source"], e["record"]): row["key"] for row in roster["software"] for e in row["editions"]}
    ipf, regional, variants = [], [], []
    for name, chipset in AMIGA_SOURCES:
        xml = _check((directory / f"{name}.xml").read_bytes(), sources[name]["sha256"], name)
        for record in ElementTree.fromstring(xml).findall("software"):
            tag = name, record.get("name")
            disks = [item.attrib for item in record.findall("part/dataarea/rom")]
            if not hol.disk_set(disks):
                continue
            # Keep excluded and flagged signatures to prevent a filename fallback.
            ipf.append({"id": "/".join(tag), "release": editions.get(tag), "chipset": chipset,
                        "publisher": record.findtext("publisher", ""), "year": record.findtext("year", ""),
                        "bad": any(d.get("status", "good") != "good" for d in disks),
                        "disks": [[d["sha1"].lower(), int(d["size"])] for d in disks]})
    if source := sources.get("libretro-amiga"):
        _check(rdb.read_bytes(), source["sha256"], source["id"])
        for n, row in enumerate(RdbReader(rdb).records(), 1):
            if key := editions.get((source["id"], str(n))):
                # The roster uses a first-disk record to establish a market only.
                regional.append({"id": f'libretro-amiga/{n}', "release": key, "sha1": row["sha1"].hex()})
    if source := sources.get("openretro-amiga"):
        with gzip.open(directory / "openretro-amiga.json.gz", "rb") as stream:
            snapshot = _check(stream.read(), source["sha256Uncompressed"], source["id"])
        variants = list(_variants(json.loads(snapshot)))
    return {"roster": sha256(content).hexdigest(), "ipf": ipf, "regional": regional, "variants": variants}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports", type=Path)
    parser.add_argument("--sources", type=Path, default=SOURCE_DIRECTORY)
    parser.add_argument("--rdb", type=Path, default=AMIGA_RDB)
    args = parser.parse_args()
    result = references(args.reports / "amiga.json", args.sources, args.rdb)
    write_report(args.reports / "amiga-disk-sources.json", result)
    print({k: len(v) for k, v in result.items() if k != "roster"})


if __name__ == "__main__":
    main()
