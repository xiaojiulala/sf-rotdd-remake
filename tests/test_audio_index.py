"""Separate audio index aliases, native routing and still-undecoded audio."""
import copy
from pathlib import Path
import unittest
from tools.catalog_audio_index import read,validate,expected
ROOT=Path(__file__).resolve().parents[1]


class AudioIndexTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.data=read(ROOT/'art/library/audio-index.json')

    def reject(self,mutate,message):
        data=copy.deepcopy(self.data);mutate(data)
        with self.assertRaisesRegex(ValueError,message):validate(ROOT,data)

    def test_complete_bounded_native_routing_and_alias_inventory(self):
        validate(ROOT,self.data)
        self.assertEqual(self.data['summary']['native_cases'],994)
        self.assertEqual(self.data['summary']['unique_headers'],122)
        self.assertEqual(self.data['summary']['driver_repeated_header_bindings'],41)

    def test_driver_low16_alias_selects_same_header_and_player(self):
        t=self.data['tables'];a=expected(t,'driver',dict(input_id=162,effective_id=162))[2];b=expected(t,'driver',dict(input_id=0x100A2,effective_id=162))[2]
        self.assertEqual(a,b)

    def test_music_cache_and_control_branch_are_distinct(self):
        t=self.data['tables'];_,_,cached=expected(t,'music',dict(enabled=0,cached=True,id=1))
        self.assertEqual([e['function'] for e in cached['events']],[0x80211C4])
        _,_,control=expected(t,'music',dict(enabled=1,cached=False,id=34))
        self.assertEqual(control['events'],[dict(function=0x802117C,args=[0x2200000,1,1000])])

    def test_effect_disabled_and_stop_routing(self):
        t=self.data['tables'];self.assertEqual(expected(t,'effect',dict(enabled=0,channel=2,id=3))[2]['events'],[])
        self.assertEqual([e['function'] for e in expected(t,'effect',dict(enabled=1,channel=2,id=87))[2]['events']],[0x8072EF8])

    def test_nonzero_extra_halfword_and_zero_header_are_preserved(self):
        self.assertTrue(any(r['extra_halfword'] for r in self.data['tables']['driver_candidates']['records']))
        zero=[h for h in self.data['tables']['headers'] if h['count_byte']==0]
        self.assertEqual(len(zero),1);self.assertFalse(zero[0]['bank_pointer_in_rom'])

    def test_wrong_original_request_is_rejected(self):
        def mutate(d):next(c for c in d['cases'] if c['events'])['events'][0]['args'][0]=0
        self.reject(mutate,'selection/call')

    def test_removing_alias_or_header_is_rejected(self):
        self.reject(lambda d:d['tables']['driver_candidates']['records'].pop(),'bounded audio table coverage')
        self.reject(lambda d:d['tables']['headers'].pop(),'header/use inventory')

    def test_formal_names_and_complete_playback_claims_are_rejected(self):
        self.reject(lambda d:d['tables']['headers'][0].update(official_name='guessed song'),'invented name')
        self.reject(lambda d:d['contract'].update(playback_executed=True),'scope')

    def test_candidate_prefix_is_not_a_proven_physical_table_length(self):
        self.reject(lambda d:d['contract'].update(driver_physical_table_length_verified=True),'scope')
        self.reject(lambda d:d['tables']['music_wrapper'].update(control_id=33),'table interpretation')

if __name__=='__main__':unittest.main()
