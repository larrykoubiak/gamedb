"""Install the reviewed Arcade images from unpacked MAME artwork packs."""

import argparse
import hashlib
import os
from pathlib import Path

from gamedb.catalog.arcade_artwork import PACKS, pack_images
from gamedb.config import PROJECT_ROOT


def install(images, root, source=None):
    """Without a source, verify the existing installation without writing."""
    count = 0
    for family in images.values():
        for image in family.values():
            path = root / image.path
            if not path.is_file() or hashlib.sha1(path.read_bytes()).hexdigest() != image.sha1:
                if source is None:
                    raise ValueError(f"Missing or incorrect Arcade image: {path}")
                original = source / PACKS[image.kind][0] / image.filename
                data = original.read_bytes()
                if hashlib.sha1(data).hexdigest() != image.sha1:
                    raise ValueError(f"Unexpected Arcade image checksum: {original}")
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
            count += 1
    return count


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, nargs="?", help="Directory of unpacked packs. Omit to verify only.")
    parser.add_argument("--root", type=Path, default=os.environ.get("GAMEDB_LIBRETRO_THUMBNAILS")
                        or PROJECT_ROOT / "data/libretro-thumbnails", help="Explorer thumbnail root")
    args = parser.parse_args()
    print(f"{install(pack_images(), args.root, args.source)} Arcade images verified")
