"""Native map-word exchange evidence must preserve state and row conventions."""
import copy
from pathlib import Path
import struct
import unittest
from tools.catalog_layer_exchange import read,validate,exchange,transitions,TRACE
ROOT=Path(__file__).resolve().parents[1]


class LayerExchangeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.data=read(ROOT/'art/library/layer-exchange.json')

    def reject(self,mutate,message):
        data=copy.deepcopy(self.data);mutate(data)
        with self.assertRaisesRegex(ValueError,message):validate(ROOT,data)

    def test_complete_original_and_controlled_coverage(self):
        validate(ROOT,self.data)
        self.assertEqual(self.data['summary']['direct_original_cases'],304)
        self.assertEqual(self.data['summary']['synthetic_direct_cases'],144)
        self.assertEqual(self.data['summary']['synthetic_sequential_steps'],72)
        self.assertEqual(self.data['summary']['images'],646)

    def test_full_u16_map_words_swapped_and_restored(self):
        a=struct.pack('<4H',0xFC01,2,3,4);b=struct.pack('<4H',0xA805,6,7,8);raw=bytes.fromhex('1010')
        after_a,after_b,trace,matched,changed=exchange(a,b,raw,2,2,1)
        self.assertEqual(struct.unpack('<4H',after_a),(0xA805,2,7,4))
        self.assertEqual((matched,changed),(2,2))
        self.assertEqual(TRACE.unpack_from(trace),(0,0,0xA805,0x801FA48,2))
        self.assertEqual(exchange(after_a,after_b,raw,2,2,1)[:2],(a,b))

    def test_odd_width_exchange_uses_floor_byte_stride(self):
        a=bytes(12);b=struct.pack('<6H',1,2,3,4,5,6)
        # Storage rows would be 1,2,3 / 4,5,6; exchange rows are 1,2,3 / 3,0,4.
        after,_,_,matched,_=exchange(a,b,bytes.fromhex('12304560'),3,2,3)
        self.assertEqual(struct.unpack('<6H',after),(0,0,3,4,0,0))
        self.assertEqual(matched,2)

    def test_equal_old_new_and_zero_transition_rules(self):
        self.assertEqual(transitions(3,3),[])
        self.assertEqual(transitions(0,3),[3])
        self.assertEqual(transitions(3,0),[3])
        self.assertEqual(transitions(2,3),[2,3])

    def test_written_values_and_original_pc_digest_cannot_be_forged(self):
        self.reject(lambda d:d['scenes'][0]['cases'][0].update(trace_sha256='0'*64),'effect/trace')

    def test_omitted_empty_or_zero_cases_rejected(self):
        self.reject(lambda d:d['scenes'][0]['cases'].pop(0),'direct value coverage')

    def test_sequential_swap_order_is_checked(self):
        self.reject(lambda d:d['synthetic']['transitions'][3].update(swap_values=[2,1]),'controller recipe')

    def test_unselected_slot_and_restoration_proofs_required(self):
        self.reject(lambda d:d['synthetic']['direct_cases'][0].update(inactive_slots_unchanged=False),'restore/inactive')

    def test_gameplay_and_default_claims_rejected(self):
        self.reject(lambda d:d['contract'].update(occlusion_semantics_verified=True),'scope')
        self.reject(lambda d:d['contract'].update(original_default_variant_verified=True),'scope')

if __name__=='__main__':unittest.main()
