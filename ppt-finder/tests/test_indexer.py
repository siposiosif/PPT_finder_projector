import io
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile

from app.core import indexer


def write_deck(path, lyric):
    with ZipFile(path, "w") as archive:
        archive.writestr("ppt/presentation.xml", """
            <p:presentation xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"
                xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
              <p:sldIdLst><p:sldId r:id="empty"/><p:sldId r:id="song"/></p:sldIdLst>
            </p:presentation>""")
        archive.writestr("ppt/_rels/presentation.xml.rels", """
            <Relationships>
              <Relationship Id="song" Type="/slide" Target="slides/slide1.xml"/>
              <Relationship Id="empty" Type="/slide" Target="slides/slide2.xml"/>
            </Relationships>""")
        archive.writestr("ppt/slides/slide2.xml", "<slide/>")
        archive.writestr("ppt/slides/slide1.xml", f"""
            <slide xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">
              <a:p><a:r><a:t>{lyric}</a:t></a:r></a:p>
            </slide>""")


class IndexerTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.folder = self.root / "songs"
        self.folder.mkdir()
        self.path = self.folder / "12 Cântare.pptx"
        self.cache = self.root / "index.json"
        self.folders = [str(self.folder)]
        for override in (patch.object(indexer, "INDEX_FILE", str(self.cache)),
                         patch.object(indexer, "load_config", return_value=self.folders)):
            override.start()
            self.addCleanup(override.stop)
        self.manager = indexer.IndexManager()

    def test_round_trip_no_op_rename_and_delete(self):
        write_deck(self.path, "Bucurie")
        (self.folder / "~$temp.ppt").touch()
        sub = self.folder / "sub"
        sub.mkdir()
        legacy = sub / "ABC.PPT"
        legacy.write_bytes("Cerul senin".encode("utf-16-le"))
        self.folders.append(str(sub))
        with patch.object(self.manager, "save_index", wraps=self.manager.save_index) as save:
            self.manager._index_files()
            save.assert_called_once()
        self.assertNotIn("norm_lines", json.loads(self.cache.read_text(encoding="utf-8"))[str(self.path)])
        other = indexer.IndexManager()
        self.assertTrue(other.load_index())
        self.assertEqual(self.manager.index_data, other.index_data)
        self.assertEqual(self.manager.resolved_paths, other.resolved_paths)
        self.assertEqual(len(other.index_data), 2)
        self.assertEqual(other.search("cerul")[0][0]["path"], str(legacy))
        self.assertEqual(other.get_document(str(self.path))["slides"],
                         [{"label": "Slide 1", "text": ""}, {"label": "Slide 2", "text": "Bucurie"}])
        generation = other.generation
        with (patch.object(other, "save_index") as save,
              patch.object(other.search_index, "build_from_documents") as build,
              patch.object(indexer, "_read_document") as read):
            other._index_files()
            save.assert_not_called()
            build.assert_not_called()
            read.assert_not_called()
        self.assertEqual(other.generation, generation)

        renamed = self.path.rename(self.folder / "13 Altul.pptx")
        legacy.unlink()
        other._index_files()
        self.assertGreater(other.generation, generation)
        self.assertFalse(other.search("#12")[0])
        self.assertFalse(other.search("cerul")[0])
        self.assertEqual(other.search("#13")[0][0]["path"], str(renamed))
        self.assertEqual(set(other.resolved_paths), {str(renamed)})
        self.assertEqual(set(json.loads(self.cache.read_text(encoding="utf-8"))), {str(renamed)})

    def test_changed_lyrics_replace_old_postings_only_after_extraction(self):
        write_deck(self.path, "Bucurie")
        self.manager._index_files()
        generation = self.manager.generation
        mtime = self.path.stat().st_mtime + 10
        write_deck(self.path, "Speranță")
        os.utime(self.path, (mtime, mtime))
        entered, resume = threading.Event(), threading.Event()
        extract = indexer.extract_pptx_slides

        def delayed_read(path):
            entered.set()
            resume.wait(5)
            return extract(path)

        with patch.object(indexer, "extract_pptx_slides", delayed_read):
            worker = threading.Thread(target=self.manager._index_files)
            worker.start()
            try:
                self.assertTrue(entered.wait(5))
                self.assertTrue(self.manager.search("bucurie")[0])
                self.assertEqual(self.manager.generation, generation)
            finally:
                resume.set()
                worker.join(5)
        self.assertFalse(worker.is_alive())
        self.assertGreater(self.manager.generation, generation)
        self.assertTrue(self.manager.search("speranta")[0])
        self.assertFalse(self.manager.search("bucurie")[0])

    def test_unavailable_directory_and_failed_extraction_keep_prior_record(self):
        write_deck(self.path, "Bucurie")
        self.manager._index_files()
        generation = self.manager.generation
        self.path.write_bytes(b"partial write")
        mtime = self.path.stat().st_mtime + 10
        os.utime(self.path, (mtime, mtime))
        self.manager._index_files()
        self.assertTrue(self.manager.search("bucurie")[0])
        self.folder.rename(self.root / "offline")
        self.manager._index_files()
        self.assertEqual(self.manager.generation, generation)
        self.assertTrue(self.manager.search("bucurie")[0])
        self.folders.clear()
        self.manager._index_files()
        self.assertFalse(self.manager.search("bucurie")[0])

    def test_failure_to_save_retries_without_reextracting(self):
        write_deck(self.path, "Bucurie")
        with (patch.object(os, "replace", side_effect=PermissionError("read-only")),
              self.assertLogs(indexer.logger, level="ERROR")):
            self.manager._index_files()
        self.assertEqual(self.manager.get_state()["status"], "error")
        self.assertTrue(self.manager.search("bucurie")[0])
        with patch.object(indexer, "_read_document") as read:
            self.manager._index_files()
            read.assert_not_called()
        self.assertTrue(self.cache.is_file())
        self.cache.write_text("{", encoding="utf-8")
        with self.assertLogs(indexer.logger, level="ERROR"):
            self.assertFalse(self.manager.load_index())
        self.assertTrue(self.manager.search("bucurie")[0])

    def test_legacy_cache_preserved_and_preview_updates_invalidate(self):
        path = self.folder / "Old.ppt"
        path.touch()
        doc = {"mtime": path.stat().st_mtime, "content": "Cerul",
               "slides": [{"label": "Original", "text": "Cerul"}]}
        self.cache.write_text(json.dumps({str(path): doc}), encoding="utf-8")
        self.assertTrue(self.manager.load_index())
        with patch.object(indexer, "_read_document") as read:
            self.manager._index_files()
            read.assert_not_called()
        self.assertEqual(self.manager.get_document(str(path))["slides"], doc["slides"])
        generation = self.manager.generation
        self.manager.update_document_slides(str(path), [{"label": "New", "text": "Cerul"}])
        self.assertGreater(self.manager.generation, generation)

    def test_legacy_stream_preserves_matches_across_boundaries_and_cap(self):
        boundary = 256 * 1024
        run = ("Cerul" * 1500).encode("utf-16-le")
        data = (b"\x00" * (boundary - 15) + run + b"\x00" * 100) * 2
        for limit in (len(data), boundary, len(data) - 777):
            self.assertEqual(list(indexer._legacy_runs(io.BytesIO(data), limit)),
                             indexer._LEGACY_TEXT.findall(data[:limit]))

    def test_link_outside_root_is_not_indexed(self):
        target = self.root / "external.pptx"
        write_deck(target, "Bucurie")
        try:
            self.path.symlink_to(target)
        except OSError:
            # Windows often restricts symlink creation. Exercise the scanner
            # with a directory entry resolving outside the root in that case.
            entry = Mock(path=str(self.path))
            entry.name = self.path.name
            entry.is_dir.return_value = False
            entry.is_symlink.return_value = True
            canonical = indexer._canonical
            with (patch.object(os, "scandir") as scan,
                  patch.object(indexer, "_canonical", lambda p: canonical(target if p == entry.path else p))):
                scan.return_value.__enter__.return_value = [entry]
                self.manager._index_files()
            entry.stat.assert_not_called()
        else:
            self.manager._index_files()
        self.assertFalse(self.manager.index_data)
