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

    def test_older(self):
        for a, b, want in (("2.0.8+0.11.2", "2.0.8+0.11.2", False), ("2.0.8+0.11.2", "2.0.8+0.12.0", True),
                           ("2.0.8+0.12.0", "2.0.8+0.11.2", False), ("2.0.8+0.9.0", "2.0.8+0.10.0", True),
                           ("2.0.6+0.12.0", "2.0.8+0.11.2", True), ("2.9.0", "2.0.8+0.11.2", True),
                           (None, "2.0.8+0.11.2", True)):
            self.assertEqual(own.older(a, b), want, (a, b))

    def test_the_page_says_the_version_a_restart_waits_for(self):
        """app.js restartEditor reloads once the new copy's page has "v<version on disk> " in it."""
        import threading
        import urllib.request
        from xifedit import restarts, server
        with open(os.path.join(server.STATIC, "app.js"), encoding="utf-8") as handle:
            self.assertIn("page.includes(`v${want} `)", handle.read())
        httpd, url = server.make_server(None, 0, None)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        try:
            page = urllib.request.urlopen(f"http://127.0.0.1:{httpd.server_address[1]}/", timeout=5).read().decode("utf-8")
        finally:
            httpd.shutdown()
            httpd.server_close()
        self.assertIn(f"v{restarts.version_on_disk(os.path.join(ROOT, 'xifedit'))} ", page)

    def test_each_lua_half_has_its_own_number(self):
        server = os.path.join(ROOT, "ingame", "server", "xifedit.lua")
        addon = os.path.join(ROOT, "ingame", "addon", "xifedit", "xifedit.lua")
        self.assertEqual(lua_value(server, "local VERSION"), __version__)
        self.assertEqual(lua_value(addon, "addon.version"), __version__)
        halves = {"server": lua_value(server, "local OWN_VERSION"), "addon": lua_value(addon, "local OWN_VERSION")}
        for half, number in halves.items():
            self.assertFalse(own.older(own.FULL, own.full(__version__, number)), f"{half}: never ahead of the editor")
        with open(addon, encoding="utf-8") as handle:
            needed = re.search(r"^local SERVER_NEEDED = addon\.version \.\. '\+([^']+)';", handle.read(), re.M).group(1)
        self.assertEqual(needed, halves["server"], "the add-on asks for the server half it ships with")
        st = ingame.Install(ROOT, server_dir=os.path.join(ROOT, "nope"), ashita_dir=os.path.join(ROOT, "nope")).status()
        self.assertEqual(st["bundled"], {half: own.full(__version__, n) for half, n in halves.items()})


if __name__ == "__main__":
    unittest.main()
