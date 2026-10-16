"""Guard uncertain timing, retained forms and scene references in the original library."""
import copy
from pathlib import Path
import unittest

from tools.audit_original_library import animation_check, duplicate_sets, read, validate

ROOT = Path(__file__).resolve().parents[1]


class OriginalAuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = read(ROOT/"art/library/original-audit.json")

    def test_all_extracted_forms_and_animation_references_are_audited(self):
        validate(ROOT,self.data)
        self.assertEqual(self.data["summary"]["form_files_checked"],5903)
        self.assertEqual(self.data["summary"]["animation_groups"],2021)

    def test_unreferenced_forms_are_retained(self):
        self.assertEqual(animation_check([{"frames":[{"form":1,"duration_raw":0}]}],3),[0,2])

    def test_invalid_frame_and_duration_are_rejected(self):
        for form, duration in [(3,1),(-1,1),(True,1),(1,-1),(1,1.5)]:
            with self.subTest(form=form,duration=duration), self.assertRaises(ValueError):
                animation_check([{"frames":[{"form":form,"duration_raw":duration}]}],3)

    def test_duplicate_reporting_keeps_every_member(self):
        members = {"same":["a","b","c"],"other":["d"]}
        self.assertEqual(duplicate_sets(members),[{"sha256":"same","members":["a","b","c"]}])
        self.assertEqual(members["other"],["d"])

    def test_scene_dependency_cannot_point_to_unknown_resource(self):
        data = copy.deepcopy(self.data)
        data["scene_coverage"][0]["dependencies"].append({"role":"layout","id":"missing"})
        with self.assertRaisesRegex(ValueError,"unknown scene reference"):
            validate(ROOT,data)

    def test_partial_scene_containers_are_expanded_without_guessing_parent(self):
        pending = [d for s in self.data["scene_coverage"] for d in s["dependencies"] if d["role"]=="incremental_layout_container"]
        self.assertFalse(pending)
        partial=[s for s in self.data["scene_coverage"] if s["kind"]=="partial_update"]
        self.assertEqual(len(partial),25)
        self.assertTrue(all(s["predecessor_scene"] is None for s in partial))
        self.assertTrue(all(s["layout_status"]=="native_loader_verified_buffers" for s in partial))
        layouts = [d for s in self.data["scene_coverage"] for d in s["dependencies"] if d["role"]=="layout"]
        self.assertTrue(layouts)
        self.assertTrue(all(d["id"].endswith(".MAPS") for d in layouts))

    def test_preview_timing_cannot_be_claimed_as_original_seconds(self):
        data = copy.deepcopy(self.data)
        data["timing"]["seconds_verified"] = True
        with self.assertRaisesRegex(ValueError,"unsupported inference"):
            validate(ROOT,data)


if __name__ == "__main__":
    unittest.main()
