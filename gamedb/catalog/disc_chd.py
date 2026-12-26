"""Convert a validated CD image to a verified CHD."""

import re
import subprocess


CD_CODECS = "cdlz,cdzl,cdfl"
_CUE_LINE = re.compile(r"([A-Za-z]+)(?:[ \t]+(.*))?")
_CUE_FILE = re.compile(r'(?:"([^"]+)"|([^"\s]+))[ \t]+(BINARY|MOTOROLA|WAVE)', re.I)


def rewrite_cue(lines, track_file):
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


def create_cd_chd(image, chd, *, executable="chdman", codecs=CD_CODECS):
    try:
        subprocess.run(
            [executable, "createcd", "-i", str(image), "-o", str(chd), "-c", codecs, "-np", "2"],
            check=True, capture_output=True, timeout=600,
        )
        subprocess.run([executable, "verify", "-i", str(chd)], check=True, capture_output=True, timeout=600)
    except subprocess.CalledProcessError as error:
        detail = (error.stderr or b"")[-512:].decode(errors="replace").strip()
        raise ValueError(detail or "chdman could not prepare the disc image") from error
    except subprocess.TimeoutExpired as error:
        raise ValueError("chdman timed out on the disc image") from error
