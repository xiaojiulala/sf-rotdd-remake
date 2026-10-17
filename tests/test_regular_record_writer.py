"""Preserve separate identity/graphic sources and conditional native writes."""
import copy
from pathlib import Path
import unittest
from tools.trace_regular_record_writer import read,validate

ROOT=Path(__file__).resolve().parents[1]


class RegularRecordWriterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data=read(ROOT/'art/library/regular-record-writer.json')
        cls.records={r['id']:r for r in cls.data['output_records']}

    def output(self,subtype=0,mask=0,predicate=0):
        case=next(c for c in self.data['cases'] if (c['interface_id'],c['graphic_id'],c['subtype'],c['status_mask'],c['entity_predicate'])==(7,22,subtype,mask,predicate))
        return self.records[case['record_id']]['fields']

    def test_registered_native_writer_evidence(self):
        validate(ROOT,self.data)
        self.assertEqual(self.data['summary']['native_writer_cases'],4098)
        self.assertEqual(self.data['summary']['documented_fields'],16)

    def test_identity_and_graphic_id_are_not_forced_equal(self):
        out=self.output()
        self.assertEqual((out['interface_id'],out['graphic_id']),(7,22))
        self.assertFalse(self.data['contract']['interface_id_equals_graphic_id_required'])

    def test_subtype_override_can_clear_equipment_value(self):
        self.assertEqual(self.output()['item_value'],0x56)
        special=self.output(subtype=5)
        self.assertEqual((special['subtype_override'],special['item_value']),(31,0))

    def test_status_priority_is_preserved_with_multiple_bits(self):
        self.assertEqual(self.output(mask=0xD8)['aux_sprite_selector'],2)
        self.assertEqual(self.output(mask=0xD0)['aux_sprite_selector'],4)
        self.assertEqual(self.output(mask=0xC0)['aux_sprite_selector'],3)
        self.assertEqual(self.output(mask=0x80)['aux_sprite_selector'],5)

    def test_entity_condition_preserves_original_template_value(self):
        template=bytes.fromhex(self.data['layout']['constructor_template_hex'])
        self.assertEqual(self.output(predicate=1)['lookup_b'],int.from_bytes(template[8:12],'little'))
        self.assertEqual(self.output(predicate=0)['lookup_b'],0x2222)

    def test_native_stat_stores_keep_actual_width(self):
        out=self.output()
        self.assertEqual(out['stat_selector_2'],0x23)
        self.assertEqual(out['stat_selector_3'],0x2345)

    def test_controlled_getter_values_are_not_claimed_as_real_game_state(self):
        data=copy.deepcopy(self.data);data['contract']['real_character_state_loaded']=True
        with self.assertRaisesRegex(ValueError,'unsupported identity or runtime'):validate(ROOT,data)

    def test_layout_cannot_merge_identity_and_graphic_fields(self):
        data=copy.deepcopy(self.data);data['layout']['fields'][1]['offset']=0
        with self.assertRaisesRegex(ValueError,'field layout mismatch'):validate(ROOT,data)


if __name__=='__main__':unittest.main()
