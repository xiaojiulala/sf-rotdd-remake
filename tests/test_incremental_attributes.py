"""Keep source padding, patch deltas and coverage separate from gameplay claims."""
import copy
from pathlib import Path
import unittest
from tools.catalog_incremental_attributes import read, validate, changes

ROOT=Path(__file__).resolve().parents[1]


class IncrementalAttributeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.data=read(ROOT/'art/library/incremental-attributes.json')

    def reject(self, mutate, message):
        data=copy.deepcopy(self.data);mutate(data)
        with self.assertRaisesRegex(ValueError,message):validate(ROOT,data)

    def test_complete_physical_resources_and_single_patch_planes(self):
        validate(ROOT,self.data)
        self.assertEqual(self.data['summary']['coverage_resources'],227)
        self.assertEqual(self.data['summary']['incremental_sources'],67)
        self.assertEqual(self.data['summary']['patch_states'],47)
        self.assertEqual(self.data['summary']['state_planes'],80)
        self.assertTrue(all(bool(c['base_planes'])!=bool(c['incremental_sources']) for c in self.data['coverage']))

    def test_short_source_retains_both_independent_and_native_bytes(self):
        sources=[s for s in self.data['sources'] if s['implicit_last_zero']]
        self.assertEqual(len(sources),2)
        for s in sources:
            self.assertEqual(s['scene_id'],15)
            self.assertEqual(len(bytes.fromhex(s['source_decoded_hex'])),7)
            self.assertEqual(bytes.fromhex(s['packed_hex']),bytes.fromhex(s['source_decoded_hex'])+b'\0')
            self.assertTrue(s['prefill_verified'])
            self.assertEqual(s['prefill_byte'],165)

    def test_missing_prefill_evidence_is_rejected(self):
        self.reject(lambda d:d['sources'][0].update(prefill_verified=False),'nonzero-prefill')

    def test_original_short_stream_cannot_be_silently_padded(self):
        def mutate(d):
            s=next(s for s in d['sources'] if s['implicit_last_zero']);s['source_decoded_hex']+='00'
        self.reject(mutate,'padding or decoded hash')

    def test_wrong_auxiliary_binding_is_rejected(self):
        self.reject(lambda d:d['states'][0]['planes'][0].update(source_id='unknown'),'source binding')

    def test_missing_resource_ledger_entry_is_rejected(self):
        self.reject(lambda d:d['coverage'].pop(),'coverage ledger')

    def test_activation_and_gameplay_claims_rejected(self):
        self.reject(lambda d:d['states'][0].update(default_state=True),'activation')
        self.reject(lambda d:d['contract'].update(role_dependent_walkability_verified=True),'scope')

    def test_change_bounds_are_inclusive_and_ignore_unchanged_cells(self):
        self.assertEqual(changes(bytes([0,1,2,3,4,5]),bytes([0,9,2,3,8,5]),3),dict(cells=2,bounds_xyxy=[1,0,1,1],transitions={'1>9':1,'4>8':1}))
        self.assertEqual(changes(bytes(6),bytes(6),3),dict(cells=0,bounds_xyxy=None,transitions={}))

    def test_native_query_hash_cannot_be_replaced_by_changed_cell_count(self):
        self.reject(lambda d:d['states'][0]['planes'][0].update(native_query_sha256='0'*64),'native query')

if __name__=='__main__':unittest.main()
