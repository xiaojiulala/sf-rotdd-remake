"""Original script parameters must retain source offsets and limited scope."""
import copy
import struct
from pathlib import Path
import unittest
from tools.trace_script_battles import read,validate,script_recipes

ROOT=Path(__file__).resolve().parents[1]


class ScriptBattleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.data=read(ROOT/'art/library/script-battles.json')

    def test_original_script_recipes_have_native_body_and_action_evidence(self):
        validate(ROOT,self.data)
        self.assertEqual(self.data['summary']['recipes'],16)
        self.assertEqual(self.data['summary']['distinct_body_resources'],31)
        self.assertEqual(self.data['summary']['action_results'],{'in_bounds':749,'no_playback':691})

    def test_label_boundary_never_reuses_prior_constructor_state(self):
        raw=b'@1\n187 1,0,0,1,0,0,0\n@2\n188 33,0,0,1,10\n189\n'
        self.assertEqual(script_recipes(raw),[])

    def test_dynamic_argument_does_not_become_a_guessed_literal(self):
        raw=b'@1\n187 1,0,0,1,0,0,0\n188 %n0,0,0,1,10\n189\n'
        self.assertEqual(script_recipes(raw),[])

    def test_offsets_and_record_modifier_survive_crlf(self):
        raw=b'@1\r\n187 1,0,0,1,0,0,7\r\n188 33,0,0,1,10\r\n17\r\n189\r\n'
        recipe=script_recipes(raw,100)[0]
        self.assertEqual([c['opcode'] for c in recipe['commands']],[187,188,17,189])
        self.assertEqual(recipe['commands'][0]['rom_offset'],104)
        self.assertFalse(recipe['script_execution_verified'])

    def test_native_role_accessor_can_select_second_record_for_first_loader(self):
        recipe=next(r for r in self.data['recipes'] if r['submit_line']==1737)
        self.assertEqual([r['graphic_id'] for r in recipe['records']],[77,11])
        self.assertEqual(recipe['selected_bodies'][0]['record_offset'],0xE4)
        self.assertEqual(recipe['selected_bodies'][0]['selector_id'],11)
        self.assertEqual(recipe['selected_bodies'][1]['record_offset'],12)

    def test_original_state_calculation_is_not_fixed_to_one(self):
        self.assertEqual({r['native_cf0'] for r in self.data['recipes']},{1,2,3})
        self.assertFalse(self.data['contract']['native_condition_getters_stubbed'])

    def test_original_modifier_runs_after_record_construction(self):
        recipe=next(r for r in self.data['recipes'] if r['submit_line']==1737)
        self.assertEqual(recipe['commands'][0]['arguments'][6],17)
        raw=bytes.fromhex(recipe['records'][0]['raw_hex'])
        self.assertEqual(struct.unpack_from('<II',raw,8),(0,17))

    def test_full_script_execution_is_not_inferred_from_lexical_recipe(self):
        data=copy.deepcopy(self.data);data['recipes'][0]['script_execution_verified']=True
        with self.assertRaisesRegex(ValueError,'unproven full script'):validate(ROOT,data)

    def test_scripted_record_builder_does_not_complete_regular_battle_builder(self):
        data=copy.deepcopy(self.data);data['contract']['regular_battle_record_generator_verified']=True
        with self.assertRaisesRegex(ValueError,'unsupported runtime'):validate(ROOT,data)


if __name__=='__main__':unittest.main()
