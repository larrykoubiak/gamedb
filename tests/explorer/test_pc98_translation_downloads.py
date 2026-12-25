from contextlib import closing
from hashlib import sha256
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from io import BytesIO
from threading import Thread
from unittest.mock import Mock
from zipfile import ZipFile

from gamedb.catalog.pc98_translations import library
from gamedb.explorer.server import ExplorerHandler


def test_translation_download_checks_release_and_serves_a_stable_playlist(tmp_path):
    source = library(tmp_path) / "Example.zip"
    source.parent.mkdir(parents=True)
    disks = [f"Example (Disk {n}).hdm" for n in (1, 2)]
    with ZipFile(source, "w") as archive:
        for disk in reversed(disks):
            archive.writestr(disk, disk.encode())
        archive.writestr("Notes.txt", "Credits")
    release = "a" * 32
    key = sha256(source.read_bytes()).hexdigest()
    item = {"key": key, "market": "Japan", "filename": source.name, "playlist": disks}
    path = f"/api/v1/pc98/releases/{release}/translations/{key}/download"

    def lookup(platform, target, digest, *, translation=False):
        if translation and (platform, target, digest) == ("pc98", release, key):
            return item
        return None

    with ThreadingHTTPServer(("127.0.0.1", 0), ExplorerHandler) as server:
        server.rom_root = tmp_path
        server.api_key = "x" * 40
        server.repository = Mock()
        server.repository.computer_disk_set.side_effect = lookup
        thread = Thread(target=server.serve_forever)
        thread.start()

        def request(url, *, auth=True, **headers):
            if auth:
                headers["Authorization"] = "Bearer " + server.api_key
            with closing(HTTPConnection(*server.server_address, timeout=5)) as client:
                client.request("GET", url, headers=headers)
                response = client.getresponse()
                return response.status, response.getheader("ETag"), response.read()

        try:
            assert request(path, auth=False)[0] == 401
            server.repository.computer_disk_set.assert_not_called()
            assert request(path.replace(release, "b" * 32))[0] == 404
            assert request(path.replace("pc98", "amiga"))[0] == 404
            assert request(path.replace("translations", "disk-sets"))[0] == 404
            status, etag, body = request(path)
            assert status == 200 and etag == f'"{sha256(body).hexdigest()}"'
            with ZipFile(BytesIO(body)) as archive:
                assert archive.read("Example.m3u").decode().splitlines() == disks
                assert archive.read("Notes.txt") == b"Credits"
            assert request(path, Range="bytes=23-") == (206, etag, body[23:])
            assert sha256(source.read_bytes()).hexdigest() == key
            source.write_bytes(b"Changed")
            assert request(path)[0] == 409
        finally:
            server.shutdown()
            thread.join()
