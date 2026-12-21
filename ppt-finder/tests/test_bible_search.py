"""Regression tests for scoring, reference selection and projection."""
import unittest
from unittest.mock import patch

from flask import Flask

from app import routes
from app.core.verse_search import VerseSearch, normalize_verse
from app.services.bible_service import BibleService


def index(*texts):
    return VerseSearch([{'text': text, 'norm_text': normalize_verse(text)} for text in texts])


class VerseRankingTests(unittest.TestCase):
    def test_phrase_coverage_typos_and_ties(self):
        verses = index("Pace pace pace", "Lumină şi pace", "Pace lumina", "Pace, lumină!",
                       "Pace lumino", "Pace lumxno")
        hits = verses.search("PACE lumină", 10)
        self.assertEqual([v['text'] for v in hits], [
            "Pace lumina", "Pace, lumină!", "Lumină şi pace", "Pace lumino",
            "Pace lumxno", "Pace pace pace",
        ])
        self.assertEqual([v['score'] for v in hits[:2]], [100, 100])
        self.assertEqual(verses.search("pace lumina", 3), hits[:3])
        self.assertEqual(verses.search("pace lumina", 1), hits[:1])
        self.assertTrue(all('score' not in v for v in verses.verses))

    def test_typo_only_and_incomplete_terms(self):
        verses = index("Dumnezeu", "Dumnezeu este bun", "bun", "Cântă")
        self.assertEqual(verses.search("dumnezu", 5)[0]['score'], 82)
        self.assertEqual(verses.search("dumnexu", 5)[0]['score'], 68)
        self.assertEqual(verses.search("dumne", 1)[0]['text'], "Dumnezeu")
        self.assertEqual(verses.search("cantx", 1)[0]['text'], "Cântă")
        for q in ["", "  - . ", "bxx", "xyzzzz", "și"]:
            self.assertEqual(verses.search(q, 4), [])
        self.assertEqual(verses.search("bun", 0), [])

    def test_common_hits_do_not_exclude_a_better_fuzzy_match(self):
        verses = index(*(["Pacea mea"] * 30), "Pace lumină")
        hits = verses.search("pacea lumino", 12)
        self.assertEqual(hits[0]['text'], "Pace lumină")
        self.assertGreater(hits[0]['score'], hits[1]['score'])
        self.assertEqual(len(hits), 12)
        self.assertEqual(hits, verses.search("pacea lumino", 50)[:12])

    def test_accents_word_boundaries_and_original_text(self):
        verses = index("Cerul", "În cer!", "Слово Божие")
        self.assertEqual(verses.search("I\u0302N CER", 1)[0]['text'], "În cer!")
        self.assertEqual(verses.search("cer", 1)[0]['text'], "În cer!")
        self.assertEqual(verses.search("слово божиe", 1)[0]['text'], "Слово Божие")


class BibleAPITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.service = BibleService()
        cls.ro = cls.service.get_version('ron-rccv')
        app = Flask(__name__)
        app.register_blueprint(routes.main_bp)
        cls.client = app.test_client()

    def get(self, endpoint, **params):
        with patch.object(routes, 'bible_service', self.service):
            response = self.client.get('/api/bible/' + endpoint, query_string=params)
        self.assertEqual(response.status_code, 200)
        return response.get_json()

    def test_real_typo_searches_rank_best_verse_first(self):
        for query, ref in [
            ('domnul este pastrul meu', 'Psalmii 23:1'),
            ('fiindca atat de mult a iubit dumnezu lumeaa', 'Ioan 3:16'),
            ('dragostea este indelug rabdatoare', '1 Corinteni 13:4'),
        ]:
            with self.subTest(query=query):
                hits = self.get('search', q=query, version='ron-rccv')
                self.assertEqual(hits[0]['ref'], ref)
                self.assertEqual(len(hits), 12)
                scores = [v['score'] for v in hits]
                self.assertEqual(scores, sorted(scores, reverse=True))
                self.assertTrue(all(0 < score < 100 for score in scores))
                chapter = self.get('chapter', ref=hits[0]['ref'], version='ron-rccv')
                slide = chapter['slides'][chapter['current_slide_index']]
                self.assertEqual(slide, {'label': ref, 'text': hits[0]['text']})

    def test_direct_reference_range_and_legacy_lookup(self):
        hits = self.get('search', q='Ioan 3:16-17')
        self.assertEqual([v['ref'] for v in hits[:2]], ['Ioan 3:16', 'Ioan 3:17'])
        self.assertEqual(hits[0]['score'], 100)
        self.assertLess(hits[2]['score'], 100)
        self.assertEqual(self.get('search', q='1 Ioan 3:16')[0]['ref'], '1 Ioan 3:16')
        self.assertEqual(self.get('search', q='Ioann 3:16')[0]['ref'], 'Ioan 3:16')
        self.assertEqual(self.get('search', q='Gen 1:1')[0]['ref'], 'Geneza 1:1')
        self.assertEqual(self.get('verses', ref='Ioan 3:16')[0],
                         {'label': 'Ioan 3:16', 'text': hits[0]['text']})
        for ref in ('Ioan 999:16', 'Ioan 3:99', 'Ioan 3:17-16', '9 Ioan 3:16'):
            self.assertEqual(self.ro.find_verses(ref), [])
        chapter, offset = self.ro.chapter_for_reference('Ioan 3:16')
        self.assertEqual(chapter[offset]['ref'], 'Ioan 3:16')
        self.assertNotIn('score', chapter[offset])

    def test_book_chapter_and_verse_select_the_same_slide_as_the_first_hit(self):
        for query, ref in (
            ('Ioan', 'Ioan 1:1'), ('Ioan 3', 'Ioan 3:1'), ('Ioan 3 16', 'Ioan 3:16'),
            ('Ioan3:16', 'Ioan 3:16'), ('Psalm', 'Psalmii 1:1'),
            ('Psalmul 23', 'Psalmii 23:1'), ('Psalmi 23 4', 'Psalmii 23:4'),
            ('1 Ioan', '1 Ioan 1:1'), ('1Ioan4:8', '1 Ioan 4:8'),
            ('2 Ioan 1 3', '2 Ioan 1:3'), ('I Corinteni 13 4', '1 Corinteni 13:4'),
            ('Corinteni 13', '1 Corinteni 13:1'), ('Cântarea cântărilor 2 1', 'Cântarea cântărilor 2:1'),
            ('Faptele apostolilor', 'Faptele apostolilor 1:1'), ('Iona', 'Iona 1:1'),
        ):
            with self.subTest(query=query):
                hits = self.get('search', q=query)
                self.assertEqual(hits[0]['ref'], ref)
                scores = [v['score'] for v in hits]
                self.assertEqual(scores, sorted(scores, reverse=True))
                chapter = self.get('chapter', ref=query)
                self.assertEqual(chapter['slides'][chapter['current_slide_index']]['label'], ref)
                self.assertEqual(self.get('verses', ref=query)[0]['label'], ref)

    def test_typo_corrections_and_spoken_numbers(self):
        for query, ref in (
            ('Pslam', 'Psalmii 1:1'), ('Pslamul 23', 'Psalmii 23:1'),
            ('Ioann 3 16', 'Ioan 3:16'), ('Ion 3 16', 'Ioan 3:16'),
            ('2 Corintni 5 17', '2 Corinteni 5:17'),
            ('Apoclipsa 22 3', 'Apocalipsa 22:3'),
        ):
            with self.subTest(query=query):
                hit = self.get('search', q=query)[0]
                self.assertEqual(hit['ref'], ref)
                self.assertLess(hit['score'], 100)
        for query, ref in (
            ('Ioan capitolul trei, versetul șaisprezece.', 'Ioan 3:16'),
            ('Psalmul douăzeci și trei cu patru', 'Psalmii 23:4'),
            ('Întâi Corinteni treisprezece patru', '1 Corinteni 13:4'),
            ('A doua Timotei trei șaisprezece', '2 Timotei 3:16'),
        ):
            with self.subTest(query=query):
                self.assertEqual(self.get('search', q=query)[0]['ref'], ref)

    def test_reference_errors_and_text_search(self):
        for query in ('Ioan 0', 'Ioan 0 1', 'Ioan 3 0', 'Ioan 999', 'Ioan 2 26',
                      'Ioan 3 99', 'Ioan 3 17-16', '2 Ioan 4 8', '9 Ioan 3 16'):
            with self.subTest(query=query):
                self.assertEqual(self.get('search', q=query), [])
        self.assertIn('lume', self.get('search', q='lume')[0]['text'].lower())
        self.assertEqual(self.get('search', q='Domnul este pastrul meu')[0]['ref'], 'Psalmii 23:1')
        self.assertEqual([v['ref'] for v in self.ro.find_verses('Ioan 3 16-18', limit=2)],
                         ['Ioan 3:16', 'Ioan 3:17'])

    def test_full_book_names_in_an_edition_with_abbreviated_ids(self):
        for query, ref in (
            ('Genesis', 'Gen 1:1'), ('Psalms 23', 'Ps 23:1'), ('John 3 16', 'John 3:16'),
            ('First John four eight', '1John 4:8'), ('1 Corinthians 13 4', '1Cor 13:4'),
            ('Psalms one hundred nineteen verse one hundred five', 'Ps 119:105'),
            ('Revelatoin 21 4', 'Rev 21:4'),
        ):
            with self.subTest(query=query):
                self.assertEqual(self.get('search', q=query, version='eng-kjv')[0]['ref'], ref)

    def test_numeric_title_does_not_override_an_ordinary_chapter(self):
        for query, ref in (('Psalm 151', 'Psalm 151 1:1'), ('Ps 2', 'Psalms 2:1')):
            self.assertEqual(self.get('search', q=query, version='eng-gb-webbe')[0]['ref'], ref)

    def test_translation_change_uses_separate_index(self):
        english = self.get('search', q='for God so lovd the world', version='eng-kjv')
        self.assertEqual(english[0]['ref'], 'John 3:16')
        self.assertIn('God so loved', english[0]['text'])
        self.assertEqual(self.get('search', q='domnul este pastorul meu', version='ron-rccv')[0]['score'], 100)


if __name__ == '__main__':
    unittest.main()
