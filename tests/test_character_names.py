"""Preserve glyph review provenance, pending readings and native slot linkage."""
import copy
from pathlib import Path
import unittest
from unittest.mock import patch
from tools.review_character_names import read,validate,validate_reviews,build
ROOT=Path(__file__).resolve().parents[1]

class CharacterNameTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data=read(ROOT/'art/library/character-names.json')
        cls.reviews=read(ROOT/'art/library/name-transcriptions.json')

    def test_generated_associations_match_native_sources(self):
        validate(ROOT,self.data)
        self.assertEqual(self.data['summary']['resource_associations'],99)

    def test_complete_visual_transcription_links_all_three_graphic_families(self):
        e=self.data['entries'][0]
        self.assertEqual(e['unicode_transcription'],'马克斯')
        self.assertEqual(e['name_token_units'],[0x132,0x12A,0x13F])
        self.assertEqual(e['map_resource_id'],'rom.resource.001FEAC4.CHAR')
        self.assertEqual(e['portrait_resource_id'],'rom.resource.0057DBF8.CHAS')

    def test_pending_characters_never_become_accepted_names(self):
        reviews=copy.deepcopy(self.reviews);r=next(r for r in reviews['glyph_reviews'] if r['token']==0x130)
        r.update(status='needs_review',unicode=None,candidates=['列'])
        with patch('tools.review_character_names.read',side_effect=lambda path: reviews if path.name=='name-transcriptions.json' else read(path)):
            e=build(ROOT)['entries'][11]
        self.assertEqual(e['display_transcription'],'阿□夫')
        self.assertIsNone(e['unicode_transcription'])
        self.assertEqual(e['unresolved_tokens'],[0x130])

    def test_reviewed_literal_q_is_not_silently_rewritten(self):
        e=self.data['entries'][32]
        self.assertEqual(e['unicode_transcription'],'柯约卡Q')
        self.assertEqual(e['name_token_units'][-1],0x3B)

    def test_pending_review_cannot_accept_a_candidate(self):
        reviews=copy.deepcopy(self.reviews);r=next(r for r in reviews['glyph_reviews'] if r['token']==0x130);r.update(status='needs_review',unicode='列',candidates=['列'])
        with self.assertRaisesRegex(ValueError,'pending glyph'):validate_reviews(ROOT,reviews)

    def test_second_pixel_review_completes_initial_names_and_corrects_yang(self):
        self.assertEqual(self.data['summary']['complete_visual_transcriptions'],33)
        self.assertEqual(self.data['summary']['transcribed_glyphs'],58)
        self.assertEqual(self.data['entries'][29]['unicode_transcription'],'养乐多')
        self.assertFalse(self.reviews['contract']['independent_human_review_completed'])

    def test_changed_pixel_evidence_rejected(self):
        reviews=copy.deepcopy(self.reviews);reviews['glyph_reviews'][0]['raw_sha256']='0'*64
        with self.assertRaisesRegex(ValueError,'glyph evidence'):validate_reviews(ROOT,reviews)

    def test_visual_review_does_not_claim_original_unicode_table(self):
        reviews=copy.deepcopy(self.reviews);reviews['contract']['original_unicode_table_recovered']=True
        with self.assertRaisesRegex(ValueError,'unsupported transcription provenance'):validate_reviews(ROOT,reviews)

    def test_graphic_reassignment_rejected(self):
        data=copy.deepcopy(self.data);data['entries'][0]['map_resource_id']=data['entries'][1]['map_resource_id']
        with self.assertRaisesRegex(ValueError,'unsupported character name associations'):validate(ROOT,data)

    def test_demo_assignments_and_party_membership_not_inferred(self):
        for key in ('demo_actor_assignments_changed','party_membership_verified','official_name_standardization_verified'):
            data=copy.deepcopy(self.data);data['contract'][key]=True
            with self.assertRaisesRegex(ValueError,'unsupported character name associations'):validate(ROOT,data)

if __name__=='__main__':unittest.main()
