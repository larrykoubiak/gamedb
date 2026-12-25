from contextlib import closing
from hashlib import sha1
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from io import BytesIO
from threading import Thread
from unittest.mock import Mock
from zipfile import ZipFile

import pytest

from gamedb.catalog.computer_disks import FOLDERS
from gamedb.catalog.computer_sets import directory, write_set
from gamedb.explorer.server import ExplorerHandler


@pytest.mark.parametrize(("platform", "fmt"), [
    ("atarist", "STX"), ("amiga", "ADF"), ("amiga", "IPF"), ("c64", "D64"), ("atari8", "ATR"), ("pc98", "FDD"),
])
def test_download_checks_api_key_release_set_membership_and_content(tmp_path, platform, fmt):
    release, key = "a" * 32, "b" * 64
    if platform in FOLDERS:
        source, folder = FOLDERS[platform][fmt]
        filename = "Example." + fmt.lower()
        file = tmp_path / folder / "Example.zip"
        file.parent.mkdir(parents=True)
        with ZipFile(file, "w") as archive:
            archive.writestr(filename, b"test")
        item = {
            "title": "Example", "format": fmt, "collection": source, "market": "Germany",
            "disks": [{"archive": file.name, "member": filename, "sha1": sha1(b"test").hexdigest(), "size": 4}],
        }
    else:
        folder = directory(tmp_path, platform, create=True)
        row = {"key": release, "titles": ["Example"], "market": "Germany"}
        entry = write_set(folder, platform, row, {"format": fmt, "collection": "TOSEC"}, [b"test"], {})
        item = dict(entry["set"], release=release, title="Example", market="Germany")
        key = item["key"]
        disk, = item["disks"]
        file, filename = folder / disk["archive"], disk["member"]
    api = f"/api/v1/{platform}/releases/{release}/disk-sets/{key}/download"
    with ThreadingHTTPServer(("127.0.0.1", 0), ExplorerHandler) as server:
        server.rom_root = tmp_path
        server.repository = Mock()
        server.repository.computer_disk_set.side_effect = lambda p, r, k: (
            item if (p, r, k) == (platform, release, key) else None
        )
        server.api_key = "x" * 40
        thread = Thread(target=server.serve_forever)
        thread.start()

        def request(url, token=None):
            with closing(HTTPConnection(*server.server_address, timeout=5)) as client:
                client.request("GET", url, headers={"Authorization": "Bearer " + token} if token else {})
                response = client.getresponse()
                return response.status, response.read()

        try:
            assert request(api)[0] == 401
            server.repository.computer_disk_set.assert_not_called()
            assert request(api.replace(release, "d" * 32), server.api_key)[0] == 404
            alternate = "amiga" if platform == "atarist" else "atarist"
            assert request(api.replace(platform, alternate), server.api_key)[0] == 404
            assert request(api + "?base=" + "e" * 64, server.api_key)[0] == 404
            status, body = request(api, server.api_key)
            assert status == 200
            with ZipFile(BytesIO(body)) as archive:
                assert archive.namelist() == [filename]
                assert archive.read(filename) == b"test"
            with ZipFile(file, "w") as archive:
                archive.writestr(filename, b"oops")
            assert request(api, server.api_key)[0] == 409
            file.unlink()
            assert request(api, server.api_key)[0] == 409
        finally:
            server.shutdown()
            thread.join()
