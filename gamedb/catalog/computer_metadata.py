"""Parse public game facts and the publishers' artwork galleries without running page scripts."""

import gzip
import json
import re
from collections import defaultdict
from hashlib import sha256
from urllib.parse import quote, unquote, urljoin, urlsplit

from bs4 import BeautifulSoup

from . import atarimania
from . import hall_of_light as hol
from .computer_cache import IMAGE_PATH, SITES, page_path, save_bytes

PARSER_VERSION = {"amiga": 3, "atarist": 5, "atari8": 1}
EMPTY = {"", "—", "-", "[unknown]", "[n/a]", "unknown", "n/a", "none"}
# A screenshot caption can include a hexadecimal room number such as $CD.
HOL_DISC = re.compile(r"(?<!\$)\b(?:cd32|cdtv|(?:amiga[ -]?)?cd(?:[ -]?rom)?|dvd)\b", re.IGNORECASE)
GALLERY = re.compile(r'"items":\s*(?=\[\{"thumb":)')
DECODER = json.JSONDecoder()


def _text(node):
    return " ".join(node.stripped_strings).strip() if node else ""


def _fields(container):
    result = {}
    if container:
        for label in container.find_all("label"):
            key = _text(label)
            value = label.parent.find_next_sibling("div")
            if key and value:
                links = [_text(a) for a in value.find_all("a") if _text(a)]
                text = _text(value)
                if text.casefold() not in EMPTY:
                    result[key] = list(dict.fromkeys(links or [text]))
    return result


def _release(row):
    fields = {}
    for label in row.find_all("label", recursive=False):
        if key := _text(label):
            fields[key] = _text(label.find_next_sibling("div"))
    return {"id": row["id"].removeprefix("release_list_"), **fields}


def _version(node):
    ident = node["id"].removeprefix("version_list_")
    header = node.select_one(".version_header_hardware")
    hardware = _text(header.select_one("span") or header) if header else ""
    chipsets = [model for model in hol.CHIPSETS if re.search(rf"\b{model}\b", hardware)]
    if not ident.isdecimal() or not chipsets or HOL_DISC.search(hardware):
        return None
    info = _fields(node.select_one(".content_version_info"))
    if info.get("Unreleased") != ["No"]:
        return None
    releases = []
    for row in node.select(".release_list_item"):
        data = _release(row)
        if (data.get("Licence") == "Commercial"
                and not HOL_DISC.search(" ".join(data.get(field, "") for field in ("Type", "Name", "Disks")))):
            releases.append(data)
    if not releases:
        return None
    return {"id": ident, "chipsets": chipsets, "info": info, "releases": releases,
            "features": _fields(node.select_one(".content_features")),
            "credits": _fields(node.select_one(".content_credits"))}


def image_url(platform, raw):
    """Only original scans and screen images on the corresponding catalogue host."""
    url = urljoin(SITES[platform], raw)
    parsed = urlsplit(url)
    if (f"{parsed.scheme}://{parsed.netloc}" != SITES[platform] or parsed.fragment
            or not IMAGE_PATH[platform].fullmatch(unquote(parsed.path))
            or (parsed.query and not re.fullmatch(r"v=\d+", parsed.query))):
        return None
    return quote(url, safe=":/?=%&()!'+,;@-._~")


def _hol_images(page, versions):
    by_id = {v["id"]: v for v in versions}
    seen = set()
    for gallery, kind in (("dbs_screens", "screen"), ("screenshot_list", "screen"),
                          ("scan_box_list", "box"), ("scan_disk_list", "disk")):
        container = page.find(id=gallery)
        if not container:
            continue
        for anchor in container.find_all("a", href=True):
            url = image_url("amiga", anchor["href"])
            if not url or url in seen:
                continue
            match = re.search(rf"/(\d+)_{kind}(\d+)\.", urlsplit(url).path)
            if not match or match[1] not in by_id:
                continue
            note = anchor.get("data-footer", "").strip()
            if "<" in note:
                note = _text(BeautifulSoup(note, "html.parser"))
            if HOL_DISC.search(note) or HOL_DISC.search(anchor.get("data-title", "")):
                continue
            seen.add(url)
            item = {"kind": kind, "version": match[1], "ordinal": int(match[2]) + 1, "url": url}
            if note:
                item["caption"] = note
            yield item


def _hol_details(page):
    general = _fields(page.find(id="content_general_info"))
    title = _text(page.select_one("#game_title h1"))
    if not general.get("HOL ID") or not page.select_one("#content_versions .version_list"):
        raise ValueError("Missing Hall of Light game details")
    versions = [v for node in page.select("#content_versions .version_list") if (v := _version(node))]
    # A few pages have an empty heading but name the game in their release rows.
    if not title:
        title = " / ".join(dict.fromkeys(r["Name"] for v in versions for r in v["releases"] if r.get("Name")))
        if not title:
            raise ValueError("Missing Hall of Light game title")
    return {
        "title": title, "holId": general["HOL ID"][0], "year": next(iter(general.get("Year", [])), ""),
        "original": general.get("Amiga original?", []), "genre": _fields(page.find(id="content_genre")),
        "versions": versions, "artwork": list(_hol_images(page, versions)),
    }


def _next_galleries(page):
    # The carousel only renders one full image. Read its embedded item data
    # without evaluating JavaScript, even when split across script tags.
    prefix = "self.__next_f.push("
    chunks = []
    for script in page.find_all("script"):
        text = script.string or ""
        if text.startswith(prefix + "[1,"):
            chunk, _ = DECODER.raw_decode(text, len(prefix))
            if isinstance(chunk[1], str):
                chunks.append(chunk[1])
    payload = "".join(chunks)
    for match in GALLERY.finditer(payload):
        items, _ = DECODER.raw_decode(payload, match.end())
        yield from items


def _atari_images(page, platform):
    seen = set()
    counts = defaultdict(int)
    # Atarimania's "Disk" carousel contains packaging as well as disk labels.
    for item in _next_galleries(page):
        url = image_url(platform, item.get("full") or item.get("main") or "")
        if not url or url in seen:
            continue
        label = item.get("alt", "").rsplit(" — ", 1)[-1]
        if "/screens/" in url:
            kind = "screen"
        elif label.partition(" ")[0] in {"Disk", "Box", "Cover", "Cartridge", "Tape"}:
            kind = "package"
        else:
            continue
        counts[kind] += 1
        seen.add(url)
        asset = {"kind": kind, "url": url, "ordinal": counts[kind]}
        if label.partition(" ")[0] == "Cartridge":
            asset["caption"] = label
        yield asset


def _atari_details(page, platform):
    specs = page.select_one("main dl.spec-grid")
    title = _text(page.select_one("main h1"))
    if not title or not specs:
        raise ValueError("Missing Atarimania game details")
    fields = {}
    for tag in specs.find_all("dt"):
        key, value = _text(tag), tag.find_next_sibling("dd")
        if not key or not value or key in ("Dump", "Dump format", "Protection"):
            continue
        if key == "Country":
            values = [i["alt"] for i in value.find_all("img", alt=True)]
        elif key == "Number of Disks":
            values = [_text(value)]
        elif platform == "atari8" and key in ("Medium", "Rarity"):
            values = [a["title"] if key == "Medium" else f'{a["title"]} {_text(a)}'
                      for a in value.select("a[title]")]
        else:
            values = [_text(a) for a in value.find_all("a")] or [_text(value)]
        values = [v for v in dict.fromkeys(values) if v.casefold() not in EMPTY]
        if values:
            fields[key] = values
    if not set(fields.get("License", ())).intersection(atarimania.LICENSES.values()):
        raise ValueError("Missing or noncommercial Atarimania license")
    # These are explicit edition links, unlike a compilation contents list or
    # the thumbnails of games with similar names elsewhere on the page.
    relations = {}
    headings = {"OTHER VERSIONS WITH THE SAME TITLE": "otherVersions",
                "OTHER VERSIONS WITH A DIFFERENT TITLE": "otherTitles"}
    for heading in page.select("main section > h2"):
        field = headings.get(_text(heading).partition(" (")[0])
        if field:
            ids = [m[1] for a in heading.parent.find_all("a", href=True)
                   if (m := re.fullmatch(rf"/games/{atarimania.MACHINES[platform]}-games-[^/]*-(\d+)", a["href"]))]
            relations[field] = sorted(set(ids), key=int)
    return {"title": title, "fields": fields, "artwork": list(_atari_images(page, platform)), **relations}


def parse_page(platform, url, body):
    page = BeautifulSoup(body.decode("utf-8"), "html.parser")
    link = page.find("link", rel="canonical")
    if not link or unquote(link.get("href", "")).rstrip("/") != unquote(url).rstrip("/"):
        raise ValueError("Unexpected canonical game URL")
    details = _hol_details(page) if platform == "amiga" else _atari_details(page, platform)
    return {"url": url, "sha256": sha256(body).hexdigest(), **details}


def read_details(cache, platform, key, url):
    path = page_path(cache, platform, key)
    parsed = cache / platform / "metadata" / f"{key}.json.gz"
    if not path.is_file():
        return None
    if parsed.is_file() and parsed.stat().st_mtime_ns >= path.stat().st_mtime_ns:
        data = json.loads(gzip.decompress(parsed.read_bytes()))
        if data.get("revision") == PARSER_VERSION[platform] and data.get("url") == url:
            return data
    details = parse_page(platform, url, gzip.decompress(path.read_bytes()))
    data = {"revision": PARSER_VERSION[platform], "record": key, **details}
    save_bytes(parsed, gzip.compress(json.dumps(data, ensure_ascii=False).encode(), mtime=0))
    return data
