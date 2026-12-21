import copy
import json
import logging
import math
import os
import posixpath
import re
import tempfile
import threading
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from xml.etree import ElementTree

from app.core.config import INDEX_FILE, load_config
from app.core.search_engine import normalize_content, normalize_text, SearchIndex

logger = logging.getLogger(__name__)

# Invalidate older slide caches that omitted blank/image-only slides.
EXTRACTION_VERSION = 2


def _normalize_slide_text(text):
    return text.replace("\r\n", "\n").replace("\r", "\n").replace("\v", "\n")


def _canonical(path):
    return os.path.normcase(os.path.realpath(os.path.abspath(path)))


def _resolve_cached_paths(documents):
    # A single directory listing identifies symlinks without a separate file
    # probe for every song, including when a whole drive is disconnected.
    parents = {}
    resolved = {}
    for path in documents:
        parent, name = os.path.split(os.path.abspath(path))
        if parent not in parents:
            links = set()
            try:
                with os.scandir(parent) as entries:
                    links.update(os.path.normcase(entry.name) for entry in entries if entry.is_symlink())
            except PermissionError:
                # Directory listings may be forbidden even when a file can be
                # opened directly. Resolve each path in that case.
                links = None
            except OSError:
                # Offline drive. Use the same cached parent for the whole folder.
                pass
            parents[parent] = _canonical(parent).rstrip(os.sep) + os.sep, links
        prefix, links = parents[parent]
        name = os.path.normcase(name)
        resolved[path] = _canonical(path) if links is None or name in links else prefix + name
    return resolved


def _scan_folders(folders):
    """Use the metadata returned by Windows directory enumeration, once per file."""
    pending = list(reversed(folders))
    visited = set()
    files = {}
    resolved = {}
    unavailable = set()
    roots = tuple(_canonical(folder).rstrip(os.sep) + os.sep for folder in folders)
    while pending:
        folder = pending.pop()
        key = os.path.normcase(folder)
        if key in visited:
            continue
        visited.add(key)
        try:
            with os.scandir(folder) as entries:
                prefix = _canonical(folder).rstrip(os.sep) + os.sep
                if not prefix.startswith(roots):
                    continue
                for entry in entries:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            # Junctions can make cycles even when symlinks are skipped.
                            if not (hasattr(entry, "is_junction") and entry.is_junction()):
                                pending.append(entry.path)
                        elif not entry.name.startswith("~$") and entry.name.lower().endswith((".ppt", ".pptx")):
                            if entry.is_symlink():
                                target = _canonical(entry.path)
                                if not target.startswith(roots):
                                    continue
                            else:
                                target = prefix + os.path.normcase(entry.name)
                            if entry.is_file():
                                files[entry.path] = entry.stat().st_mtime
                                resolved[entry.path] = target
                    except OSError:
                        unavailable.add(os.path.normcase(entry.path))
        except OSError:
            unavailable.add(key)
    return files, resolved, unavailable


def _unavailable(path, unavailable):
    """Match a failed path or ancestor without matching sibling folder prefixes."""
    path = os.path.normcase(os.path.abspath(path))
    while path not in unavailable:
        parent = os.path.dirname(path)
        if parent == path:
            return False
        path = parent
    return True


def _title_document(path):
    name = os.path.basename(path)
    title = os.path.splitext(name)[0]
    return {
        "path": path, "name": name, "title": title, "norm_title": normalize_text(title),
        "mtime": 0, "content": "", "norm_content": "", "slides": [],
        "extraction_version": EXTRACTION_VERSION,
    }


def _read_document(item):
    """Extract lyrics from files only. Never attach to a live PowerPoint process."""
    path, mtime = item
    try:
        if path.lower().endswith(".pptx"):
            slides = extract_pptx_slides(path)
        else:
            carved = extract_ppt_text_carving(path)
            slides = [part.strip() for part in re.split(r"\n\n+", carved) if part.strip()]
        if not slides:
            return path, None
        first_words = " ".join(" ".join(slide.split(None, 5)[:5]) for slide in slides)
        content = "\n".join(slides)
        if first_words:
            content += "\n\n" + first_words
        document = _title_document(path)
        norm_content, norm_lines = normalize_content(content)
        document.update(
            mtime=mtime, content=content, norm_content=norm_content, norm_lines=norm_lines,
            slides=[{"label": f"Slide {i}", "text": text} for i, text in enumerate(slides, 1)],
        )
        return path, document
    except Exception:
        logger.warning("Could not index %s", path, exc_info=True)
        return path, None


class IndexManager:
    """Thread-safe file-only indexer that never opens or closes the audience's app."""

    def __init__(self):
        self.index_data = {}
        self.resolved_paths = {}
        self.lock = threading.Lock()
        self.save_lock = threading.Lock()
        self.search_index = SearchIndex()
        self.generation = 0
        self._persisted_generation = None
        self.state = {
            "status": "idle",
            "text": "Index idle",
            "progress": 0.0,
            "total_files": 0,
        }
        self.state_lock = threading.Lock()
        self._indexing = False
        self.on_state_change = None

    def set_state(self, status, text, progress, total_files=None):
        with self.state_lock:
            self.state.update(status=status, text=text, progress=progress)
            if total_files is not None:
                self.state["total_files"] = total_files
            current_state = dict(self.state)
        if self.on_state_change:
            try:
                self.on_state_change(current_state)
            except Exception:
                logger.debug("State change callback error", exc_info=True)

    def get_state(self):
        with self.lock:
            total_count = len(self.index_data)
        with self.state_lock:
            state = dict(self.state)
        if state["status"] == "idle":
            state["total_files"] = total_count
            state["text"] = f"Index idle. Total: {total_count} files."
        return state

    def load_index(self):
        """Build a validated replacement before swapping the live search index."""
        if not os.path.isfile(INDEX_FILE):
            return False
        try:
            with open(INDEX_FILE, "r", encoding="utf-8") as source:
                raw = json.load(source)
            if not isinstance(raw, dict):
                raise ValueError("Index cache must contain a document mapping")
            # Replace parsed entries in place so their old strings/slide lists
            # can be reclaimed before building the inverted index.
            documents = raw
            invalid = []
            for path, value in raw.items():
                if not isinstance(path, str) or not path or "\x00" in path or not isinstance(value, dict):
                    logger.warning("Skipping malformed index entry")
                    invalid.append(path)
                    continue
                name = value.get("name")
                name = name if isinstance(name, str) else os.path.basename(path)
                title = value.get("title")
                title = title if isinstance(title, str) else os.path.splitext(name)[0]
                content = value.get("content", "")
                content = content if isinstance(content, str) else ""
                content = _normalize_slide_text(content)
                mtime = value.get("mtime", 0)
                if not isinstance(mtime, (int, float)) or not math.isfinite(mtime):
                    mtime = 0
                slides = value.get("slides", [])
                version = value.get("extraction_version", 0)
                if version != EXTRACTION_VERSION and path.lower().endswith(".pptx"):
                    # Existing text remains searchable while fresh, correctly
                    # numbered slide previews are generated on demand/reindex.
                    slides = []
                if not isinstance(slides, list) or any(
                    not isinstance(slide, dict) or not isinstance(slide.get("text"), str)
                    or not isinstance(slide.get("label", ""), str) for slide in slides
                ):
                    slides = []
                    version = 0
                slides = [
                    {"label": slide.get("label", f"Slide {idx + 1}"), "text": _normalize_slide_text(slide["text"])}
                    for idx, slide in enumerate(slides)
                ]
                norm_content, norm_lines = normalize_content(content)
                documents[path] = {
                    "path": path, "name": name, "title": title,
                    "norm_title": normalize_text(title), "mtime": mtime,
                    "content": content, "norm_content": norm_content, "norm_lines": norm_lines,
                    "slides": slides, "extraction_version": version,
                }
            for path in invalid:
                del documents[path]
            replacement = SearchIndex()
            replacement.build_from_documents(documents)
            resolved = _resolve_cached_paths(documents)
            with self.lock:
                self.index_data = documents
                self.search_index = replacement
                self.resolved_paths = resolved
                self.generation += 1
                self._persisted_generation = self.generation
            logger.info("Loaded %s indexed presentations.", len(documents))
            return True
        except Exception:
            # Do not destroy an already usable in-memory index when a disk cache
            # is damaged or temporarily unavailable.
            logger.exception("Failed to load index file")
            return False

    def save_index(self):
        """Serialize concurrent writers and atomically replace a flushed cache."""
        with self.save_lock:
            # Document objects are replaced rather than mutated after insertion.
            with self.lock:
                snapshot = dict(self.index_data)
                generation = self.generation
            temp_name = None
            try:
                directory = os.path.dirname(os.path.abspath(INDEX_FILE))
                os.makedirs(directory, exist_ok=True)
                with tempfile.NamedTemporaryFile("w", dir=directory, delete=False, encoding="utf-8") as target:
                    temp_name = target.name
                    # Use the fast JSON encoder one deck at a time, keeping peak
                    # memory independent of the total amount of text in the library.
                    target.write("{")
                    for i, (path, document) in enumerate(snapshot.items()):
                        if i:
                            target.write(",")
                        target.write(json.dumps(path, ensure_ascii=False))
                        target.write(":")
                        cached = document.copy()
                        cached.pop("norm_lines", None)
                        target.write(json.dumps(cached, ensure_ascii=False, separators=(",", ":"), allow_nan=False))
                    target.write("}")
                    target.flush()
                    os.fsync(target.fileno())
                os.replace(temp_name, INDEX_FILE)
                with self.lock:
                    self._persisted_generation = generation
                return True
            except Exception:
                logger.exception("Error saving index")
                return False
            finally:
                if temp_name and os.path.exists(temp_name):
                    try:
                        os.remove(temp_name)
                    except OSError:
                        logger.debug("Could not remove temporary index cache", exc_info=True)

    def search(self, query, limit=None):
        with self.lock:
            return self.search_index.search(query, self.index_data, limit=limit)

    def get_document(self, file_path):
        with self.lock:
            document = self.index_data.get(file_path)
        return copy.deepcopy(document)

    def update_document_slides(self, file_path, slides):
        updated = False
        with self.lock:
            existing = self.index_data.get(file_path)
            if existing is not None:
                document = dict(existing)
                document["slides"] = copy.deepcopy(slides)
                document["extraction_version"] = EXTRACTION_VERSION
                self.index_data[file_path] = document
                self.generation += 1
                updated = True
        if updated:
            self.save_index()

    def start_reindex(self):
        """Reserve the worker slot before starting its thread."""
        with self.state_lock:
            if self._indexing:
                return False
            self._indexing = True
            self.state.update(status="indexing", text="Scanning folders...", progress=0.0)
        try:
            threading.Thread(target=self._run_indexing_worker, name="presentation-indexer", daemon=True).start()
            return True
        except Exception:
            with self.state_lock:
                self._indexing = False
            self.set_state("error", "Could not start indexing. The existing index is still available.", 0.0)
            logger.exception("Could not start index worker")
            return False

    def _run_indexing_worker(self):
        try:
            self._index_files()
        except Exception:
            logger.exception("Presentation indexing failed")
            self.set_state("error", "Indexing stopped because of an error. Existing search results remain available; see the log.", 0.0)
        finally:
            with self.state_lock:
                self._indexing = False

    def _index_files(self):
        self.set_state("indexing", "Scanning folders...", 0.0, 0)
        folders = [os.path.abspath(p) for p in load_config() if isinstance(p, str) and p.strip()]
        files, resolved, inaccessible = _scan_folders(folders)
        with self.lock:
            previous = dict(self.index_data)
            old_targets = self.resolved_paths

        removed = []
        for path in previous:
            if path in files:
                continue
            if inaccessible and _unavailable(path, inaccessible):
                resolved[path] = old_targets[path]
            else:
                removed.append(path)

        pending = []
        placeholders = {}
        for path, mtime in files.items():
            existing = previous.get(path)
            if not existing or old_targets.get(path) != resolved[path]:
                # Make new titles searchable even while their lyrics are being read.
                placeholders[path] = _title_document(path)
            elif existing.get("mtime") == mtime:
                # Preserve accurate slide order from legacy COM-generated caches.
                legacy = path.lower().endswith(".ppt") and (existing.get("slides") or existing.get("content"))
                if existing.get("extraction_version") == EXTRACTION_VERSION or legacy:
                    continue
            pending.append((path, mtime))

        # A first scan or complete folder change has no postings worth keeping.
        # Prepare that index outside the lock and release all old vocabulary.
        # With a partial change only edit affected postings in place.
        if removed or placeholders:
            if len(removed) == len(previous):
                replacement = SearchIndex()
                replacement.build_from_documents(placeholders)
                with self.lock:
                    self.search_index = replacement
                    self.index_data = placeholders
                    self.resolved_paths = resolved
                    self.generation += 1
            else:
                with self.lock:
                    for path in removed:
                        self.search_index.remove_document(path)
                        del self.index_data[path]
                    for path, document in placeholders.items():
                        self.search_index.add_document(path, document)
                        self.index_data[path] = document
                    self.resolved_paths = resolved
                    self.generation += 1
        total_files = len(resolved)
        del previous, files, placeholders, old_targets, resolved

        failed_files = 0
        processed = total_files - len(pending)
        last_update = 0.0
        # Keep the queue bounded, and do all file I/O outside the search lock.
        with ThreadPoolExecutor(max_workers=min(2, os.cpu_count() or 1), thread_name_prefix="presentation-read") as executor:
            for offset in range(0, len(pending), 8):
                for path, document in executor.map(_read_document, pending[offset:offset + 8]):
                    if document is None:
                        failed_files += 1
                    else:
                        with self.lock:
                            self.search_index.add_document(path, document)
                            self.index_data[path] = document
                            self.generation += 1
                    processed += 1
                    now = time.monotonic()
                    if processed == total_files or now - last_update >= 0.1:
                        # Keep progress traffic from evicting live slide events.
                        progress = processed / total_files
                        self.set_state("indexing", f"Indexing: {processed}/{total_files} files ({int(progress * 100)}%)",
                                       progress, total_files)
                        last_update = now

        # A single atomic save avoids quadratic writes. Failed writes are retried
        # on the next scan even if all the presentation files are unchanged.
        with self.lock:
            clean = self._persisted_generation == self.generation
        persisted = (clean and os.path.isfile(INDEX_FILE)) or self.save_index()
        notes = []
        if inaccessible:
            notes.append(f"{len(inaccessible)} unavailable folders/files; cached entries retained")
        if failed_files:
            notes.append(f"{failed_files} files have no readable text")
        if not persisted:
            notes.append("disk cache could not be saved; current search remains available")
        message = f"Index completed. Total: {total_files} files."
        if notes:
            message += " " + "; ".join(notes) + "."
        self.set_state("completed" if persisted else "error", message, 1.0, total_files)


# --- TEXT EXTRACTION UTILITIES ---

def extract_pptx_slides(file_path):
    """Read ordered slide XML without loading embedded media into memory."""
    try:
        namespaces = {
            "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
            "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
            "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
        }
        slides_text = []
        with zipfile.ZipFile(file_path) as archive:
            def read_xml(name):
                # Typical slide XML is small, even for video-heavy decks.
                # Bound corrupt/hostile archive expansion per XML document.
                if archive.getinfo(name).file_size > 32 * 1024 * 1024:
                    raise ValueError("Presentation XML exceeds the safe preview size")
                return ElementTree.fromstring(archive.read(name))

            presentation = read_xml("ppt/presentation.xml")
            relationships = read_xml("ppt/_rels/presentation.xml.rels")
            targets = {
                item.get("Id"): item.get("Target")
                for item in relationships
                if item.get("TargetMode") != "External" and item.get("Type", "").endswith("/slide")
            }
            for slide_id in presentation.findall("p:sldIdLst/p:sldId", namespaces):
                target = targets.get(slide_id.get("{" + namespaces["r"] + "}id"))
                if not target:
                    raise ValueError("Presentation has a missing slide relationship")
                name = posixpath.normpath(posixpath.join("ppt", target)) if not target.startswith("/") else target.lstrip("/")
                slide_xml = read_xml(name)
                paragraphs = []
                # Paragraph order also covers text inside grouped shapes/tables.
                # Formatting runs are joined before stripping, preserving words.
                for paragraph in slide_xml.findall(".//a:p", namespaces):
                    parts = []
                    for element in paragraph.iter():
                        if element.tag == "{" + namespaces["a"] + "}t":
                            parts.append(element.text or "")
                        elif element.tag == "{" + namespaces["a"] + "}br":
                            parts.append("\n")
                    text = _normalize_slide_text("".join(parts)).strip()
                    if text:
                        paragraphs.append(text)
                # Image-only and blank slides still occupy a real slide number.
                slides_text.append("\n".join(paragraphs))
        return slides_text
    except Exception as e:
        logger.debug(f"pptx extraction error for {file_path}: {e}")
        return []


_LEGACY_TEXT = re.compile(rb'(?:[\x20-\x7e\xa0-\xff]\x00|[\x00-\xff][\x01-\x04]){4,4096}')


def _legacy_runs(source, remaining):
    """Stream binary text matches, including runs across read boundaries."""
    data = b""
    while remaining:
        block = source.read(min(remaining, 256 * 1024))
        if not block:
            break
        remaining -= len(block)
        data += block
        # A run can span 4,096 UTF-16 units. Don't accept a potentially
        # truncated match until all its possible bytes have been read.
        boundary = len(data) - 8192
        consumed = max(0, boundary)
        for match in _LEGACY_TEXT.finditer(data):
            if match.start() >= boundary:
                break
            yield match.group()
            consumed = max(consumed, match.end())
        data = data[consumed:]
    for match in _LEGACY_TEXT.finditer(data):
        yield match.group()


def extract_ppt_text_carving(file_path):
    """Binary UTF-16LE carving for legacy .ppt files."""
    try:
        # Embedded media can make a legacy deck enormous. Bound memory use
        # during background search indexing while retaining title-only results.
        max_bytes = 64 * 1024 * 1024
        if os.path.getsize(file_path) > max_bytes:
            logger.warning('Legacy text scan limited to the first 64 MiB: %s', file_path)

        extracted_lines = []
        seen_lines = set()

        ignore_words = {
            'root entry', 'summaryinformation', 'documentsummaryinformation',
            'powerpoint document', 'current user', 'ksoproductbuildver',
            'utilizator', 'arial', 'simsun', 'wingdings', 'georgia',
            'times new roman', 'microsoft yahei', 'arial unicode ms',
            'calibri', 'segoe ui', 'verdana', 'tahoma', 'courier new',
            'click to edit master', 'second level', 'third level',
            'fourth level', 'fifth level', 'slide master', 'title master'
        }

        with open(file_path, 'rb') as source:
            for run in _legacy_runs(source, max_bytes):
                s = run.decode('utf-16-le').strip()
                s = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f]', '', s).strip()
                if len(s) < 4:
                    continue
                s_lower = s.lower()
                if any(w in s_lower for w in ignore_words):
                    continue
                if re.match(r'^(rectangle|text box|freeform|group|oval|line|picture|straight connector)\s*\d*$', s_lower):
                    continue
                if s not in seen_lines:
                    seen_lines.add(s)
                    extracted_lines.append(s)

        return "\n".join(extracted_lines)
    except Exception:
        return ""


def extract_ppt_slides_com(ppt_app, file_path):
    """Extract from an explicitly owned COM instance, never an audience deck.

    Callers must initialize COM on their current thread. Background indexing
    deliberately does not call this function.
    """
    pres = None
    owns_presentation = False
    try:
        file_path_abs = os.path.abspath(file_path)
        for existing in ppt_app.Presentations:
            if os.path.normcase(os.path.abspath(existing.FullName)) == os.path.normcase(file_path_abs):
                pres = existing
                break
        if pres is None:
            pres = ppt_app.Presentations.Open(file_path_abs, ReadOnly=True, WithWindow=False)
            owns_presentation = True
        slides_text = []

        for slide in pres.Slides:
            slide_runs = []

            def extract_com_shape_text(shape):
                if shape.HasTextFrame and shape.TextFrame.HasText:
                    slide_runs.append(shape.TextFrame.TextRange.Text)
                if shape.HasTable:
                    table = shape.Table
                    for r in range(1, table.Rows.Count + 1):
                        for c in range(1, table.Columns.Count + 1):
                            cell = table.Cell(r, c)
                            if cell.Shape.HasTextFrame and cell.Shape.TextFrame.HasText:
                                slide_runs.append(cell.Shape.TextFrame.TextRange.Text)
                if shape.Type == 6:  # msoGroup
                    try:
                        for sub in shape.GroupItems:
                            extract_com_shape_text(sub)
                    except Exception:
                        pass

            for shape in slide.Shapes:
                extract_com_shape_text(shape)

            text = _normalize_slide_text("\n".join(slide_runs)).strip()
            slides_text.append(text)

        return slides_text
    except Exception:
        logger.debug('PowerPoint text extraction failed for %s', file_path, exc_info=True)
        return []
    finally:
        if pres is not None and owns_presentation:
            try:
                pres.Close()
            except Exception:
                logger.debug('Could not close the extraction document', exc_info=True)
