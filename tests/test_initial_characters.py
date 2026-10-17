"""Verify ROM slot provenance and preserve undecoded name/scope boundaries."""
import copy
from pathlib import Path
import struct
import unittest
from tools.catalog_initial_characters import read,read_tokens,validate,INIT_BASE,NAME_BASE

ROOT=Path(__file__).resolve().parents[1]

class InitialCharacterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.data=read(ROOT/'art/library/initial-characters.json')

    def test_registered_rom_initialization(self):
        validate(ROOT,self.data)
        self.assertTrue(self.data['contract']['native_character_interfaces'])
        self.assertEqual(self.data['summary']['initial_slots'],33)

    def test_name_provenance_tracks_each_initial_slot(self):
        for i,e in enumerate(self.data['entries']):
            self.assertEqual(e['initialization_table_rom_offset'],INIT_BASE+i*20)
            self.assertEqual(e['name_string_id'],NAME_BASE+i)
            self.assertIsNone(e['unicode_name'])

    def test_slot_one_uses_its_native_graphic_associations(self):
        e=self.data['entries'][1]
        self.assertIn('203B38',e['map_resource_id'].upper())
        self.assertIn('57ECAC',e['portrait_resource_id'].upper())

    def test_real_native_stats_replace_tagged_fixture_values(self):
        self.assertEqual(self.data['entries'][0]['record_fields']['stat_selector_3'],12)
        self.assertEqual(self.data['entries'][29]['record_fields']['stat_selector_3'],1)

    def test_default_state_uses_documented_native_fallback(self):
        self.assertEqual(self.data['summary']['native_fallback_cases'],33)
        for e in self.data['entries']:
            self.assertEqual(struct.unpack_from('<I',bytes.fromhex(e['presentation_record_hex']),0x18)[0],1)
            self.assertTrue(e['native_fallback_executed'])

    def test_unproven_unicode_name_is_rejected(self):
        data=copy.deepcopy(self.data);data['entries'][0]['unicode_name']='猜测'
        with self.assertRaisesRegex(ValueError,'unproven name'):validate(ROOT,data)

    def test_initial_slots_do_not_claim_party_or_full_pipeline(self):
        for field in ('party_membership_verified','full_regular_battle_pipeline_verified','all_variants_covered'):
            data=copy.deepcopy(self.data);data['contract'][field]=True
            with self.assertRaisesRegex(ValueError,'unsupported initial character scope'):validate(ROOT,data)

    def test_name_reader_requires_terminator_and_bounds(self):
        self.assertEqual(read_tokens(b'\x32\x01\0\0',0),[0x132])
        with self.assertRaisesRegex(ValueError,'outside ROM'):read_tokens(b'\x32\x01',0)
        with self.assertRaisesRegex(ValueError,'unterminated'):read_tokens(b'\x01\x01'*64,0)

if __name__=='__main__':unittest.main()
