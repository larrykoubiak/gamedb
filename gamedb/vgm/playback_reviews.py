"""Preserve checked playback choices for local PlayStation 2 soundtrack sets."""

from functools import cache
import json

from gamedb.config import PROJECT_ROOT


@cache
def ps2_playback_reviews():
    path = PROJECT_ROOT / "reference/playstation2_soundtrack_playback.json"
    return json.loads(path.read_text(encoding="utf-8"))


def apply_playback_review(assets, review):
    streams = review.get("streams", {})
    downloads = set(review.get("downloads", ()))
    preferred = review.get("preferred")
    for asset in assets:
        identity = asset["member_name"] or asset["source_path"]
        if identity in streams:
            asset.update(format="vgmstream", kind="track", playable=False)
            if extension := streams[identity]:
                asset["streamExtension"] = extension
            if header := review.get("header"):
                asset["streamHeader"] = header
        elif identity in downloads:
            asset.update(kind="support", playable=False)
        if identity == preferred:
            asset["preferred"] = True
