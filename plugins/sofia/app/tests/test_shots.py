"""The banner pictures of a project folder, as the panel's preview gets them (the user 2026-12-11)."""
import json
import os
import struct
import tempfile
import unittest

from sofia import shots


def png(path, w, h):
    with open(path, "wb") as fh:
        fh.write(b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", w, h) + b"\x08\x06\x00\x00\x00")


class Folder(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = self.tmp.name
        os.makedirs(os.path.join(self.folder, "shots", "draft"))
        for name, w, h in (("300x600-key-art.png", 600, 1200), ("ctv-showroom.png", 960, 540), ("sheet-300x600.png", 608, 616),
                           ("survey-300x250-quiz.png", 600, 500)):
            png(os.path.join(self.folder, "shots", name), w, h)
        png(os.path.join(self.folder, "shots", "draft", "old.png"), 10, 10)
        with open(os.path.join(self.folder, "register-300x600.json"), "w") as fh:
            json.dump([{"dir": "300x600-key-art", "name": "Hulu - Display - 300x600 - Key Art · Flow components", "size": [300, 600]},
                       {"dir": "300x250-quiz", "name": "Quiz", "size": [300, 250]}], fh)

    def test_only_the_unit_shots(self):
        names = [os.path.basename(p) for p in shots.files(self.folder)]
        self.assertEqual(names, ["300x600-key-art.png", "ctv-showroom.png", "survey-300x250-quiz.png"])

    def test_names_and_sizes(self):
        reg = shots.units(self.folder)
        at = lambda n: shots.describe(os.path.join(self.folder, "shots", n), reg)
        self.assertEqual(at("300x600-key-art.png"), ("Hulu - Display - 300x600 - Key Art", 300, 600))   # shown at the unit's size
        self.assertEqual(at("survey-300x250-quiz.png"), ("Quiz", 300, 250))                            # a prefixed file
        self.assertEqual(at("ctv-showroom.png"), ("ctv-showroom", 960, 540))                           # not registered: its own

    def test_no_folder(self):
        self.assertEqual(shots.files(os.path.join(self.folder, "nope")), [])


if __name__ == "__main__":
    unittest.main()
