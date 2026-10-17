"""Do not promote controlled record combinations into real character configs."""
import copy
from pathlib import Path
import unittest
from tools.link_battle_records import read,validate,bounds

ROOT=Path(__file__).resolve().parents[1]


class BattleRecordTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.data=read(ROOT/'art/library/battle-records.json')

    def test_native_profile_coverage_preserves_unknown_identities(self):
        validate(ROOT,self.data)
        self.assertEqual(self.data['summary']['record_profiles'],404)
        self.assertEqual(self.data['summary']['resources'],133)
        self.assertEqual(self.data['summary']['request_bounds']['out_of_bounds'],323)

    def test_missing_and_out_of_range_group_are_distinct(self):
        anim=[{'frames':[{'form':2}]}]
        self.assertEqual(bounds([-1,0,1],anim),[
            {'request':0,'group_index':-1,'status':'no_animation','forms':[]},
            {'request':1,'group_index':0,'status':'in_bounds','forms':[2]},
            {'request':2,'group_index':1,'status':'out_of_bounds','forms':[]}])

    def test_out_of_range_group_is_retained_without_clamping(self):
        variant=next(v for v in self.data['variants'] if v['source']=='first_loader' and v['source_case_index']==22)
        checks=next(c for c in self.data['check_sets'] if c['id']==variant['cf6_check_set_id'])
        mode=checks['cf6_checks'][2]
        self.assertEqual(mode['style_row'],8)
        self.assertEqual(mode['requests'][1]['group_index'],5)
        self.assertEqual(mode['requests'][1]['status'],'out_of_bounds')
        self.assertFalse(variant['runtime_feasibility_verified'])

    def test_renamed_runtime_pairing_is_rejected(self):
        data=copy.deepcopy(self.data);data['variants'][0]['runtime_feasibility_verified']=True
        with self.assertRaisesRegex(ValueError,'unproven runtime pairing'):validate(ROOT,data)

    def test_group_exists_does_not_prove_runtime_validity(self):
        data=copy.deepcopy(self.data);data['contract']['in_bounds_means_runtime_valid']=True
        with self.assertRaisesRegex(ValueError,'unsupported semantic'):validate(ROOT,data)

    def test_changed_record_fields_cannot_keep_original_graphic_link(self):
        data=copy.deepcopy(self.data);data['profiles'][0]['fields']['04']=999
        with self.assertRaisesRegex(ValueError,'record fields differ'):validate(ROOT,data)

    def test_body_checks_cannot_be_reused_for_other_layer(self):
        data=copy.deepcopy(self.data);data['contract']['cf7_paired_with_body_resource']=True
        with self.assertRaisesRegex(ValueError,'unsupported semantic'):validate(ROOT,data)


if __name__=='__main__':unittest.main()
