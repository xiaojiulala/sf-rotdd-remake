"""Original sample bytes stay distinct from uncertain banks and hardware wave generators."""
import copy
from pathlib import Path
import unittest
from tools.catalog_audio_samples import read,validate,classify
ROOT=Path(__file__).resolve().parents[1]

class AudioSampleTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.data=read(ROOT/'art/library/audio-samples.json')

 def reject(self,mutate,message):
  d=copy.deepcopy(self.data);mutate(d)
  with self.assertRaisesRegex(ValueError,message):validate(ROOT,d)

 def test_all_native_redirects_and_sample_sources(self):
  validate(ROOT,self.data)
  self.assertEqual(self.data['summary']['sample_kinds'],{'pcm_s8':94,'wave_4bit':8})
  self.assertEqual(self.data['summary']['native_redirect_cases'],1152)
  self.assertEqual(self.data['summary']['rejected_redirects'],87)

 def test_nested_type_rejection_cannot_be_changed_to_acceptance(self):
  def mutate(d):next(r for r in d['grid'] if r['rejected'])['rejected']=False
  self.reject(mutate,'redirect decision')

 def test_child_source_must_come_from_original_keymap(self):
  def mutate(d):d['grid'][0]['child_pointer']+=12
  self.reject(mutate,'redirect decision')

 def test_sample_range_must_follow_original_header_length(self):
  def mutate(d):next(s for s in d['samples'] if s['kind']=='pcm_s8')['bytes']+=1
  self.reject(mutate,'sample range')

 def test_original_sample_reference_cannot_be_dropped(self):
  self.reject(lambda d:d['samples'][0]['descriptor_references'].pop(),'sample range')

 def test_candidate_bank_length_is_not_complete_coverage(self):
  self.reject(lambda d:d['contract'].update(physical_bank_lengths_verified=True),'scope/source')

 def test_hardware_types_do_not_become_rom_recordings(self):
  for typ in (1,2,4,12):
   kind,ptr,n=classify(bytes([typ])+bytes(11),{})
   self.assertTrue(kind.startswith('hardware_'));self.assertIsNone(ptr);self.assertIsNone(n)

 def test_invalid_pcm_header_remains_unresolved(self):
  kind,ptr,n=classify(bytes(12),{0:'ff'*16})
  self.assertEqual(kind,'unresolved_sample_header');self.assertIsNone(n)

if __name__=='__main__':unittest.main()
