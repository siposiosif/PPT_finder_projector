"""Recognize complete book, chapter and passage requests before verse-text search."""

import re
from typing import NamedTuple

from app.core.bible_numbers import CHAPTER_MARKER_RE, VERSE_MARKER_RE, spoken_digits
from app.core.search_engine import levenshtein_distance
from app.core.verse_search import normalize_verse


class Reference(NamedTuple):
    title: str
    chapter: int | None
    first: int | None
    last: int | None


# A leading number belongs to the title. Only numbers after it select a passage.
_PASSAGE = re.compile(
    rf'(?: (?:(?:{CHAPTER_MARKER_RE}|cap|chapter|ch) )?(\d+)'
    rf'(?: (?:(?:{VERSE_MARKER_RE}|vers|v|cu|verse|verses|with) )?(\d+)'
    r'(?: (?:to|through|pana la|si|and) (\d+))?)?)?'
)
_REFERENCE = re.compile(r'((?:\d+ )?[^\d ]+(?: [^\d ]+)*?)' + _PASSAGE.pattern)


def normalize_book(text):
    # "1Ioan4" and "1 Ioan 4" must have the same token boundaries.
    return ' '.join(re.findall(r'\d+|[^\d ]+', normalize_verse(text)))


def parse_reference(query, numeric_titles=()):
    if not query or len(query) > 250:
        return None
    text = re.sub(r'(?<=\d)\s*[-–—]\s*(?=\d)', ' to ', query)
    text = spoken_digits(normalize_book(text))
    # Some editions list "Psalm 151" as a separate book. Respect the
    # complete local title before treating its number as a chapter.
    for title in numeric_titles:
        if text.startswith(title) and (tail := _PASSAGE.fullmatch(text, len(title))):
            chapter, first, last = tail.groups()
            break
    else:
        match = _REFERENCE.fullmatch(text)
        if not match:
            return None
        title, chapter, first, last = match.groups()
    return Reference(title, int(chapter) if chapter else None, int(first) if first else None,
                     int(last or first) if first else None)


def _parts(title):
    prefix, _, rest = title.partition(' ')
    return (prefix, rest) if prefix.isdecimal() else ('', title)


def _spelling_score(name, alias, with_chapter):
    # A short code is useful verbatim, but a poor basis for guessing a book.
    minimum = 3 if with_chapter else 4
    if len(name) < minimum or len(alias) < 4 or name.count(' ') != alias.count(' '):
        return 0
    budget = 2 if max(len(name), len(alias)) >= 6 else 1
    if abs(len(name) - len(alias)) > budget:
        return 0
    distance = levenshtein_distance(name, alias)
    # A common slip such as "Pslam" swaps two neighboring letters.
    if distance == 2 and len(name) == len(alias):
        i = next(i for i, char in enumerate(name) if char != alias[i])
        if name[:i] + name[i:i+2][::-1] + name[i+2:] == alias:
            distance = 1
    return (82 if distance == 1 else 68) if distance <= budget else 0


def matching_books(aliases, reference, *, spoken=False):
    """Keep numbered siblings separate and rank exact titles above abbreviations."""
    number, name = _parts(reference.title)
    with_chapter = reference.chapter is not None
    found = {}
    candidates = []
    for book, names in aliases.items():
        for title in names:
            other, alias = _parts(title)
            if number and number != other:
                continue
            # "Corinteni" can offer both letters, "2 Corinteni" only the second.
            penalty = 12 if other and not number else 0
            if name == alias:
                score = 100
            elif len(name) >= (4 if spoken and not with_chapter else 2) and alias.startswith(name):
                score = 94
            else:
                candidates.append((book, alias, penalty))
                continue
            found[book] = max(found.get(book, 0), score - penalty)

    # A prefix can point to a book that lacks the requested verse. Include
    # spelling alternatives in that case, but never override an exact title.
    if not found or (with_chapter and max(found.values()) < 100):
        for book, alias, penalty in candidates:
            score = _spelling_score(name, alias, with_chapter)
            if score and score - penalty > found.get(book, 0):
                found[book] = score - penalty
    return sorted(found.items(), key=lambda entry: -entry[1])
