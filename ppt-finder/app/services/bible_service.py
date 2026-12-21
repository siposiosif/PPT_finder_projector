import os
import re
import html
import logging
import threading
import sys
from collections import defaultdict
from app.core.resources import embedded_zip
from app.core.config import BIBLE_DIR, DEFAULT_BIBLE_FILE
from app.core.bible_references import matching_books, normalize_book, parse_reference
from app.core.book_names import book_aliases
from app.core.verse_search import VerseSearch, normalize_verse as normalize_text

logger = logging.getLogger(__name__)


class BibleVersion:
    """Represents a single parsed and indexed Bible translation."""

    def __init__(self, file_path, name, lang, embedded=False):
        self.file_path = file_path
        self.embedded = embedded
        self.name = name
        self.lang = lang
        self.verses = []
        self._aliases = {}
        self._numeric_titles = []
        self._chapters = defaultdict(list)
        self._first_chapter = {}
        self._search = None
        self.books = []
        self.loaded = False

    def load(self):
        if self.loaded:
            return True
        try:
            if self.embedded:
                with embedded_zip("bibles.zip") as archive:
                    content = archive.read(self.file_path).decode("utf-8", errors="ignore")
            else:
                with open(self.file_path, 'r', encoding='utf-8', errors='ignore') as f:
                    content = f.read()

            verses = []
            if self.file_path.endswith('.usfx.xml'):
                verses = self._parse_usfx(content)
            elif self.file_path.endswith('.osis.xml'):
                verses = self._parse_osis(content)
            elif self.file_path.endswith('.zefania.xml'):
                verses = self._parse_zefania(content)
            else:
                verses = self._parse_usfx(content)

            self.verses = verses
            self._aliases.clear()
            self._chapters.clear()
            self._first_chapter.clear()
            for v in verses:
                book = v['book']
                if book not in self._aliases:
                    titles = book_aliases(book, v.get('book_id', ''), self.lang)
                    self._aliases[book] = {normalize_book(title) for title in titles} - {''}
                try:
                    chapter = int(v['chapter'])
                    # A combined verse (for example 15-16) occupies one slide.
                    number = int(v['verse'].split('-', 1)[0])
                except ValueError:
                    continue
                self._chapters[book, chapter].append((number, v))
                self._first_chapter.setdefault(book, chapter)
            for chapter in self._chapters.values():
                chapter.sort(key=lambda entry: entry[0])

            self.books = list(self._aliases)
            # Only the actual title can consume a trailing number. For example
            # the PS2 code for Psalm 151 must not take over a search for Ps 2.
            self._numeric_titles = sorted(
                (normalize_book(book) for book in self.books if re.search(r'\D\d', book)),
                key=len, reverse=True,
            )
            self._search = VerseSearch(verses)
            self.loaded = True
            logger.info(f"Loaded Bible '{self.name}': {len(self.verses)} verses, {len(self.books)} books.")
            return True
        except Exception as e:
            logger.error(f"Failed to parse Bible '{self.file_path}': {e}")
            return False

    def _parse_usfx(self, xml):
        verses = []
        book_pattern = re.compile(
            r'<book id="([^"]+)"[^>]*>(.*?)(?=</book\s*>|<book id=|</usfx\s*>|\Z)', re.DOTALL
        )
        event_pattern = re.compile(r'<c id="([^"]+)"[^>]*/>|<v id="([^"]+)"[^>]*/>')

        for book_match in book_pattern.finditer(xml):
            book_id, body = book_match.groups()
            header = (re.search(r'<h>(.*?)</h>', body, re.DOTALL)
                      or re.search(r'<p sfm="mt"[^>]*>(.*?)</p>', body, re.DOTALL))
            book_name = header[1] if header else book_id
            book_name = html.unescape(re.sub(r'<[^>]+>', '', book_name)).strip()
            chapter = None
            events = list(event_pattern.finditer(body))
            for index, event in enumerate(events):
                chapter_id, verse_id = event.groups()
                if chapter_id:
                    chapter = chapter_id
                    continue
                if not verse_id or not chapter:
                    continue
                next_start = events[index + 1].start() if index + 1 < len(events) else len(body)
                # Some USFX editions add cross-references, notes and section
                # headings after a verse. Only index and project the verse.
                body_text = body[event.end():next_start].partition('<ve')[0]
                body_text = re.sub(r'<(f|x)\b[^>]*>.*?</\1>', '', body_text, flags=re.DOTALL)
                body_text = re.sub(r'</?w\b[^>]*>', '', body_text)
                text = html.unescape(re.sub(r'<[^>]+>', ' ', body_text))
                text = ' '.join(text.split())
                if text:
                    verses.append({
                        'book': book_name,
                        'book_id': book_id,
                        'chapter': str(chapter),
                        'verse': str(verse_id),
                        'text': text,
                        'norm_text': normalize_text(text),
                        'ref': f"{book_name} {chapter}:{verse_id}"
                    })
        return verses

    def _parse_osis(self, xml):
        from xml.etree import ElementTree

        # A verse may be a container, or two empty sID/eID milestones.
        # Milestones can span multiple paragraphs, even in the same chapter.
        verses = []
        reference = None
        chunks = []

        def finish():
            nonlocal reference
            text = ' '.join(''.join(chunks).split())
            if reference and text:
                book_id, chapter, verse = reference.groups()
                verses.append({
                    'book': book_id,
                    'book_id': book_id,
                    'chapter': chapter,
                    'verse': verse,
                    'text': text,
                    'norm_text': normalize_text(text),
                    'ref': f"{book_id} {chapter}:{verse}"
                })
            reference = None
            chunks.clear()

        def visit(node):
            nonlocal reference
            tag = node.tag.rsplit('}', 1)[-1]
            if tag in ('note', 'title'):
                return
            if tag == 'verse':
                if 'eID' in node.attrib:
                    finish()
                    return
                # Use the first numeric verse for combined or split identifiers.
                reference = re.match(r'([^.\s]+)\.(\d+)\.(\d+)', node.get('osisID', ''))
                chunks.clear()
                if 'sID' in node.attrib:
                    return
            if reference:
                if tag in ('lb', 'p', 'l'):
                    chunks.append(' ')
                chunks.append(node.text or '')
            for child in node:
                visit(child)
                if reference:
                    chunks.append(child.tail or '')
            if tag == 'verse':
                finish()

        visit(ElementTree.fromstring(xml))
        return verses

    def _parse_zefania(self, xml):
        from xml.etree import ElementTree

        verses = []
        root = ElementTree.fromstring(xml)
        for node in root.iter():
            node.tag = node.tag.rsplit('}', 1)[-1].upper()
            if node.tag == 'NOTE':
                tail = node.tail
                node.clear()
                node.tail = tail
        for book in root.iter('BIBLEBOOK'):
            b_name = book.get('bname')
            if not b_name:
                continue
            for chapter in book.findall('CHAPTER'):
                c_num = chapter.get('cnumber')
                if not c_num:
                    continue
                for verse in chapter.findall('VERS'):
                    v_num = verse.get('vnumber')
                    if not v_num:
                        continue
                    text = ' '.join(''.join(verse.itertext()).split())
                    if text:
                        verses.append({
                            'book': b_name,
                            'book_id': book.get('bsname') or b_name,
                            'chapter': str(c_num),
                            'verse': str(v_num),
                            'text': text,
                            'norm_text': normalize_text(text),
                            'ref': f"{b_name} {c_num}:{v_num}"
                        })
        return verses

    def reference_verses(self, query, limit=12, *, spoken=False):
        """Return None for prose and an empty list for an invalid reference."""
        if limit <= 0 or not self.load():
            return []
        reference = parse_reference(query, self._numeric_titles)
        if not reference:
            return None
        books = matching_books(self._aliases, reference, spoken=spoken)
        if not books:
            # A longer transcript can end with "din Ioan 3:16". Let the
            # contextual voice detector examine it as a sentence.
            if spoken or not any(c.isdigit() for c in query):
                return None
            return [] if reference.chapter is not None else None
        if reference.chapter == 0 or reference.first == 0 or (
                reference.first is not None and reference.last < reference.first):
            return []
        if (reference.chapter is None and books[0][1] < 88
                and reference.title in self._search.postings):
            # Don't replace an actual word like "lume" with a guess like "Luke".
            return None
        results = []
        for book, score in books:
            # A missing verse in an exact book must not redirect to a sibling.
            if not results and books[0][1] == 100 and score < 100:
                break
            chapter = reference.chapter or self._first_chapter.get(book)
            for number, verse in self._chapters.get((book, chapter), ()):
                if reference.first is None or reference.first <= number <= reference.last:
                    results.append(dict(verse, score=score))
                    if len(results) == limit:
                        return results
                    if reference.first is None:
                        break
        return results

    def find_verses(self, query, limit=12):
        query = (query or '').strip()
        if not query or limit <= 0 or not self.load():
            return []
        matches = self.reference_verses(query, limit)
        return self._search.search(query, limit) if matches is None else matches

    def chapter_for_reference(self, reference):
        """Return the selected verse's full chapter and its zero-based position."""
        matches = self.reference_verses(reference, limit=1)
        if matches:
            selected = matches[0]
            entries = self._chapters[selected['book'], int(selected['chapter'])]
            for idx, (_, verse) in enumerate(entries):
                if verse['ref'] == selected['ref']:
                    return [verse for _, verse in entries], idx
        return [], 0


class BibleService:
    """Manages available Bible translations."""

    def __init__(self):
        self.versions = {}
        self.default_version_key = "ron-rccv"
        self.lock = threading.Lock()
        self._discover_versions()

    def _discover_versions(self):
        """Scan open-bibles-master folder for available versions."""
        bundled = []
        if getattr(sys, 'frozen', False):
            with embedded_zip("bibles.zip") as archive:
                bundled = archive.namelist()

        friendly_names = {
            'ron-rccv': 'Română (Cornilescu RCCV)',
            'eng-kjv': 'English (King James Version)',
            'eng-web': 'English (World English Bible)',
            'eng-bsb': 'English (Berean Standard Bible)',
            'hun-karoli': 'Magyar (Károli Gáspár)',
            'spa-rv1909': 'Español (Reina-Valera 1909)',
            'deu-luther1912': 'Deutsch (Luther 1912)',
            'fra-ostervald': 'Français (Ostervald)',
            'ita-riveduta': 'Italiano (Riveduta)',
            'rus-synodal': 'Русский (Синодальный перевод)',
            'ukr': 'Українська'
        }

        # A local translation with the same key overrides its embedded version.
        local = os.listdir(BIBLE_DIR) if os.path.isdir(BIBLE_DIR) else []
        for file_name in bundled + local:
            if file_name.endswith('.xml'):
                key = file_name.split('.')[0]
                name = friendly_names.get(key, key.replace('-', ' ').title())
                embedded = file_name not in local
                file_path = file_name if embedded else os.path.join(BIBLE_DIR, file_name)
                self.versions[key] = BibleVersion(file_path, name, key[:3], embedded=embedded)

        if 'ron-rccv' not in self.versions and os.path.exists(DEFAULT_BIBLE_FILE):
            self.versions['ron-rccv'] = BibleVersion(DEFAULT_BIBLE_FILE, 'Română (Cornilescu RCCV)', 'ron')

    def get_available_versions(self):
        """Return list of available Bible versions."""
        return [{
            "key": key,
            "name": bv.name,
            "lang": bv.lang
        } for key, bv in sorted(self.versions.items(), key=lambda x: (0 if x[0] == 'ron-rccv' else 1, x[1].name))]

    def get_version(self, key=None):
        """Get or lazily load specific Bible version."""
        if not key or key not in self.versions:
            key = self.default_version_key
        
        bv = self.versions.get(key)
        if bv:
            # Requests arriving while a translation loads must never see a
            # partially rebuilt reference/word index.
            with self.lock:
                if not bv.load():
                    return None
            return bv
        return None

    def search(self, query, version_key=None, limit=12):
        bv = self.get_version(version_key)
        if not bv:
            return []
        return bv.find_verses(query, limit=limit)

    def chapter(self, reference, version_key=None):
        bv = self.get_version(version_key)
        if not bv:
            return [], 0
        return bv.chapter_for_reference(reference)


# Singleton Bible service
bible_service = BibleService()
