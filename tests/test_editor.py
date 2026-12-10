"""Runs the editor against a THROWAWAY copy of the world's database (never the real one).

Start a copy first (see README, "Testing"), then:
    .venv\\Scripts\\python.exe -m unittest tests.test_editor -v
XIF_TEST_DB_PORT (default 3317) must be the copy's port; the test refuses the world's own port.
"""
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from xifedit.service import Service, EditorError  # noqa: E402

KIT = os.environ.get("XIF_KIT", r"D:\XIForeverOffline")
PORT = int(os.environ.get("XIF_TEST_DB_PORT", "3317"))


class EditorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="xifedit-test-")
        cls.svc = Service(KIT, port=PORT, backup_dir=cls.tmp)
        if PORT == int(cls.svc.db.cfg.get("db_port", 3306)):
            raise unittest.SkipTest("refusing to test on the world's own database port")
        if not cls.svc.db.reachable():
            raise unittest.SkipTest(f"no test database on port {PORT}")
        chars = cls.svc.characters()
        cls.char = chars[0]["charid"]
        cls.name = chars[0]["name"]
        # every test starts from the character as it was: a saved baseline backup when there is one
        # (_testdb/baseline-<Name>.zip, so earlier runs or trials in the page don't move the starting point)
        import shutil
        baseline = os.path.join(os.path.dirname(HERE), "_testdb", f"baseline-{cls.name}.zip")
        if os.path.exists(baseline):
            cls.original = os.path.join(cls.tmp, f"{cls.name}-before-baseline.zip")
            shutil.copy(baseline, cls.original)
        else:
            conn = cls.svc.db.connect()
            cls.original = cls.svc.db.backup(conn, cls.char, cls.name)
            conn.close()

    def setUp(self):
        self.svc.restore(self.char, os.path.basename(self.original))

    @classmethod
    def tearDownClass(cls):
        cls.svc.restore(cls.char, os.path.basename(cls.original))

    def test_no_trusts_and_warrior_casts_nothing(self):
        cat = self.svc.catalog()
        self.assertFalse(any("WAR" in s["levels"] for s in cat["spells"]))
        self.assertFalse(any(s["name"] == "Shantotto" for s in cat["spells"]))

    def plan(self, *reqs):
        return self.svc.plan(self.char, list(reqs))

    def test_catalog(self):
        cat = self.svc.catalog()
        self.assertEqual(len(cat["jobs"]), 18)                 # ToAU era: WAR..PUP
        self.assertEqual(cat["max_level"], 75)
        self.assertGreater(len(cat["quests"][0]), 50)
        self.assertNotIn(7, cat["quests"])                     # Crystal War log is WotG
        self.assertGreater(len(cat["spells"]), 200)
        self.assertGreater(len(cat["key_items"]), 1000)

    def test_item_browser_filters(self):
        every = self.svc.browse_items({})
        self.assertGreater(every["all"], 10000)
        self.assertEqual(every["total"], every["all"])
        self.assertLessEqual(len(every["items"]), 250)
        self.assertIn("Weapons", [g["name"] for g in every["tree"]])
        swords = self.svc.browse_items({"cat": "Weapons->Sword", "giveable": "1"})
        self.assertTrue(swords["items"])
        self.assertTrue(all(not it["blocked"] for it in swords["items"]))
        self.assertGreaterEqual(self.svc.browse_items({"cat": "Weapons->Sword", "giveable": "0"})["total"], swords["total"])
        war = self.svc.browse_items({"cat": "Weapons->Sword", "job": "1", "max_level": "10", "sort": "level"})
        self.assertLess(war["total"], swords["total"])
        levels = [it["level"] or 0 for it in war["items"]]
        self.assertEqual(levels, sorted(levels))
        self.assertTrue(all(lv <= 10 for lv in levels))
        named = self.svc.browse_items({"q": "fire crystal"})
        self.assertIn("Fire Crystal", [it["name"] for it in named["items"]])
        no_rare = self.svc.browse_items({"group": "Weapons", "hide_rare": "1"})
        self.assertFalse(any(it["rare"] for it in no_rare["items"]))

    def test_advanced_job_needs_level_30(self):
        p = self.plan({"op": "set_level", "job": "PLD", "level": 75})
        self.assertTrue(p["errors"], p)
        self.assertIn("level 30", p["errors"][0]["text"])

    def test_level_chain_and_apply(self):
        reqs = [{"op": "set_level", "job": "WAR", "level": 30}, {"op": "set_level", "job": "PLD", "level": 75},
                {"op": "set_main", "job": "PLD"}, {"op": "set_sub", "job": "WAR"}]
        p = self.plan(*reqs)
        self.assertEqual(p["errors"], [])
        text = "\n".join(l["text"] for l in p["log"])
        for quest in ("A Knights Test", "In Defiant Challenge", "Shattering Stars", "Elder Memories"):
            self.assertIn(quest, text)
        r = self.svc.apply(self.char, reqs)
        self.assertTrue(r["written"] and os.path.exists(r["backup"]))
        s = self.svc.state(self.char)
        self.assertEqual(s["levels"]["PLD"], 75)
        self.assertEqual(s["genkai"], 75)
        self.assertEqual((s["mjob"], s["mlvl"], s["sjob"], s["slvl"]), (7, 75, 1, 30))   # WAR 30 < 75/2
        self.assertIn(7, s["unlocked"])
        self.assertTrue(s["subjob_unlocked"])
        self.assertEqual(s["quests"][0].get(29), "done")                                  # A Knight's Test

    def test_lower_cap_lowers_levels(self):
        self.svc.apply(self.char, [{"op": "set_level", "job": "WAR", "level": 75}])
        r = self.svc.apply(self.char, [{"op": "set_genkai", "cap": 55}])
        s = self.svc.state(self.char)
        self.assertEqual((s["genkai"], s["levels"]["WAR"]), (55, 55))
        self.assertTrue(any("Shattering Stars" in l["text"] for l in r["log"]))

    def test_lock_main_job_refused(self):
        self.svc.apply(self.char, [{"op": "set_level", "job": "WAR", "level": 30},
                                   {"op": "set_main", "job": "PLD"}])
        p = self.plan({"op": "lock_job", "job": "PLD"})
        self.assertTrue(p["errors"])
        p = self.plan({"op": "set_main", "job": "WAR"}, {"op": "lock_job", "job": "PLD"})
        self.assertEqual(p["errors"], [])

    def test_spells(self):
        before = len(self.svc.state(self.char)["spells"])
        self.svc.apply(self.char, [{"op": "set_level", "job": "WHM", "level": 40}, {"op": "learn_all"}])
        after = self.svc.state(self.char)["spells"]
        self.assertGreater(len(after), before + 20)
        cat = {s["id"]: s for s in self.svc.catalog()["spells"]}
        for sid in after:
            self.assertFalse(cat[sid]["quest"])
        p = self.plan({"op": "learn_spell", "spell": 3})                                   # Cure III: WHM 21
        self.assertEqual(p["errors"], [])
        p = self.plan({"op": "learn_spell", "spell": 4})                                   # Cure IV: WHM 41
        self.assertTrue(p["errors"])

    def test_items_and_gil(self):
        r = self.svc.apply(self.char, [{"op": "add_item", "item": 4116, "qty": 3, "container": 0},     # Hi-Potion
                                       {"op": "add_item", "item": 16555, "qty": 1, "container": 1},    # Ridill (Rare)
                                       {"op": "set_gil", "amount": 1234567}])
        self.assertTrue(r["written"])
        s = self.svc.state(self.char)
        self.assertEqual(s["gil"], 1234567)
        inv = {b["id"]: b for b in s["bags"]}
        self.assertEqual(sum(i["qty"] for i in inv[0]["items"] if i["item"] == 4116), 3)
        self.assertTrue(any(i["item"] == 16555 for i in inv[1]["items"]))
        p = self.plan({"op": "add_item", "item": 16555, "qty": 1, "container": 0})
        self.assertIn("Rare", p["errors"][0]["text"])
        p = self.plan({"op": "add_item", "item": 65535, "qty": 1, "container": 0})
        self.assertTrue(p["errors"])

    def test_fame_quest_keyitem_title(self):
        cat = self.svc.catalog()
        ki = next(k["id"] for k in cat["key_items"] if k["name"] == "Chocobo License")
        r = self.svc.apply(self.char, [{"op": "set_fame", "area": "sandoria", "level": 9},
                                       {"op": "set_quest", "log": 0, "quest": 58, "status": "done"},   # Mog exit quest
                                       {"op": "key_item", "ki": ki, "on": True},
                                       {"op": "title", "title": 5, "current": True}])
        s = self.svc.state(self.char)
        self.assertEqual(s["fame"]["sandoria"]["level"], 9)
        self.assertEqual(s["quests"][0].get(58), "done")
        self.assertIn(ki, s["key_items"])
        self.assertEqual(s["title"], 5)
        self.assertTrue(any("Mog House exit" in l["text"] for l in r["log"]))

    def test_identity(self):
        conn = self.svc.db.connect()                                     # any other character's name (a bot's, say)
        cur = conn.cursor()
        cur.execute("SELECT charname FROM chars WHERE charid <> ? LIMIT 1", (self.char,))
        taken = cur.fetchone()[0]
        conn.close()
        p = self.plan({"op": "rename", "name": str(taken)})
        self.assertTrue(p["errors"])
        p = self.plan({"op": "rename", "name": "bad name"})
        self.assertTrue(p["errors"])
        self.svc.apply(self.char, [{"op": "rename", "name": "Testedname"}, {"op": "set_look", "race": 8, "face": 3, "size": 2}])
        s = self.svc.state(self.char)
        self.assertEqual((s["name"], s["race"], s["face"], s["size"]), ("Testedname", 8, 3, 2))
        self.svc.apply(self.char, [{"op": "rename", "name": self.name}])

    def test_unlock_quest_unlocks_job(self):
        self.svc.apply(self.char, [{"op": "set_level", "job": "BLM", "level": 30}])
        p = self.plan({"op": "set_quest", "log": 1, "quest": self._qid(1, "Blade of Darkness"), "status": "done"})
        self.assertEqual(p["errors"], [])
        self.assertTrue(any("Dark Knight unlocked" in l["text"] for l in p["log"]))

    def test_bypass_requirements_one_by_one(self):
        reqs = [{"op": "unlock_job", "job": "PLD"}, {"op": "subjob", "on": True}, {"op": "set_genkai", "cap": 75}]
        p = self.plan(*reqs)
        self.assertEqual(len(p["errors"]), 3, p)                       # all three need levels the character doesn't have
        ids = [e["req"] for e in p["errors"]]
        self.assertEqual(ids, ["adv_job:PLD", "subjob_level", "limit_break:75"])
        p = self.svc.plan(self.char, reqs, {"bypass": ids[:1]})        # just the one
        self.assertEqual([e["req"] for e in p["errors"]], ids[1:])
        p = self.svc.plan(self.char, reqs, {"bypass": ids})
        self.assertEqual(p["errors"], [], p)
        self.assertEqual(p["bypassed"], sorted(ids))
        self.assertEqual(sum(1 for l in p["log"] if l["kind"] == "bypass"), 3)
        self.svc.apply(self.char, reqs, {"bypass": ids})
        s = self.svc.state(self.char)
        self.assertIn(7, s["unlocked"])
        self.assertTrue(s["subjob_unlocked"])
        self.assertEqual(s["genkai"], 75)
        self.assertEqual(s["levels"]["PLD"], 1)                         # unlocking doesn't level anything

    def test_prerequisite_queued_later_runs_first(self):
        reqs = [{"op": "unlock_job", "job": "PLD"}, {"op": "learn_all", "scope": "PLD"},
                {"op": "set_level", "job": "WAR", "level": 30}]
        p = self.plan(*reqs)
        self.assertEqual(p["errors"], [], p)
        self.assertEqual(p["order"], [2, 0, 1])
        self.assertEqual(p["moved"]["0"]["after"], [2])
        self.assertIn("30", p["moved"]["0"]["why"])
        self.assertEqual(p["log"][0]["index"], 2)                       # log lines say which request made them
        p = self.plan(*[reqs[i] for i in p["order"]])                   # the page re-sends them in that order
        self.assertEqual((p["errors"], p["moved"]), ([], {}))
        r = self.svc.apply(self.char, reqs)
        self.assertTrue(r["written"])
        self.assertIn(7, self.svc.state(self.char)["unlocked"])

    def test_spell_and_rare_bypass(self):
        p = self.plan({"op": "learn_spell", "spell": 4})                                   # Cure IV: WHM 41
        self.assertEqual(p["errors"][0]["req"], "spell_level:4")
        p = self.svc.plan(self.char, [{"op": "learn_spell", "spell": 4}], {"bypass": ["spell_level:4"]})
        self.assertEqual(p["errors"], [])
        p = self.plan({"op": "add_item", "item": 16555, "qty": 2, "container": 0})          # Ridill (Rare) x2
        self.assertEqual(p["errors"][0]["req"], "rare:16555")

    def test_feature_unlocks(self):
        cat = self.svc.catalog()["features"]
        self.assertEqual(len(cat["gobbiebag"]), 10)
        reqs = [{"op": "gobbiebag", "parts": 10}, {"op": "mog_locker", "state": "lease", "days": 30, "access": 1},
                {"op": "mog_sack", "size": 80}, {"op": "outpost", "region": "all", "on": True},
                {"op": "runic_portal", "portal": "all", "on": True}]
        p = self.plan(*reqs)
        fame_errs = [e for e in p["errors"] if e.get("req", "").startswith("jeuno_fame")]
        if fame_errs:
            self.assertEqual(p["order"], list(range(len(reqs))))        # a refused change keeps its place
        bypass = [e["req"] for e in fame_errs]
        # the sack needs an 80 inventory: fine in a START_INVENTORY 80 world, else it waits for the Gobbiebag
        p = self.svc.plan(self.char, reqs, {"bypass": bypass})
        self.assertEqual(p["errors"], [], p)
        self.svc.apply(self.char, reqs, {"bypass": bypass})
        f = self.svc.state(self.char)["features"]
        self.assertEqual(f["gobbiebag"]["parts"], 10)
        self.assertEqual(f["gobbiebag"]["inventory"], 80)
        self.assertEqual(f["locker"]["state"], "lease")
        self.assertIn(f["locker"]["days_left"], (29, 30))
        self.assertEqual(f["locker"]["access"], 1)
        self.assertEqual(f["locker_size"], 30)
        self.assertEqual(f["sack"], 80)
        self.assertEqual(len(f["outposts"]), len(cat["outposts"]))
        self.assertEqual(f["runic_portals"], [1, 2, 3, 4, 5, 6])
        # and back again
        self.svc.apply(self.char, [{"op": "mog_locker", "state": "closed"}, {"op": "mog_sack", "size": 0},
                                   {"op": "outpost", "region": "all", "on": False},
                                   {"op": "runic_portal", "portal": 3, "on": False}])
        f = self.svc.state(self.char)["features"]
        self.assertEqual((f["locker"]["state"], f["locker_size"], f["sack"], f["outposts"]), ("closed", 0, 0, []))
        self.assertEqual(f["runic_portals"], [1, 2, 4, 5, 6])

    def test_bag_with_items_cannot_shrink(self):
        self.svc.apply(self.char, [{"op": "mog_sack", "size": 30},
                                   {"op": "add_item", "item": 4116, "qty": 1, "container": 6}])
        p = self.plan({"op": "mog_sack", "size": 0})
        self.assertTrue(p["errors"])
        self.assertNotIn("req", p["errors"][0])                         # a hard limit: no bypass

    def test_learn_all_one_job(self):
        self.svc.apply(self.char, [{"op": "set_level", "job": "WHM", "level": 30}, {"op": "set_level", "job": "RDM", "level": 30}])
        p = self.plan({"op": "learn_all", "scope": "RDM"})
        self.assertEqual(p["errors"], [])
        self.assertIn("RDM (level 30)", p["log"][0]["text"])
        before = set(self.svc.state(self.char)["spells"])
        self.svc.apply(self.char, [{"op": "learn_all", "scope": "RDM"}])
        cat = {s["id"]: s for s in self.svc.catalog()["spells"]}
        new = set(self.svc.state(self.char)["spells"]) - before
        self.assertGreater(len(new), 20)
        for sid in new:                                                    # only what RDM 30 learns
            self.assertLessEqual(cat[sid]["levels"].get("RDM", 99), 30, cat[sid]["name"])
        names = {cat[sid]["name"] for sid in new}
        self.assertIn("Gravity", names)                                    # RDM only (21)
        self.assertNotIn("Dia II", names)                                  # RDM 31
        self.assertNotIn("Banish", names)                                  # WHM/PLD only, though WHM is 30 too
        self.assertNotIn("Phalanx", names)                                 # RDM 33
        p = self.plan({"op": "learn_all", "scope": "PLD"})
        self.assertTrue(p["errors"])                                                         # locked

    def _qid(self, log, name):
        return next(q["id"] for q in self.svc.catalog()["quests"][log] if q["name"] == name)

    def test_skill_caps_follow_jobs_and_era(self):
        r = self.svc.rules
        self.assertEqual(r.skill_cap("sword", 7, 75), 276)                 # PLD A+
        self.assertEqual(r.skill_cap("dagger", 6, 75), 269)                # THF A in the era (A+ only from 2014)
        self.assertEqual(r.skill_cap("katana", 1, 75), 0)                  # WAR has no katana
        self.assertNotIn("geomancy", [k for _i, k, _n in r.era_skills()])  # no GEO in the era
        # the automaton's skills: Puppetmaster's, up to the best frame and head (A+), nobody else's
        self.assertEqual([k for i, k, _n in r.era_skills() if 22 <= i <= 24],
                         ["automaton_melee", "automaton_ranged", "automaton_magic"])
        self.assertEqual(r.skill_cap("automaton_ranged", 18, 75), 276)
        self.assertEqual(r.skill_cap("automaton_ranged", 1, 75), 0)
        p = self.plan({"op": "set_skill", "skill": "automaton_melee", "level": 276}, {"op": "set_level", "job": "WAR", "level": 30},
                      {"op": "set_level", "job": "PUP", "level": 75})
        self.assertEqual(p["errors"], [])
        p = self.plan({"op": "set_skill", "skill": "automaton_melee", "level": 277}, {"op": "set_level", "job": "WAR", "level": 30},
                      {"op": "set_level", "job": "PUP", "level": 75})
        self.assertTrue(p["errors"])
        p = self.plan({"op": "set_skill", "skill": "sword", "level": 276})
        self.assertTrue(p["errors"])                                       # no job high enough yet
        p = self.plan({"op": "set_skill", "skill": "sword", "level": 276}, {"op": "set_level", "job": "WAR", "level": 30},
                      {"op": "set_level", "job": "PLD", "level": 75})
        self.assertEqual(p["errors"], [])
        self.assertEqual(p["order"], [1, 2, 0])                            # the skill waits for the levels
        p = self.plan({"op": "set_skill", "skill": "sword", "level": 277}, {"op": "set_level", "job": "WAR", "level": 30},
                      {"op": "set_level", "job": "PLD", "level": 75})
        self.assertIn("up to 276", p["errors"][0]["text"])
        self.assertNotIn("req", p["errors"][0])                            # a hard limit: no bypass

    def test_skills_to_cap_and_crafts_apply(self):
        reqs = [{"op": "skills_to_cap", "scope": "all"}, {"op": "set_level", "job": "WAR", "level": 50},
                {"op": "set_craft", "craft": 50, "level": 45}, {"op": "set_craft", "craft": "Fishing", "level": 10}]
        p = self.plan(*reqs)
        self.assertEqual(p["errors"], [])
        self.assertEqual(p["order"][-1], 0)                                # to-cap goes after the level change
        r = self.svc.apply(self.char, reqs)
        self.assertTrue(r["written"])
        s = self.svc.state(self.char)
        skills = {k["key"]: k for k in s["skills"]}
        self.assertEqual(skills["great_axe"]["level"], self.svc.rules.skill_cap("great_axe", 1, 50))   # WAR A+
        self.assertTrue(all(k["level"] == k["cap"] for k in s["skills"]))
        crafts = {c["id"]: c for c in s["crafts"]}
        self.assertEqual((crafts[50]["level"], crafts[50]["rank_name"]), (45, "Apprentice"))
        self.assertEqual((crafts[48]["level"], crafts[48]["rank_name"]), (10, "Amateur"))
        conn = self.svc.db.connect()
        cur = conn.cursor()
        cur.execute("SELECT value, `rank` FROM char_skills WHERE charid = ? AND skillid = 50", (self.char,))
        self.assertEqual(cur.fetchone(), (450, 4))                         # tenths, Apprentice
        conn.close()
        # nothing left to raise; lowering is allowed; crafts stop at Veteran
        self.assertIn("No skill to raise", self.plan({"op": "skills_to_cap"})["log"][0]["text"])
        self.assertEqual(self.plan({"op": "set_skill", "skill": "great_axe", "level": 3})["errors"], [])
        self.assertTrue(self.plan({"op": "set_craft", "craft": 50, "level": 101})["errors"])

    def test_weaponskill_follows_its_quest(self):
        ws = self.svc.catalog()["weaponskills"][0]
        q = ws["quest"]
        self.svc.apply(self.char, [{"op": "weaponskill", "ws": ws["id"], "on": True}])
        s = self.svc.state(self.char)
        self.assertIn(ws["id"], s["weaponskills"])
        self.assertEqual(s["quests"][q["log"]].get(q["id"]), "done")
        r = self.svc.apply(self.char, [{"op": "set_quest", "log": q["log"], "quest": q["id"], "status": "none"}])
        self.assertTrue(any("forgotten" in l["text"] for l in r["log"]))
        self.assertNotIn(ws["id"], self.svc.state(self.char)["weaponskills"])

    def test_warps_and_attachments(self):
        cat = self.svc.catalog()
        self.svc.apply(self.char, [{"op": "home_point", "point": "all", "on": True},
                                   {"op": "survival_guide", "guide": "all", "on": True}])
        s = self.svc.state(self.char)
        self.assertEqual(len(s["home_points"]), len(cat["home_points"]))
        self.assertEqual(len(s["survival_guides"]), len(cat["survival_guides"]))
        conn = self.svc.db.connect()
        cur = conn.cursor()
        cur.execute("SELECT LENGTH(homepoints), LENGTH(survivals) FROM char_unlocks WHERE charid = ?", (self.char,))
        self.assertEqual(cur.fetchone(), (56, 56))                         # the server's telepoint_t
        conn.close()
        first = cat["home_points"][0]["id"]
        self.svc.apply(self.char, [{"op": "home_point", "point": first, "on": False}])
        self.assertNotIn(first, self.svc.state(self.char)["home_points"])
        # attachments need a Puppetmaster (bypassable)
        p = self.plan({"op": "attachment", "item": "all", "on": True})
        bypass = [e["req"] for e in p["errors"]]
        self.assertTrue(all(b == "pup_unlocked" for b in bypass), p)
        self.svc.apply(self.char, [{"op": "attachment", "item": "all", "on": True}], {"bypass": bypass})
        got = self.svc.state(self.char)["attachments"]
        self.assertEqual(len(got), len(cat["attachments"]))
        self.svc.apply(self.char, [{"op": "attachment", "item": got[0], "on": False}])
        self.assertEqual(self.svc.state(self.char)["attachments"], got[1:])

    def test_assaults(self):
        cat = self.svc.catalog()
        self.assertEqual(len(cat["assaults"]), 52)
        self.assertEqual(cat["assaults"][28], {"id": 29, "name": "Operation: Black Pearl", "area": "Lebros"})
        conn = self.svc.db.connect()
        cur = conn.cursor()
        cur.execute("UPDATE chars SET assault = ? WHERE charid = ?", (bytes([7, 0]) + bytes(128), self.char))
        conn.commit()                                                     # holding the orders for assault 7
        self.svc.apply(self.char, [{"op": "assault", "mission": "all", "on": True}])
        self.assertEqual(self.svc.state(self.char)["assaults"], list(range(1, 53)))
        r = self.svc.apply(self.char, [{"op": "assault", "mission": 33, "on": False}])
        self.assertTrue(any("Saving Private Ryaaf" in l["text"] for l in r["log"]))
        self.assertNotIn(33, self.svc.state(self.char)["assaults"])
        cur.execute("SELECT assault FROM chars WHERE charid = ?", (self.char,))
        blob = bytes(cur.fetchone()[0])
        conn.close()
        self.assertEqual((len(blob), blob[:2], blob[2 + 33], blob[2 + 52], blob[2 + 53]), (130, bytes([7, 0]), 0, 1, 0))
        self.assertTrue(self.plan({"op": "assault", "mission": 53, "on": True})["errors"])

    def test_points_and_send_home(self):
        col = self.svc.catalog()["points"][0]["column"]
        self.svc.apply(self.char, [{"op": "set_points", "column": col, "amount": 5000}])
        self.assertEqual(self.svc.state(self.char)["points"][col], 5000)
        self.assertTrue(self.plan({"op": "set_points", "column": col, "amount": 10_000_000})["errors"])
        self.assertTrue(self.plan({"op": "set_points", "column": "gil", "amount": 1})["errors"])
        if self.svc.state(self.char)["home"]["zone"]:
            self.svc.apply(self.char, [{"op": "send_home"}])
            self.assertTrue(self.svc.state(self.char)["home"]["at_home"])

    def test_missions_ranks_and_allegiance(self):
        cat = {l["id"]: l for l in self.svc.catalog()["mission_logs"]}
        nation = self.svc.state(self.char)["nation"]
        steps = cat[nation]["missions"]
        self.assertGreater(len(steps), 10)
        other = (nation + 1) % 3
        self.assertTrue(self.plan({"op": "set_missions", "log": other, "done": 1})["errors"])    # another nation's
        upto = next(i for i, m in enumerate(steps) if m["rank"] == 5) + 1
        self.svc.apply(self.char, [{"op": "set_missions", "log": nation, "done": upto},
                                   {"op": "set_missions", "log": 3, "done": 2}])             # Rise of the Zilart
        s = self.svc.state(self.char)
        self.assertEqual(s["ranks"][nation], 5)
        self.assertEqual(s["rank_points"], 0)
        self.assertEqual((s["missions"][nation]["done"], s["missions"][nation]["current"]), (upto, None))
        self.assertEqual(s["missions"][3]["done"], 2)
        self.assertTrue(s["missions"][3]["current"].startswith(cat[3]["missions"][2]["number"]))
        self.svc.apply(self.char, [{"op": "set_missions", "log": nation, "done": 0}])
        self.assertEqual(self.svc.state(self.char)["ranks"][nation], 1)
        # allegiance: no mission under way, so it just changes
        p = self.plan({"op": "set_nation", "nation": other})
        self.assertEqual(p["errors"], [], p)
        self.svc.apply(self.char, [{"op": "set_nation", "nation": other}])
        self.assertEqual(self.svc.state(self.char)["nation"], other)
        self.assertEqual(self.plan({"op": "set_missions", "log": other, "done": 1})["errors"], [])

    def test_toau_jump_gives_the_mercenary_badge(self):
        """Jumping past Immortal Sentries gives its Private Second Class badge (the mercenary rank that Runic Portals
        and the staging points ask for), not the Supplies Package that mission uses up; a later badge is kept."""
        ki = self.svc.rules.key_items
        psc, pfc, pack = ki["PSC_WILDCAT_BADGE"], ki["PFC_WILDCAT_BADGE"], ki["SUPPLIES_PACKAGE"]
        held = lambda: set(self.svc.state(self.char)["key_items"])
        self.svc.apply(self.char, [{"op": "set_missions", "log": 4, "done": 0}, {"op": "key_item", "ki": psc, "on": False},
                                   {"op": "key_item", "ki": pfc, "on": False}, {"op": "key_item", "ki": pack, "on": False}])
        self.svc.apply(self.char, [{"op": "set_missions", "log": 4, "done": 1}])     # through 1: the package, for 2
        self.assertIn(pack, held())
        self.assertNotIn(psc, held())
        done = self.svc.apply(self.char, [{"op": "set_missions", "log": 4, "done": 5}])
        self.assertIn(psc, held())
        self.assertNotIn(pack, held())                     # held, then used up by Immortal Sentries: it would shut the portals
        self.assertIn("Key item 'Supplies Package' taken away (Immortal Sentries uses it up).", str(done))
        self.svc.apply(self.char, [{"op": "set_missions", "log": 4, "done": 0}, {"op": "key_item", "ki": pack, "on": False},
                                   {"op": "key_item", "ki": psc, "on": False}, {"op": "key_item", "ki": pfc, "on": True}])
        self.svc.apply(self.char, [{"op": "set_missions", "log": 4, "done": 5}])
        self.assertNotIn(psc, held())                                               # promoted already: no second badge
        self.assertNotIn(pack, held())                                              # used up within the jump
        self.svc.apply(self.char, [{"op": "set_missions", "log": 4, "done": 0}, {"op": "key_item", "ki": pfc, "on": False}])

    def test_cop_jump_moves_the_current_mission(self):
        """Chains of Promathia keeps no flags: done is below the current mission, so a jump sets only that (0 when
        none is begun, The Last Verse once the story is done), with the titles and key items as for the others."""
        cat = next(l for l in self.svc.catalog()["mission_logs"] if l["id"] == 6)
        self.assertEqual((cat["missions"][0]["number"], cat["missions"][1]["name"], cat["missions"][-1]["name"]),
                         ("1-0", "The Rites of Life", "Dawn"))
        ki = self.svc.rules.key_items
        amulet = ki["MYSTERIOUS_AMULET"]
        held = lambda: set(self.svc.state(self.char)["key_items"])
        before = self.svc.state(self.char)["missions"][6]["done"]
        self.svc.apply(self.char, [{"op": "set_missions", "log": 6, "done": 0}, {"op": "key_item", "ki": amulet, "on": False}])
        done = self.svc.apply(self.char, [{"op": "set_missions", "log": 6, "done": 4}])     # through 1-3 The Mothercrystals
        st = self.svc.state(self.char)["missions"][6]
        self.assertEqual((st["done"], st["current"]), (4, "2-1 An Invitation West"))
        self.assertIn(amulet, held())
        self.assertIn("Current mission: 2-1 An Invitation West.", str(done))
        self.svc.apply(self.char, [{"op": "set_missions", "log": 6, "done": len(cat["missions"])}])
        st = self.svc.state(self.char)["missions"][6]
        self.assertEqual((st["done"], st["current"]), (len(cat["missions"]), None))
        self.assertNotIn(amulet, held())                                         # 3-5 uses it up
        self.svc.apply(self.char, [{"op": "set_missions", "log": 6, "done": 0}])
        self.assertEqual(self.svc.state(self.char)["missions"][6]["done"], 0)
        self.svc.apply(self.char, [{"op": "set_missions", "log": 6, "done": before}])

    def test_merit_caps(self):
        cat = next(c for c in self.svc.catalog()["merit_categories"] if not c["job"] and len(c["merits"]) > 1)
        m = cat["merits"][0]
        p = self.plan({"op": "set_merit", "merit": m["id"], "upgrades": 1})
        if self.svc.state(self.char)["levels"] and max(self.svc.state(self.char)["levels"].values()) < 75:
            self.assertEqual(p["errors"][0]["req"], "merit_level")
        lvl = {"op": "set_level", "job": "WAR", "level": 75}
        self.assertTrue(self.plan(lvl, {"op": "set_merit", "merit": m["id"], "upgrades": m["max"] + 1})["errors"])
        if sum(x["max"] for x in cat["merits"]) > cat["max"]:             # the category's shared cap is hard too
            p = self.plan(lvl, *[{"op": "set_merit", "merit": x["id"], "upgrades": x["max"]} for x in cat["merits"]])
            self.assertTrue(p["errors"])
            self.assertNotIn("req", p["errors"][0])
        mp = self.svc.catalog()["max_merit_points"]
        self.assertTrue(self.plan(lvl, {"op": "merit_points", "points": mp + 1})["errors"])
        self.svc.apply(self.char, [lvl, {"op": "set_merit", "merit": m["id"], "upgrades": m["max"]},
                                   {"op": "merit_points", "points": mp}])
        s = self.svc.state(self.char)
        self.assertEqual((s["merits"].get(str(m["id"])), s["merit_points"]), (m["max"], mp))
        self.svc.apply(self.char, [{"op": "set_merit", "merit": m["id"], "upgrades": 0}])
        self.assertNotIn(str(m["id"]), self.svc.state(self.char)["merits"])

    def _clear_delivery(self):
        conn = self.svc.db.connect()
        conn.cursor().execute("DELETE FROM delivery_box WHERE charid = ?", (self.char,))
        conn.commit()
        conn.close()

    def test_delivery_box(self):
        self._clear_delivery()                       # the launcher's baseline backups leave the box out
        try:
            r = self.svc.apply(self.char, [{"op": "delivery_send", "item": 4116, "qty": 30, "sender": "Tester"},   # Hi-Potion
                                           {"op": "delivery_send", "item": "gil", "qty": 5000},
                                           {"op": "delivery_send", "item": 16555, "qty": 1}])                  # Ridill (Rare)
            self.assertTrue(r["written"])
            self.assertTrue(os.path.exists(r["backup"][:-4] + ".delivery.json"))
            inc = [d for d in self.svc.state(self.char)["delivery"] if d["box"] == 1]
            potions = [d for d in inc if d["item"] == 4116]
            self.assertEqual(sum(d["qty"] for d in potions), 30)
            self.assertGreater(len(potions), 1)                                      # in stacks
            self.assertTrue(all(d["sender"] == "Tester" for d in potions))
            self.assertTrue(all(d["slot"] >= 8 for d in inc))                         # numbered by the server's trigger
            self.assertFalse(any(d["waiting"] for d in inc[:8]))
            gil = next(d for d in inc if d["item"] == 65535)
            self.assertEqual((gil["qty"], gil["sender"], gil["name"]), (5000, "Moogle", "Gil"))
            # a second Rare one (in the box already counts); a bad sender name; a currency item
            p = self.plan({"op": "delivery_send", "item": 16555, "qty": 1})
            self.assertEqual(p["errors"][0]["req"], "rare:16555")
            p = self.plan({"op": "add_item", "item": 16555, "qty": 1, "container": 0})
            self.assertEqual(p["errors"][0]["req"], "rare:16555")
            self.assertTrue(self.plan({"op": "delivery_send", "item": 4116, "qty": 1, "sender": "x" * 16})["errors"])
            self.assertTrue(self.plan({"op": "delivery_send", "item": 4116, "qty": 0})["errors"])
            # taking one out
            self.svc.apply(self.char, [{"op": "delivery_remove", "slot": gil["slot"]}])
            self.assertFalse(any(d["item"] == 65535 for d in self.svc.state(self.char)["delivery"]))
            # the first backup puts the box back as it was then: empty
            self.svc.restore(self.char, os.path.basename(r["backup"]))
            self.assertEqual(self.svc.state(self.char)["delivery"], [])
            # and the second one, with what was in it before the gil came out
            r2 = self.svc.apply(self.char, [{"op": "delivery_send", "item": 4116, "qty": 1}])
            self.svc.restore(self.char, os.path.basename(r2["backup"]))
            self.assertEqual(self.svc.state(self.char)["delivery"], [])
        finally:
            self._clear_delivery()

    def test_delivery_numbers_past_255_are_repaired(self):
        """A full box makes the server's trigger number each new delivery higher and higher; past 255 the server can't
        read them (in the game: "You can only hold one item of that type"). The editor numbers them from 8 again."""
        self._clear_delivery()
        try:
            conn = self.svc.db.connect()
            cur = conn.cursor()
            for item, qty, slot in ((4524, 1, 0), (65535, 2000, 300), (65535, 1500, 439), (4494, 1, 450)):
                cur.execute("INSERT INTO delivery_box (charid, charname, box, slot, itemid, itemsubid, quantity, senderid, sender) "
                            "VALUES (?, ?, 1, 0, ?, 0, ?, 0, 'AH-Jeuno')", (self.char, self.name, item, qty))
                cur.execute("UPDATE delivery_box SET slot = ? WHERE charid = ? AND box = 1 AND slot = "
                            "(SELECT s FROM (SELECT MAX(slot) AS s FROM delivery_box WHERE charid = ? AND box = 1) AS m)",
                            (slot, self.char, self.char))
            conn.commit()
            conn.close()
            s = self.svc.state(self.char)
            self.assertEqual(sorted(d["slot"] for d in s["delivery"]), [0, 300, 439, 450])
            self.assertEqual(s["delivery_unreadable"], 3)
            self.assertEqual(s["delivery_gil"], [2, 3500])
            # repairing renumbers what waits from 8, in order; the one shown stays where it is
            r = self.svc.apply(self.char, [{"op": "delivery_renumber"}])
            s = self.svc.state(self.char)
            self.assertEqual([(d["slot"], d["item"]) for d in s["delivery"]], [(0, 4524), (8, 65535), (9, 65535), (10, 4494)])
            self.assertEqual(s["delivery_unreadable"], 0)
            # collecting the gil empties those rows into the character's gil, and the rest close up
            gil = s["gil"]
            self.svc.apply(self.char, [{"op": "delivery_collect_gil"}])
            s = self.svc.state(self.char)
            self.assertEqual(s["gil"], gil + 3500)
            self.assertEqual([(d["slot"], d["item"]) for d in s["delivery"]], [(0, 4524), (8, 4494)])
            # taking one out (by the slot the page saw) also closes the numbers up
            self.svc.apply(self.char, [{"op": "delivery_remove", "slot": 0}])
            self.assertEqual([d["slot"] for d in self.svc.state(self.char)["delivery"]], [8])
            # restoring the backup from before the repair puts the rows back, but numbered so the server reads them
            self.svc.restore(self.char, os.path.basename(r["backup"]))
            s = self.svc.state(self.char)
            self.assertEqual([(d["slot"], d["item"]) for d in s["delivery"]], [(0, 4524), (8, 65535), (9, 65535), (10, 4494)])
            self.assertEqual(s["delivery_unreadable"], 0)
        finally:
            self._clear_delivery()

    def test_delivery_send_stops_at_255(self):
        """Sending can't number a delivery past 255 either: the box takes what fits, counting what this batch sends."""
        self._clear_delivery()
        try:
            conn = self.svc.db.connect()
            conn.cursor().executemany(
                "INSERT INTO delivery_box (charid, charname, box, slot, itemid, itemsubid, quantity, senderid, sender) "
                "VALUES (?, ?, 1, 0, 65535, 0, 10, 0, 'AH-Jeuno')", [(self.char, self.name)] * 245)   # slots 8 .. 252
            conn.commit()
            conn.close()
            gil = {"op": "delivery_send", "item": "gil", "qty": 1}
            self.assertFalse(self.plan(gil, gil, gil)["errors"])
            p = self.plan(gil, gil, gil, gil)
            self.assertIn("no room", p["errors"][0]["text"])
            p = self.plan({"op": "delivery_send", "item": 4116, "qty": 100})                # Hi-Potions: 4 stacks or more
            self.assertIn("room for 3", p["errors"][0]["text"])
        finally:
            self._clear_delivery()

    def test_delivery_collect(self):
        """Collect takes a delivery out the way the game does: into the inventory (gil into the gil), with its charges."""
        self._clear_delivery()
        held = lambda s, bag=None: [i for b in s["bags"] if bag is None or b["id"] == bag for i in b["items"]]
        try:
            self.svc.apply(self.char, [{"op": "delivery_send", "item": 4116, "qty": 3},          # Hi-Potion
                                       {"op": "delivery_send", "item": "gil", "qty": 700},
                                       {"op": "delivery_send", "item": 4116, "qty": 2},
                                       {"op": "delivery_send", "item": 16555, "qty": 1}])        # Ridill (Rare)
            s = self.svc.state(self.char)
            inc = {d["item"]: d for d in s["delivery"] if d["box"] == 1}
            gil0 = s["gil"]
            have0 = sum(i["qty"] for i in held(s, 0) if i["item"] == 4116)
            # one by one
            r = self.svc.apply(self.char, [{"op": "delivery_collect", "slot": inc[65535]["slot"]}])
            self.assertTrue(r["written"])
            s = self.svc.state(self.char)
            self.assertEqual(s["gil"], gil0 + 700)
            self.assertEqual(sum(d["qty"] for d in s["delivery"] if d["item"] == 4116), 5)
            self.assertEqual(sum(1 for d in s["delivery"] if d["item"] == 65535), 0)
            self.assertEqual([d["slot"] for d in s["delivery"]], list(range(8, 8 + len(s["delivery"]))))   # from 8 again
            # selected ones, then the rest
            potions = [d["slot"] for d in s["delivery"] if d["item"] == 4116]
            self.svc.apply(self.char, [{"op": "delivery_collect_all", "slots": potions}])
            s = self.svc.state(self.char)
            self.assertEqual(sum(i["qty"] for i in held(s, 0) if i["item"] == 4116), have0 + 5)
            self.assertEqual([d["item"] for d in s["delivery"]], [16555])
            # a Rare one the character already holds stays (collect all) or needs the bypass (collect)
            holds = any(i["item"] == 16555 for i in held(s))
            if not holds:
                self.svc.apply(self.char, [{"op": "delivery_collect_all"}])
                self.assertEqual(self.svc.state(self.char)["delivery"], [])
                self.assertTrue(any(i["item"] == 16555 for i in held(self.svc.state(self.char))))
                self.svc.apply(self.char, [{"op": "delivery_send", "item": 16555, "qty": 1}], {"bypass": ["rare:16555"]})
            slot = self.svc.state(self.char)["delivery"][0]["slot"]
            p = self.plan({"op": "delivery_collect", "slot": slot})
            self.assertEqual(p["errors"][0]["req"], "rare:16555")
            p = self.plan({"op": "delivery_collect_all"})
            self.assertFalse(p["errors"])
            self.assertTrue(any("Rare" in l["text"] for l in p["log"]))
            # remove all
            self.svc.apply(self.char, [{"op": "delivery_send", "item": "gil", "qty": 5}, {"op": "delivery_remove_all"}])
            self.assertEqual([d["item"] for d in self.svc.state(self.char)["delivery"]], [65535])     # what this batch sent stays
            self.svc.apply(self.char, [{"op": "delivery_remove_all"}])
            self.assertEqual(self.svc.state(self.char)["delivery"], [])
        finally:
            self._clear_delivery()

    def test_merit_points_fit_one_byte(self):
        self.assertLessEqual(self.svc.rules.max_merit_points, 255)

    def test_refused_edit_writes_nothing(self):
        with self.assertRaises(EditorError):
            self.svc.apply(self.char, [{"op": "set_gil", "amount": 5}, {"op": "set_level", "job": "PLD", "level": 75}])
        self.assertNotEqual(self.svc.state(self.char)["gil"], 5)


if __name__ == "__main__":
    unittest.main()


class UpdateTests(unittest.TestCase):
    """The update check, against a release file on disk (no network, no database)."""

    def _updater(self, tag, digest="sha256:00"):
        import json as _json
        import tempfile as _tempfile
        from xifedit.update import Updater
        path = os.path.join(_tempfile.mkdtemp(), "latest.json")
        with open(path, "w", encoding="utf-8") as handle:
            _json.dump({"tag_name": tag, "html_url": "https://example.invalid/r",
                        "assets": [{"name": f"XIForeverCharEditor-{tag.lstrip('v')}.zip", "size": 10, "digest": digest,
                                    "browser_download_url": "https://example.invalid/z.zip"}]}, handle)
        u = Updater()
        u.source = "file:///" + path.replace("\\", "/")
        return u

    def test_versions(self):
        from xifedit.update import version_tuple
        self.assertGreater(version_tuple("v1.10.0"), version_tuple("1.9.9"))
        self.assertEqual(version_tuple("nonsense"), (0, 0, 0))

    def test_check(self):
        from xifedit import __version__
        newer = self._updater("v99.0.0").check()
        self.assertTrue(newer["newer"])
        self.assertFalse(newer["can_install"])                   # run from the source, not the packaged app
        self.assertFalse(self._updater("v" + __version__).check()["newer"])
        self.assertFalse(self._updater("v0.1.0").check()["newer"])
