from types import SimpleNamespace

from gamedb.explorer import disc_audio
from gamedb.explorer.disc_audio import cue_audio_tracks


def test_only_split_audio_tracks_are_exposed_and_index_01_skips_the_pregap():
    cue = b'''
FILE "data.bin" BINARY
  TRACK 01 MODE1/2352
    INDEX 01 00:00:00
FILE "music.bin" BINARY
  TRACK 02 AUDIO
    INDEX 00 00:00:00
    INDEX 01 00:02:00
FILE "joined.bin" BINARY
  TRACK 03 AUDIO
    INDEX 01 00:00:00
  TRACK 04 AUDIO
    INDEX 01 01:00:00
'''
    files = [{"memberPath": name, "size": 2352 * 300, "sha1": "a" * 40}
             for name in ("data.bin", "music.bin", "joined.bin")]

    assert cue_audio_tracks(cue, files) == {"02": ("music.bin", 2352 * 300, "a" * 40, 2352 * 150)}


def test_playstation_disc_audio_fills_release_without_rip(monkeypatch):
    with_rip, without_rip = "a" * 32, "b" * 32
    package_key = "c" * 32
    manifest = {
        "system": {"manufacturer": "Sony", "name": "PlayStation"},
        "packages": [{"packageSignature": package_key}],
    }
    checked = []

    def load_manifest(signature):
        checked.append(signature)
        return manifest

    handler = SimpleNamespace(_load_install_manifest=load_manifest)
    monkeypatch.setattr(disc_audio, "_package_tracks", lambda package: {"02": ()})
    game = {
        "title": "Game",
        "soundtrackLinks": [{"releases": ["with-rip"]}],
        "releases": [
            {"key": key, "status": "matched", "archives": [
                {"signature": signature, "installManifestUrl": "/install"}
            ]}
            for key, signature in (("with-rip", with_rip), ("without-rip", without_rip))
        ],
    }

    album, = disc_audio.disc_soundtracks(handler, "playstation", game)

    assert checked == [without_rip]
    assert album["releases"] == ["without-rip"]
    assert album["collection"] == "Disc audio"
    assert disc_audio.DISC_AUDIO_PATH.fullmatch(album["assets"][0]["url"]).groups() == (
        "playstation", without_rip, package_key, "02",
    )
    assert disc_audio._disc_manifest(handler, "megadrive", without_rip) is None
