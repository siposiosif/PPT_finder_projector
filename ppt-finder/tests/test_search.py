"""Regression tests for the ranked song search API, independent of local files."""

import random
import unittest

from app.core.search_engine import (
    SearchIndex,
    get_highlighted_snippet,
    is_fuzzy_match,
    normalize_content,
    normalize_text,
)


def document(title, content=""):
    return {
        "name": title + ".pptx", "title": title, "content": content,
        "norm_title": normalize_text(title), "norm_content": normalize_text(content),
    }


class SearchTests(unittest.TestCase):
    def setUp(self):
        self.index = SearchIndex()
        self.docs = {}

    def add(self, path, title, content=""):
        self.docs[path] = document(title, content)
        self.index.add_document(path, self.docs[path])

    def search(self, query, limit=100):
        return self.index.search(query, self.docs, limit)

    def test_numeric_search_uses_title_and_exact_number(self):
        self.add("b", "7. Song 124")
        self.add("d", "1240")
        self.add("c", "Unrelated", "124")
        self.add("a", "Cântare 124")
        for query in ("124", "#124", "C. 124", "nr 124", "hymn 124"):
            results, numeric = self.search(query)
            self.assertTrue(numeric)
            self.assertEqual([(r["path"], r["score"]) for r in results], [("a", 10000), ("b", 5000)])
        self.assertEqual(self.search("424"), ([], True))
        self.assertEqual(self.search("  *  "), ([], False))

    def test_ranking_and_safe_snippets(self):
        self.add("e", "Alt titlu", "prima linie\nÎN CER & <text>")
        self.add("d", "Merg în cer")
        self.add("b", "În cer", "în cer în cer")
        self.add("c", "În cer departe")
        self.add("a", "În cer", "în cer în cer")
        results, numeric = self.search("in-cer")
        self.assertFalse(numeric)
        self.assertEqual([(r["path"], r["score"]) for r in results], [
            ("a", 1720), ("b", 1720), ("c", 800), ("d", 400), ("e", 210)])
        self.assertEqual(results[-1]["snippet"], "<mark>ÎN</mark> <mark>CER</mark> &amp; &lt;text&gt;")
        self.assertEqual(self.search("ÎN CER", limit=2)[0], results[:2])
        self.assertEqual(get_highlighted_snippet(" \n\n   & text\nother", "none"), "&amp; text")
        self.assertEqual(normalize_text("Ș Ş ț Ţ ă â Î A\u0302  \t"), "s s t t a a i a")

    def test_word_scores_and_threshold_for_fuzzy_candidates(self):
        self.add("typo", "Cântx", "cântx")
        self.add("partial", "alt", "cântă și cântă")
        results, _ = self.search("canta")
        self.assertEqual([r["score"] for r in results], [220, 140])
        self.assertEqual(results[1]["snippet"], "<mark>cântx</mark>")
        for i in range(10):
            self.add(str(i), "Cântă", "Cântă")
        self.assertNotIn("typo", [r["path"] for r in self.search("canta")[0]])
        # A fuzzy word still contributes to a document found by an exact word.
        self.add("mixed", "Cântx cer", "Cântă și cântă")
        hit = next(r for r in self.search("canta cer")[0] if r["path"] == "mixed")
        self.assertEqual((hit["title_score"], hit["content_score"]), (150, 46))

    def test_phrase_spans_lines_but_snippet_uses_one_line(self):
        song = document("Alt titlu", "Și-îngerii\n\nîn cer\nîn cântări…")
        normalized, lines = normalize_content(song["content"])
        self.assertEqual(normalized, song["norm_content"])
        self.assertEqual(lines.count("\n"), 3)
        song["norm_lines"] = lines
        self.docs["song"] = song
        self.index.build_from_documents(self.docs)
        result = self.search("cer in cantari")[0][0]
        self.assertEqual(result["content_score"], 210)
        self.assertEqual(result["snippet"], "<mark>în</mark> <mark>cer</mark>")
        self.assertEqual(self.search("cer cer")[0][0]["content_score"], 86)

    def test_reindex_removes_stale_postings_and_reuses_slots(self):
        self.add("one", "42 lumina", "cantec")
        self.add("two", "muzica", "lumina")
        self.add("one", "altul", "")
        self.assertEqual(self.search("#42"), ([], True))
        self.assertEqual(self.search("cantec"), ([], False))
        self.assertEqual([r["path"] for r in self.search("lumina")[0]], ["two"])
        self.index.remove_document("two")
        self.index.remove_document("two")
        self.add("three", "aprilie")
        self.assertEqual(self.search("lumina"), ([], False))
        self.assertEqual(self.search("aprilie")[0][0]["path"], "three")
        self.index.build_from_documents({})
        self.assertEqual(self.search("aprilie"), ([], False))

    def test_bit_parallel_matches_agree_with_scalar_distance(self):
        rng = random.Random(12)
        vocabulary = {"".join(rng.choices("abcdefg", k=rng.randint(3, 10))) for _ in range(220)}
        vocabulary.update(("isus", "issus", "isuss", "cuvinte", "cvinte", "cuvintele", "cuvknta"))
        self.add("tokens", "", " ".join(vocabulary))
        for query in sorted(vocabulary):
            expected = {w for w in vocabulary if w != query and is_fuzzy_match(query, w)}
            self.assertEqual(set(self.index._fuzzy_words(query)), expected, query)


if __name__ == "__main__":
    unittest.main()
