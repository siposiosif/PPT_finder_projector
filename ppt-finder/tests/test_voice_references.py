"""Spoken reference lookup works offline, without microphone or GPU dependencies."""
import unittest

from app.voice.references import local_reference_matches


class SpokenReferenceTests(unittest.TestCase):
    def test_short_final_utterances_only_announce_the_best_book(self):
        for spoken, expected in (
            ("Rut", "Rut 1:1"),
            ("Ioan", "Ioan 1:1"),
            ("Ioann 3", "Ioan 3:1"),
            ("Pslam 23", "Psalmii 23:1"),
            ("Psalmul douăzeci și trei", "Psalmii 23:1"),
            ("Ioan 3 16", "Ioan 3:16"),
            ("Ioan trei șaisprezece", "Ioan 3:16"),
            ("John chapter three verse sixteen.", "Ioan 3:16"),
            ("1 Ioan 4 8", "1 Ioan 4:8"),
        ):
            with self.subTest(spoken=spoken):
                matches = local_reference_matches(spoken)
                self.assertEqual([m["reference"] for m in matches], [expected])
                self.assertTrue(matches[0]["text"])

    def test_range_has_one_label_and_starts_at_the_requested_verse(self):
        match, = local_reference_matches("Ioan 3:16-17")
        self.assertEqual(match["reference"], "Ioan 3:16-17")
        self.assertTrue(match["url"].endswith("/ioan/3/16"))
        for number in (16, 17):
            single, = local_reference_matches(f"Ioan 3:{number}")
            self.assertIn(single["text"], match["text"])

    def test_invalid_reference_is_distinct_from_longer_speech(self):
        self.assertEqual(local_reference_matches("Ioan 999:16"), [])
        self.assertEqual(local_reference_matches("  "), [])
        self.assertIsNone(local_reference_matches("Astăzi citim din Ioan 3:16"))
        self.assertIsNone(local_reference_matches("Astăzi citim din Ioan 3:16 și discutăm pasajul."))
