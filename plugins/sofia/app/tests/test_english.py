"""Sofia speaks only English (the user 2026-12-08, the terminal commands 2026-12-16)."""
import os
import re
import unittest

APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class EnglishTest(unittest.TestCase):
    def test_the_terminal_commands_are_in_english(self):
        # daemon.py is not here: it must still understand Russian words and the old button labels; what it
        # SENDS is checked by every test of test_flow.py
        for name in ("sofia/cli.py", "bin/sofia"):
            with open(os.path.join(APP, *name.split("/")), encoding="utf-8") as f:
                russian = [line.strip() for line in f if re.search("[а-яё]", line, re.I)]
            self.assertEqual(russian, [], name)


if __name__ == "__main__":
    unittest.main()
