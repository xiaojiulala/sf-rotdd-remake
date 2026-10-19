"""Test evidence for native formatting without assuming display semantics."""
import copy
from pathlib import Path
import unittest
from tools.trace_text_formatter import read,validate
ROOT=Path(__file__).resolve().parents[1]

class TextFormatterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.data=read(ROOT/'art/library/text-formatter.json')

    def numeric(self,value,width):return next(c for c in self.data['cases'] if c['group']=='signed_integer_and_width' and c['arguments'][0]['value']==value and c['arguments'][0]['width']==width)['output_tokens'][1:-1]

    def test_native_cases_and_pool_position_evidence(self):
        validate(ROOT,self.data)
        self.assertEqual(self.data['summary']['native_formatter_cases'],129)
        self.assertEqual(self.data['summary']['pool_placeholder_occurrences'],963)

    def test_width_counts_sign_and_never_truncates(self):
        self.assertEqual(self.numeric(-123,5),[0x10,0x22,0x12,0x13,0x14])
        self.assertEqual(self.numeric(999,1),[0x1A]*3)

    def test_int32_minimum_survives_native_absolute_value_arithmetic(self):
        self.assertEqual(self.numeric(-2147483648,0),[0x22]+[0x11+int(c) for c in '2147483648'])

    def test_current_name_is_read_from_mutable_ram(self):
        rows=[c for c in self.data['cases'] if c['group']=='controlled_current_name_override']
        self.assertEqual(len(rows),2)
        for c in rows:
            self.assertEqual(c['output_tokens'],[0x3B,0x132])
            self.assertEqual(c['queried_strings'],[])

    def test_primary_name_placeholder_does_not_consume_argument(self):
        c=next(c for c in self.data['cases'] if c['group']=='mixed_argument_consumption')
        self.assertEqual([r['argument_index'] for r in c['argument_reads']],[0,0,1,2,3,4,5,5])

    def test_display_control_is_passed_through_at_formatting_stage(self):
        c=next(c for c in self.data['cases'] if c['input_tokens']==[0x132,10,0x13F])
        self.assertEqual(c['output_tokens'],c['input_tokens'])
        self.assertFalse(self.data['contract']['display_control_state_machine_verified'])

    def test_wrong_parameter_consumption_is_rejected(self):
        data=copy.deepcopy(self.data);data['cases'][0]['argument_reads'][0]['argument_index']=1
        with self.assertRaisesRegex(ValueError,'consumption/query mismatch'):validate(ROOT,data)

    def test_controlled_arguments_do_not_become_claimed_gameplay_state(self):
        data=copy.deepcopy(self.data);data['contract']['gameplay_argument_values_verified']=True
        with self.assertRaisesRegex(ValueError,'unsupported formatter scope'):validate(ROOT,data)

    def test_corrupted_name_query_offset_rejected(self):
        data=copy.deepcopy(self.data);data['reference_name_mappings'][0]['rom_offset']+=2
        with self.assertRaisesRegex(ValueError,'reference name source mismatch'):validate(ROOT,data)

if __name__=='__main__':unittest.main()
