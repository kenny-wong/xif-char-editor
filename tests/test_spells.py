"""Where the desktop editor takes the spells from: the server's data/spells.yaml with the modules' patches over it, or the
database's spell_list table on a server from before that file. No database needed.

Run: python -m unittest tests.test_spells      (XIF_SERVER: a real server folder to check as well)
"""
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from tests.test_ingame import write_spell_yaml  # noqa: E402
from xifedit import rules as R  # noqa: E402
from xifedit.character import Catalog  # noqa: E402

WHM, RDM, PLD, BLM, SCH = (R.JOBS.index(j) + 1 for j in ("WHM", "RDM", "PLD", "BLM", "SCH"))


class Cursor:
    """The database: a spell_list table with one spell, or none at all (the server's update dropped it)."""
    def __init__(self, table):
        self.table, self.rows = table, []

    def execute(self, sql, _args=()):
        self.rows = []
        if "spell_list" in sql:
            if not self.table:
                raise RuntimeError("Table 'spell_list' doesn't exist")
            self.rows = [(1, "cure", bytes([0, 0, 1, 0, 3, 0, 5] + [0] * 12 + [5, 0, 0]), None, 6)]

    def fetchall(self):
        return self.rows


class Conn:
    def __init__(self, table):
        self.table = table

    def cursor(self):
        return Cursor(self.table)

    def rollback(self):
        pass


class SpellSourceTests(unittest.TestCase):
    def setUp(self):
        self.server = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.server, True)

    def test_yaml_with_the_loaded_modules_patch_and_no_table(self):
        write_spell_yaml(self.server)
        rules = R.Rules(self.server)
        rows = {row[1]: row for row in rules.spell_rows()}
        self.assertEqual(rows["cure"], (1, "cure", {WHM: 2, RDM: 3, SCH: 5}, None, 6), "WHM 2 and no PLD: the patch")
        self.assertEqual(rows["stone_ii"], (160, "stone_ii", {BLM: 26, RDM: 35}, None, 2))
        self.assertEqual(rows["venom_shell"][3:], ("TOAU", 3))
        self.assertEqual(len(rows), 5, "nothing but the spells")
        self.assertEqual(Catalog(Conn(False), rules).spells[160]["name"], "stone_ii")

    def test_the_yaml_wins_over_a_table_left_behind(self):
        write_spell_yaml(self.server)
        self.assertEqual(Catalog(Conn(True), R.Rules(self.server)).spells[1]["levels"][WHM], 2)

    def test_an_older_server_still_has_the_table(self):
        rules = R.Rules(self.server)
        self.assertEqual(rules.spell_rows(), [])
        spells = Catalog(Conn(True), rules).spells
        self.assertEqual(list(spells), [1])
        self.assertEqual((spells[1]["levels"][WHM], spells[1]["levels"][RDM]), (1, 3))

    @unittest.skipUnless(os.path.isfile(os.path.join(os.environ.get("XIF_SERVER", ""), "data", "spells.yaml")),
                         "XIF_SERVER is not a server folder with data/spells.yaml")
    def test_a_real_server(self):
        rows = {row[1]: row for row in R.Rules(os.environ["XIF_SERVER"]).spell_rows()}
        self.assertGreater(len(rows), 850)
        self.assertEqual(len({row[0] for row in rows.values()}), len(rows), "every id once")
        self.assertTrue(all(row[4] for row in rows.values()), "every group is known")
        wanted = set(R.QUEST_SPELLS) | {unlock[4] for unlock in R.JOB_UNLOCK.values() if unlock[4]}
        self.assertEqual(wanted - set(rows), set(), "the spells the rules name are there")


if __name__ == "__main__":
    unittest.main()
