"""Keep native boundaries, nested search effects and partial commit scope explicit."""
import copy
from pathlib import Path
import unittest
from tools.trace_map_query_routes import read,validate,coordinates,model
ROOT=Path(__file__).resolve().parents[1]


class MapQueryRouteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.data=read(ROOT/'art/library/map-query-routes.json')

    def reject(self,mutate,message):
        data=copy.deepcopy(self.data);mutate(data)
        with self.assertRaisesRegex(ValueError,message):validate(ROOT,data)

    def test_all_profiles_have_original_queries_and_complete_regions(self):
        validate(ROOT,self.data)
        self.assertEqual(self.data['summary']['kinds'],dict(guard=526,neighbor=144,connected=80,motion=704))
        self.assertEqual(self.data['summary']['queries'],2376)
        self.assertEqual(self.data['summary']['object_region_pairs'],2014)

    def test_left_samples_preserve_original_order(self):
        self.assertEqual(coordinates(6,24,40),[(16,40),(8,40),(0,40),(16,48),(8,48),(0,48)])

    def test_invalid_boundary_rejects_before_world_lookup(self):
        s=dict(direction=0,packed_hex=bytes(60).hex(),occupant=-1,dynamic=0,x=24,y=16,skip=0)
        _,_,e=model('guard',s)
        self.assertEqual([q['native_value'] for q in e['queries']],[255])
        self.assertEqual(e['world_requests'],[])
        self.assertEqual(e['decisions'],[dict(flag=0,xy=[24,16])])

    def test_attribute_ten_changes_neighbor_distance(self):
        _,_,near=model('neighbor',dict(direction=2,uniform_attribute=9))
        _,_,far=model('neighbor',dict(direction=2,uniform_attribute=10))
        self.assertEqual(near['entity_requests'][0]['tile_xy'],[7,8])
        self.assertEqual(far['entity_requests'][0]['tile_xy'],[11,8])
        self.assertEqual(far['native_return'],42)

    def test_connected_side_effect_and_decision_are_both_preserved(self):
        _,_,e=model('connected',dict(direction=0,selector=0x91,enabled=1,inside=True))
        self.assertEqual([q['dynamic_flag'] for q in e['queries']],[1]*6+[0])
        self.assertEqual(e['writes'],[dict(actor_index=0,offset=0x88,size=4,value=0,pc=0x80055EE)])
        self.assertEqual(e['decisions'],[dict(flag=1,xy=[24,24])])

    def test_motion_field_b4_preserves_existing_interpolation_fields(self):
        s=dict(selector=0,enabled=1,extra94=1,field_b4=0,inside=True,argument=6)
        _,_,e=model('motion',s);self.assertEqual(len(e['writes']),12)
        s['field_b4']=1;before,after,e=model('motion',s)
        self.assertEqual(len(e['writes']),6)
        self.assertEqual(before[0x30:0x48],after[0x30:0x48])
        self.assertEqual(e['native_return'],0xffffffff)

    def test_changed_original_return_pc_rejected(self):
        self.reject(lambda d:d['cases'][0]['queries'][0].update(return_pc=0),'route/decision/write')

    def test_missing_connected_snapshot_is_rejected(self):
        def mutate(d):next(c for c in d['cases'] if c['kind']=='connected')['snapshot_actor_count']=1
        self.reject(mutate,'complete snapshots')

    def test_complete_world_movement_claim_is_rejected(self):
        self.reject(lambda d:d['contract'].update(full_ui_world_commit_verified=True),'scope')
        self.reject(lambda d:d['contract'].update(full_movement_verified=True),'scope')

if __name__=='__main__':unittest.main()
