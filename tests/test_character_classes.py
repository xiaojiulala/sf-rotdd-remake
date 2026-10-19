"""Validate class provenance and explicit conditions of native promotion probes."""
import copy
from pathlib import Path
import unittest
from tools.catalog_character_classes import read,validate,word
ROOT=Path(__file__).resolve().parents[1]

class CharacterClassTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.data=read(ROOT/'art/library/character-classes.json')

    def case(self,slot,mode='initial_level'):return next(e for e in self.data['promotion_cases'] if (e['slot_id'],e['mode'])==(slot,mode))

    def test_native_descriptor_closure_and_role_coverage(self):
        validate(ROOT,self.data)
        self.assertEqual(self.data['summary']['descriptor_candidates'],39)
        self.assertEqual(self.data['summary']['promotion_cases'],60)

    def test_class_id_is_not_appearance_selector(self):
        e=self.case(10)
        self.assertEqual((e['class_before'],e['class_after']),(4,22))
        self.assertEqual((e['graphics_before']['appearance_selector'],e['graphics_after']['appearance_selector']),(1,2))

    def test_original_and_injected_level_conditions_are_distinct(self):
        self.assertEqual(self.case(0)['predicates_before']['level'],0)
        seeded=self.case(0,'raw_level_10')
        self.assertEqual((seeded['raw_level_before'],seeded['predicates_before']['level']),(10,1))
        self.assertEqual(self.data['summary']['original_level_gate_satisfied'],3)

    def test_special_descriptors_are_not_forced_through_conversion(self):
        self.assertEqual([s['slot_id'] for s in self.data['initial_slots'] if not s['initial_descriptor_predicate']],[13,29,32])
        self.assertFalse(any(e['slot_id'] in (13,29,32) for e in self.data['promotion_cases']))

    def test_portrait_reuse_is_recorded_instead_of_fabricating_variants(self):
        self.assertNotEqual(self.case(0)['graphics_before']['portrait_resource_id'],self.case(0)['graphics_after']['portrait_resource_id'])
        self.assertEqual(self.case(1)['graphics_before']['portrait_resource_id'],self.case(1)['graphics_after']['portrait_resource_id'])
        self.assertEqual(self.data['summary']['portrait_changes'],1)

    def test_status_bit_reaches_original_battle_record(self):
        e=self.case(0);after=bytes.fromhex(e['after_transition_hex'])
        self.assertEqual((word(after,0x58),word(after,0x108)),(1,1))
        self.assertEqual(bytes.fromhex(e['graphics_after']['battle_record_hex'])[0x31],1)

    def test_wrong_stat_scaling_rejected(self):
        data=copy.deepcopy(self.data);e=data['promotion_cases'][0];raw=bytearray.fromhex(e['after_transition_hex']);raw[0x64]+=1;e['after_transition_hex']=raw.hex()
        with self.assertRaisesRegex(ValueError,'stat scaling mismatch'):validate(ROOT,data)

    def test_injected_level_does_not_claim_growth_or_full_ui(self):
        for key in ('seeded_level_includes_stat_growth','full_promotion_ui_rules_verified'):
            data=copy.deepcopy(self.data);data['contract'][key]=True
            with self.assertRaisesRegex(ValueError,'unsupported promotion scope'):validate(ROOT,data)

    def test_reference_to_wrong_class_name_rejected(self):
        data=copy.deepcopy(self.data);data['descriptors'][0]['name_string_id']+=1
        with self.assertRaisesRegex(ValueError,'descriptor/name mismatch'):validate(ROOT,data)

if __name__=='__main__':unittest.main()
