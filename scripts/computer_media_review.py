"""Generate or serve an offline, searchable review of the two enriched computer drafts."""

import argparse
import io
import json
import re
from collections import Counter
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryFile
from threading import BoundedSemaphore
from urllib.parse import urlsplit

DIRECTORY = Path(__file__).resolve().parents[1] / "data/logs/computer-retail"
ASSETS = Path(__file__).resolve().parents[1] / "gamedb/explorer/assets"
IMAGE = re.compile(r"/media/cache/computer-retail/details/(?:amiga|atarist)/images/"
                   r"[0-9a-f]{2}/[0-9a-f]{64}\.(?:jpg|jpeg|png|gif|webp|bmp)")
TRACK = re.compile(r"/tracks/([0-9a-f]{64})(?:/([1-9]\d{0,3})\.wav)?")
DECODERS = BoundedSemaphore(2)
PLAYER = b'<script src="/vgm/player.js"></script><script src="/vgm/soundtracks.js"></script>'


def compact(data):
    from gamedb.catalog.computer_publication import _album, game_details

    games = data["software"] + data["heldGames"]
    pages = data["records"]
    names = Counter(game["title"].casefold() for game in games)
    for game in games:
        rows = game["releases"]
        editions, gallery, genres, year = game_details(game, pages)
        facts = [[e["label"], e["fields"]] for e in editions]
        images = [[i["kind"], i["path"], i["label"], i["width"], i["height"]] for i in gallery]
        urls = list(dict.fromkeys(pages[k]["url"] for k in game["recordIds"] if k in pages))
        releases = [[row["region"], row["title"], row["year"], row["publisher"]] for row in rows]
        music = []
        for source in game.get("soundtrackLinks", []):
            if source.get("duplicateOf"):
                continue
            album = _album(source)
            if not album["assets"]:
                continue
            allowed = {asset["url"].rsplit("/", 1)[1] for asset in album["assets"]}
            tracks = [[a["name"], a["format"], a["key"], a.get("subsongs"), a.get("defaultSubsong"),
                       a.get("subsongDurationsMs"), a.get("subsongNumbers")]
                      for a in source["tracks"] if a["key"] in allowed]
            music.append({"title": album["title"], "files": source.get("files") or [source["sourceName"]],
                          "tracks": tracks, "formats": list(album["formats"]), "composer": album["assets"][0]["artist"]})
        first = min(rows, key=lambda row: row["year"] or "9999", default={})
        publisher = first.get("publisher", "") if names[game["title"].casefold()] > 1 else ""
        yield {
            "key": game["key"], "title": game["title"], "names": game["names"],
            "year": year or first.get("year", ""),
            "publisher": publisher, "description": game.get("description", {}).get("text", ""),
            "genre": next(iter(genres), ""), "urls": urls, "facts": facts, "releases": releases, "music": music,
            "images": images, "held": game.get("scopeReview", False),
        }


def render(directory):
    data = {}
    for platform, label in [("amiga", "Amiga"), ("atarist", "Atari ST")]:
        report = json.loads((directory / f"{platform}-media.json").read_bytes())
        data[label] = {"cache": report["cache"], "summary": report["summary"], "games": list(compact(report))}
    encoded = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    html = Path(__file__).with_suffix(".html").read_text(encoding="utf-8").replace("__CATALOG_DATA__", encoded)
    with NamedTemporaryFile("w", dir=directory, encoding="utf-8", delete=False) as file:
        file.write(html)
    Path(file.name).replace(directory / "computer-media.html")


def playback_index(directory):
    """Only keys matched to an eligible game can reach the local VGM reader."""
    from gamedb.vgm import uade

    index = {}
    for platform in ("amiga", "atarist"):
        report = json.loads((directory / f"{platform}-media.json").read_bytes())
        for game in report["software"]:
            for album in game.get("soundtrackLinks", ()):
                for track in album["tracks"]:
                    relative = Path(track.get("source_path", ""))
                    if relative.is_absolute() or ".." in relative.parts:
                        continue
                    if platform == "atarist":
                        eligible = (relative.parts[:1] == ("sndh_lf",) and relative.suffix.lower() == ".sndh"
                                    and track["format"] == "sndh" and track.get("member_no") == 0)
                    else:
                        eligible = (relative.parts[:2] == ("UnExotica", "Game") and relative.suffix.lower() == ".lha"
                                    and (track["format"] in {"mod", "med", "okt", "sfx"}
                                         or track.get("replay") == "uade" and uade.eligible(track))
                                    and track.get("archive_format") == "lha" and track.get("member_no", 0) > 0)
                    if eligible and 0 < track.get("size_bytes", 0) <= 32 * 1024 * 1024:
                        index[track["key"]] = track
    return index


class ReviewHandler(SimpleHTTPRequestHandler):
    """Serve the review, cached pictures and optionally matched local music."""

    def content(self, body, mime):
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        return io.BytesIO(body)

    def track(self, key, selection):
        from gamedb.vgm.archives import open_vgm_location

        asset = self.server.tracks.get(key)
        if not asset or self.headers.get("Sec-Fetch-Site") not in (None, "same-origin"):
            return self.send_error(404)
        allowed = asset.get("subsongNumbers", range(1, asset.get("subsongs", 0) + 1))
        if selection and (asset["format"] == "sndh" or int(selection) not in allowed):
            return self.send_error(404)
        try:
            with open_vgm_location(self.server.vgm_root, asset) as stream:
                body = stream.read(asset["size_bytes"] + 1)
            if len(body) != asset["size_bytes"]:
                raise ValueError("Incomplete soundtrack")
            if selection:
                return self.subsong(asset, body, int(selection))
        except (ValueError, OSError, KeyError):
            return self.send_error(404, "Soundtrack unavailable")
        return self.content(body, "application/octet-stream")

    def subsong(self, asset, body, number):
        from gamedb.explorer.related_media import _serve_file
        from gamedb.vgm import uade
        from gamedb.vgm.modules import write_subsong

        with TemporaryFile() as output:
            with DECODERS:
                if asset.get("replay") == "uade":
                    uade.write_subsong(body, asset["format"], number, output)
                else:
                    write_subsong(body, number, output)
            size = output.seek(0, 2)
            output.seek(0)
            return _serve_file(self, f"{asset['key']}-{number}", self.server.vgm_root, {
                "path": f"subtune-{number}.wav", "revision": asset["mtime_ns"],
                "locations": [{"size_bytes": size, "member_no": 0}],
            }, open_media=lambda *_: output, content_type="audio/wav", cache_control="no-store")

    def send_head(self):
        port = self.server.server_port
        if self.headers.get("Host") not in {f"127.0.0.1:{port}", f"localhost:{port}"}:
            self.send_error(403)
            return None
        path = urlsplit(self.path).path
        playback = bool(getattr(self.server, "tracks", None))
        if path in {"/", "/computer-media.html"}:
            self.file = DIRECTORY / "computer-media.html"
        elif IMAGE.fullmatch(path):
            self.file = DIRECTORY.parents[1] / path.lstrip("/")
        elif playback and path in self.server.player_files:
            self.file = ASSETS / path.lstrip("/")
        elif playback and (match := TRACK.fullmatch(path)):
            return self.track(*match.groups())
        else:
            self.send_error(404)
            return None
        if not self.file.is_file() or self.file.resolve() != self.file:
            self.send_error(404)
            return None
        if playback and self.file.suffix == ".html":
            return self.content(self.file.read_bytes().replace(b"<!--REVIEW_PLAYER-->", PLAYER, 1),
                                "text/html; charset=utf-8")
        return super().send_head()

    def translate_path(self, path):
        return str(self.file)

    def end_headers(self):
        if not self.path.endswith(".wav"):
            self.send_header("Cache-Control", "no-store" if self.path.startswith("/tracks/") else "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        super().end_headers()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serve", action="store_true", help="Serve the existing review on this computer")
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--vgm-root", type=Path, help="Enable playback from the local VGM By Format directory")
    args = parser.parse_args()
    if args.serve:
        with ThreadingHTTPServer(("127.0.0.1", args.port), ReviewHandler) as server:
            if args.vgm_root:
                from gamedb.explorer.server import VGM_STATIC_TYPES

                server.vgm_root = args.vgm_root.resolve(strict=True)
                server.tracks = playback_index(DIRECTORY)
                server.player_files = VGM_STATIC_TYPES
            print(f"http://127.0.0.1:{server.server_port}/", flush=True)
            server.serve_forever()
    else:
        render(DIRECTORY)
