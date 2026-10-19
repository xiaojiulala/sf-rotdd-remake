"""An initialized RAM voice is not the same as an unselected MIDI program."""
import copy
from pathlib import Path
import unittest
from tools.trace_audio_defaults import read,validate
ROOT=Path(__file__).resolve().parents[1]

class AudioDefaultTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.data=read(ROOT/'art/library/audio-defaults.json')

 def reject(self,mutate,message):
  d=copy.deepcopy(self.data);mutate(d)
  with self.assertRaisesRegex(ValueError,message):validate(ROOT,d)

 def test_both_initialized_ram_notes_have_original_provenance(self):
  validate(ROOT,self.data)
  self.assertEqual(self.data['summary']['initialized_ram_notes'],2)
  self.assertEqual(self.data['summary']['main_calls'],128)

 def test_ram_descriptor_cannot_be_replaced_by_fabricated_rom_source(self):
  def mutate(d):
   n=next(n for r in d['headers'] for n in r['note_prefixes'] if n['resolved_rom_source_pointer'] is None);n['resolved_rom_source_pointer']=0x807B380;n['resolved_source_equals_rom']=True
  self.reject(mutate,'missing initialized default')

 def test_initialized_bytes_cannot_be_all_zero(self):
  def mutate(d):next(n for r in d['headers'] for n in r['note_prefixes'] if n['resolved_rom_source_pointer'] is None)['resolved_descriptor_hex']='00'*12
  self.reject(mutate,'RAM voice provenance')

 def test_state_continuity_is_preserved(self):
  self.reject(lambda d:d['headers'][0]['steps'][1].update(before_sha256='0'*64),'state continuity')

 def test_audibility_and_full_conversion_remain_unverified(self):
  self.reject(lambda d:d['contract'].update(default_voice_audibility_verified=True),'scope/source')
  self.reject(lambda d:d['contract'].update(full_midi_conversion_verified=True),'scope/source')

if __name__=='__main__':unittest.main()
