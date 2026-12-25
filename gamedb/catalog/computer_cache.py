"""Resumable public game-page and artwork cache for the computer drafts."""

import argparse
import gzip
import io
import json
import re
import shutil
import time
from contextlib import contextmanager
from http.client import HTTPException, HTTPSConnection
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import quote, unquote, urlsplit

from gamedb.config import PROJECT_ROOT

from . import atarimania, hall_of_light
from .computers import SOURCE_DIRECTORY

REPORTS = PROJECT_ROOT / "data/logs/computer-retail"
CACHE = SOURCE_DIRECTORY / "details"
SITES = {"amiga": hall_of_light.SITE, **dict.fromkeys(atarimania.MACHINES, atarimania.SITE)}
PAGE_LIMIT = 6 * 1024 * 1024
IMAGE_LIMIT = 24 * 1024 * 1024
IMAGE_PATH = {
    "amiga": re.compile(r"/(?:screen|box|disk)/[\w-]+/[\w.-]+\.(?:png|jpg|gif|webp|jpeg)", re.IGNORECASE),
    "atarist": re.compile(r"/st/(?:screens|boxes/hi_res)/[^/?#]+\.(?:png|jpg|gif|webp|jpeg)", re.IGNORECASE),
    "atari8": re.compile(r"/8bit/(?:screens|boxes/hi_res)/[^/?#]+\.(?:png|jpg|gif|webp|jpeg)", re.IGNORECASE),
}


def page_targets(roster):
    """Deduplicate shared editions before visiting a site."""
    platform = roster["platform"]
    if platform == "amiga":
        targets = {game["slug"]: game["url"] for game in roster["hallOfLight"]["games"]
                   if not game["formatReview"]}
    elif platform == "atari8":
        targets = {row["record"]: row["url"] for row in roster["listings"]}
    elif platform == "atarist":
        targets = {edition["record"]: edition["url"] for row in roster["software"] for edition in row["editions"]}
        for group in ("identityReview", "regionReview"):
            targets.update((row["record"], row["url"]) for row in roster.get(group, ()))
    else:
        raise ValueError(f"Unknown computer platform: {platform}")
    for key, url in targets.items():
        parsed = urlsplit(url)
        path = unquote(parsed.path)
        if (f"{parsed.scheme}://{parsed.netloc}" != SITES[platform] or parsed.query or parsed.fragment
                or (platform == "amiga" and (not re.fullmatch(r"[\w-]+", key) or path != f"/games/view/{key}"))
                or (platform in atarimania.MACHINES and (not key.isdecimal() or not re.fullmatch(
                    rf"/games/{atarimania.MACHINES[platform]}-games-[^/]*-{key}", path)))):
            raise ValueError(f"Unexpected {platform} game URL: {url}")
        yield key, quote(url, safe=":/%")


def page_path(cache, platform, key):
    return cache / platform / "pages" / f"{key}.html.gz"


def save_bytes(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        tmp = Path(stream.name)
        try:
            stream.write(content)
            stream.close()
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)


class Paused(RuntimeError):
    """Stop the entire pass on access restrictions or persistent failures."""


@contextmanager
def _atarimania():
    connection = HTTPSConnection(urlsplit(atarimania.SITE).hostname, timeout=30)

    def get(url, size):
        connection.request("GET", url.removeprefix(atarimania.SITE), headers={
            "User-Agent": "GameDB/2.0 (computer catalog metadata and artwork)", "Accept-Encoding": "gzip",
        })
        response = connection.getresponse()
        data = response.read(size + 1)
        if len(data) > size:
            connection.close()
            raise ValueError("Oversized response")
        if response.getheader("Content-Encoding") == "gzip":
            with gzip.GzipFile(fileobj=io.BytesIO(data)) as decoded:
                data = decoded.read(size + 1)
        return response.status, response.getheader("Content-Type", ""), data

    try:
        yield get
    finally:
        connection.close()


@contextmanager
def _hol(first_game):
    """Use a fresh, normal browser session. Keep all browser state ephemeral."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=False, executable_path=shutil.which("chromium"),
                                     args=["--start-minimized"])
        try:
            page = browser.new_page()
            page.route("**/*", lambda route: route.abort() if route.request.resource_type in
                       ("image", "media", "font") else route.continue_())
            response = page.goto(first_game, wait_until="domcontentloaded", timeout=45000)
            if not response or response.status in (401, 403, 429):
                raise Paused("Hall of Light browser access was denied or rate limited")
            page.locator("#content_general_info").wait_for(state="attached", timeout=45000)
            initial = {first_game: page.content().encode()}

            def get(url, size):
                if url in initial:
                    return 200, "text/html", initial.pop(url)
                if IMAGE_PATH["amiga"].fullmatch(urlsplit(url).path):
                    # The site serves scans in its own gallery. Load them in
                    # the live page so they have the normal browser context.
                    with page.expect_response(url, timeout=35000) as event:
                        page.evaluate("""async src => {
                            const response = await fetch(src, {mode: 'same-origin', redirect: 'error'});
                            await response.arrayBuffer();
                        }""", url)
                    image = event.value
                    return image.status, image.headers.get("content-type", ""), image.body()
                resource = page.request.get(url, timeout=60000, max_redirects=0)
                try:
                    if int(resource.headers.get("content-length", 0)) > size:
                        raise ValueError("Oversized response")
                    return resource.status, resource.headers.get("content-type", ""), resource.body()
                finally:
                    resource.dispose()

            yield get
        finally:
            browser.close()


def pace(start, interval):
    """Reduce load when a response takes a long time."""
    elapsed = time.monotonic() - start
    if elapsed > 2:
        time.sleep(min(120, elapsed * 5))
    else:
        time.sleep(max(0, interval - elapsed))


def cache_pages(roster, cache=CACHE, *, limit=None, delay=None):
    platform = roster["platform"]
    if delay is None:
        delay = 1.0 if platform == "amiga" else 0.3
    targets = [(key, url) for key, url in page_targets(roster)
               if not page_path(cache, platform, key).is_file()][:limit]
    if not targets:
        print("All requested game pages are cached.", flush=True)
        return
    print(f"{platform} · {len(targets)} uncached game pages", flush=True)
    marker = b"content_general_info" if platform == "amiga" else b"spec-grid"
    failures = 0
    start = time.monotonic()
    client = _hol(targets[0][1]) if platform == "amiga" else _atarimania()
    with client as get:
        for i, (key, url) in enumerate(targets, 1):
            t = time.monotonic()
            try:
                status, mime, body = get(url, PAGE_LIMIT)
                if status in (401, 403, 429, 503) or b"anubis_challenge" in body:
                    raise Paused(f"{platform} requested a pause at {url} (HTTP {status})")
                if status != 200 or "text/html" not in mime or len(body) > PAGE_LIMIT or marker not in body:
                    raise ValueError(f"Unexpected page, HTTP {status}, {mime}")
                save_bytes(page_path(cache, platform, key), gzip.compress(body, compresslevel=4, mtime=0))
                failures = 0
            except (OSError, ValueError, HTTPException) as exc:
                print(f"{url} · {exc}", flush=True)
                failures += 1
                if failures >= 3:
                    raise Paused("Three consecutive failures. Cached pages retained.") from exc
                time.sleep(15 * failures)
            if i <= 3 or i % 100 == 0 or i == len(targets):
                print(f"{platform} · {i}/{len(targets)} · {time.monotonic()-start:.1f}s", flush=True)
            pace(t, delay)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("platform", choices=SITES)
    parser.add_argument("--roster", type=Path)
    parser.add_argument("--cache", type=Path, default=CACHE)
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    roster = json.loads((args.roster or REPORTS / (args.platform + ".json")).read_bytes())
    if roster["platform"] != args.platform:
        parser.error("Roster platform does not match")
    cache_pages(roster, args.cache, limit=args.limit)


if __name__ == "__main__":
    main()
