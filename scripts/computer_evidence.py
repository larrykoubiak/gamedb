"""Refresh the private Atari 8-bit listing, C64 original media or C64Music index."""

import argparse
import gzip
import json
import time
from pathlib import Path
from zipfile import ZipFile

from sqlalchemy import text

from gamedb.catalog import atarimania
from gamedb.catalog.computer_cache import PAGE_LIMIT, Paused, _atarimania, save_bytes
from gamedb.catalog.computers import SOURCE_DIRECTORY
from gamedb.catalog.retail import write_report
from gamedb.config import PROJECT_ROOT
from gamedb.database import create_database_engine
from gamedb.rdb.reader import RdbReader


def atari_listings(directory):
    machine = atarimania.MACHINES["atari8"]
    with _atarimania() as get:
        for license_id in atarimania.LICENSES:
            page = 1
            while True:
                file = directory / f"license-{license_id}-page-{page}.html"
                if not file.exists():
                    url = f"{atarimania.SITE}/machines/{machine}?license={license_id}&per={atarimania.PAGE_SIZE}"
                    if page > 1:
                        url += f"&page={page}"
                    time.sleep(1)
                    status, mime, body = get(url, PAGE_LIMIT)
                    if status != 200 or not mime.startswith("text/html") or b"anubis_challenge" in body:
                        raise Paused(f"Unexpected listing response {status} {mime}")
                    save_bytes(file, body)
                total, rows, _ = atarimania._listing_page(directory, license_id, page, machine)
                if len(rows) != min(atarimania.PAGE_SIZE, total - (page - 1) * atarimania.PAGE_SIZE):
                    raise ValueError(f"Incomplete listing in {file}")
                if page * atarimania.PAGE_SIZE >= total:
                    break
                page += 1
    return len(atarimania.read_listings(directory, "atari8")[0])


def original_media(directory, rdb):
    """Match original media using the central directory, without extracting game data."""
    inventory = {(x["rom_name"], x["size"], x["crc"].hex()): x.get("region") for x in RdbReader(rdb).records()
                 if x.get("rom_name") and x.get("size") and x.get("crc")}
    for label in ("Commodore - Commodore 64", "Commodore - Commodore 64 (Tapes)"):
        folder = directory / label
        if not folder.is_dir():
            raise FileNotFoundError(folder)
        for file in sorted(folder.glob("*.zip")):
            with ZipFile(file) as archive:
                members = [member for member in archive.infolist() if not member.is_dir()]
            if len(members) != 1:
                continue
            member, = members
            crc = f"{member.CRC:08x}"
            region = inventory.get((member.filename, member.file_size, crc))
            if region:
                yield {"file": file.stem, "region": region, "kind": Path(member.filename).suffix[1:],
                       "size": member.file_size, "crc": crc}


def sid_index(engine, file):
    """Export just the existing asset keys and file tags for offline matching."""
    query = text("""
        SELECT soundtrack_key, detail
        FROM vgm.asset
        WHERE detail->>'format' = 'sid'
          AND detail->>'source_path' LIKE 'C64Music/%'
          AND detail->>'source_path' NOT LIKE 'C64Music/DEMOS/%'
        ORDER BY key
    """)
    with engine.connect() as connection:
        data = [json.dumps({"albumKey": album, "detail": detail}, ensure_ascii=False) + "\n"
                for album, detail in connection.execution_options(stream_results=True).execute(query)]
    if not data:
        raise ValueError("No C64Music assets in the VGM index")
    save_bytes(file, gzip.compress("".join(data).encode(), mtime=0))
    return len(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sources", type=Path, default=SOURCE_DIRECTORY)
    parser.add_argument("--atari8", action="store_true", help="Resume the two Atarimania license listings")
    parser.add_argument("--no-intro", type=Path, help="Local No-Intro root")
    parser.add_argument("--rdb", type=Path, default=PROJECT_ROOT / "data/rdb/Commodore - 64.rdb")
    parser.add_argument("--sid", action="store_true", help="Read installed C64Music tags from PostgreSQL")
    args = parser.parse_args()
    if not (args.atari8 or args.no_intro or args.sid):
        parser.error("Select a source")
    if args.atari8:
        print("Atarimania records", atari_listings(args.sources / "atarimania-8bit"))
    if args.no_intro:
        items = list(original_media(args.no_intro, args.rdb))
        if not items:
            raise ValueError("No verified original media")
        write_report(args.sources / "c64-originals.json", items)
        print("Verified original media", len(items))
    if args.sid:
        engine = create_database_engine()
        try:
            print("Local SID references", sid_index(engine, args.sources / "sid.jsonl.gz"))
        finally:
            engine.dispose()


if __name__ == "__main__":
    main()
