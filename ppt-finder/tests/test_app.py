import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from app import create_app, routes
from app.core import config, indexer
from app.core.resources import ArchiveSlice
from app.services.song_search import SongSearch
from ppt_finder import parse_options


class OperatorTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(scratch.cleanup)
        root = Path(scratch.name)
        self.library = root / "songs"
        self.library.mkdir()
        self.deck = self.library / "124 Cântare.ppt"
        self.deck.write_bytes("Har minunat".encode("utf-16-le"))
        manager = indexer.IndexManager()
        for override in (
            patch.object(config, "CONFIG_FILE", str(root / "config.txt")),
            patch.object(config, "APP_DIR", str(root)),
            patch.object(indexer, "INDEX_FILE", str(root / "index.json")),
            patch.object(routes, "indexer", manager),
            patch.object(routes, "song_search", SongSearch(manager)),
            patch("app.indexer", manager),
            patch.dict(os.environ, {"PPT_FINDER_COM_ENABLED": "0"}),
        ):
            override.start()
            self.addCleanup(override.stop)
        self.assertTrue(config.save_config([str(self.library)]))
        self.manager = manager
        manager._index_files()
        self.client = create_app().test_client()

    def test_cached_response_tracks_index_and_folder_changes(self):
        url = "/api/search?q=cantare"
        with patch.object(self.manager, "search", wraps=self.manager.search) as search:
            results = self.client.get(url).get_json()["results"]
            self.assertEqual(results[0]["path"], str(self.deck))
            self.assertEqual(self.client.get(url).get_json()["results"], results)
            self.assertEqual(search.call_count, 1)
            self.assertTrue(config.save_config([str(self.library.parent / "song")]))
            self.assertEqual(self.client.get(url).get_json()["results"], [])
            self.assertTrue(config.save_config([str(self.library)]))
            self.deck.unlink()
            self.manager._index_files()
            self.assertEqual(self.client.get(url).get_json()["results"], [])
            self.assertEqual(self.client.get("/api/reveal", query_string={"path": self.deck}).status_code, 404)

    def test_cache_size_and_access(self):
        remote = {"REMOTE_ADDR": "192.0.2.1"}
        self.assertEqual(self.client.get("/api/search?q=124", environ_overrides=remote).status_code, 403)
        response = self.client.get("/api/search?q=124", environ_overrides=remote,
                                   headers={"X-PPT-Access-Code": routes.REMOTE_ACCESS_CODE})
        self.assertTrue(response.get_json()["is_numeric"])
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        for i in range(75):
            routes.song_search.response(str(i))
        self.assertLessEqual(len(routes.song_search._entries), routes.song_search.MAX_ENTRIES)
        self.assertEqual(sum(map(len, routes.song_search._entries.values())), routes.song_search._size)
        self.assertLessEqual(routes.song_search._size, routes.song_search.MAX_BYTES)
        self.assertEqual(self.client.get("/voice", environ_overrides=remote).status_code, 403)
        self.assertEqual(self.client.post("/api/voice/start").status_code, 403)
        self.assertEqual(self.client.get("/api/voice/status").get_json()["state"], "idle")

    def test_text_to_com_handoff_only_on_success(self):
        slides = self.client.get("/api/slides/local", query_string={"path": self.deck}).get_json()
        self.assertEqual(slides[0]["text"], "Har minunat")
        self.client.post("/api/projection/session", json={"slides": slides})
        self.addCleanup(self.client.post, "/api/projection/session/clear")
        data = {"path": str(self.deck), "mode": "powerpoint"}
        self.assertEqual(self.client.post("/api/open", json=data).status_code, 409)
        with patch.object(routes, "com_enabled", return_value=True), \
                patch.object(routes, "open_powerpoint_presentation", side_effect=[(False, "Busy"), (True, "OK")]):
            self.assertEqual(self.client.post("/api/open", json=data).status_code, 503)
            self.assertEqual(self.client.get("/api/remote/status").get_json()["mode"], "projection")
            self.assertEqual(self.client.post("/api/open", json=data).status_code, 200)
            self.assertFalse(self.client.get("/api/projection/session").get_json()["active"])


class PackageTests(unittest.TestCase):
    def test_launch_modes(self):
        defaults = parse_options([])
        self.assertFalse(defaults.server or defaults.com or defaults.voice)
        args = parse_options(["--server", "--ppt-port", "9200", "--voice-port", "9201"])
        self.assertTrue(args.server)
        self.assertEqual((args.ppt_port, args.voice_port), (9200, 9201))

    def test_embedded_file_is_bounded(self):
        stream = io.BytesIO()
        with ZipFile(stream, "w") as archive:
            archive.writestr("data", json.dumps([1, 2]))
        data = stream.getvalue()
        source = io.BytesIO(b"header" + data + b"trailer")
        with io.BufferedReader(ArchiveSlice(source, 6, len(data))) as entry:
            self.assertEqual(entry.read(), data)
            with ZipFile(entry) as archive:
                self.assertEqual(json.loads(archive.read("data")), [1, 2])


if __name__ == "__main__":
    unittest.main()
