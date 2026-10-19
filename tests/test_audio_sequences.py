"""Keep bounded native evidence linked to original header and descriptor sources."""
import copy
from pathlib import Path
import unittest
from tools.trace_audio_sequences import read,validate
ROOT=Path(__file__).resolve().parents[1]


class AudioSequenceTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.data=read(ROOT/'art/library/audio-sequences.json')

 def reject(self,mutate,message):
  data=copy.deepcopy(self.data);mutate(data)
  with self.assertRaisesRegex(ValueError,message):validate(ROOT,data)

 def test_original_bounded_coverage_and_source_links(self):
  validate(ROOT,self.data)
  self.assertEqual(self.data['summary']['command_dispatches'],4234)
  self.assertEqual(self.data['summary']['note_prefixes'],416)
  self.assertEqual(self.data['summary']['unique_descriptor_sources'],103)

 def test_running_status_must_keep_original_fetch_cursor(self):
  def mutate(d):
   c=next(c for r in d['headers'] for c in r['commands'] if c['raw_byte']<0x80);c['cursor_at_dispatch']+=1
  self.reject(mutate,'fetch/running status')

 def test_voice_selector_must_reference_header_bank(self):
  def mutate(d):next(v for r in d['headers'] for v in r['instrument_descriptors'])['selector']+=1
  self.reject(mutate,'descriptor copy')

 def test_resolved_note_cannot_claim_different_rom_descriptor(self):
  def mutate(d):next(n for r in d['headers'] for n in r['note_prefixes'])['resolved_descriptor_hex']='00'*12
  self.reject(mutate,'resolved ROM descriptor')

 def test_note_prefix_bytes_preserve_consumed_length(self):
  def mutate(d):next(n for r in d['headers'] for n in r['note_prefixes'])['prefix_hex']+='00'
  self.reject(mutate,'note prefix bytes')

 def test_full_state_hashes_remain_continuous_between_calls(self):
  self.reject(lambda d:d['headers'][0]['steps'][1].update(before_sha256='0'*64),'state continuity')

 def test_no_rendering_or_full_sequence_coverage_claim(self):
  self.reject(lambda d:d['contract'].update(audio_rendered=True),'scope/source')
  self.reject(lambda d:d['contract'].update(full_sequence_coverage_verified=True),'scope/source')

 def test_dummy_header_kept_without_invented_notes(self):
  audio=read(ROOT/'art/library/audio-index.json');dummy=next(h for h in audio['tables']['headers'] if h['count_byte']==0)
  row=next(r for r in self.data['headers'] if r['header_id']==dummy['id'])
  self.assertEqual(row['commands'],[]);self.assertEqual(row['note_prefixes'],[]);self.assertEqual(len(row['steps']),8)

if __name__=='__main__':unittest.main()
