"""Guard second-loader coverage and preserve action-routing limits."""
import copy
from pathlib import Path
import unittest
from tools.trace_battle_actions import read,validate

ROOT=Path(__file__).resolve().parents[1]


class BattleActionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.data=read(ROOT/'art/library/battle-actions.json')

    def case(self,style,channel,request,predicate):
        return next(r for r in self.data['action_wrapper_cases'] if
            (r['style_row'],r['channel'],r['action_request'],r['predicate_7155c'])==(style,channel,request,predicate))

    def test_combined_loaders_cover_current_classified_battle_set(self):
        validate(ROOT,self.data)
        self.assertEqual(self.data['summary']['additional_resources'],62)
        self.assertEqual(self.data['summary']['combined_battle_resources'],133)
        self.assertEqual(self.data['untraced_classified_battle_resources'],[])

    def test_second_loader_uses_original_id_offset(self):
        first=self.data['second_loader_cases'][0];last=self.data['second_loader_cases'][63]
        self.assertEqual(first['selector_id'],33)
        self.assertEqual(first['table_reads'][0]['word_rom_offset'],0x7AD18)
        self.assertEqual(last['selector_id'],96)
        self.assertEqual(last['table_reads'][0]['word_rom_offset'],0x7AE14)

    def test_rejected_ids_never_read_table(self):
        rejected=self.data['second_loader_cases'][64:]
        self.assertTrue(all(not r['table_reads'] and r['status']=='no_sprite_load' for r in rejected))

    def test_native_counter_is_not_capped_to_five_requests(self):
        row=self.data['style_rows'][4]
        self.assertEqual(row['groups'],[1,2,3,4,5])
        self.assertEqual(row['native_count'],12)
        self.assertTrue(row['count_crosses_row'])
        data=copy.deepcopy(self.data);data['style_rows'][4]['native_count']=5
        with self.assertRaisesRegex(ValueError,'invalid native count'):validate(ROOT,data)

    def test_branch_selects_configured_style_or_native_fallback(self):
        self.assertEqual(self.case(4,0,4,1)['animation_calls'][0]['group_index'],5)
        self.assertEqual(self.case(4,0,4,0)['animation_calls'],[])
        self.assertEqual(self.case(4,1,4,0)['animation_calls'][0]['group_index'],5)

    def test_unsupported_channels_do_not_start_playback(self):
        self.assertTrue(all(not r['animation_calls'] and r['native_return']==0
            for r in self.data['action_wrapper_cases'] if r['channel'] in (2,4)))

    def test_missing_request_does_not_get_an_invented_idle_group(self):
        self.assertEqual(self.case(0,1,0,0)['animation_calls'],[])
        self.assertEqual(self.case(1,1,0,0)['animation_calls'][0]['group_index'],0)

    def test_animation_names_require_further_evidence(self):
        data=copy.deepcopy(self.data);data['contract']['action_semantics_verified']=True
        with self.assertRaisesRegex(ValueError,'unsupported semantic'):validate(ROOT,data)


if __name__=='__main__':unittest.main()
