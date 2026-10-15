"""Regressions for unsafe handoff references and broken map boundaries."""
import copy
from pathlib import Path
import unittest

from tools.validate_art import read_json, validate_spec, validate_registry, validate_map

ROOT = Path(__file__).resolve().parents[1]


class ArtContractTests(unittest.TestCase):
    def setUp(self):
        self.registry = read_json(ROOT/"art/asset-registry.json")
        self.spec = read_json(ROOT/"game/data/art-spec.json")
        self.castle = read_json(ROOT/"game/data/maps/castle-demo.json")
        self.battle = read_json(ROOT/"game/data/maps/south-road-demo.json")

    def test_current_maps_have_reachable_objectives(self):
        errors, metrics = validate_map(self.castle,self.registry)
        self.assertEqual(errors,[])
        self.assertEqual(metrics["reachable_cells"],metrics["walkable_cells"])
        self.assertEqual(validate_map(self.battle,self.registry)[0],[])

    def test_blocking_bridge_breaks_exit_and_npc_route(self):
        self.castle["blocked_regions"] = [[0,29,60,1]]
        errors, _ = validate_map(self.castle,self.registry)
        self.assertIn("exit is unreachable/outside trigger",errors)
        self.assertTrue(any("unreachable dialogue" in message for message in errors))

    def test_rejects_out_of_bounds_collision(self):
        self.castle["walk_regions"].append([59,43,2,2])
        self.assertTrue(validate_map(self.castle,self.registry)[0])

    def test_rejects_spawn_on_npc(self):
        self.castle["spawn"] = self.castle["actors"][0]["cell"]
        self.assertIn("spawn is blocked/out-of-world",validate_map(self.castle,self.registry)[0])

    def test_rejects_mismatched_visual_binding(self):
        self.castle["actors"][0]["asset_id"] = "chr.archer.walk"
        self.assertIn("actor asset id does not match sprite binding",validate_map(self.castle,self.registry)[0])

    def test_rejects_battle_unit_in_water(self):
        self.battle["units"][0]["cell"] = [1,3]
        self.assertIn("unit on blocked/occupied terrain",validate_map(self.battle,self.registry)[0])

    def test_rejects_unknown_terrain_symbol(self):
        self.battle["layout"][0] = "?"+self.battle["layout"][0][1:]
        self.assertTrue(validate_map(self.battle,self.registry)[0])

    def test_rejects_anchor_that_clips_character(self):
        self.spec["sprite"]["anchor"] = [128,10]
        self.assertIn("invalid v1 normalized frame geometry",validate_spec(self.spec))

    def test_rejects_changed_source_hash(self):
        self.registry["assets"] = [copy.deepcopy(self.registry["assets"][0])]
        self.registry["assets"][0]["sha256"] = "0"*64
        self.assertTrue(any("source changed" in message for message in validate_registry(ROOT,self.registry,self.spec)[0]))

    def test_rejects_external_source(self):
        self.registry["assets"] = [copy.deepcopy(self.registry["assets"][0])]
        self.registry["assets"][0]["source"] = "../outside.png"
        self.assertTrue(any("external source" in message for message in validate_registry(ROOT,self.registry,self.spec)[0]))


if __name__ == "__main__":
    unittest.main()
