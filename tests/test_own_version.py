"""This copy's own version line on top of upstream's (xifedit/own.py). No database needed.

Run: python -m unittest tests.test_own_version
"""
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from xifedit import __author__, __version__, ingame, own  # noqa: E402


def lua_value(path, name):
    with open(path, encoding="utf-8") as handle:
        return re.search(rf"^{name}\s*=\s*'([^']+)'", handle.read(), re.M).group(1)


class OwnVersionTests(unittest.TestCase):
    def test_full_and_label(self):
        self.assertEqual(own.FULL, f"{__version__}+{own.VERSION}")
        self.assertEqual(own.LABEL, f"v{__version__} by {__author__} + v{own.VERSION} by Kenny Wong")
        self.assertEqual(own.full("2.0.6", "0.11.0"), "2.0.6+0.11.0")
        self.assertEqual(own.full("2.0.6", None), "2.0.6")
        self.assertIsNone(own.full(None, "0.11.0"))

    def test_own_part(self):
        self.assertEqual(own.own_part("2.0.6+0.11.0"), (0, 11, 0))
        self.assertEqual(own.own_part("2.9.0"), (0, 9, 0), "a copy from before the split: 2.9.0 was our 0.9.0")
        self.assertEqual(own.own_part("2.0.6"), (0, 0, 0), "upstream's own")
        self.assertEqual(own.own_part(None), (0, 0, 0))
        self.assertEqual(own.own_part("junk"), (0, 0, 0))

    def test_both_lua_halves_carry_the_same_numbers(self):
        server = os.path.join(ROOT, "ingame", "server", "xifedit.lua")
        addon = os.path.join(ROOT, "ingame", "addon", "xifedit", "xifedit.lua")
        self.assertEqual(lua_value(server, "local VERSION"), __version__)
        self.assertEqual(lua_value(addon, "addon.version"), __version__)
        self.assertEqual(lua_value(server, "local OWN_VERSION"), own.VERSION)
        self.assertEqual(lua_value(addon, "local OWN_VERSION"), own.VERSION)
        st = ingame.Install(ROOT, server_dir=os.path.join(ROOT, "nope"), ashita_dir=os.path.join(ROOT, "nope")).status()
        self.assertEqual(st["bundled"], {"server": own.FULL, "addon": own.FULL})


if __name__ == "__main__":
    unittest.main()
