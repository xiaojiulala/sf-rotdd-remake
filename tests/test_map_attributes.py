"""Preserve native map attribute indexing, query bounds and limited semantics."""
import copy
from pathlib import Path
import unittest
from tools.catalog_map_attributes import read,validate,storage_values,query_values,bg0_value
ROOT=Path(__file__).resolve().parents[1]

class MapAttributeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.data=read(ROOT/'art/library/map-attributes.json')

    def test_complete_base_plane_queries(self):
        validate(ROOT,self.data)
        self.assertEqual(self.data['summary']['attribute_planes'],166)
        self.assertEqual(self.data['summary']['cells'],1388624)

    def test_high_nibble_first_and_distinct_odd_row_strides(self):
        raw=bytes.fromhex('12304560')
        self.assertEqual(list(storage_values(raw,3,2)),[1,2,3,4,5,6])
        self.assertEqual(list(query_values(raw,3,2,'BG1')),[1,2,3,0,4,5])

    def test_boundaries_precede_attribute_read(self):
        raw=bytes((i*37+0xA5)&255 for i in range(60))
        self.assertEqual(bg0_value(raw,12,10,0,15),255)
        self.assertEqual(bg0_value(raw,12,10,0,16),6)
        self.assertEqual(bg0_value(raw,12,10,8,16),1)
        self.assertEqual(bg0_value(raw,12,10,72,16),5)
        self.assertEqual(bg0_value(raw,12,10,73,16),255)

    def test_dynamic_cell_only_ff_masks_query_when_enabled(self):
        raw=bytes((i*37+0xA5)&255 for i in range(60))
        self.assertEqual(bg0_value(raw,12,10,0,16,1,254),6)
        self.assertEqual(bg0_value(raw,12,10,0,16,1,255),255)
        self.assertEqual(bg0_value(raw,12,10,0,16,0,255),6)

    def test_guarded_allocations_preserve_original_request_size(self):
        scenes={s['scene_id']:s for s in self.data['scenes']}
        self.assertIn({'requested':4752,'capacity':4800},scenes[8]['reservation_overrides'])
        self.assertEqual(self.data['summary']['reserved_allocation_scenes'],5)
        self.assertEqual(self.data['summary']['reservation_events'],6)

    def test_reader_storage_differences_are_retained(self):
        self.assertEqual(self.data['summary']['reader_storage_mismatch_cells'],38)
        self.assertTrue(any(p['layer']=='BG1' and p['reader_storage_mismatch_cells'] for p in self.data['planes']))

    def test_scene_one_variants_remain_separate(self):
        self.assertEqual([(p['layer'],p['slot']) for p in self.data['planes'] if p['scene_id']==1],[('BG0',0),('BG1',0),('BG0',1),('BG1',1),('BG0',2),('BG1',2)])

    def test_wrong_native_query_digest_rejected(self):
        data=copy.deepcopy(self.data);data['planes'][0]['native_query_sha256']='0'*64
        with self.assertRaisesRegex(ValueError,'decode/query mismatch'):validate(ROOT,data)

    def test_raw_values_do_not_claim_full_walkability(self):
        for key in ('role_dependent_walkability_verified','bg1_swap_effect_verified','demo_collision_changed'):
            data=copy.deepcopy(self.data);data['contract'][key]=True
            with self.assertRaisesRegex(ValueError,'unsupported map attribute scope'):validate(ROOT,data)

if __name__=='__main__':unittest.main()
