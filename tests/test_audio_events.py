"""Keep event controls, lexical guards and map candidates separate from actual playback."""
import copy
from pathlib import Path
import unittest
from tools.catalog_audio_events import read,validate
ROOT=Path(__file__).resolve().parents[1]

class AudioEventTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.data=read(ROOT/'art/library/audio-events.json')

 def reject(self,mutate,message):
  d=copy.deepcopy(self.data);mutate(d)
  with self.assertRaisesRegex(ValueError,message):validate(ROOT,d)

 def test_all_main_script_audio_commands_and_native_forwarding(self):
  validate(ROOT,self.data)
  self.assertEqual(self.data['summary']['script_commands'],784)
  self.assertEqual(self.data['summary']['native_cases'],75)
  self.assertEqual(self.data['summary']['linked_headers'],69)

 def test_original_trailing_comma_is_preserved(self):
  r=next(r for r in self.data['commands'] if r['line']==29285)
  self.assertEqual(r['text'],'117 &46,');self.assertEqual(r['argument'],46)
  self.assertEqual(r['link']['kind'],'effect')

 def test_control_request_cannot_be_assigned_an_audio_header(self):
  def mutate(d):next(r for r in d['commands'] if r['link']['kind']=='music_control')['link']['header_id']='audio.header.0015B2D4'
  self.reject(mutate,'line or header link')

 def test_restore_has_no_constant_header_for_all_script_sites(self):
  rows=[r for r in self.data['commands'] if r['opcode']==177]
  self.assertEqual(len(rows),34);self.assertTrue(all(r['link']['header_id'] is None for r in rows))

 def test_missing_source_command_is_rejected(self):
  self.reject(lambda d:d['commands'].pop(),'command coverage')

 def test_map_context_does_not_prove_runtime_reachability(self):
  def mutate(d):next(c for r in d['commands'] for c in r['contexts'])['runtime_reachability_verified']=True
  self.reject(mutate,'context scope')

 def test_native_enable_store_keeps_original_pc_and_value(self):
  def mutate(d):next(c for c in d['native_cases'] if c['opcode']==118)['manager_writes'][0]['pc']+=2
  self.reject(mutate,'VM audio result')

 def test_full_playback_is_not_claimed(self):
  self.reject(lambda d:d['contract'].update(audio_rendered=True),'scope/source')

 def test_disabled_effect_request_is_skipped_until_reenabled(self):
  rows=[r for r in self.data['continuous_cases'] if r['recipe']==2]
  self.assertEqual(rows[1]['opcode'],117);self.assertEqual(rows[1]['events'],[])
  self.assertEqual(rows[3]['events'][0]['function'],0x8072E14)
  self.assertEqual(rows[4]['events'][0]['function'],0x8072EF8)

 def test_restore_control_uses_saved_34_instead_of_fixture_20(self):
  row=next(r for r in self.data['continuous_cases'] if r['recipe']==1 and r['step']==3)
  self.assertEqual(row['events'],[{'function':0x802117C,'args':[0x2200000,1,1000]}])
  self.reject(lambda d:next(r for r in d['continuous_cases'] if r['recipe']==1 and r['step']==3)['events'][0]['args'].__setitem__(1,0),'continuous VM audio state')

if __name__=='__main__':unittest.main()
