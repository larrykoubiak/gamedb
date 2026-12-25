"""Turn verified TI-99 software-list chips into one cartridge, preserving GROM offsets."""

from hashlib import sha1
from io import BytesIO
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile, ZipInfo


def reference(node, record):
    parts = node.findall("part")
    if len(parts) != 1 or node.find("info[@name='comment'][@value='Requires disk']") is not None:
        return None
    pcb = parts[0].find("feature[@name='pcb']")
    if pcb is None or pcb.get("value") not in {"standard", "paged16k"}:
        return None
    board = {"pcb": "paged" if pcb.get("value") == "paged16k" else "standard", "chips": []}
    disks = []
    for area in parts[0].findall("dataarea"):
        kind = area.get("name")
        if kind not in {"rom", "grom"}:
            return None
        for rom in area.findall("rom"):
            offset = int(rom.get("offset", "0"), 0)
            size = int(rom.get("size", "0"), 0)
            if (rom.get("status", "good") != "good" or rom.get("loadflag") or not rom.get("sha1")
                    or not 0 < size <= 8192 or offset % 8192 or not 0 <= offset < 40960):
                return None
            if kind == "rom" and offset and (board["pcb"] != "paged" or offset != 8192):
                return None
            board["chips"].append([kind, offset])
            disks.append({"member": rom.get("name"), "size": size, "crc": rom.get("crc"),
                          "sha1": rom.get("sha1"), "status": "good"})
    if disks and len({tuple(c) for c in board["chips"]}) == len(disks):
        return {"record": record, "board": board, "disks": disks}


def resolve_cartridge(ref, index, root):
    archive = "isos/MESS/ROMs/" + ref["record"] + ".zip"
    members = []
    for chip, (kind, offset) in zip(ref["disks"], ref["board"]["chips"], strict=True):
        options = [name for path, name in index.get((chip["crc"], chip["size"]), ())
                   if path == archive and Path(name).name == name and name.lower().endswith(".bin")]
        if not options and kind == "grom":
            # Older MESS packages store the GROMs together in 8 KiB banks.
            # Check each populated range against its independent chip digest.
            path = root / archive
            if not path.is_file() or path.resolve(strict=True) != path:
                return None
            with ZipFile(path) as z:
                files = [m for m in z.infolist() if m.filename.lower().endswith("g.bin")
                         and Path(m.filename).name == m.filename and offset + chip["size"] <= m.file_size <= 40960]
                if len(files) != 1:
                    return None
                raw = z.read(files[0])
            if sha1(raw[offset:offset + chip["size"]]).hexdigest() != chip["sha1"]:
                return None
            members.append({"path": archive, "member": files[0].filename, "size": len(raw), "offset": offset,
                            "length": chip["size"], "sha1": chip["sha1"]})
            continue
        if len(options) != 1:
            return None
        members.append({"path": archive, "member": options[0], "size": chip["size"], "sha1": chip["sha1"]})
    return ({"format": "RPK", "collection": "MESS"},
            {"record": ref["record"], "members": members, "board": ref["board"]})


def cartridge(board, images):
    sockets = {}
    for (kind, offset), image in sorted(zip(board["chips"], images, strict=True)):
        if kind == "grom":
            data = sockets.setdefault("grom", bytearray())
            if offset < len(data) or offset > 32768:
                raise ValueError("Invalid GROM offset")
            data.extend(bytes(offset - len(data)) + image)
        else:
            sockets["rom2" if offset else "rom"] = image
    root = ET.Element("romset")
    resources = ET.SubElement(root, "resources")
    pcb = ET.SubElement(ET.SubElement(root, "configuration"), "pcb", type=board["pcb"])
    output = BytesIO()
    with ZipFile(output, "w") as archive:
        for name, image in sockets.items():
            ET.SubElement(resources, "rom", id=name, file=name + ".bin")
            ET.SubElement(pcb, "socket", id=name + "_socket", uses=name)
            archive.writestr(ZipInfo(name + ".bin"), image)
        archive.writestr(ZipInfo("layout.xml"), ET.tostring(root))
    return output.getvalue()
