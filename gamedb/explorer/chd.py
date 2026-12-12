"""Prepare verified optical disc packages on demand."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import hashlib
import json
import logging
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
from tempfile import TemporaryDirectory
from threading import Lock
from time import monotonic
from zipfile import ZIP_STORED, ZipFile, ZipInfo

from gamedb.arcade.resolver import safe_path
from gamedb.catalog.disc_catalog import DISC_SYSTEMS


_LOG = logging.getLogger(__name__)
_SYSTEMS = {
    DISC_SYSTEMS[name] for name in (
        "3do", "cd32", "cdi", "cdtv", "dreamcast", "neogeocd", "pcecd", "pcfx", "saturn", "segacd",
    )
} | {("Sony", "PlayStation"), ("Sega", "32X")}
_DREAMCAST = DISC_SYSTEMS["dreamcast"]
_HASH = re.compile(r"[0-9a-f]{40}")
_CACHE_KEY = re.compile(r"[0-9a-f]{64}")
_CUE_LINE = re.compile(r"([A-Za-z]+)(?:[ \t]+(.*))?")
_CUE_FILE = re.compile(r'(?:"([^"]+)"|([^"\s]+))[ \t]+(BINARY|MOTOROLA|WAVE)', re.I)
_GDI_TRACK = re.compile(r'(\d+)[ \t]+(\d+)[ \t]+([04])[ \t]+(2048|2352)[ \t]+(?:"([^"]+)"|([^"\s]+))[ \t]+(\d+)')
_CD_CODECS = "cdlz,cdzl,cdfl"
_DESCRIPTOR_LIMIT = 256 * 1024
_CHUNK_SIZE = 1024 * 1024
_CACHE_LIMIT = 32 * 1024 ** 3
_MAX_JOBS = 8
_FAILURE_RETRY_SECONDS = 120


@dataclass(frozen=True)
class DiscSource:
    archive: Path
    descriptor: PurePosixPath
    files: dict[PurePosixPath, dict]


@dataclass(frozen=True)
class ChdPreparation:
    pending: bool
    packages: tuple[dict, ...] = ()


def _disc_sources(manifest):
    system = manifest["system"]
    platform = (system.get("manufacturer"), system.get("name"))
    if platform not in _SYSTEMS:
        return ()

    sources = []
    for package in manifest["packages"]:
        try:
            files = {PurePosixPath(safe_path(file["memberPath"])): file for file in package["files"]}
        except ValueError:
            return ()
        if len(files) != len(package["files"]) or not all(
            _HASH.fullmatch(file.get("sha1") or "") and (file.get("size") or 0) > 0
            for file in files.values()
        ):
            return ()
        descriptors = {".cue", ".gdi"} if platform == _DREAMCAST else {".cue"}
        candidates = [path for path in files if path.suffix.casefold() in descriptors]
        if not candidates and platform not in {_DREAMCAST, ("Sega", "32X")}:
            candidates = [path for path in files if path.suffix.casefold() == ".iso"]
        if len(candidates) != 1:
            return ()
        source, = candidates
        if source.suffix.casefold() != ".iso" and files[source]["size"] > _DESCRIPTOR_LIMIT:
            return ()
        sources.append(DiscSource(package["_path"], source, files))
    return tuple(sources)


def _extract(archive, member, spec, destination):
    entry = archive.getinfo(str(member))
    if entry.file_size != spec["size"] or stat.S_ISLNK(entry.external_attr >> 16):
        raise ValueError(f"Unexpected disc archive member {member}")
    digest = hashlib.sha1(usedforsecurity=False)
    with archive.open(entry) as source, destination.open("xb") as output:
        while chunk := source.read(_CHUNK_SIZE):
            output.write(chunk)
            digest.update(chunk)
    if digest.hexdigest() != spec["sha1"]:
        raise ValueError(f"Checksum changed for disc archive member {member}")


def _cue(lines, track_file):
    output = []
    for line in lines:
        command = _CUE_LINE.fullmatch(line)
        if not command:
            raise ValueError("Invalid CUE directive")
        kind = command[1].upper()
        if kind == "FILE":
            reference = _CUE_FILE.fullmatch(command[2] or "")
            if not reference:
                raise ValueError("Unsupported CUE track file")
            output.append(f'FILE "{track_file(reference[1] or reference[2])}" {reference[3].upper()}')
        else:
            output.append(kind + (f" {command[2]}" if command[2] else ""))
    return output


def _gdi(lines, track_file):
    if not lines or not re.fullmatch(r"[1-9][0-9]?", lines[0]) or int(lines[0]) != len(lines) - 1:
        raise ValueError("Invalid GDI track count")
    output = [lines[0]]
    for number, line in enumerate(lines[1:], 1):
        track = _GDI_TRACK.fullmatch(line)
        if not track or int(track[1]) != number:
            raise ValueError("Invalid GDI track")
        output.append(f"{number} {track[2]} {track[3]} {track[4]} {track_file(track[5] or track[6])} {track[7]}")
    return output


def _extract_disc(source, work):
    descriptor = source.descriptor
    suffix = descriptor.suffix.casefold()
    input_path = work / f"disc{suffix}"
    extracted = {descriptor: input_path}
    sidecars = {}
    with ZipFile(source.archive) as archive:
        names = archive.namelist()
        if len(names) != len(set(names)):
            raise ValueError("Duplicate members in disc archive")
        _extract(archive, descriptor, source.files[descriptor], input_path)

        def track_file(reference):
            member = descriptor.parent / safe_path(reference.replace("\\", "/"))
            if member == descriptor or member not in source.files:
                raise ValueError(f"Track {reference!r} is missing from the disc archive")
            if member not in extracted:
                path = work / f"track-{len(extracted):02d}"
                _extract(archive, member, source.files[member], path)
                extracted[member] = path
            return extracted[member].name

        if suffix in {".cue", ".gdi"}:
            contents = input_path.read_bytes()
            if b"\0" in contents or any(len(line) > 500 for line in contents.splitlines()):
                raise ValueError("Invalid disc descriptor")
            text = contents.decode("utf-8-sig", errors="surrogateescape")
            lines = [line.strip() for line in text.splitlines() if line.strip()]
            rewritten = (_cue if suffix == ".cue" else _gdi)(lines, track_file)
            if len(extracted) == 1:
                raise ValueError("Disc descriptor references no tracks")
            input_path.write_text("\n".join(rewritten) + "\n", encoding="utf-8", errors="surrogateescape")

        for member in sorted(source.files.keys() - extracted.keys()):
            if member.suffix.casefold() not in {".sbi", ".txt", ".nfo"}:
                raise ValueError(f"Disc layout includes an unreferenced file {member}")
            path = work / f"sidecar-{len(sidecars)}"
            _extract(archive, member, source.files[member], path)
            sidecars[member] = path
    return input_path, sidecars


def _write_package(destination, files):
    records = []
    with ZipFile(destination, "w", compression=ZIP_STORED) as archive:
        for member, path in files.items():
            entry = ZipInfo(str(member))
            entry.file_size = path.stat().st_size
            digest = hashlib.sha1(usedforsecurity=False)
            with path.open("rb") as source, archive.open(entry, "w", force_zip64=True) as output:
                while chunk := source.read(_CHUNK_SIZE):
                    output.write(chunk)
                    digest.update(chunk)
            records.append({
                "memberPath": str(member), "name": member.name,
                "size": entry.file_size, "sha1": digest.hexdigest(),
            })
    with destination.open("rb") as source:
        signature = hashlib.file_digest(source, "sha256").hexdigest()[:32]
    return {"packageSignature": signature, "archiveSize": destination.stat().st_size, "files": records}


class ChdCache:
    """Build each release once and publish its complete ZIP packages together."""

    def __init__(self, root, *, executable="chdman", max_bytes=_CACHE_LIMIT):
        self.root = Path(root)
        self.executable = shutil.which(executable)
        self.max_bytes = max_bytes
        self._lock = Lock()
        self._workers = ThreadPoolExecutor(max_workers=1, thread_name_prefix="chd")
        self._pending: set[str] = set()
        self._failed: dict[str, float] = {}
        self._tool_hash = ""
        if self.executable:
            with open(self.executable, "rb") as binary:
                self._tool_hash = hashlib.file_digest(binary, "sha256").hexdigest()

    def close(self):
        self._workers.shutdown(wait=False, cancel_futures=True)

    def supports(self, manifest):
        return bool(self.executable and _disc_sources(manifest))

    def _key(self, sources):
        discs = [
            [str(disc.descriptor), sorted((str(path), file["sha1"], file["size"]) for path, file in disc.files.items())]
            for disc in sources
        ]
        return hashlib.sha256(json.dumps([1, _CD_CODECS, self._tool_hash, discs]).encode()).hexdigest()

    def prepare(self, manifest):
        sources = _disc_sources(manifest) if self.executable else ()
        if not sources:
            return None
        key = self._key(sources)
        with self._lock:
            cached = self._cached(key, manifest)
            if cached:
                return ChdPreparation(False, cached)
            if key in self._pending:
                return ChdPreparation(True)
            now = monotonic()
            self._failed = {item: retry for item, retry in self._failed.items() if retry > now}
            if key in self._failed or len(self._pending) >= _MAX_JOBS:
                return None
            self._pending.add(key)
            self._workers.submit(self._build, key, sources)
            return ChdPreparation(True)

    def open_package(self, manifest, signature):
        sources = _disc_sources(manifest) if self.executable else ()
        if not sources:
            return None
        with self._lock:
            for package in self._cached(self._key(sources), manifest):
                if package["packageSignature"] == signature:
                    return package, package["_path"].open("rb")
        return None

    def _cached(self, key, manifest):
        directory = self.root / key
        try:
            records = json.loads((directory / "packages.json").read_text(encoding="utf-8"))
            packages = []
            for index, (package, record) in enumerate(zip(manifest["packages"], records, strict=True)):
                archive = directory / f"{index}.zip"
                if archive.stat().st_size != record["archiveSize"]:
                    return ()
                packages.append({
                    **package, **record, "_path": archive,
                    "archiveName": Path(package["archiveName"]).stem + ".chd.zip",
                })
            os.utime(directory)
            return tuple(packages)
        except (OSError, ValueError, TypeError, KeyError):
            return ()

    def _build(self, key, sources):
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            with TemporaryDirectory(prefix=".chd-", dir=self.root) as temporary:
                staging = Path(temporary)
                ready = staging / "packages"
                ready.mkdir()
                records = []
                for index, source in enumerate(sources):
                    with TemporaryDirectory(dir=staging) as work:
                        work = Path(work)
                        image, sidecars = _extract_disc(source, work)
                        chd = work / "prepared.chd"
                        self._convert(image, chd)
                        output = ready / f"{index}.zip"
                        records.append(_write_package(output, {source.descriptor.with_suffix(".chd"): chd, **sidecars}))
                (ready / "packages.json").write_text(json.dumps(records), encoding="utf-8")
                with self._lock:
                    destination = self.root / key
                    if destination.exists():
                        shutil.rmtree(destination)
                    self._make_room(sum(record["archiveSize"] for record in records))
                    os.replace(ready, destination)
        except Exception as error:
            detail = str(error)
            if isinstance(error, subprocess.CalledProcessError) and error.stderr:
                detail = error.stderr[-512:].decode(errors="replace").strip()
            _LOG.warning("CHD preparation failed for %s: %s", key, detail)
            with self._lock:
                self._failed[key] = monotonic() + _FAILURE_RETRY_SECONDS
        finally:
            with self._lock:
                self._pending.discard(key)

    def _convert(self, image, chd):
        assert self.executable is not None
        subprocess.run(
            [self.executable, "createcd", "-i", str(image), "-o", str(chd), "-c", _CD_CODECS, "-np", "2"],
            check=True, capture_output=True, timeout=600,
        )
        subprocess.run([self.executable, "verify", "-i", str(chd)], check=True, capture_output=True, timeout=600)

    def _make_room(self, needed):
        if needed > self.max_bytes:
            raise ValueError("Prepared release exceeds the CHD cache limit")
        entries = [
            (path.stat().st_mtime, path, sum(item.stat().st_size for item in path.glob("*.zip")))
            for path in self.root.iterdir() if path.is_dir() and _CACHE_KEY.fullmatch(path.name)
        ]
        used = sum(size for _, _, size in entries)
        for _, path, size in sorted(entries):
            if used + needed <= self.max_bytes:
                break
            shutil.rmtree(path)
            used -= size
