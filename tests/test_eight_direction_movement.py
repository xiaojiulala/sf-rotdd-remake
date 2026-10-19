"""Keep raw returns distinct from actual target calls and preserve original corner decisions."""
import copy
from pathlib import Path
import unittest
from tools.trace_eight_direction_movement import read,validate
ROOT=Path(__file__).resolve().parents[1]

class EightDirectionMovementTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.data=read(ROOT/'art/library/eight-direction-movement.json');cls.traces={k:{t['id']:t['records'] for t in v} for k,v in cls.data['traces'].items()}

 def case(self,**fields):return next(c for c in self.data['cases'] if all(c['input'][k]==v for k,v in fields.items()))
 def records(self,c,kind):return self.traces[kind][c['trace_ids'][kind]]

 def test_complete_original_scores_and_connected_states(self):
  validate(ROOT,self.data)
  self.assertEqual(self.data['summary']['native_cases'],6400)
  self.assertEqual(self.data['summary']['original_queries'],73600)
  self.assertEqual(self.data['summary']['original_world_searches'],31552)

 def test_return_one_can_have_no_target_helper(self):
  c=self.case(family='uniform',selector=0,attribute=0,direction=1,step_mode=1,field_ac=0)
  self.assertEqual(c['native_return'],1);self.assertFalse(c['target_prepared']);self.assertEqual(self.records(c,'helpers'),[])

 def test_field_ac_changes_attribute_gate_in_extended_mode(self):
  fields=dict(family='uniform',selector=0,attribute=1,direction=0,step_mode=1)
  a=self.case(**fields,field_ac=0);b=self.case(**fields,field_ac=1)
  self.assertTrue(a['target_prepared']);self.assertFalse(b['target_prepared']);self.assertEqual(a['native_return'],b['native_return'])

 def test_extended_mode_still_respects_255_dynamic_mask(self):
  c=self.case(family='dynamic',selector=0,direction=0,step_mode=1,field_ac=0,dynamic=255)
  self.assertFalse(c['target_prepared']);self.assertTrue(all(q[4]==255 for q in self.records(c,'queries')));self.assertEqual(self.records(c,'requests'),[])

 def test_single_left_north_obstacle_adjusts_target_east_and_keeps_north_facing(self):
  c=self.case(family='single_point',selector=0,direction=0,facing=0,point_override=[0,1])
  self.assertEqual(c['native_scores'][0],1);self.assertEqual(self.records(c,'helpers')[0][0],0x8007370)
  self.assertEqual([w[3] for w in self.records(c,'writes') if w[1]==0x1C],[2,0])

 def test_middle_north_obstacle_does_not_use_corner_adjustment(self):
  c=self.case(family='single_point',selector=0,direction=0,facing=0,point_override=[1,1])
  self.assertEqual(c['native_scores'][0],2);self.assertFalse(c['target_prepared']);self.assertEqual(c['native_return'],0)

 def test_corner_object_and_old_facing_choose_different_fallback_targets(self):
  fields=dict(family='occupancy',selector=0,direction=1,field0=0,obstacle_offset=[3,-2])
  a=self.case(**fields,facing=0);b=self.case(**fields,facing=2)
  self.assertEqual(a['native_scores'][:4],[0,0,0,0]);self.assertEqual(a['native_scores'][4],100)
  self.assertEqual(self.records(a,'helpers')[0][0],0x8007370);self.assertEqual(self.records(b,'helpers')[0][0],0x80072E8)

 def test_diagonal_helper_preserves_valid_old_facing_and_normalizes_other_value(self):
  a=self.case(family='uniform',selector=0,direction=1,attribute=0,step_mode=0,field_ac=0)
  b=self.case(family='controls',selector=0,direction=1,speed=0,field0=0,step_mode=0,field_ac=0)
  self.assertFalse(any(w[1]==0x1C for w in self.records(a,'writes')))
  self.assertEqual([w[3] for w in self.records(b,'writes') if w[1]==0x1C],[2])
  self.assertEqual(self.records(b,'helpers')[0][4],99)

 def test_unknown_speed_has_no_pre_helper_field34_store(self):
  c=self.case(family='controls',selector=0,direction=0,speed=3,field0=0,step_mode=0,field_ac=0)
  self.assertFalse(any(w[1]==0x34 for w in self.records(c,'writes')))

 def test_extended_target_keeps_original_cache_step_and_counter_scaling(self):
  c=self.case(family='uniform',selector=0,direction=2,attribute=0,step_mode=1,field_ac=0)
  writes=self.records(c,'writes')
  self.assertEqual(next(w[3] for w in writes if w[1]==0x40),72)
  self.assertEqual(next(w[3] for w in writes if w[1]==0x48),7)
  self.assertEqual([w[3] for w in writes if w[1]==0x34],[2,6])

 def test_raw_return_cannot_be_relabelled_as_success(self):
  d=copy.deepcopy(self.data);d['contract']['raw_return_is_movement_success']=True
  with self.assertRaisesRegex(ValueError,'source/scope'):validate(ROOT,d)
  d=copy.deepcopy(self.data);d['cases'][0]['native_scores'][0]+=1
  with self.assertRaisesRegex(ValueError,'input/score/target'):validate(ROOT,d)

if __name__=='__main__':unittest.main()
