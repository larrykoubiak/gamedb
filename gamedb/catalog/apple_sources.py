"""Look up existing Apple catalog titles in cached public metadata, without assigning media."""

import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from pathlib import PurePosixPath

from bs4 import BeautifulSoup

from .computer_titles import name_key, title_first

SITE = "https://www.macintoshrepository.org/"
LINK = re.compile(re.escape(SITE) + r"([1-9]\d*)-[^/?#\r\n]+")
# The Apple II games category also contains IIgs-only games. The architecture
# on the details page takes precedence over headings such as "(for Apple II)".
APPLE_MODELS = {
    23963: ("apple2gs",),  # The Black Cauldron
    57870: ("apple2gs",),  # Arkanoid
    23972: ("apple2", "apple2gs"),  # Clue
    10231: ("apple2", "apple2gs"),  # Omega
    59949: ("apple2", "apple2gs"),  # Carmen Sandiego
    59946: ("apple2", "apple2gs"),
}
APPLE_SUFFIX = re.compile(r"\s+\((?:for )?apple (?:ii|iigs|ii and iigs)\)$", re.IGNORECASE)
MAC_SUFFIX = re.compile(
    r"\s+\((?:cd|cd-rom|mac|macintosh|68k|ppc|floppy|floppy version|cd version|mac version)\)$", re.IGNORECASE)
VERSION = re.compile(r"\s+(?:v(?:ersion)?\s*)?\d+\.\d+(?:\.\d+)*[a-z]?$", re.IGNORECASE)
SUPPLEMENT = re.compile(
    r"\b(demo|trailer|patch(?:es)?|update[rs]?|prototype|expansion pack|beta|screensaver|"
    r"sound ?track|cheats?|walkthrough|map pack|shareware version)\b", re.IGNORECASE)
MANIFEST = re.compile(r"\s*([1-9]\d*)\s+\d{4}-\d\d-\d\d\s+\d\d:\d\d\s+ftp.apple.asimov.net/pub/apple_II/images/(.+)")
MEDIA = re.compile(r"\.(?:dsk|do|po|nib|2mg|woz|img|d13|dsk2|shk|sdk|zip|bxy)$", re.IGNORECASE)
EXTRA = re.compile(r"\b(work disk|user disk|save disk|blank disk|utility|manual|docs?|source code|"
                   r"trainer|character disk|hint book|instructions)\b", re.IGNORECASE)


def spelling(title):
    title = re.sub(r"^(the|an|a)\s+", "", title_first(title.strip()), flags=re.IGNORECASE)
    return name_key("".join(c for c in unicodedata.normalize("NFKD", title) if not unicodedata.combining(c)))


@dataclass(frozen=True)
class Page:
    number: int
    title: str
    year: str
    url: str


def pages(html):
    """Parse both normal and compact listings. Numbers identify pages across different categories."""
    for link in BeautifulSoup(html, "html.parser").select("article header h2 a[href]"):
        match = LINK.fullmatch(link["href"])
        if not match:
            continue
        date = link.find_parent("article").select_one(".date")
        year = re.search(r"\b(?:19|20)\d{2}\b", date.get_text(" ", strip=True)) if date else None
        yield Page(int(match[1]), link.get_text(" ", strip=True), year[0] if year else "", link["href"])


def apple_platforms(page, gs_numbers):
    if page.number in APPLE_MODELS:
        return APPLE_MODELS[page.number]
    if page.number in gs_numbers or re.search(r"\b(?:apple )?iigs\b", page.title, re.IGNORECASE):
        return ("apple2gs",)
    return ("apple2",)


class TitleIndex:
    """A title, its aliases and its release names must resolve to just one software record."""

    def __init__(self, catalog):
        self.platform = catalog["platform"]
        self.names = defaultdict(set)
        self.games = {}
        for game in catalog["games"]:
            key = game["key"]
            self.games[key] = game
            titles = {game["title"], *(row["title"] for row in game.get("aliases", ())),
                      *(t for r in game["releases"] for t in r["titles"])}
            for title in titles:
                if label := spelling(title):
                    self.names[label].add(key)

    def lookup(self, title):
        keys = self.names.get(spelling(title), ())
        if len(keys) == 1:
            return self.games[next(iter(keys))]

    def repository(self, page):
        # Phelios' 2005 Swap is unrelated to the 1991 Microïds game.
        if (self.platform == "mac" and page.number == 28742) or SUPPLEMENT.search(page.title):
            return
        suffix = MAC_SUFFIX if self.platform == "mac" else APPLE_SUFFIX
        stripped = suffix.sub("", page.title)
        for t in dict.fromkeys((page.title, stripped, VERSION.sub("", stripped))):
            if spelling(t) in self.names:
                return self.lookup(t)


def asimov_images(lines):
    """Read the 2016 Asimov text index, excluding documentation, utilities and compilations."""
    for line in lines:
        match = MANIFEST.fullmatch(line.rstrip())
        if not match:
            continue
        path = PurePosixPath(match[2])
        if ".." in path.parts or path.is_absolute():
            continue
        if path.parts[:2] in {("gs", "games"), ("gs", "educational")}:
            platform = "apple2gs"
        elif path.parts[0] in ("games", "educational"):
            platform = "apple2"
        else:
            continue
        if {"file_based", "collections", "compilations"}.intersection(path.parts):
            continue
        name = re.sub(r"\.gz$", "", path.name, flags=re.IGNORECASE)
        if not MEDIA.search(name):
            continue
        title = MEDIA.sub("", name).replace("_", " ")
        if SUPPLEMENT.search(title) or EXTRA.search(title):
            continue
        yield platform, str(path), int(match[1]), title


def image_names(title):
    """Generate increasingly loose filename spellings. Keep sequel numbers intact."""
    yield title
    title = re.sub(r"^MECC[- ]?[a-z]\d{3}\s+", "", title, flags=re.IGNORECASE)
    title = re.sub(r"\s*\((?:4am crack|apple ii(?:gs)?|original|cracked|[12]\d{3}[^)]*)\)", "", title, flags=re.IGNORECASE)
    title = re.sub(r"(?:[ _-]+(?:disk|disc|side|part)[ _-]*[a-z0-9]+(?:\s+of\s+\d+)?)+$", "", title, flags=re.IGNORECASE)
    title = re.sub(r"[- ]s[1-9]$", "", title, flags=re.IGNORECASE)
    yield title.strip()
    yield VERSION.sub("", title).strip()
