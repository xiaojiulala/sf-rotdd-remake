"""Avoid turning every small sprite into a map actor or every large sprite into combat art."""
from pathlib import Path
import unittest
import uuid

from tools.classify_original_assets import classify, digest, read, safe_source, verify

ROOT = Path(__file__).resolve().parents[1]


class OriginalClassificationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.policy = read(ROOT/"art/library/classification-rules.json")

    def entry(self, offset, tag="CHAS", forms=1):
        return {"tag":tag,"rom_offset":offset,"directory":f"resources/{offset:08X}_{tag}","rendered_forms":forms}

    def test_card_is_not_character(self):
        self.assertEqual(classify(self.entry(0x64A154),self.policy)[0],"card_art")

    def test_minimap_is_not_battle_character(self):
        self.assertEqual(classify(self.entry(0x637370),self.policy)[0],"mini_map")

    def test_chest_inside_portrait_region_is_exception(self):
        self.assertEqual(classify(self.entry(0x59E6C0),self.policy)[0],"map_object")
        self.assertEqual(classify(self.entry(0x59ED70),self.policy)[0],"portrait")

    def test_item_icon_is_separate_from_large_weapon_sprite(self):
        self.assertEqual(classify(self.entry(0x5BF908,"CHAR"),self.policy)[0],"item_icon")
        self.assertEqual(classify(self.entry(0x54ACDC),self.policy)[0],"weapon_sprite")

    def test_unknown_sprite_is_not_guessed(self):
        self.assertEqual(classify(self.entry(0x1F791C,"CHAR",13),self.policy)[0],"unclassified_sprite")

    def test_raw_graphics_do_not_inherit_sprite_range(self):
        self.assertEqual(classify(self.entry(0x406EA4,forms=0),self.policy)[0],"unparsed_graphics")

    def test_layout_and_attributes_are_structural(self):
        self.assertEqual(classify(self.entry(0x406EA4,"MAPS"),self.policy)[:2],("map_layout","structural"))
        self.assertEqual(classify(self.entry(0x406EA4,"ATTS"),self.policy)[:2],("map_attributes","structural"))

    def test_all_original_ids_are_covered_once(self):
        data = read(ROOT/"art/library/original-classification.json")
        verify(ROOT,data)
        self.assertEqual(sum(e["kind"]=="sprite" for e in data["entries"]),703)
        self.assertEqual(sum(e.get("form_count",0) for e in data["entries"]),5903)

    def test_preview_sources_cannot_escape_extraction(self):
        with self.assertRaises(ValueError):
            safe_source(ROOT/"out/rotdd-final","../../README.md")

    def test_json_digest_is_portable_across_git_line_endings(self):
        folder = ROOT/"out/test-temp"/uuid.uuid4().hex
        folder.mkdir(parents=True)
        first, second = folder/"lf.json", folder/"crlf.json"
        try:
            first.write_bytes(b'{"schema_version":1}\n')
            second.write_bytes(b'{"schema_version":1}\r\n')
            self.assertEqual(digest(first),digest(second))
        finally:
            first.unlink(missing_ok=True)
            second.unlink(missing_ok=True)
            folder.rmdir()


if __name__ == "__main__":
    unittest.main()
