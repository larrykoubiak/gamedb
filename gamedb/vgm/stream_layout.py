"""Stage archive-local files needed to decode vgmstream tracks."""

from functools import lru_cache
from pathlib import PurePosixPath
import re
from shutil import copyfileobj

from gamedb.exo.media import location_path

from .archives import members, open_vgm_location


MAX_RECIPE_SIZE = 64 * 1024
FILE_FIELDS = {"body_file", "header_file", "name_table"}
PLAYLIST_FIELDS = {"mode", "loop_mode", "loop_start_segment", "loop_end_segment", "commands", "group"}
PAIRED_EXTENSIONS = {".mpf": (".mus",), ".mus": (".mpf",), ".skx": (".tbl",), ".str": (".wav", ".sth")}


def relative_stream_path(name):
    path = PurePosixPath(name)
    if (not path.parts or path.is_absolute() or ".." in path.parts
            or any(character in name for character in "\\:\r\n\x00")):
        raise ValueError("Invalid soundtrack companion path")
    return path


def _relative_member(name):
    try:
        relative_stream_path(name)
    except ValueError:
        return False
    return True


@lru_cache(maxsize=32)
def _members(path, archive_format, mtime_ns, size):
    stat = path.stat()
    if (stat.st_mtime_ns, stat.st_size) != (mtime_ns, size):
        raise ValueError("Soundtrack archive changed")
    entries = {}
    for position, name, length in members(path, archive_format, accept_member=_relative_member):
        folded = name.casefold()
        # Treat case-folded duplicates as ambiguous.
        entries[folded] = None if folded in entries else (position, name, length)
    return entries


def _read_member(location, entry):
    position, name, length = entry
    return {**location, "member_no": position, "member_name": name, "size_bytes": length}


def _archive_entries(root, location):
    if not location.get("archive_format") or not location["member_no"]:
        raise ValueError("Soundtrack recipes must refer to one archive")
    source = location_path(root, location["source_path"])
    return _members(source, location["archive_format"], location["mtime_ns"], location["archive_size_bytes"])


def _read_recipe(root, location):
    if location["size_bytes"] > MAX_RECIPE_SIZE:
        raise ValueError("Soundtrack recipe is too large")
    with open_vgm_location(root, location) as stream:
        return stream.read().decode("utf-8-sig")


def _copy_reference(root, location, entries, parent, reference, destination):
    entry = entries.get((parent / reference).as_posix().casefold())
    if entry is None:
        raise ValueError("Soundtrack companion file is unavailable")
    member = _read_member(location, entry)
    if not destination.exists():
        destination.parent.mkdir(parents=True, exist_ok=True)
        with open_vgm_location(root, member) as stream, destination.open("xb") as target:
            copyfileobj(stream, target)
    return member


def _stage_file_map(root, location, entries, parent, map_name, original):
    entry = entries.get((parent / map_name).as_posix().casefold())
    if entry is None:
        return False
    mapping = _read_recipe(root, _read_member(location, entry))
    references = set()
    for line in mapping.splitlines():
        _, separator, value = line.partition("#")[0].partition(":")
        if separator:
            references.update(relative_stream_path(part.strip()) for part in value.split(",") if part.strip())
    for reference in references:
        if reference.suffix.casefold() in {".txtm", ".txtp", ".txth"}:
            raise ValueError("Nested soundtrack file maps are unsupported")
        _copy_reference(root, location, entries, parent, reference, original.parent.joinpath(*reference.parts))
    original.parent.joinpath(*map_name.parts).write_text(mapping, encoding="utf-8")
    return True


def _stage_paired_file(root, location, entries, parent, original):
    name = PurePosixPath(original.name)
    suffix = name.suffix.casefold()
    choices = [name.with_suffix(extension) for extension in PAIRED_EXTENSIONS.get(suffix, ())]
    if suffix == ".str" and name.with_suffix("").suffix.casefold() in {".wav", ".wma"}:
        choices.insert(0, name.with_suffix(""))
    for companion in choices:
        if entry := entries.get((parent / companion).as_posix().casefold()):
            destination = original.with_name(companion.name)
            _copy_reference(root, location, entries, parent, companion, destination)
            archived_name = PurePosixPath(entry[1]).name
            if archived_name != companion.name and not original.with_name(archived_name).exists():
                original.with_name(archived_name).hardlink_to(destination)
            return True
    return False


def _stage_header(root, location, entries, parent, destination, header, audio_name=None):
    lines = []
    for line in header.splitlines():
        lines.append(line)
        field, _, value = line.partition("#")[0].partition("=")
        field, value = field.strip(), value.strip()
        if field not in FILE_FIELDS or not value or (value == "*" and field != "name_table"):
            continue
        if re.fullmatch(r"\*\.[A-Za-z0-9_]+", value):
            reference = (audio_name or PurePosixPath(destination.stem)).with_suffix(value[1:])
        else:
            reference = relative_stream_path(".names.txt" if value == "*" else value)
        if reference == audio_name:
            continue
        if reference.suffix.casefold() in {".txtp", ".txth"} and field != "name_table":
            raise ValueError("Nested soundtrack recipes are unsupported")
        if reference.name == ".txtm" and field != "name_table":
            if not _stage_file_map(root, location, entries, parent, reference, destination):
                raise ValueError("Soundtrack companion file map is unavailable")
            continue
        name = reference
        if field == "name_table" and reference.suffix.casefold() not in {".txt", ".txth"}:
            name = reference.with_name(reference.name + ".txt")
            lines[-1] = f"name_table = {name.as_posix()}"
        _copy_reference(root, location, entries, parent, reference, destination.parent.joinpath(*name.parts))
    destination.write_text("\n".join(lines) + "\n", encoding="utf-8")


def stage_stream_companions(root, location, original):
    """Restore a track's archived TXTH header or companion-file mapping."""
    archive_format = location.get("archive_format")
    if not archive_format or not location["member_no"]:
        return False
    entries = _archive_entries(root, location)
    member = relative_stream_path(location["member_name"])
    parent = member.parent
    header_names = ((f"{member.name}.txth", f"{original.name}.txth"),
                    (f"{member.suffix}.txth", f"{original.suffix}.txth"), (".txth", ".txth"))
    for source_name, output_name in header_names:
        if entry := entries.get((parent / source_name).as_posix().casefold()):
            break
    else:
        staged = _stage_paired_file(root, location, entries, parent, original)
        return _stage_file_map(root, location, entries, parent, PurePosixPath(".txtm"), original) or staged
    header = _read_recipe(root, _read_member(location, entry))
    _stage_header(root, location, entries, parent, original.with_name(output_name), header, PurePosixPath(original.name))
    return True


def stage_stream_recipe(root, location, original):
    """Materialize an archive-local TXTP playlist or standalone TXTH recipe."""
    entries = _archive_entries(root, location)
    parent = relative_stream_path(location["member_name"]).parent
    recipe = _read_recipe(root, location)
    if original.suffix.casefold() == ".txth":
        _stage_header(root, location, entries, parent, original, recipe)
        return
    references = set()
    for line in recipe.splitlines():
        filename = line.partition("#")[0].strip()
        field, separator, _ = filename.partition("=")
        if filename and not (separator and field.strip() in PLAYLIST_FIELDS):
            references.add(relative_stream_path(filename))
    if not references:
        raise ValueError("Soundtrack playlist has no archive-local tracks")
    for reference in references:
        if reference.suffix.casefold() in {".txtp", ".txth", ".txtm"}:
            raise ValueError("Nested soundtrack playlists are unsupported")
        path = original.parent.joinpath(*reference.parts)
        member = _copy_reference(root, location, entries, parent, reference, path)
        stage_stream_companions(root, member, path)
    original.write_text(recipe, encoding="utf-8")
