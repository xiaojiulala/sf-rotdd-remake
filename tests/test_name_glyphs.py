"""Check native pixel order, control-code bias and partial font scope."""
import copy
from pathlib import Path
import unittest
from tools.catalog_name_glyphs import read,validate,expand,glyph_offset,render,BASE
ROOT=Path(__file__).resolve().parents[1]

class NameGlyphTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.data=read(ROOT/'art/library/name-glyphs.json')

    def test_registered_native_evidence(self):
        validate(ROOT,self.data)
        self.assertEqual(self.data['summary']['native_expansion_cases'],116)

    def test_address_uses_control_bias_and_signed_wrap(self):
        self.assertEqual(glyph_offset(16),BASE)
        self.assertEqual(glyph_offset(0x132),BASE+(0x132-16)*36)
        self.assertEqual(glyph_offset(0xFFFF),BASE-17*36)

    def test_native_pixel_order_and_zero_modes(self):
        raw=bytes([0x1B])*36
        self.assertEqual(expand(raw,1),b'\x10\x32'*36)
        self.assertEqual(expand(raw,0),b'\x19\x32'*36)
        self.assertEqual(render(raw).getpixel((0,0)),(255,255,255,0))
        self.assertEqual(render(raw).getpixel((1,0)),(0,0,0,255))

    def test_truncated_glyph_rejected(self):
        with self.assertRaisesRegex(ValueError,'invalid glyph'):expand(bytes(35),0)

    def test_missing_glyph_rejected(self):
        data=copy.deepcopy(self.data);data['glyphs'].pop()
        with self.assertRaisesRegex(ValueError,'coverage mismatch'):validate(ROOT,data)

    def test_modified_native_pixel_evidence_rejected(self):
        data=copy.deepcopy(self.data);data['glyphs'][0]['native_expansions'][0]['sha256']='0'*64
        with self.assertRaisesRegex(ValueError,'expansion mismatch'):validate(ROOT,data)

    def test_unverified_unicode_transcription_rejected(self):
        data=copy.deepcopy(self.data);data['names'][0]['unicode_transcription']='guess'
        with self.assertRaisesRegex(ValueError,'unverified name'):validate(ROOT,data)

    def test_used_name_glyphs_do_not_claim_complete_font(self):
        for key in ('runtime_palette_verified','complete_font_extent_verified','full_unicode_mapping_verified'):
            data=copy.deepcopy(self.data);data['contract'][key]=True
            with self.assertRaisesRegex(ValueError,'unsupported font scope'):validate(ROOT,data)

if __name__=='__main__':unittest.main()
