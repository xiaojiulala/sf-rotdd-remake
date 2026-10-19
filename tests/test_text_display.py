"""Verify native control-field evidence and distinguish dispatch from full display."""
import copy
from pathlib import Path
import unittest
from tools.trace_text_display import read,validate
ROOT=Path(__file__).resolve().parents[1]

class TextDisplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.data=read(ROOT/'art/library/text-display.json')

    def case(self,token,mode=0,row=0,profile=0):return next(c for c in self.data['cases'] if (c['token'],c['mode'],c['row'],c['profile'])==(token,mode,row,profile))

    def test_all_native_dispatch_and_write_traces(self):
        validate(ROOT,self.data)
        self.assertEqual(self.data['summary']['native_dispatch_cases'],760)
        self.assertEqual(self.data['summary']['unique_write_traces'],85)

    def test_terminator_does_not_consume_or_apply_row_limit(self):
        e=self.case(0,mode=1,row=255,profile=1)
        self.assertEqual((e['fields']['state'],e['fields']['row'],e['fields']['index']),(7,255,1))

    def test_newline_wraps_byte_before_limit_check(self):
        e=self.case(10,row=255)
        self.assertEqual((e['fields']['row'],e['fields']['column'],e['fields']['index'],e['fields']['state']),(0,0,1,6))

    def test_limit_overrides_initial_control_state(self):
        self.assertEqual(self.case(1,row=0)['fields']['state'],13)
        e=self.case(1,row=3)
        self.assertEqual((e['fields']['state'],e['fields']['row'],e['fields']['column']),(27,2,0))

    def test_layout_modes_have_distinct_row_limits(self):
        self.assertEqual(self.case(10,mode=0,row=1)['fields']['state'],6)
        e=self.case(10,mode=1,row=1)
        self.assertEqual((e['fields']['state'],e['fields']['row']),(27,1))

    def test_counter_writes_and_gui_requests_stay_distinct(self):
        self.assertEqual(self.case(2)['fields']['counter22'],0)
        self.assertEqual(self.case(5)['fields']['counter22'],0x1234)
        e=self.case(14)
        self.assertEqual(e['fields']['counter26'],0)
        self.assertEqual(e['ui_requests'],[{'interface_slot':248,'args':[604,233,0],'stack_arg':0}])

    def test_ordinary_character_markers_use_position_bound(self):
        self.assertEqual(self.case(0x132,profile=1)['fields']['flag31'],0)
        self.assertEqual(self.case(0x132,profile=2)['fields']['flag31'],1)
        self.assertEqual(self.case(0x63,profile=0)['fields']['flag31'],1)

    def test_fake_write_pc_and_wrong_result_are_rejected(self):
        data=copy.deepcopy(self.data);data['write_traces'][0]['writes'][0]['rom_pc']=0
        with self.assertRaisesRegex(ValueError,'invalid native display write'):validate(ROOT,data)

    def test_one_dispatch_does_not_claim_button_or_full_state_machine(self):
        for key in ('wait_input_semantics_verified','full_state_machine_verified','ui_request_effect_executed'):
            data=copy.deepcopy(self.data);data['contract'][key]=True
            with self.assertRaisesRegex(ValueError,'unsupported display scope'):validate(ROOT,data)

    def test_optional_presence_is_not_an_audio_or_object_validity_claim(self):
        c=self.data['contract']
        self.assertNotIn('audio_service_absent',c)
        self.assertEqual(c['optional_service_global'],0x3000300)
        self.assertFalse(c['optional_service_role_verified'])
        self.assertEqual(self.data['optional_service_presence_cases'][1],dict(pointer=1,native_return=1))
        data=copy.deepcopy(self.data);data['contract']['audio_service_absent']=True
        with self.assertRaisesRegex(ValueError,'optional service identity or audio label'):validate(ROOT,data)

if __name__=='__main__':unittest.main()
