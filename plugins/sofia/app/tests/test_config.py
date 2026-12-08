"""write_json survives Windows refusing the file swap for a moment (PermissionError, "Access is denied")."""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sofia import config  # noqa: E402


class WriteJsonTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.file = os.path.join(self.dir, "state.json")
        config.write_json(self.file, {"n": 1})

    def refusing(self, times):
        real, left = os.replace, [times]

        def replace(src, dst):
            if left[0] > 0:
                left[0] -= 1
                raise PermissionError(13, "Access is denied")
            return real(src, dst)
        return replace

    def test_a_busy_file_is_written_on_a_later_try(self):
        with mock.patch("os.replace", self.refusing(3)), mock.patch("time.sleep"):
            config.write_json(self.file, {"n": 2})
        self.assertEqual(config.read_json(self.file, None), {"n": 2})
        self.assertEqual(os.listdir(self.dir), ["state.json"])

    def test_a_file_that_stays_busy_raises_and_leaves_no_tmp(self):
        with mock.patch("os.replace", self.refusing(99)), mock.patch("time.sleep"):
            with self.assertRaises(PermissionError):
                config.write_json(self.file, {"n": 2})
        self.assertEqual(config.read_json(self.file, None), {"n": 1})   # the old state is intact
        self.assertEqual(os.listdir(self.dir), ["state.json"])


if __name__ == "__main__":
    unittest.main()
