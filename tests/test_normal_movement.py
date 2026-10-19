"""Ordinary movement keeps all ten reads, connected occupancy and raw target fields."""
import copy
from pathlib import Path
import unittest
from tools.trace_normal_movement import read,validate
ROOT=Path(__file__).resolve().parents[1]

class NormalMovementTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.data=read(ROOT/'art/library/normal-movement.json');cls.traces={k:{t['id']:t['records'] for t in v} for k,v in cls.data['traces'].items()}

 def case(self,**fields):return next(c for c in self.data['cases'] if all(c['input'][k]==v for k,v in fields.items()))

 def records(self,c,kind):return self.traces[kind][c['trace_ids'][kind]]

 def test_complete_original_connected_coverage(self):
  validate(ROOT,self.data)
  self.assertEqual(self.data['summary']['native_cases'],3396)
  self.assertEqual(self.data['summary']['original_queries'],33960)
  self.assertEqual(self.data['summary']['original_world_searches'],10480)
  self.assertEqual(self.data['summary']['original_actor_stores'],26276)

 def test_inactive_side_obstacle_does_not_block_requested_direction(self):
  n=self.case(family='single_point',selector=0,point_override=[0,1],direction=0)
  e=self.case(family='single_point',selector=0,point_override=[0,1],direction=2)
  self.assertEqual(n['return_value'],-1);self.assertEqual(e['return_value'],0)
  self.assertEqual(n['trace_ids']['queries'],e['trace_ids']['queries']);self.assertEqual(len(self.records(n,'queries')),10)

 def test_dynamic_mask_is_read_but_collision_bypass_accepts(self):
  c=self.case(family='dynamic',selector=0,direction=0,dynamic=255,collision_check=0)
  self.assertEqual(c['return_value'],0);self.assertTrue(all(q[4]==255 for q in self.records(c,'queries')))

 def test_special_selector_has_entry_specific_attribute_predicate(self):
  common=dict(family='uniform',direction=0,field0=0,occupant=-1,collision_check=1)
  self.assertEqual(self.case(**common,selector=0,attribute=0)['return_value'],0)
  self.assertEqual(self.case(**common,selector=154,attribute=0)['return_value'],-1)
  self.assertEqual(self.case(**common,selector=0,attribute=6)['return_value'],-1)
  self.assertEqual(self.case(**common,selector=154,attribute=6)['return_value'],0)

 def test_field_zero_value_two_skips_connected_occupancy_and_still_reads_map(self):
  c=self.case(family='uniform',selector=0,direction=0,attribute=0,field0=2,occupant=3,collision_check=1)
  self.assertEqual(c['return_value'],0);self.assertEqual(self.records(c,'requests'),[]);self.assertEqual(len(self.records(c,'queries')),10)

 def test_blocked_setup_keeps_original_initial_writes(self):
  c=self.case(family='uniform',selector=0,direction=0,attribute=0,field0=0,occupant=3,collision_check=1)
  self.assertEqual(c['return_value'],-1);self.assertEqual([w[1] for w in self.records(c,'writes')],[0x30,0x38,0x3C,0x34])

 def test_negative_coordinate_target_cache_truncates_toward_zero(self):
  c=self.case(family='boundary',selector=0,direction=2,x=-1,y=64)
  self.assertEqual(c['return_value'],0)
  self.assertEqual(next(w[3] for w in self.records(c,'writes') if w[1]==0x48),1)

 def test_unknown_speed_keeps_original_field34(self):
  c=self.case(family='controls',selector=0,direction=0,speed=0xFFFFFFFF,field0=0)
  self.assertFalse(any(w[1]==0x34 for w in self.records(c,'writes')))

 def test_changed_trace_or_scope_rejected(self):
  d=copy.deepcopy(self.data);d['cases'][0]['after_sha256']='0'*64
  with self.assertRaisesRegex(ValueError,'snapshots'):validate(ROOT,d)
  d=copy.deepcopy(self.data);d['contract']['continuous_interpolation_verified']=True
  with self.assertRaisesRegex(ValueError,'source/scope'):validate(ROOT,d)

if __name__=='__main__':unittest.main()
