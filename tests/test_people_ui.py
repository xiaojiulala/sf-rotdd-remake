"""Keep native branch evidence separate from unproven character identities."""
import copy
from pathlib import Path
import unittest

from tools.catalog_people_ui import read, validate, aligned_references

ROOT=Path(__file__).resolve().parents[1]


class PeopleUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data=read(ROOT/'art/library/people-ui.json')

    def test_complete_test_matrix_preserves_unresolved_state(self):
        validate(ROOT,self.data)
        self.assertEqual(self.data['summary']['selector_cases'],1376)
        pending=[r for r in self.data['selectors'] if r['status']=='requires_extra_runtime_state']
        self.assertEqual(len(pending),8)
        self.assertTrue(all(r['selector_id']==70 for r in pending))

    def test_getter_branches_select_different_original_graphics(self):
        selected={(r['selector_id'],r['getter_return']):r.get('resource_id')
                  for r in self.data['selectors'] if r['kind']=='map'}
        self.assertEqual(selected[1,1],'rom.resource.00203B38.CHAR')
        self.assertNotEqual(selected[1,0],selected[1,1])
        self.assertNotEqual(selected[1,1],selected[1,5])

    def test_missing_case_is_rejected(self):
        data=copy.deepcopy(self.data);data['selectors'].pop()
        with self.assertRaisesRegex(ValueError,'coverage mismatch'):validate(ROOT,data)

    def test_unknown_name_cannot_be_filled_without_evidence(self):
        data=copy.deepcopy(self.data);data['selectors'][0]['official_name']='guessed'
        with self.assertRaisesRegex(ValueError,'identity requires'):validate(ROOT,data)

    def test_same_numbers_cannot_establish_cross_family_identity(self):
        data=copy.deepcopy(self.data);data['probe_contract']['same_selector_id_means_same_person']=True
        with self.assertRaisesRegex(ValueError,'unsupported identity'):validate(ROOT,data)

    def test_battle_empty_slots_are_retained(self):
        data=copy.deepcopy(self.data);data['battle_pointer_run']['entries'][46]['resource_id']='rom.resource.invalid'
        data['summary']['battle_pointer_candidates']+=1
        with self.assertRaisesRegex(ValueError,'empty slots'):validate(ROOT,data)

    def test_pointer_matches_remain_aligned_and_distinct(self):
        rom=bytes.fromhex('10000008001000000800000010000008')
        self.assertEqual(aligned_references(rom,{16:{'id':'sprite'}}),[
            {'word_rom_offset':0,'resource_id':'sprite'},
            {'word_rom_offset':12,'resource_id':'sprite'}])


if __name__=='__main__':unittest.main()
