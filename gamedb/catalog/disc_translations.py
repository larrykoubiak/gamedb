"""Build reviewed translation sets from published Redump releases."""

from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from hashlib import file_digest, sha1, sha256
from html import unescape
import json
from pathlib import Path
import re
from shutil import copyfile, copyfileobj
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZIP_DEFLATED, ZIP_STORED, ZipFile

from libarchive.exception import ArchiveError

from gamedb.config import PROJECT_ROOT
from gamedb.database import create_database_engine
from gamedb.exo.media import location_path
from gamedb.vgm.archives import safe_member

from .disc_catalog import DISC_ADDON_PARENTS, REDUMP_FILES
from .disc_chd import create_cd_chd, rewrite_cue
from .disc_patching import (
    DISC_PATCH_EXTENSIONS, MODE1_USER_DATA_SIZE, RAW_CD_SECTOR_SIZE, extract_mode1_iso,
    patch_disc_image, repair_xa_form1_checksums,
)
from .retail import retail_tables, write_report
from .translations import (
    DISC_LAYOUT, DISC_PATCH_ARCHIVES, INDEX_NAME, INDEX_VERSION, RHDN_CONSOLES, _archive_members, _dump_rows,
    _sevenzip_member, _translation_authors, translation_order,
)


FILE_LINE = re.compile(r'^\s*FILE +"([^"\r\n]+)" +BINARY\s*$', re.I | re.M)
MODE1_TRACK_LINE = r'(?m)^(FILE +"%s" +BINARY[ \t]*\r?\n[ \t]+TRACK +[0-9]{2} +)MODE1/2352(?=[ \t]*\r?$)'
CHUNK_SIZE = 1024 * 1024

def _digest(path, algorithm):
    with path.open("rb") as stream:
        return file_digest(stream, algorithm).hexdigest()


def _reviewed_bases(connection, platform, reviews):
    table, _, _ = retail_tables(DISC_ADDON_PARENTS.get(platform, platform))
    if connection.exec_driver_sql(f"SELECT to_regclass('{table}')").scalar_one() is None:
        raise ValueError(f"Publish the {platform} retail catalog before importing translations")
    catalog = connection.exec_driver_sql(f"SELECT payload FROM {table} WHERE singleton").scalar_one_or_none()
    if catalog is None:
        raise ValueError(f"Publish the {platform} retail catalog before importing translations")
    wanted = {tuple(disc["archiveName"] for disc in review["discs"]): review.get("market", "NA")
              for review in reviews.values()}
    markets = set()
    published = defaultdict(dict)
    components = {}
    for game in catalog["games"]:
        for release in game["releases"]:
            markets.add(release["market"])
            if release["status"] != "matched":
                continue
            for archive in release.get("archives", ()):
                names = tuple(archive["archiveNames"])
                if names not in wanted:
                    continue
                if platform == "playstation":
                    region = {"NA": "US", "JP": "JP"}[wanted[names]]
                    if release["market"] != wanted[names] or region not in archive["regions"]:
                        continue
                published[names].setdefault(archive["signature"], game["title"])
                if archive.get("components"):
                    components[archive["signature"]] = archive["components"]
    signatures = {signature for matches in published.values() for signature in matches}
    signatures.update(part["signature"] for parts in components.values() for part in parts)
    files = defaultdict(list)
    for row in connection.execute(REDUMP_FILES, {"signatures": sorted(signatures)}).mappings():
        files[row["signature"], row["archive"]].append(dict(row))
    for signature, parts in components.items():
        for part in parts:
            files[signature, part["name"]] = files[part["signature"], part["name"]]
    return published, files, markets


def _extract_patches(archive, plan, work):
    wanted = {step for disc in plan for track in (disc, *disc.get("additionalTracks", ())) for step in track["patches"]}
    cues = {disc["joinedCue"] for disc in plan if "joinedCue" in disc}
    wanted.update(cues)
    extracted = {}
    with closing(_archive_members(archive)) as members:
        for name, size, blocks in members:
            if name not in wanted:
                continue
            extension = Path(name).suffix.lower()
            allowed = {".cue"} if name in cues else DISC_PATCH_EXTENSIONS
            if name in extracted or not safe_member(name) or extension not in allowed or not size:
                raise ValueError(f"Invalid disc patch member: {name}")
            path = work / f"patch-{len(extracted)}{extension}"
            try:
                with path.open("wb") as output:
                    for block in blocks():
                        if output.tell() + len(block) > size:
                            raise ValueError(f"Disc patch member exceeds its recorded size: {name}")
                        output.write(block)
            except ArchiveError:
                if archive.suffix.lower() != ".rar":
                    raise
                path.write_bytes(_sevenzip_member(archive, name, size))
            if path.stat().st_size != size:
                raise ValueError(f"Incomplete disc patch member: {name}")
            extracted[name] = path
    if extracted.keys() != wanted:
        raise ValueError("A reviewed disc patch member is missing")
    return extracted


def _write_verified(source, output, member):
    size, checksum = 0, sha1()
    with source.open(member["name"]) as stream:
        while block := stream.read(CHUNK_SIZE):
            size += len(block)
            if size > member["size"]:
                raise ValueError(f"Disc member grew: {member['name']}")
            checksum.update(block)
            output.write(block)
    if size != member["size"] or checksum.hexdigest() != member["sha1"]:
        raise ValueError(f"Disc member checksum changed: {member['name']}")


def _verified_data(members, disc):
    image_member = disc.get("imageMember")
    data, = [member for member in members
             if (member["name"] == image_member if image_member else Path(member["name"]).suffix.lower() == ".bin")
             and member["sha1"] == disc["inputSha1"] and member["verified"] and member["size"]]
    return data


def _iso_cue(cue, data_name, iso_name):
    track, count = re.subn(MODE1_TRACK_LINE % re.escape(data_name), r"\g<1>MODE1/2048", cue)
    if count != 1:
        raise ValueError("Expected a separate MODE1/2352 data track in the cue sheet")
    return track.replace(f'FILE "{data_name}"', f'FILE "{iso_name}"', 1).encode("cp1252")


def _patch_steps(original, track, patches, work, sector_size, *, keep=None):
    for index, step in enumerate(track["patches"]):
        target = work / f"target-{index}.bin"
        patch_disc_image(original, patches[step], target, sector_size=sector_size)
        if original != keep:
            original.unlink()
        original = target
    return original


def _patch_track(source, member, track, patches, work):
    source_image = work / "source.bin"
    pregap_image = None
    repair_checksums = track.get("repairXaChecksums", False)
    original = source_image
    sector_size = MODE1_USER_DATA_SIZE if track.get("imageMember") else RAW_CD_SECTOR_SIZE
    with original.open("wb") as output:
        _write_verified(source, output, member)
    if iso_sha1 := track.get("inputIsoSha1"):
        if repair_checksums:
            raise ValueError("XA repair requires a raw data track")
        original, sector_size = work / "source.iso", MODE1_USER_DATA_SIZE
        if track.get("patchIsoAfterPregap"):
            pregap_image = work / "pregap.iso"
        extract_mode1_iso(source_image, original, pregap_sectors=track.get("isoPregapSectors", 0),
                          pregap_target=pregap_image)
        source_image.unlink()
        if _digest(original, "sha1") != iso_sha1:
            raise ValueError("Extracted MODE1 track checksum differs from the reviewed input")
    original = _patch_steps(original, track, patches, work, sector_size,
                            keep=source_image if repair_checksums else None)
    if repair_checksums:
        repair_xa_form1_checksums(source_image, original)
    if pregap_image is not None:
        # Restore the pregap so the original CUE index still points to the data.
        with pregap_image.open("ab") as output, original.open("rb") as stream:
            copyfileobj(stream, output, CHUNK_SIZE)
        original = pregap_image
    if _digest(original, "sha1") != track["outputSha1"]:
        raise ValueError(f"Patched disc checksum differs from the reviewed build: {member['name']}")
    return original


def _build_joined_disc(bundle, source, by_name, cue, track, patches, work):
    ordered = FILE_LINE.findall(cue)
    if len(ordered) != len(set(ordered)):
        raise ValueError("The source CUE repeats a track file")
    original = work / "joined.bin"
    with original.open("wb") as stream:
        for name in ordered:
            _write_verified(source, stream, by_name[name])
    if _digest(original, "sha1") != track["inputJoinedSha1"]:
        raise ValueError("The joined Redump image differs from the reviewed input")
    patched = _patch_steps(original, track, patches, work, RAW_CD_SECTOR_SIZE)
    if _digest(patched, "sha1") != track["outputSha1"]:
        raise ValueError("The patched joined image checksum differs from the reviewed build")
    cue_bytes = patches[track["joinedCue"]].read_bytes()
    image_name, = FILE_LINE.findall(cue_bytes.decode("cp1252"))
    cue_name = str(Path(image_name).with_suffix(".cue"))
    if (not safe_member(image_name) or Path(image_name).name != image_name or "\\" in image_name
            or not image_name.isprintable() or not image_name.lower().endswith(".bin")
            or not {image_name, cue_name}.isdisjoint(bundle.namelist())):
        raise ValueError("Invalid translated CUE file reference")
    with patched.open("rb") as stream, bundle.open(image_name, "w", force_zip64=True) as member:
        copyfileobj(stream, member, CHUNK_SIZE)
    with bundle.open(cue_name, "w") as member:
        member.write(cue_bytes)
    return cue_name


def _build_disc(bundle, members, disc, patches, work, rom_root):
    paths = {member["path"] for member in members}
    if len(paths) != 1 or not all(member["verified"] and member["size"] for member in members):
        raise ValueError(f"The verified disc is unavailable: {disc['archiveName']}")
    names = {member["name"] for member in members}
    if len(names) != len(members) or any(Path(name).name != name or "\\" in name or not safe_member(name)
                                        or not name.isprintable() or name in bundle.namelist() for name in names):
        raise ValueError(f"Conflicting disc member names: {disc['archiveName']}")
    data = _verified_data(members, disc)
    source_path = location_path(rom_root, paths.pop())
    if disc.get("imageMember"):
        if names != {data["name"]} or Path(data["name"]).suffix.lower() != ".iso":
            raise ValueError("Expected an archive containing one verified ISO")
        # Member paths and digests are checked as the ISO is streamed out of the source archive.
        with ZipFile(source_path) as source, TemporaryDirectory(dir=work) as directory:
            if [member.filename for member in source.infolist() if not member.is_dir()] != [data["name"]]:
                raise ValueError("The reviewed ISO archive contents changed")
            output = _patch_track(source, data, disc, patches, Path(directory))
            with output.open("rb") as stream, bundle.open(data["name"], "w", force_zip64=True) as member:
                copyfileobj(stream, member, CHUNK_SIZE)
        return data["name"]
    cue, = [member for member in members if Path(member["name"]).suffix.lower() == ".cue"]
    track_edits = {data["name"]: disc}
    for track in disc.get("additionalTracks", ()):
        member = _verified_data(members, track)
        if member["name"] in track_edits or track.get("inputIsoSha1"):
            raise ValueError("Invalid additional disc track patch")
        track_edits[member["name"]] = track
    with ZipFile(source_path) as source:
        input_names = [member.filename for member in source.infolist() if not member.is_dir()]
        if set(input_names) != names or len(input_names) != len(names):
            raise ValueError(f"Disc archive contents changed: {disc['archiveName']}")
        if source.getinfo(cue["name"]).file_size != cue["size"]:
            raise ValueError(f"Disc member size changed: {cue['name']}")
        cue_text = source.read(cue["name"]).decode("cp1252")
        if set(FILE_LINE.findall(cue_text)) != {
            name for name in names if Path(name).suffix.lower() == ".bin"
        }:
            raise ValueError(f"The cue sheet does not describe the archived tracks: {cue['name']}")
        if disc.get("joinedCue"):
            if sha1(cue_text.encode("cp1252")).hexdigest() != cue["sha1"]:
                raise ValueError("The source CUE checksum has changed")
            with TemporaryDirectory(dir=work) as directory:
                return _build_joined_disc(bundle, source, {member["name"]: member for member in members},
                                          cue_text, disc, patches, Path(directory))
        data_name, cue_content = data["name"], None
        if disc.get("inputIsoSha1"):
            if sha1(cue_text.encode("cp1252")).hexdigest() != cue["sha1"]:
                raise ValueError("The MODE1 cue sheet checksum has changed")
            data_name = str(Path(data_name).with_suffix(".iso"))
            if data_name in names or data_name in bundle.namelist():
                raise ValueError("Conflicting ISO track name")
            cue_content = _iso_cue(cue_text, data["name"], data_name)
        for member in members:
            with bundle.open(data_name if member == data else member["name"], "w", force_zip64=True) as output:
                if track := track_edits.get(member["name"]):
                    with TemporaryDirectory(dir=work) as directory:
                        original = _patch_track(source, member, track, patches, Path(directory))
                        with original.open("rb") as stream:
                            copyfileobj(stream, output, CHUNK_SIZE)
                elif member == cue and cue_content:
                    output.write(cue_content)
                else:
                    _write_verified(source, output, member)
    return cue["name"]


def _build_chd_disc(bundle, members, disc, patches, work, rom_root):
    with TemporaryDirectory(dir=work) as directory:
        root = Path(directory)
        verified = root / "verified.zip"
        with ZipFile(verified, "w") as archive:
            name = _build_disc(archive, members, disc, patches, root, rom_root)
        source = root / "image"
        source.mkdir()
        with ZipFile(verified) as archive:
            names = set(archive.namelist())
            for member in names:
                # The verified intermediate ZIP contains only flat disc files.
                if Path(member).name != member or not safe_member(member):
                    raise ValueError(f"Invalid patched disc member: {member}")
                with archive.open(member) as stream, (source / member).open("xb") as output:
                    copyfileobj(stream, output, CHUNK_SIZE)
        verified.unlink()

        descriptor = source / name
        referenced = {name}
        if descriptor.suffix.lower() == ".cue":
            def track_file(reference):
                if reference not in names or Path(reference).suffix.lower() not in {".bin", ".iso"}:
                    raise ValueError(f"Patched CUE references an unavailable track: {reference}")
                referenced.add(reference)
                return reference

            lines = descriptor.read_text(encoding="cp1252").splitlines()
            cue = rewrite_cue([line.strip() for line in lines if line.strip()], track_file)
            if len(referenced) == 1:
                raise ValueError("The patched CUE references no tracks")
            descriptor.write_text("\n".join(cue) + "\n", encoding="utf-8")

        chd = root / descriptor.with_suffix(".chd").name
        sidecars = sorted(names - referenced)
        if any(Path(member).suffix.lower() not in {".sbi", ".txt", ".nfo"} for member in sidecars):
            raise ValueError("The patched disc contains an unreferenced track")
        if not {chd.name, *sidecars}.isdisjoint(bundle.namelist()):
            raise ValueError("Conflicting CHD disc member names")
        create_cd_chd(descriptor, chd, codecs="cdzl,cdfl")
        for path in (chd, *(source / member for member in sidecars)):
            with path.open("rb") as stream, bundle.open(path.name, "w", force_zip64=True) as output:
                copyfileobj(stream, output, CHUNK_SIZE)
    return chd.name


def _store_artifact(directory, temporary, digest):
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / f"{digest}{temporary.suffix.lower()}"
    temporary.chmod(0o644)
    try:
        target.hardlink_to(temporary)
    except FileExistsError:
        if _digest(target, "sha256") != digest:
            temporary.replace(target)
    stat = target.stat()
    return {"size": stat.st_size, "mtimeNs": stat.st_mtime_ns, "sha256": digest}


def _project_archive(source, root, platform, review):
    name = Path(review["archive"])
    extension = name.suffix.lower()
    if name.name != review["archive"] or extension[1:] not in DISC_PATCH_ARCHIVES:
        raise ValueError("Invalid reviewed patch archive name")
    if not (page := review.get("archivePage")):
        return source / "translations" / RHDN_CONSOLES[platform] / "patches" / name
    downloaded = root / "sources" / name
    if downloaded.is_file():
        return downloaded
    cached = root / "patches" / f"{review['archiveSha256']}{extension}"
    if cached.is_file():
        return cached
    raise ValueError(f"Download {page} to {downloaded}")


def _publish_project(root, archive, review, title, signature, files, rom_root, metadata):
    plan = review["discs"]
    build = not review.get("patchOnly")
    disc_format = review.get("discFormat")
    if disc_format not in {None, "chd"}:
        raise ValueError(f"Unsupported patched disc format: {disc_format}")
    for disc in plan:
        _verified_data(files[signature, disc["archiveName"]], disc)
    with TemporaryDirectory(dir=root, prefix=".build-") as directory:
        work = Path(directory)
        local_patch = work / f"patch{archive.suffix.lower()}"
        copyfile(archive, local_patch)
        if _digest(local_patch, "sha256") != review["archiveSha256"]:
            raise ValueError("The source patch archive checksum changed")
        if prepared := review.get("preparedDiscSha256"):
            disc_path = root / "discs" / f"{prepared}.zip"
            if not build or not re.fullmatch(r"[0-9a-f]{64}", prepared) or _digest(disc_path, "sha256") != prepared:
                raise ValueError("The prepared disc set checksum has changed")
            stat = disc_path.stat()
            disc_set = {"size": stat.st_size, "mtimeNs": stat.st_mtime_ns, "sha256": prepared}
        elif build:
            patches = _extract_patches(local_patch, plan, work)
            translated = work / "translated.zip"
            build_disc = _build_chd_disc if disc_format == "chd" else _build_disc
            compression = ZIP_STORED if disc_format == "chd" else ZIP_DEFLATED
            with ZipFile(translated, "w", compression=compression, compresslevel=1) as bundle:
                launches = [build_disc(bundle, files[signature, disc["archiveName"]], disc, patches, work, rom_root)
                            for disc in plan]
                if len(launches) > 1:
                    with bundle.open("Play.m3u", "w") as playlist:
                        playlist.write(("\n".join(launches) + "\n").encode("utf-8"))
            disc_set = _store_artifact(root / "discs", translated, _digest(translated, "sha256"))
        patch = _store_artifact(root / "patches", local_patch, review["archiveSha256"])
    tag = " ".join(item for item in (metadata["language"], metadata["version"]) if item)
    extension = ".chd.zip" if disc_format == "chd" else ".zip"
    filename = re.sub(r'[/\\\x00-\x1f\x7f]', "_", f"{title} [{tag}]{extension}")
    fingerprint = f"disc-set\0{signature}\0{patch['sha256']}\0" + (disc_set["sha256"] if build else "")
    return {
        **metadata, **patch, "key": sha256(fingerprint.encode()).hexdigest(), "signatures": [signature],
        "format": archive.suffix.lower()[1:], "filename": re.sub(r"^\[\d+\]", "", review["archive"]),
        "layout": DISC_LAYOUT, "evidence": review.get("evidence", "verified-disc-build" if build else "patch-release"),
        "baseDiscs": [{key: disc[key] for key in ("archiveName", "inputSha1", "outputSha1") if key in disc}
                      for disc in plan],
        **({"discSet": {**disc_set, "filename": filename}} if build else {}),
    }


def sync_disc_translations(source, root, rom_root, *, platform, report=None, workers=1):
    review_path = PROJECT_ROOT / "reference" / f"{platform}_translation_reviews.json"
    reviews = json.loads(review_path.read_text(encoding="utf-8"))["projects"]
    console_keys = {row["consolekey"]: row["consoleid"] for row in _dump_rows(source, "console")}
    console = console_keys[RHDN_CONSOLES[platform]]
    rows = {str(row["transkey"]): row for row in _dump_rows(source, "transdata") if row["consolekey"] == console}
    languages = {row["id"]: unescape(row["name"]) for row in _dump_rows(source, "language")}
    statuses = {row["id"]: row["description"] for row in _dump_rows(source, "patchstatus")}
    selected = [rows[key] for project, review in reviews.items() if (key := str(review.get("rhdnId", project))) in rows]
    authors = _translation_authors(source, selected)

    engine = create_database_engine()
    try:
        with engine.connect().execution_options(isolation_level="REPEATABLE READ") as connection, connection.begin():
            connection.exec_driver_sql("SET TRANSACTION READ ONLY")
            bases, files, markets = _reviewed_bases(connection, platform, reviews)
    finally:
        engine.dispose()
    if platform == "playstation":
        reviews = {key: project for key, project in reviews.items() if project.get("market", "NA") in markets}
    root.mkdir(parents=True, exist_ok=True)

    def build_project(item):
        project, review = item
        try:
            row = rows.get(str(review.get("rhdnId", project)))
            names = tuple(disc["archiveName"] for disc in review["discs"])
            if len(matches := bases.get(names, {})) != 1:
                raise ValueError("The reviewed disc set is unavailable or ambiguous")
            (signature, title), = matches.items()
            archive = _project_archive(source, root, platform, review)
            metadata = {
                "rhdnId": row["transkey"], "title": title, "language": languages[row["language"]],
                "authors": review.get("authors", authors.get(row["transkey"], [])),
                "version": review.get("version", unescape(row["patchver"] or "").strip()),
                "status": statuses[row["patchstatus"]],
                "releasedAt": review.get("releasedAt", row["patchrel_unix"] or 0),
            } if row else {**review["projectMetadata"], "title": title}
            if source_url := review.get("sourceUrl"):
                metadata["sourceUrl"] = source_url
            return project, _publish_project(root, archive, review, title, signature, files, rom_root, metadata), None
        except (ArchiveError, BadZipFile, KeyError, NotImplementedError, OSError, RuntimeError, ValueError) as error:
            return project, None, str(error)

    records, failures = [], {}
    with ThreadPoolExecutor(max_workers=workers) as executor:
        for project, record, error in executor.map(build_project, reviews.items()):
            if record is None:
                failures[project] = error
            else:
                records.append(record)

    records.sort(key=translation_order)
    builds = [record for record in records if record.get("discSet")]
    summary = {"sourceRecords": len(rows), "reviewedProjects": len(reviews), "matchedProjects": len(records),
               "discDownloads": len(builds), "patchedDiscs": sum(len(record["baseDiscs"]) for record in builds),
               "languages": dict(Counter(record["language"] for record in records)),
               "failures": failures}
    if report is not None:
        write_report(report, {"summary": summary, "translations": records})
    if not records:
        raise ValueError(f"No reviewed disc translations could be built: {failures}")
    write_report(root / INDEX_NAME, {"version": INDEX_VERSION, "translations": records})
    return summary
