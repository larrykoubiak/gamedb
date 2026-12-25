"""Read the disk images linked by a cached Atarimania edition, avoiding flux tracks."""

import csv
import gzip
import html
import io
import re
import time
from functools import cache
from hashlib import sha1, sha256
from http.client import HTTPException, HTTPSConnection
from pathlib import PurePosixPath
from urllib.parse import unquote, urlsplit
from zipfile import BadZipFile, ZipFile

from gamedb.config import PROJECT_ROOT

from .computer_cache import CACHE, PAGE_LIMIT, Paused, page_path

HOST = "www.atarimania.com"
FOLDERS = {"atarist": "st", "atari8": "8bit"}
FORMATS = {"atarist": ("stx", "st", "msa", "ipf", "stt", "hfe"), "atari8": ("atr", "atx", "xfd", "car", "rom", "cas", "xex", "com", "bin")}
MAX_IMAGE = 8 * 1024**2
MAX_SET = 32 * 1024**2


def download_path(platform, url):
    parts = urlsplit(url)
    prefix = f"/{FOLDERS[platform]}/dumps/"
    name = unquote(parts.path.removeprefix(prefix))
    if (parts.scheme != "https" or parts.netloc != HOST or not parts.path.startswith(prefix)
            or parts.query or parts.fragment or not name.lower().endswith(".zip")
            or re.search(r"[/\\\x00-\x1f]", name) or not parts.path.isascii()):
        raise ValueError("Invalid Atarimania download")
    return parts.path


def download_url(platform, record, cache=CACHE):
    key = record["record"]
    if not key.isdecimal():
        raise ValueError("Invalid Atarimania record")
    with gzip.open(page_path(cache, platform, key), "rb") as stream:
        page = stream.read(PAGE_LIMIT + 1)
    if len(page) > PAGE_LIMIT or sha256(page).hexdigest() != record["sha256"]:
        raise ValueError("Atarimania page has changed")
    links = re.findall(r'<a href="([^"]*)"[^>]*>[^<]{0,40}(?:<svg.+?</svg>)?Download</a>', page.decode())
    if not links:
        return None
    if len(links) != 1:
        raise ValueError("Ambiguous download")
    url = html.unescape(links[0])
    download_path(platform, url)
    return url


class Downloads:
    """One paced connection. Never follow redirects or try to bypass a site pause."""

    def __init__(self, interval=0.3):
        self.connection = HTTPSConnection(HOST, timeout=30)
        self.interval = interval
        self.last = 0
        self.transferred = 0

    def close(self):
        self.connection.close()

    def read(self, path, byte_range):
        time.sleep(max(0, self.last + self.interval - time.monotonic()))
        self.last = time.monotonic()
        try:
            self.connection.request("GET", path, headers={
                "User-Agent": "GameDB/2.0 (computer release archive)",
                "Range": "bytes=" + byte_range, "Accept-Encoding": "identity",
            })
            response = self.connection.getresponse()
            if response.status in (401, 403, 429, 503):
                raise Paused(f"Atarimania requested a pause (HTTP {response.status})")
            if response.status not in (200, 206):
                raise ValueError(f"HTTP {response.status}")
            content = response.read(MAX_SET + 1)
            self.transferred += len(content)
            if len(content) > MAX_SET:
                raise ValueError("Server returned too much data")
            if response.status == 200:
                return 0, len(content), content
            match = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", response.getheader("Content-Range", ""))
            if not match:
                raise ValueError("Invalid HTTP range")
            start, end, size = map(int, match.groups())
            if end - start + 1 != len(content) or end >= size:
                raise ValueError("Short HTTP range")
            return start, size, content
        except (HTTPException, OSError, Paused, ValueError):
            self.close()
            raise


class RemoteZip(io.BufferedIOBase):
    """Provide ZipFile with the central directory and only the selected ZIP members."""

    def __init__(self, client, path):
        self.client, self.path = client, path
        start, self.size, tail = client.read(path, "-131072")
        self.blocks = [(start, tail)]
        self.pos = 0
        self.total = len(tail)

    def tell(self):
        return self.pos

    def seekable(self):
        return True

    def seek(self, offset, whence=0):
        pos = (0, self.pos, self.size)[whence] + offset
        if not 0 <= pos <= self.size:
            raise OSError("Invalid ZIP seek")
        self.pos = pos
        return pos

    def fetch(self, pos, count):
        end = min(pos + count, self.size)
        if any(start <= pos and end <= start + len(block) for start, block in self.blocks):
            return
        if pos < 0 or count > MAX_SET or self.total + end - pos > MAX_SET * 2 or len(self.blocks) > 40:
            raise ValueError("ZIP ranges too large")
        start, size, data = self.client.read(self.path, f"{pos}-{end - 1}")
        if size != self.size or start > pos or end > start + len(data):
            raise ValueError("ZIP changed or range unavailable")
        self.blocks.append((start, data))
        self.total += len(data)

    def read(self, n=-1):
        pos = self.pos
        count = self.size - pos if n < 0 else min(n, self.size - pos)
        if count <= 0:
            return b""
        self.fetch(pos, count)
        self.pos += count
        for start, block in self.blocks:
            if start <= pos and self.pos <= start + len(block):
                return block[pos - start:self.pos - start]
        raise BadZipFile("Missing range")


def _members(archive, platform, *, nested=False, expected=None):
    formats = FORMATS[platform] + (() if nested else ("zip",))
    available = [m for m in archive.infolist() if not m.is_dir() and "__MACOSX" not in m.filename
                 and not PurePosixPath(m.filename).name.startswith(".")]
    for ext in formats:
        members = [m for m in available if m.filename.lower().endswith("." + ext)]
        if not members:
            continue
        # A protected first disk can have an ordinary sector dump for disk 2.
        if platform == "atarist" and expected and len(members) < expected:
            all_disks = [m for m in available if m.filename.lower().endswith((".st", ".stx", ".msa"))]
            if len(all_disks) == expected and ext in ("st", "stx", "msa"):
                members = all_disks
        if platform == "atari8" and ext in ("atr", "atx", "xfd"):
            all_disks = [m for m in available if m.filename.lower().endswith((".atr", ".atx", ".xfd"))]
            if len({PurePosixPath(m.filename).stem.casefold() for m in all_disks}) == len(all_disks):
                members = all_disks
        if (len(members) > 20 or sum(m.file_size for m in members) > MAX_SET
                or any(not 0 < m.file_size <= MAX_IMAGE or m.compress_size > MAX_IMAGE + 65536
                       or m.flag_bits & 1 for m in members)):
            raise ValueError("Invalid image size or encrypted archive")
        return ext, sorted(members, key=lambda member: member.header_offset)
    raise ValueError("No supported images")


def read_images(client, platform, url, *, record=None):
    """Return one media format, discarding screenshots, emulator files and flux dumps."""
    with RemoteZip(client, download_path(platform, url)) as stream, ZipFile(stream) as archive:
        expected = _disk_count(record)[0] if platform == "atarist" and record else None
        ext, members = _members(archive, platform, expected=expected)
        result = []
        size = 0
        for m in members:
            stream.fetch(m.header_offset, m.compress_size + 4096)
            data = archive.read(m)
            if len(data) != m.file_size:
                raise ValueError("Image length mismatch")
            if ext == "zip":
                # Some editions have one small ZIP per disk. Only descend one level.
                with ZipFile(io.BytesIO(data)) as inner:
                    _, nested = _members(inner, platform, nested=True)
                    size += sum(i.file_size for i in nested)
                    if len(result) + len(nested) > 20 or size > MAX_SET:
                        raise ValueError("Oversized nested set")
                    result.extend((i.filename, inner.read(i)) for i in nested)
            else:
                result.append((m.filename, data))
        return result


def _st_sides(fmt, data):
    """Count recorded sides. A blank side cannot substitute for a second disk."""
    from struct import unpack_from

    if fmt == "stx" and data[:4] == b"RSY\x00" and len(data) > 16:
        pos, populated = 16, set()
        for _ in range(data[10]):
            if pos + 16 > len(data):
                raise ValueError("Truncated STX header")
            size, fuzz, count, flags, _, track, _ = unpack_from("<IIHHHBB", data, pos)
            if size < 16 or pos + size > len(data) or count > 256:
                raise ValueError("Truncated STX track")
            side = track >> 7
            if count and side not in populated:
                for i in range(count):
                    length = 512
                    start = 16 + i * length
                    if flags & 1:
                        if 16 + count * 16 > size:
                            raise ValueError("Truncated STX descriptors")
                        desc = pos + 16 + i * 16
                        if data[desc + 11] > 6 or data[desc + 9] != side:
                            continue
                        length = 128 << data[desc + 11]
                        start = 16 + count * 16 + fuzz + unpack_from("<I", data, desc)[0]
                    if start + length <= size and len(set(data[pos + start:pos + start + length])) > 1:
                        populated.add(side)
                        break
            pos += size
        if data[10] < 30 or not populated:
            raise ValueError("No verifiable STX sectors")
        return len(populated)
    if fmt == "st" and 160 * 1024 <= len(data) <= 2 * 1024**2 and len(data) % 512 == 0:
        options = [n for n in range(8, 12) if len(data) % (1024 * n) == 0
                   and 77 <= len(data) // (1024 * n) <= 85]
        if len(options) == 1 and any(len(set(data[i:i + 512])) > 1 for i in range(0, len(data), 512)
                                     if i // 512 // options[0] % 2):
            return 2
        return 1
    if fmt == "msa" and data.startswith(b"\x0e\x0f") and len(data) >= 10:
        sectors, last_side, first, last = unpack_from(">4H", data, 2)
        if not (1 <= sectors <= 36 and last_side in (0, 1) and first == 0 and 30 <= last < 100):
            raise ValueError("Incorrect MSA geometry")
        pos, populated = 10, set()
        for n in range((last + 1) * (last_side + 1)):
            if pos + 2 > len(data):
                raise ValueError("Truncated MSA image")
            size = int.from_bytes(data[pos:pos + 2], "big")
            pos += 2
            block = data[pos:pos + size]
            if len(block) != size or size > sectors * 512:
                raise ValueError("Truncated MSA track")
            if size < sectors * 512:
                raw = bytearray()
                i = 0
                while i < size:
                    if block[i] == 0xe5:
                        if i + 4 > size:
                            raise ValueError("Invalid MSA run")
                        count = int.from_bytes(block[i + 2:i + 4], "big")
                        if len(raw) + count > sectors * 512:
                            raise ValueError("Oversized MSA run")
                        raw.extend(block[i + 1:i + 2] * count)
                        i += 4
                    else:
                        raw.append(block[i])
                        i += 1
                if len(raw) != sectors * 512:
                    raise ValueError("Incomplete MSA track")
                block = raw
            if len(set(block)) > 1:
                populated.add(n % (last_side + 1))
            pos += size
        if not populated:
            raise ValueError("Empty MSA image")
        return len(populated)
    if fmt == "stt" and data.startswith(b"STEM") and len(data) > 1024:
        return 1
    if fmt == "hfe" and data.startswith((b"HXCPICFE", b"HXCHFEV3")) and len(data) > 1024:
        return 1
    if fmt == "ipf" and data.startswith(b"CAPS") and len(data) > 1024:
        return 1
    raise ValueError("Invalid ST image")


def _atari8_image(fmt, data):
    signatures = {"atr": b"\x96\x02", "atx": b"AT8X", "cas": b"FUJI", "car": b"CART", "xex": b"\xff\xff"}
    if (len(data) < 32 or not data.startswith(signatures.get(fmt, b""))
            or data.lstrip()[:5].lower() in (b"<html", b"<!doc")):
        raise ValueError("Invalid Atari 8-bit image")
    if fmt == "atr":
        length = int.from_bytes(data[2:4] + data[6:7], "little") * 16
        if not length or len(data) < length + 16:
            raise ValueError("Truncated ATR disk")


NUMBER = re.compile(r"(?:^|[^a-z0-9])(?:dis[ck]|disquette|diskette|part|side)(?:[ _.-]+|(?=[\da-rt]))"
                    r"(\d{1,2}|[a-t])(?:[ _.-]*(?:of|/|sur)[ _.-]*(\d+))?(?![a-z0-9])", re.IGNORECASE)
DISK_SIDE = re.compile(r"^(.*?)(?:[ _.-]+(?:dis[ck][ _.-]*)?(\d{1,2}))"
                       r"(?:[ _.-]+side[ _.-]*([ab]))?$", re.IGNORECASE)


def _disk_sides(images):
    """Some Atari 8-bit sets have two images per disk, and others have just one."""
    groups = {}
    title = None
    for name, body in images:
        stem = PurePosixPath(name).stem.casefold()
        numbered = re.fullmatch(r"(.+?) _ side (\d+)-([12])", stem)
        if numbered:
            stem = f"{numbered[1]} _ {numbered[2]} _ side " + ("a" if numbered[3] == "1" else "b")
        match = DISK_SIDE.fullmatch(stem)
        if not match or title is not None and title != match[1]:
            return None
        title = match[1]
        disk = groups.setdefault(int(match[2]), {})
        if match[3] in disk:
            raise ValueError("Duplicate disk side")
        disk[match[3]] = name, body
    if len(groups) < 2 or not any("a" in group or "b" in group for group in groups.values()):
        return None
    if sorted(groups) != list(range(1, len(groups) + 1)):
        raise ValueError("Missing numbered image")
    ordered = []
    for key in sorted(groups):
        sides = groups[key]
        if sides.keys() == {None}:
            ordered.append(sides[None])
        elif sides.keys() == {"a", "b"}:
            ordered.extend([sides["a"], sides["b"]])
        else:
            raise ValueError("Incomplete disk sides")
    return ordered


def _drive_sides(images):
    # A two-drive set boots with side A in both drives.
    by_label = {}
    for name, body in images:
        stem = PurePosixPath(name).stem.casefold()
        match = re.fullmatch(r"(.+) \[side ([ab])\] \[drive ([12])\]", stem)
        if not match:
            return None
        by_label[match.groups()] = name, body
    labels = sorted(by_label)
    if labels != [(labels[0][0], s, d) for s in "ab" for d in "12"]:
        raise ValueError("Incomplete two-drive set")
    return [by_label[key] for key in labels]


def _unnumbered_first(images):
    # "Title.stx", "Title (B).stx" etc. The unlabelled file must match
    # the complete stem of every labelled disk, including any title number.
    by_name = {PurePosixPath(n).stem.casefold(): (n, b) for n, b in images}
    if len(by_name) != len(images):
        return None
    first = min(by_name, key=len)
    if NUMBER.search(first):
        return None
    ordered = [by_name[first]]
    for stem in sorted(set(by_name) - {first}):
        if not stem.startswith(first):
            return None
        match = re.fullmatch(r"[ _.-]+(?:\(([b-t])\)|(\d{1,2}))", stem[len(first):])
        if not match:
            return None
        pos = ord(match[1]) - 96 if match[1] else int(match[2])
        if pos != len(ordered) + 1:
            return None
        ordered.append(by_name[stem])
    return ordered


def _position(name):
    stem = PurePosixPath(name).stem
    tag = NUMBER.search(stem)
    suffix = re.search(r"(?:[ _.(\[-]([a-t])|(\d{1,2}))[)\]]?$", stem, re.IGNORECASE)
    label = tag[1] if tag else (suffix[1] or suffix[2]) if suffix else ""
    pos = int(label) if label.isdecimal() else ord(label.lower()) - 96 if label else None
    return pos, int(tag[2]) if tag and tag[2] else None


def _disk_count(record):
    count = next(iter(record["fields"].get("Number of Disks", ())), "")
    match = re.match(r"(\d+)\b", count)
    return (int(match[1]) if match else None), "Single Sided" in count


def image_format(name):
    ext = PurePosixPath(name).suffix.lower()[1:]
    return "xex" if ext == "com" else ext


@cache
def _orders():
    result = {}
    with (PROJECT_ROOT / "reference/atarimania_image_order.csv").open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            key = row["platform"], row["record"]
            selected = row["ordered_sha1"].split()
            hashes = selected + row["alternate_sha1"].split()
            if (key in result or key[0] not in FOLDERS or not key[1].isdecimal()
                    or not selected or not 2 <= len(hashes) <= 20 or len(set(hashes)) != len(hashes)
                    or any(not re.fullmatch("[0-9a-f]{40}", h) for h in hashes)):
                raise ValueError(f"Incorrect image order for {key}")
            result[key] = set(hashes), selected, row["note"]
    return result


def order_images(platform, record, images):
    """Verify one edition and order its disks by labels, never by ZIP insertion order."""
    images = [(n, b) for n, b in images if not re.search(r"(?i)\bsource(?: code)?\b", n.replace("_", " "))]
    if not images or len(images) > 20 or len({b for _, b in images}) != len(images):
        raise ValueError("Empty or duplicate media")
    # Compilations can have several independent "Disk 1" labels. Some archives
    # include alternate dumps. Require all reviewed hashes before choosing.
    review = _orders().get((platform, record.get("record")))
    if review:
        hashes, selected, note = review
        by_hash = {sha1(data).hexdigest(): (name, data) for name, data in images}
        if by_hash.keys() != hashes:
            raise ValueError("Reviewed image set changed")
        images = [by_hash[h] for h in selected]
    exts = {PurePosixPath(n).suffix.lower()[1:] for n, _ in images}
    mixable = {"st", "stx", "msa"} if platform == "atarist" else {"atr", "atx", "xfd"}
    if not exts.issubset(FORMATS[platform]) or (len(exts) > 1 and not exts.issubset(mixable)):
        raise ValueError("Inconsistent image formats")
    fmt = next(ext for ext in FORMATS[platform] if ext in exts)
    notes = []
    disks = None
    if platform == "atarist":
        sides = [_st_sides(image_format(name), data) for name, data in images]
        disks, single_sided = _disk_count(record)
        extra_save = review and disks == len(images) - 1 and images[-1][0].lower().endswith("_save_disk.st")
        if disks is not None and disks != len(images) and not extra_save:
            if disks == 2 and single_sided and sides == [2]:
                notes.append("single-disk repack")
            else:
                raise ValueError("Check original disk count")
        if disks == 2 and len(images) == 2:
            utility = [x for x in images if re.search(r"\butility(?: disk)?\)?$", PurePosixPath(x[0]).stem, re.IGNORECASE)]
            if len(utility) == 1 and not any(NUMBER.search(PurePosixPath(n).stem) for n, _ in images):
                return fmt.upper(), ["utility disk last"], [x for x in images if x != utility[0]] + utility
    else:
        # Atari binary load files also circulated with the .com suffix.
        if fmt == "com":
            fmt = "xex"
        for name, data in images:
            _atari8_image(image_format(name), data)
        if len(images) == 1 and re.search(r"\bside[ .-]+a\b", images[0][0].replace("_", " "), re.IGNORECASE):
            raise ValueError("Missing second side")
        if len(images) > 1 and len(extra := [x for x in images if x[0].lower().endswith(" _ character disk.atr")]) == 1:
            ordered = _disk_sides([x for x in images if x != extra[0]])
            if ordered:
                return fmt.upper(), ["character disk last"], ordered + extra
        if len(images) > 1 and (ordered := _disk_sides(images) or _drive_sides(images)):
            return fmt.upper(), notes, ordered
    if review:
        return fmt.upper(), [note], images
    if len(images) > 1 and (ordered := _unnumbered_first(images)):
        return fmt.upper(), notes, ordered
    numbered = {}
    for name, data in images:
        pos, total = _position(name)
        if total is not None and total != len(images):
            raise ValueError("Incomplete numbered set")
        if len(images) == 1:
            # A single-disk edition in a numbered pack retains the pack's label.
            if disks != 1 and NUMBER.search(PurePosixPath(name).stem) and pos not in (0, 1):
                raise ValueError("Missing first image")
            return fmt.upper(), notes, images
        if pos in numbered or not pos:
            raise ValueError("Check image order")
        numbered[pos] = name, data
    if sorted(numbered) != list(range(1, len(images) + 1)):
        raise ValueError("Missing numbered image")
    return fmt.upper(), notes, [numbered[k] for k in sorted(numbered)]
