"""Original driver preparation preserves inactive fields and guarded rejection."""
import copy
from pathlib import Path
import struct
import unittest
from tools.trace_audio_headers import read,validate,model,MAGIC
ROOT=Path(__file__).resolve().parents[1]


class AudioHeaderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data=read(ROOT/'art/library/audio-headers.json');cls.headers=read(ROOT/'art/library/audio-index.json')['tables']['headers']

    def spec(self,h,**overrides):return dict(header_id=h['id'],profile='capacity',capacity=16,protected=0,old_priority=165,bad_magic=None)|overrides

    def reject(self,mutate,message):
        data=copy.deepcopy(self.data);mutate(data)
        with self.assertRaisesRegex(ValueError,message):validate(ROOT,data)

    def test_complete_sources_and_original_write_traces(self):
        validate(ROOT,self.data)
        self.assertEqual(self.data['summary']['native_cases'],976)
        self.assertEqual(self.data['summary']['original_store_records'],28462)
        self.assertEqual(self.data['summary']['headers'],122)

    def test_capacity_one_preserves_all_outside_slots(self):
        h=next(h for h in self.headers if h['count_byte']>1);before,after,_,e=model(h,self.spec(h,capacity=1))
        self.assertEqual(e['active_track_prefix'],1)
        self.assertEqual(before[1][80:],after[1][80:])
        self.assertEqual(struct.unpack_from('<I',after[1],0x40)[0],h['track_pointer_candidates'][0])

    def test_zero_count_header_clears_status_but_keeps_old_sequence_pointer(self):
        h=next(h for h in self.headers if h['count_byte']==0);before,after,_,e=model(h,self.spec(h))
        self.assertEqual(e['active_track_prefix'],0)
        self.assertTrue(all(after[1][i*80]==0 for i in range(16)))
        self.assertEqual(struct.unpack_from('<I',after[1],0x40)[0],0xBAD0000)
        self.assertEqual(struct.unpack_from('<I',after[0],0x30)[0],h['bank_pointer_candidate'])

    def test_bad_signature_has_no_writes_or_helper_calls(self):
        h=self.headers[0];before,after,records,e=model(h,self.spec(h,bad_magic=MAGIC+1))
        self.assertEqual(before,after);self.assertEqual(records,[]);self.assertEqual(e['release_track_indices'],[])
        self.assertFalse(e['accepted'])

    def test_equal_priority_accepts_and_higher_old_priority_rejects(self):
        h=next(h for h in self.headers if h['header_bytes'][2]<255);p=h['header_bytes'][2]
        self.assertTrue(model(h,self.spec(h,protected=1,old_priority=p))[3]['accepted'])
        self.assertFalse(model(h,self.spec(h,protected=1,old_priority=p+1))[3]['accepted'])

    def test_old_priority_is_ignored_without_protected_input(self):
        h=next(h for h in self.headers if h['header_bytes'][2]<255)
        self.assertTrue(model(h,self.spec(h,old_priority=255))[3]['accepted'])

    def test_changed_original_store_value_is_rejected(self):
        def mutate(d):next(t for t in d['traces'] if t['records'])['records'][0][3]=0
        self.reject(mutate,'trace archive')

    def test_missing_source_case_or_snapshot_rejected(self):
        self.reject(lambda d:d['cases'].pop(),'case/trace coverage')
        self.reject(lambda d:d['cases'][0].update(after_sha256='0'*64),'complete header snapshots')

    def test_original_helpers_do_not_claim_rendering_or_active_channel_teardown(self):
        self.reject(lambda d:d['contract'].update(audio_rendered=True),'scope')
        self.reject(lambda d:d['contract'].update(active_mixer_channel_release_verified=True),'scope')

if __name__=='__main__':unittest.main()
