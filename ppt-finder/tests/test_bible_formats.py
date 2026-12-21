"""Verify that different Bible XML layouts supply searchable verse text."""

import unittest

from app.services.bible_service import BibleVersion


class BibleFormatTests(unittest.TestCase):
    def setUp(self):
        self.version = BibleVersion("", "Example", "eng")

    def test_usfx_optional_attributes_notes_and_implicit_book_end(self):
        verses = self.version._parse_usfx("""
            <usfx>
              <book id="GEN"><p sfm="mt">Genesis</p>
              <c id="1"/><v id="1" bcv="GEN.1.1"/>In the <w s="H7225">beginning</w>,
              God<f caller="+">a footnote</f> created.<ve/>
              <p>Unrelated title</p>
              <book id="EXO"><h>Exodus</h><c id="2"/><v id="5"/>A new book.<ve/>
        """)
        self.assertEqual([(v['ref'], v['text']) for v in verses], [
            ('Genesis 1:1', 'In the beginning, God created.'), ('Exodus 2:5', 'A new book.'),
        ])

    def test_osis_paired_verses(self):
        verses = self.version._parse_osis("""
            <osis xmlns="http://www.bibletechnologies.net/2003/OSIS/namespace">
              <verse osisID='Gen.1.1'>In the <w>beginning</w>, God created.</verse>
              <verse osisID='Gen.1.2'>Darkness<lb/>and light.</verse>
            </osis>
        """)
        self.assertEqual([v['ref'] for v in verses], ['Gen 1:1', 'Gen 1:2'])
        self.assertEqual(verses[0]['text'], 'In the beginning, God created.')
        self.assertEqual(verses[0]['norm_text'], 'in the beginning god created')
        self.assertEqual(verses[1]['text'], 'Darkness and light.')

    def test_osis_milestones_across_paragraphs(self):
        verses = self.version._parse_osis("""
            <osis>
              <p><verse osisID="John.3.16" sID="John.3.16.seID.34596" n="16"/>
                For God so <transChange type="added">loved</transChange></p>
              <p>the world<note>cross reference</note>.<verse eID="John.3.16.seID.34596"/>
                <title>Unrelated title</title>
                <verse sID="John.3.17" osisID="John.3.17" />For God sent
                <verse eID="John.3.17" /></p>
            </osis>
        """)
        self.assertEqual([(v['ref'], v['text']) for v in verses], [
            ('John 3:16', 'For God so loved the world.'),
            ('John 3:17', 'For God sent'),
        ])

    def test_zefania_extra_attributes_and_formatting(self):
        verses = self.version._parse_zefania("""
            <XMLBIBLE>
              <BIBLEBOOK bnumber="43" bname="John" bsname="Jn">
                <CHAPTER cnumber="3">
                  <CAPTION vref="16">Heading</CAPTION>
                  <VERS vnumber="16">For <STYLE>God</STYLE> so loved
                    the world<NOTE>annotation</NOTE>.</VERS>
                </CHAPTER>
              </BIBLEBOOK>
            </XMLBIBLE>
        """)
        self.assertEqual(len(verses), 1)
        self.assertEqual(verses[0]['ref'], 'John 3:16')
        self.assertEqual(verses[0]['book_id'], 'Jn')
        self.assertEqual(verses[0]['text'], 'For God so loved the world.')
        self.assertEqual(verses[0]['norm_text'], 'for god so loved the world')


if __name__ == '__main__':
    unittest.main()
