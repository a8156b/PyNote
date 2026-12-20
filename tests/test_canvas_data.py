from __future__ import annotations

import json
import unittest

from pynote.canvas_data import (
    INK_VERSION,
    OBJECTS_VERSION,
    decode_json,
    encode_ink,
    encode_objects,
    normalize_ink,
    normalize_objects,
)


class CanvasDataTests(unittest.TestCase):
    def test_legacy_stroke_array_upgrades_to_v2(self) -> None:
        ink, upgraded = normalize_ink([{"points": [[1, 2]]}])
        self.assertTrue(upgraded)
        self.assertEqual(ink["v"], INK_VERSION)
        self.assertEqual(len(ink["strokes"]), 1)

    def test_legacy_object_array_upgrades_to_v2(self) -> None:
        objects, upgraded = normalize_objects(
            [{"name": "a.png", "x": 1, "y": 2, "w": 30, "h": 40}]
        )
        self.assertTrue(upgraded)
        self.assertEqual(objects["v"], OBJECTS_VERSION)
        self.assertEqual(objects["items"][0]["name"], "a.png")

    def test_current_version_is_not_marked_upgraded(self) -> None:
        ink, upgraded = normalize_ink({"v": INK_VERSION, "width": 100, "height": 50, "strokes": []})
        self.assertFalse(upgraded)
        objects, upgraded = normalize_objects({"v": OBJECTS_VERSION, "width": 100, "items": []})
        self.assertFalse(upgraded)

    def test_invalid_json_falls_back(self) -> None:
        self.assertEqual(decode_json("{bad", {}), {})
        ink, upgraded = normalize_ink("not json")
        self.assertTrue(upgraded)
        self.assertEqual(ink["strokes"], [])

    def test_encode_round_trip(self) -> None:
        raw = encode_ink(800, 600, [{"points": [[1, 2]]}])
        parsed = json.loads(raw)
        self.assertEqual(parsed["v"], INK_VERSION)
        self.assertEqual(parsed["width"], 800)
        raw_objects = encode_objects(800, [{"name": "a.png"}])
        parsed_objects = json.loads(raw_objects)
        self.assertEqual(parsed_objects["v"], OBJECTS_VERSION)


if __name__ == "__main__":
    unittest.main()
