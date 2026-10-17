"""Preserve native selection evidence, fallback slots and low-16-bit predicates."""
import copy
from pathlib import Path
import unittest

from tools.trace_battle_graphics import read,validate

ROOT=Path(__file__).resolve().parents[1]


class BattleGraphicsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.data=read(ROOT/'art/library/battle-graphics.json')

    def case(self,ident,flag=0,arg5=0,predicate=0,field=0):
        return next(r for r in self.data['battle_cases'] if
            (r['selector_id'],r['arg3_flag'],r['arg5'],r['predicate_71668'],r['object_cf0'])==(ident,flag,arg5,predicate,field))

    def test_registered_evidence_retains_uncertainty(self):
        validate(ROOT,self.data)
        self.assertEqual(self.data['summary']['battle_distinct_resources'],71)
        self.assertFalse(self.data['contract']['character_identity_verified'])

    def test_null_pointer_keeps_original_slot_and_native_fallback(self):
        case=self.case(13,flag=1)
        self.assertEqual(case['table_reads'],[
            {'word_rom_offset':0x7AC78+13*4,'pointer':0},
            {'word_rom_offset':0x7ABF4,'pointer':0x8406EA4}])
        self.assertEqual(case['resource_id'],self.case(0)['resource_id'])

    def test_special_replacement_precedes_normal_table_selection(self):
        special=self.case(0,arg5=31)
        self.assertEqual(special['table_reads'][0]['word_rom_offset'],0x7ACFC+8)
        self.assertEqual(special['resource_id'],self.case(0,flag=1,arg5=31,predicate=1,field=3)['resource_id'])

    def test_object_state_special_case_is_retained(self):
        self.assertNotEqual(self.case(6)['resource_id'],self.case(6,field=3)['resource_id'])
        self.assertEqual(self.case(6,field=3)['table_reads'][0]['word_rom_offset'],0x7ACFC)

    def test_shared_predicate_checks_low16_instead_of_full_word(self):
        for kind in ('map','portrait'):
            cases={r['predicate_return']:r['resource_id'] for r in self.data['shared_predicate_cases'] if r['kind']==kind and r['getter_return']==0}
            self.assertEqual(cases[0],cases[65536])
            self.assertEqual(cases[1],cases[65535])
            self.assertNotEqual(cases[0],cases[1])

    def test_wrong_table_pointer_cannot_claim_matching_capture(self):
        data=copy.deepcopy(self.data);data['battle_cases'][0]['table_reads'][-1]['pointer']=0
        with self.assertRaisesRegex(ValueError,'differs from final'):validate(ROOT,data)

    def test_invented_character_identity_is_rejected(self):
        data=copy.deepcopy(self.data);data['contract']['character_identity_verified']=True
        with self.assertRaisesRegex(ValueError,'unsupported runtime or identity'):validate(ROOT,data)


if __name__=='__main__':unittest.main()
