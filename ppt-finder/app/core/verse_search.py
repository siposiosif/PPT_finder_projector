"""Rank verse text using the same indexed spelling matcher as song search."""
from array import array
from collections import defaultdict
from heapq import nlargest, nsmallest
from itertools import pairwise
import re
import unicodedata

from app.core.search_engine import FuzzyVocabulary, levenshtein_distance, normalize_text

_COVERAGE_WEIGHT = 0.92


def normalize_verse(text):
    """Fold accents and punctuation without dropping non-Latin translations."""
    if not text or text.isascii():
        return normalize_text(text)
    folded = unicodedata.normalize("NFKD", text.casefold())
    letters = ''.join(c for c in folded if not unicodedata.combining(c))
    return re.sub(r'[\W_]+', ' ', letters).strip()


class VerseSearch:
    def __init__(self, verses):
        self.verses = verses
        self.postings = defaultdict(lambda: array('I'))
        self.vocabulary = FuzzyVocabulary()
        for idx, verse in enumerate(verses):
            for word in set(verse['norm_text'].split()):
                if len(word) >= 3:
                    self.postings[word].append(idx)
        for word in self.postings:
            self.vocabulary.add(word)

    def _variants(self, word):
        """Prefer exact words, then close spellings, then incomplete words."""
        variants = {}
        if word in self.postings:
            variants[word] = 100
        else:
            # Retain the old substring fallback for unfinished search terms.
            for token in self.postings:
                if word in token:
                    variants[token] = 55 if token.startswith(word) else 40
        for token in self.vocabulary.matches(word):
            edits = levenshtein_distance(word, token)
            variants[token] = 82 if edits == 1 else 68
        return variants

    def search(self, query, limit):
        phrase = normalize_verse(query)
        words = phrase.split()
        terms = dict.fromkeys(w for w in words if len(w) >= 3)
        if not terms or limit <= 0:
            return []

        # A complete, word-bounded quotation always earns 100. Stop early for
        # common phrases once there are enough perfect hits in scripture order.
        anchor = min(terms, key=lambda w: len(self.postings.get(w, ())))
        exact = []
        needle = f' {phrase} '
        for idx in self.postings.get(anchor, ()):
            if needle in f" {self.verses[idx]['norm_text']} ":
                exact.append(idx)
                if len(exact) == limit:
                    return [dict(self.verses[i], score=100) for i in exact]

        # Only the strongest spelling of each term counts in each verse.
        # Include fuzzy-only candidates even when other words are very common.
        totals = defaultdict(int)
        canonical = {w: w for w in words}
        for term in terms:
            best = {}
            for token, quality in self._variants(term).items():
                canonical.setdefault(token, term)
                for idx in self.postings[token]:
                    if quality > best.get(idx, 0):
                        best[idx] = quality
            for idx, quality in best.items():
                totals[idx] += quality

        # Give neighboring words a small bonus. For a two-word query, both
        # exact words still beat one exact word and a near spelling in order.
        pairs = set(pairwise(words))
        perfect = set(exact)
        # Skip splitting verses that cannot reach the top results even with
        # every adjacent pair matched. Keep ties in the translation's order.
        cutoff = 0
        if pairs and len(totals) > limit:
            cutoff = nlargest(limit, totals.values())[-1] * _COVERAGE_WEIGHT

        def rank(idx):
            if idx in perfect:
                return -100, idx
            quality = totals[idx] / len(terms)
            if pairs:
                tokens = self.verses[idx]['norm_text'].split()
                adjacent = pairs.intersection(pairwise(map(canonical.get, tokens)))
                order = len(adjacent) / len(pairs)
                quality *= _COVERAGE_WEIGHT + (1 - _COVERAGE_WEIGHT) * order
            return -min(99, quality), idx

        ranked = nsmallest(limit, (rank(idx) for idx, total in totals.items() if total >= cutoff))
        return [dict(self.verses[idx], score=round(-negative)) for negative, idx in ranked]
