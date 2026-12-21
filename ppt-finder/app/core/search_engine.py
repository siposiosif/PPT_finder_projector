"""Presentation search. All postings contain small integer document IDs."""

from array import array
from collections import Counter, defaultdict
from functools import lru_cache
import html
import os
import re
from typing import NamedTuple
import unicodedata


# Translate separators in one pass, retaining newlines for snippet lookup.
_LINE_TABLE = bytes(i if chr(i).isalnum() or i == 10 else 32 for i in range(128))
_ROMANIAN = tuple(zip("ăâîșțşţ", "aaistst"))
_WORDS = re.compile(r"\w+|\W+")
_NUMBER = re.compile(r"\b\d+\b")
_SONG = re.compile(r"^(?:#|c\b|c\.|cantarea\b|cantecul\b|imnul\b|song\b|hymn\b|nr\.?|no\.?)\s*(\d+)$", re.I)
_NON_ASCII = re.compile(r"[^\x00-\x7f]")


def _normalize_lines(text):
    text = text.lower()
    if not text.isascii():
        # Most songs need only the Romanian replacements. Other scripts and
        # decomposed accents still use the full Unicode normalization rules.
        for letter, plain in _ROMANIAN:
            text = text.replace(letter, plain)
        if not text.isascii():
            text = unicodedata.normalize("NFKD", text)
            text = _NON_ASCII.sub(lambda m: "" if unicodedata.combining(m[0]) else " ", text)
    return text.translate(_LINE_TABLE)


def normalize_text(text):
    """Fold accents, punctuation and whitespace for both songs and Bible text."""
    return " ".join(_normalize_lines(text).split()) if text else ""


def normalize_content(text):
    """Derive phrase text and line-preserving snippet text in one Unicode pass."""
    lines = _normalize_lines(text or "")
    return " ".join(lines.split()), lines


def extract_song_number(query):
    clean = query.strip()
    if clean.isdigit():
        return clean
    match = _SONG.match(clean)
    return match.group(1) if match else None


def levenshtein_distance(s1, s2):
    """Edit distance for individual words outside the presentation index."""
    if len(s1) < len(s2):
        s1, s2 = s2, s1
    row = range(len(s2) + 1)
    for i, a in enumerate(s1, 1):
        next_row = [i]
        for j, b in enumerate(s2, 1):
            next_row.append(min(row[j] + 1, next_row[-1] + 1, row[j - 1] + (a != b)))
        row = next_row
    return row[-1]


def _edit_budget(word):
    return 2 if len(word) > 5 else 1


def is_fuzzy_match(q_word, target_word):
    distance = _edit_budget(q_word)
    return (min(len(q_word), len(target_word)) >= 4
            and abs(len(q_word) - len(target_word)) <= distance
            and len(set(q_word).intersection(target_word)) >= len(q_word) - 2 * distance
            and levenshtein_distance(q_word, target_word) <= distance)


class _Vocabulary:
    """Compare one query to every token of a given length in parallel.

    Each bit represents a distinct word. For example, positions[2]['a']
    contains the bits of all words with 'a' as their third letter.
    """

    def __init__(self, length):
        self.positions = [defaultdict(int) for _ in range(length)]
        self.words = []
        self.slots = {}
        self.free = []

    def add(self, word):
        if self.free:
            slot = self.free.pop()
            self.words[slot] = word
        else:
            slot = len(self.words)
            self.words.append(word)
        self.slots[word] = slot
        bit = 1 << slot
        for position, char in zip(self.positions, word):
            position[char] |= bit

    def remove(self, word):
        slot = self.slots.pop(word)
        self.words[slot] = None
        self.free.append(slot)
        keep = ~(1 << slot)
        for position, char in zip(self.positions, word):
            position[char] &= keep

    def matches(self, query, distance):
        # row[d][j] marks tokens whose first j characters match the current
        # query prefix within d edits. Only the diagonal band can qualify.
        length = len(self.positions)
        full = (1 << len(self.words)) - 1
        budgets = range(distance + 1)
        row = [[full if j <= d else 0 for j in range(length + 1)] for d in budgets]
        for i, char in enumerate(query, 1):
            current = [[full if i <= d else 0] + [0] * length for d in budgets]
            for j in range(max(1, i - distance), min(length, i + distance) + 1):
                same = self.positions[j - 1].get(char, 0)
                for d in range(abs(i - j), distance + 1):
                    hits = row[d][j - 1] & same
                    if d:
                        # Substitute, remove or insert one character.
                        hits |= row[d - 1][j - 1] | row[d - 1][j] | current[d - 1][j - 1]
                    current[d][j] = hits
            row = current
        bits = row[distance][length]
        while bits:
            lowest = bits & -bits
            yield self.words[lowest.bit_length() - 1]
            bits ^= lowest


class FuzzyVocabulary:
    """Index distinct words once and find spelling variants without scanning documents."""

    def __init__(self):
        self._groups = {}

    def add(self, word):
        length = len(word)
        if 4 <= length <= 42:
            if length not in self._groups:
                self._groups[length] = _Vocabulary(length)
            self._groups[length].add(word)

    def remove(self, word):
        if 4 <= len(word) <= 42:
            self._groups[len(word)].remove(word)

    def matches(self, word):
        if len(word) < 4:
            return
        distance = _edit_budget(word)
        for length in range(len(word) - distance, len(word) + distance + 1):
            group = self._groups.get(length)
            if group:
                for hit in group.matches(word, distance):
                    if hit and hit != word:
                        yield hit


def _postings():
    return array("I")


class _Document(NamedTuple):
    path: str
    title: str
    content: str
    numbers: tuple
    lines: str
    folded_path: str


class SearchIndex:
    """Rank exact phrases, individual words, misspellings and song numbers."""

    def __init__(self):
        self.clear()

    def clear(self):
        self.title_index = defaultdict(_postings)
        self.content_index = defaultdict(_postings)
        self._numbers = defaultdict(_postings)
        self._vocabulary = FuzzyVocabulary()
        self._ids = {}
        self._documents = []
        self._free = []

    def build_from_documents(self, documents):
        self.clear()
        for path, doc in documents.items():
            self.add_document(path, doc)

    def add_document(self, path, doc):
        if path in self._ids:
            self.remove_document(path)
        doc_id = self._free.pop() if self._free else len(self._documents)
        title = doc.get("norm_title", "")
        content = doc.get("norm_content", "")
        numbers = tuple(set(_NUMBER.findall(doc.get("title", "") + " " + title)))
        # One compact string per deck retains line boundaries for snippets.
        # Avoid allocating lists of words or per-slide objects for every hit.
        lines = doc.get("norm_lines")
        if lines is None:
            lines = _normalize_lines(doc.get("content", ""))
        entry = _Document(path, title, content, numbers, lines, path.casefold())
        if doc_id == len(self._documents):
            self._documents.append(entry)
        else:
            self._documents[doc_id] = entry
        self._ids[path] = doc_id
        for number in numbers:
            self._numbers[number].append(doc_id)
        for index, text in ((self.title_index, title), (self.content_index, content)):
            for word in set(text.split()):
                if word not in self.title_index and word not in self.content_index:
                    self._vocabulary.add(word)
                index[word].append(doc_id)

    def remove_document(self, path):
        doc_id = self._ids.pop(path, None)
        if doc_id is None:
            return
        doc = self._documents[doc_id]
        self._documents[doc_id] = None
        self._free.append(doc_id)
        for index, words in ((self.title_index, doc.title.split()),
                             (self.content_index, doc.content.split()), (self._numbers, doc.numbers)):
            for word in set(words):
                index[word].remove(doc_id)
                if not index[word]:
                    del index[word]
                    if (index is not self._numbers and word not in self.title_index
                            and word not in self.content_index):
                        self._vocabulary.remove(word)

    def _fuzzy_words(self, word):
        if len(word) < 4:
            return
        distance = _edit_budget(word)
        chars = set(word)
        minimum = len(word) - distance * 2
        if len(chars) < minimum:
            return
        for hit in self._vocabulary.matches(word):
            if len(chars.intersection(hit)) >= minimum:
                yield hit

    def _rank(self, phrase, words, limit, highlights):
        candidates = set()
        postings = {}
        counts = Counter(words)
        for word in counts:
            titles = set(self.title_index.get(word, ()))
            contents = set(self.content_index.get(word, ()))
            candidates.update(titles, contents)
            postings[word] = (titles, contents, set(), set())

        # Fuzzy scores still break ties on multi-word searches even when
        # exact matches alone supply all of the candidate presentations.
        expand = len(candidates) < 10
        for word, (_, _, near_titles, near_contents) in postings.items():
            for typo in self._fuzzy_words(word):
                highlights.add(typo)
                near_titles.update(self.title_index.get(typo, ()))
                near_contents.update(self.content_index.get(typo, ()))
            if expand:
                candidates.update(near_titles, near_contents)

        matches = [(word, repeats, *postings[word]) for word, repeats in counts.items()]
        count = len(words)
        # A single word appearing in both fields scores at least 610.
        # Without a title substring it can score at most 400, even if fuzzy.
        prune = False
        if count == 1 and limit > 0:
            titles, contents, _, _ = postings[phrase]
            prune = len(titles & contents) >= limit
        for doc_id in candidates:
            doc = self._documents[doc_id]
            title, content = doc.title, doc.content
            if title == phrase:
                ts = 1500
            elif title.startswith(phrase):
                ts = 800
            elif phrase in title:
                ts = 400
            elif prune:
                continue
            else:
                matched = 0
                for _, repeats, titles, _, near_titles, _ in matches:
                    if doc_id in titles:
                        matched += repeats
                    elif doc_id in near_titles:
                        matched += 0.5 * repeats
                ts = 200 * (matched / count) if matched else 0
            cs = 0
            if content:
                if phrase in content:
                    cs = 200 + 10 * min(content.count(phrase), 10)
                else:
                    matched = 0
                    for word, repeats, _, contents, _, near_contents in matches:
                        if doc_id in contents:
                            matched += repeats
                            cs += min(content.count(word), 8) * 3 * repeats
                        elif doc_id in near_contents:
                            matched += 0.5 * repeats
                    if matched:
                        cs += 80 * (matched / count)
            if ts or cs:
                yield (-(ts + cs), -ts, -cs, title, doc.folded_path, doc_id)

    def search(self, query, index_data, limit=None):
        """Return (ranked results, is_numeric), rendering only the requested hits."""
        query = query.strip()
        phrase = normalize_text(query)
        words = phrase.split()
        if not words:
            return [], False
        number = extract_song_number(query)
        if limit is None:
            limit = 20 if number else 10
        highlights = set(words)
        if number:
            highlights = None
            leading = re.compile(rf"^\D*{number}\b")
            ranked = []
            for doc_id in self._numbers.get(number, ()):
                entry = self._documents[doc_id]
                doc = index_data.get(entry.path)
                if doc:
                    score = 10000 if leading.match(doc.get("title", "")) else 5000
                    ranked.append((-score, -score, 0, entry.title, entry.folded_path, doc_id))
            ranked.sort()
        else:
            ranked = sorted(self._rank(phrase, words, limit, highlights))

        results = []
        token_cache = {}
        for total, ts, cs, _, _, doc_id in ranked[:limit]:
            entry = self._documents[doc_id]
            path = entry.path
            doc = index_data.get(path)
            if doc:
                results.append({
                    "path": path, "name": doc.get("name", ""), "title": doc.get("title", ""),
                    "title_score": -ts, "content_score": -cs, "score": -total,
                    "snippet": _snippet(doc.get("content", ""), entry.lines, words, token_cache,
                                        highlights, self.content_index),
                    "folder": os.path.dirname(path),
                })
        return results, number is not None


@lru_cache(maxsize=4096)
def _normalize_word(word):
    return normalize_text(word)


def _highlight(word, words, highlights, vocabulary):
    if not word.isalnum():
        return html.escape(word)
    norm = _normalize_word(word) if len(word) <= 64 else normalize_text(word)
    if highlights is not None and norm in highlights:
        return f"<mark>{word}</mark>"
    # A combining accent may split the raw token where the folded index
    # contains a single word. Fall back only for tokens outside the index.
    check_distance = highlights is None or norm not in vocabulary
    for q in words:
        if (q == norm or (len(q) > 3 and q in norm) or (len(norm) > 3 and norm in q)
                or (check_distance and is_fuzzy_match(q, norm))):
            return f"<mark>{word}</mark>"
    return word


def _snippet(content, lines, words, token_cache, highlights=None, vocabulary=None):
    if not content:
        return ""
    if not words:
        return html.escape(content[:150]) + ("..." if len(content) > 150 else "")
    if len(words) == 1:
        pos = lines.find(words[0])
        best = lines.count("\n", 0, pos) if pos >= 0 else None
    else:
        best = None
        most = 0
        for index, line in enumerate(lines.split("\n")):
            matches = 0
            for word in words:
                matches += word in line
            if matches > most:
                best = index
                most = matches
                if most == len(words):
                    break
    if best is None:
        text = content.lstrip().partition("\n")[0].rstrip()
    else:
        text = content.split("\n", best + 1)[best].strip()
    parts = []
    for token in _WORDS.findall(text):
        if token not in token_cache:
            token_cache[token] = _highlight(token, words, highlights, vocabulary)
        parts.append(token_cache[token])
    snippet = "".join(parts)
    if len(snippet) > 200:
        idx = snippet.find("<mark>")
        if idx > 50:
            return "..." + snippet[idx - 30:idx + 150] + "..."
        return snippet[:180] + "..."
    return snippet


def get_highlighted_snippet(content, query):
    lines = _normalize_lines(content or "")
    return _snippet(content, lines, normalize_text(query).split(), {})
