"""Protect color mode, blank tile treatment and uncertainty in gap findings."""
from pathlib import Path
import struct
import unittest

from tools.investigate_original_gaps import read, render_standalone, validate, validate_semantics, patch_rectangle, ResourceError

ROOT=Path(__file__).resolve().parents[1]


class OriginalInvestigationTests(unittest.TestCase):
    def layer(self,entry):return {'width':1,'height':1,'data':struct.pack('<H',entry)}

    def test_eight_bit_ignores_palette_bank_and_honors_flip(self):
        palette=bytearray(512);struct.pack_into('<H',palette,2,31)
        image=render_standalone(b'\x01'+bytes(63),palette,self.layer(0xA400),8)
        self.assertEqual(image.getpixel((7,0)),(255,0,0,255))
        self.assertEqual(image.getpixel((0,0))[3],0)

    def test_four_bit_uses_bank_and_nibble_order(self):
        palette=bytearray(512);struct.pack_into('<H',palette,17*2,31)
        image=render_standalone(b'\x01'+bytes(31),palette,self.layer(0x1000),4)
        self.assertEqual(image.getpixel((0,0)),(255,0,0,255))
        self.assertEqual(image.getpixel((1,0))[3],0)

    def test_only_explicit_blank_tail_can_reference_unloaded_tiles(self):
        self.assertIsNone(render_standalone(bytes(64),bytes(512),self.layer(511),8).getbbox())
        with self.assertRaisesRegex(ResourceError,'non-uploaded'):
            render_standalone(bytes(64),bytes(512),self.layer(2),8)

    def test_all_gap_resources_have_registered_native_evidence(self):
        data=read(ROOT/'art/library/original-investigation.json');validate(ROOT,data)
        self.assertEqual(data['summary']['resolved_backgrounds'],35)
        self.assertEqual(data['summary']['incremental_layers'],67)
        self.assertEqual(len(data['base_variant_warnings'][0]['paired_preview_images']),3)

    def test_partial_predecessor_is_not_guessed(self):
        data=read(ROOT/'art/library/original-investigation.json')
        data['partial_scenes'][0]['predecessor_scene']=1
        with self.assertRaisesRegex(ValueError,'predecessor'):
            validate(ROOT,data)

    def test_demo_alias_cannot_be_promoted_to_original_identity(self):
        data=read(ROOT/'art/library/semantic-reviews.json');validate_semantics(ROOT,data)
        data['entries'][0]['official_name']='hero'
        with self.assertRaisesRegex(ValueError,'identity'):
            validate_semantics(ROOT,data)

    def test_demo_association_requires_actual_source_offset(self):
        data=read(ROOT/'art/library/semantic-reviews.json')
        data['entries'][0]['demo_role']='mentor'
        with self.assertRaisesRegex(ValueError,'association'):
            validate_semantics(ROOT,data)

    def test_patch_preserves_surrounding_cells_and_rejects_crossing_edges(self):
        original=bytes(range(1,10))
        self.assertEqual(patch_rectangle(original,3,3,bytes([20,21]),2,1,1,1,1),bytes([1,2,3,4,20,21,7,8,9]))
        self.assertEqual(original,bytes(range(1,10)))
        for x,y in [(2,1),(-1,0),(0,3)]:
            with self.subTest(x=x,y=y),self.assertRaisesRegex(ValueError,'outside'):
                patch_rectangle(original,3,3,bytes([20,21]),2,1,x,y,1)


if __name__=='__main__':unittest.main()
