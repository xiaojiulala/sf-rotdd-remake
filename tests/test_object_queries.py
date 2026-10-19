"""Object search can write state; preserve this distinction and source linkage."""
import copy
from pathlib import Path
import unittest
from tools.catalog_object_queries import read,validate,model_one,expected
ROOT=Path(__file__).resolve().parents[1]


class ObjectQueryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.data=read(ROOT/'art/library/object-queries.json')

    def reject(self,mutate,message):
        data=copy.deepcopy(self.data);mutate(data)
        with self.assertRaisesRegex(ValueError,message):validate(ROOT,data)

    def test_all_native_cases_have_whole_actor_snapshots(self):
        validate(ROOT,self.data)
        self.assertEqual(self.data['summary']['native_cases'],1248)
        self.assertEqual(self.data['summary']['kinds'],dict(bounds=980,bridge=28,list=240))
        self.assertEqual(self.data['summary']['linked_resources'],6)

    def test_cached_bounds_are_inclusive_and_independent_of_image_alpha(self):
        self.assertEqual(model_one((0,1,0),(4,7)),(True,False))
        self.assertEqual(model_one((0,1,0),(8,9)),(True,False))
        self.assertEqual(model_one((0,1,0),(3,8)),(False,False))
        self.assertEqual(model_one((0,0,0),(6,8)),(False,False))

    def test_side_effect_is_not_a_hit_and_95_is_distinct(self):
        self.assertEqual(model_one((0x91,1,0),(6,8)),(False,True))
        self.assertEqual(model_one((0x95,1,0),(6,8)),(False,False))

    def test_self_skip_and_continue_after_side_effect(self):
        spec=dict(selector=0x91,enabled=1,extra94=0,second_enabled=1,self_index=0,target_tile_xy=[6,8])
        before,after,e=expected('list',spec)
        self.assertEqual(e['native_return'],2)
        self.assertEqual(e['writes'],[dict(actor_index=1,offset=0x88,size=4,value=0,pc=0x80055EE)])
        self.assertEqual(before[:512],after[:512])

    def test_omitted_side_effect_request_is_rejected(self):
        def mutate(d):next(c for c in d['cases'] if c['service_requests'])['service_requests']=[]
        self.reject(mutate,'result/request/write')

    def test_modified_snapshot_is_rejected(self):
        self.reject(lambda d:d['cases'][0].update(after_sha256='0'*64),'snapshot evidence')

    def test_wrong_graphic_resource_link_is_rejected(self):
        self.reject(lambda d:d['resource_links'][0]['resources'][0].update(id='wrong'),'resource association')

    def test_complete_case_order_required(self):
        self.reject(lambda d:d['cases'].pop(),'coverage')

    def test_unsupported_names_and_movement_claims_rejected(self):
        self.reject(lambda d:d['contract'].update(official_names_assigned=True),'scope')
        self.reject(lambda d:d['contract'].update(full_movement_verified=True),'scope')

if __name__=='__main__':unittest.main()
