"""Verify pool reconstruction and keep inferred font/text limits explicit."""
import copy
from pathlib import Path
import unittest
from tools.catalog_text_pool import read,validate,token_units,read_string,POOL_START
ROOT=Path(__file__).resolve().parents[1]

class TextPoolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.data=read(ROOT/'art/library/text-pool.json')

    def test_native_inventory_and_complete_pool_reconstruction(self):
        validate(ROOT,self.data)
        self.assertEqual(self.data['summary']['translated_pool_entries'],4425)
        self.assertEqual(self.data['summary']['native_glyph_expansion_cases'],4674)

    def test_initialized_name_string_stays_byte_exact(self):
        e=self.data['entries'][4029]
        self.assertEqual(token_units(bytes.fromhex(e['tokens_hex'])),[0x132,0x12A,0x13F])
        self.assertEqual(e['pointer_rom_offset'],0x875CA4)

    def test_external_rows_are_not_decoded_as_translated_text(self):
        e=self.data['entries'][4533]
        self.assertEqual(e['status'],'outside_translated_pool_uninterpreted')
        self.assertNotIn('tokens_hex',e)
        self.assertEqual(self.data['summary']['external_pointer_entries'],109)

    def test_native_expansion_and_source_glyphs_are_distinct(self):
        self.assertEqual(self.data['summary']['glyph_candidates'],2337)
        self.assertEqual(self.data['summary']['highest_observed_token'],0xED7)
        self.assertEqual(self.data['summary']['max_referenced_glyph_end'],0x81CE20)

    def test_candidate_span_does_not_claim_full_table_or_font(self):
        for key in ('table_declared_count_verified','complete_font_extent_verified','control_semantics_verified','all_noncontrol_units_are_runtime_drawn_glyphs'):
            data=copy.deepcopy(self.data);data['contract'][key]=True
            with self.assertRaisesRegex(ValueError,'unsupported text/font scope'):validate(ROOT,data)

    def test_wrong_pointer_address_rejected(self):
        data=copy.deepcopy(self.data);data['entries'][0]['table_rom_offset']+=4
        with self.assertRaisesRegex(ValueError,'pointer row mismatch'):validate(ROOT,data)

    def test_expansion_evidence_corruption_rejected(self):
        data=copy.deepcopy(self.data);data['glyphs'][0]['native_expansion_sha256'][0]='0'*64
        with self.assertRaisesRegex(ValueError,'expansion mismatch'):validate(ROOT,data)

    def test_unaligned_units_and_external_string_reads_rejected(self):
        with self.assertRaisesRegex(ValueError,'unaligned'):token_units(b'1')
        with self.assertRaisesRegex(ValueError,'outside translated pool'):read_string(b'',POOL_START-2)

if __name__=='__main__':unittest.main()
