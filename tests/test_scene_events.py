"""Conservative source offsets, call returns and conditional map patch contexts."""
from pathlib import Path
import unittest

from tools.trace_scene_events import literal,parse_script,trace_contexts,read,validate
from tools.build_scene_states import recipes,validate as validate_states

ROOT=Path(__file__).resolve().parents[1]


class SceneEventTests(unittest.TestCase):
    def analyze(self,text):
        parsed=parse_script(text.encode('ascii'),0x1000)
        return parsed[0],trace_contexts(*parsed)[0]

    def test_literal_rejects_state_expression(self):
        self.assertEqual(literal('&100'),100)
        self.assertEqual(literal('-2'),-2)
        self.assertIsNone(literal('%n10'))
        self.assertIsNone(literal('1+2'))

    def test_byte_offsets_survive_crlf_and_blank_lines(self):
        records,*_=parse_script(b'@1\r\n\r\n36 &10\r\n',100)
        self.assertEqual(records[2]['rom_offset'],106)
        self.assertEqual(records[2]['line'],3)

    def test_map_load_inside_call_keeps_return_context(self):
        records,contexts=self.analyze('@1\n3 @2\n37 0,2,4\n4\n@2\n33 &9\n36 &10\n4\n')
        candidates=list(contexts[2].values())
        self.assertTrue(candidates)
        self.assertTrue(all(records[c['base_line_index']]['text']=='33 &9' for c in candidates))
        self.assertTrue(all(records[c['auxiliary_line_indices'][0]]['text']=='36 &10' for c in candidates))

    def test_if_else_keeps_two_alternatives_not_two_sequential_loads(self):
        text='@1\n33 &9\n2 (%n0)\n{\n36 &10\n}\n0\n{\n36 &13\n}\n37 0,2,4\n4\n'
        records,contexts=self.analyze(text)
        candidates=list(contexts[10].values())
        self.assertEqual({tuple(records[i]['text'] for i in c['auxiliary_line_indices']) for c in candidates},{('36 &10',),('36 &13',)})

    def test_callback_context_remains_candidate(self):
        records,contexts=self.analyze('@1\n33 &9\n36 &10\n77 1,@2\n4\n@2\n37 0,2,4\n4\n')
        self.assertTrue(all(c['evidence']=='registration_context_candidate' for c in contexts[6].values()))

    def test_clear_does_not_reuse_previous_auxiliary(self):
        records,contexts=self.analyze('@1\n33 &9\n36 &10\n38\n37 0,2,4\n4\n')
        self.assertTrue(all(not c['auxiliary_line_indices'] for c in contexts[4].values()))

    def test_missing_base_is_not_guessed_from_neighbor(self):
        _,contexts=self.analyze('@1\n36 &10\n37 0,2,4\n4\n')
        self.assertFalse(contexts)

    def test_registered_data_preserves_unresolved_runtime_state(self):
        events=read(ROOT/'art/library/scene-events.json');validate(ROOT,events)
        self.assertEqual(events['summary']['auxiliary_load_commands'],45)
        self.assertEqual(events['summary']['patch_commands'],73)
        self.assertEqual(events['summary']['partial_selectors_with_recipe_context'],25)
        states=read(ROOT/'art/library/scene-states.json');validate_states(ROOT,states)
        self.assertEqual(len(recipes(events)),47)
        states['states'][0]['default_state']=True
        with self.assertRaisesRegex(ValueError,'activation'):
            validate_states(ROOT,states)

    def test_state_coordinates_cannot_drift_from_script_source(self):
        states=read(ROOT/'art/library/scene-states.json')
        states['states'][0]['destination_tile_xy'][0]+=2
        with self.assertRaisesRegex(ValueError,'script evidence'):
            validate_states(ROOT,states)

    def test_odd_width_attributes_keep_the_complete_row_padded_output(self):
        states=read(ROOT/'art/library/scene-states.json')
        cases=[s for s in states['states'] if s['base_selector_id'] in (8,9)]
        self.assertTrue(cases)
        self.assertTrue(all({'requested':4752,'capacity':4800} in s['allocator_capacity_adjustments'] for s in cases))
        self.assertEqual(states['contract']['attribute_row_stride_bytes'],'ceil(width_tiles / 2)')


if __name__=='__main__':unittest.main()
