"""Cache selected original computer artwork and index the other available scans."""

import argparse
import io
import json
import re
import time
from collections import Counter, defaultdict
from hashlib import sha256
from http.client import HTTPException
from pathlib import Path
from urllib.parse import urlsplit

from PIL import Image

from .computer_cache import (
    CACHE,
    IMAGE_LIMIT,
    REPORTS,
    SITES,
    Paused,
    _atarimania,
    _hol,
    pace,
    page_path,
    page_targets,
    save_bytes,
)
from .computer_metadata import image_url, read_details

BACK = re.compile(r"\b(back|rear|spine|inside|reverse|bottom|side panel|inlay)\b", re.IGNORECASE)
FRONT = re.compile(r"\bfront\b", re.IGNORECASE)


def primary_images(items, unavailable=()):
    """Cover candidates and two screen samples per version. Keep all gallery URLs in the index."""
    grouped = defaultdict(list)
    for image in items:
        if image["url"] not in unavailable:
            grouped[image.get("version"), image["kind"]].append(image)
    for (version, kind), group in grouped.items():
        group.sort(key=lambda i: i["ordinal"])
        if kind == "screen":
            yield group[0]
            if len(group) > 1:
                yield group[1]
        elif kind in {"box", "package"}:
            candidates = [i for i in group if not BACK.search(i.get("caption", ""))]
            # Preserve additional named front covers for different markets.
            fronts = [i for i in candidates if FRONT.search(i.get("caption", ""))]
            yield from fronts or candidates[:1]
        elif kind == "disk" and not any((version, k) in grouped for k in ("screen", "box", "package")):
            yield group[0]


def image_key(platform, url):
    # Atarimania appends a different edition update timestamp to the same scan.
    return url.partition("?")[0] if platform in {"atarist", "atari8"} else url


def image_path(cache, platform, url):
    if image_url(platform, url) != url:
        raise ValueError(f"Unexpected {platform} image URL")
    digest = sha256(image_key(platform, url).encode()).hexdigest()
    suffix = Path(urlsplit(url).path).suffix.lower()
    return cache / platform / "images" / digest[:2] / (digest + suffix)


def inspect_image(data):
    if len(data) > IMAGE_LIMIT:
        raise ValueError("Oversized artwork")
    with Image.open(io.BytesIO(data), formats=("JPEG", "GIF", "PNG", "WEBP", "BMP")) as img:
        if min(img.size) < 32 or img.width * img.height > 50_000_000:
            raise ValueError(f"Unexpected image size: {img.size}")
        img.verify()
    with Image.open(io.BytesIO(data)) as img:
        img.load()
        return {"sha256": sha256(data).hexdigest(), "width": img.width, "height": img.height,
                "bytes": len(data), "format": img.format}


def store_image(path, content, url=None):
    facts = inspect_image(content)
    if url:
        facts["fetchedUrl"] = url
    # Some ST screenshots have a .gif URL but contain uncompressed BMPs.
    save_bytes(path.with_suffix(".bmp") if facts["format"] == "BMP" else path, content)
    save_bytes(path.with_suffix(".json"), json.dumps(facts).encode())
    path.with_suffix(".missing").unlink(missing_ok=True)


def local_image(cache, platform, url):
    path = image_path(cache, platform, url)
    info = path.with_suffix(".json")
    if not info.is_file():
        return None
    facts = json.loads(info.read_bytes())
    if facts["format"] == "BMP":
        path = path.with_suffix(".bmp")
    if not path.is_file() or path.stat().st_size != facts["bytes"]:
        return None
    return {"path": path.relative_to(cache).as_posix(), **facts}


def missing_images(cache, platform, items):
    return {i["url"] for i in items
            if image_path(cache, platform, i["url"]).with_suffix(".missing").is_file()}


def pending(roster, cache, *, everything=False, follow=False, retry_missing=False):
    """Follow an in-progress page cache without requesting partial or missing documents."""
    platform = roster["platform"]
    todo = dict(page_targets(roster))
    seen = set()
    idle = time.monotonic()
    while todo:
        ready = [key for key in todo if page_path(cache, platform, key).is_file()]
        for key in ready:
            url = todo.pop(key)
            try:
                entry = read_details(cache, platform, key, url)
            except ValueError as exc:
                print(f"Review {key}: {exc}", flush=True)
                continue
            images = entry["artwork"]
            unavailable = set() if retry_missing else missing_images(cache, platform, images)
            for item in images if everything else primary_images(images, unavailable):
                link = item["url"]
                identity = image_key(platform, link)
                if link not in unavailable and identity not in seen and not local_image(cache, platform, link):
                    yield url, link
                seen.add(identity)
            idle = time.monotonic()
        if not follow or time.monotonic() - idle > 120:
            return
        if not ready:
            time.sleep(5)


def cache_images(roster, cache, *, everything=False, limit=None, follow=False, delay=None, retry_missing=False):
    from itertools import islice

    platform = roster["platform"]
    tasks = islice(pending(roster, cache, everything=everything, follow=follow, retry_missing=retry_missing), limit)
    return fetch_images(platform, cache, tasks, delay)


def fetch_images(platform, cache, tasks, delay=None):
    from itertools import chain

    if delay is None:
        delay = 0.65 if platform == "amiga" else 0.25
    tasks = iter(tasks)
    first = next(tasks, None)
    if first is None:
        return {}
    client = _hol(first[0]) if platform == "amiga" else _atarimania()
    totals = Counter()
    failures = 0
    start = time.monotonic()
    with client as get:
        for i, (_, url) in enumerate(chain([first], tasks), 1):
            t = time.monotonic()
            path = image_path(cache, platform, url)
            try:
                status, mime, body = get(url, IMAGE_LIMIT)
                if status in (401, 403, 429, 503) or (mime.startswith("text/html") and b"anubis_challenge" in body):
                    raise Paused(f"Paused on HTTP {status} at {url}")
                if status == 404:
                    save_bytes(path.with_suffix(".missing"), url.encode())
                if status != 200 or not mime.startswith("image/"):
                    raise ValueError(f"Unexpected HTTP {status} {mime}")
                store_image(path, body, url)
                totals["downloaded"] += 1
                totals["bytes"] += len(body)
                failures = 0
            except (OSError, ValueError, HTTPException, Image.DecompressionBombError) as exc:
                print(f"Error {url} · {exc}", flush=True)
                failures += 1
                totals["errors"] += 1
                if failures >= 4:
                    raise Paused("Four consecutive image failures. Cached images retained.") from exc
                time.sleep(2 * failures)
            if i <= 3 or i % 200 == 0:
                print(f"{platform} · {i} images · {time.monotonic()-start:.1f}s · {dict(totals)}", flush=True)
            pace(t, delay)
    return dict(totals)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("platform", choices=SITES)
    parser.add_argument("--roster", type=Path)
    parser.add_argument("--cache", type=Path, default=CACHE)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--all-images", action="store_true", help="Include all screens, box and disk scans")
    parser.add_argument("--follow", action="store_true", help="Watch the page cache until it stops growing")
    parser.add_argument("--retry-missing", action="store_true", help="Recheck previously missing images (HTTP 404)")
    args = parser.parse_args()
    roster = json.loads((args.roster or REPORTS / (args.platform + ".json")).read_bytes())
    if roster["platform"] != args.platform:
        parser.error("Roster platform does not match")
    print(cache_images(roster, args.cache, everything=args.all_images, limit=args.limit, follow=args.follow,
                       retry_missing=args.retry_missing))


if __name__ == "__main__":
    main()
