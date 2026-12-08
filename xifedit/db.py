"""Database access and the safety rules around it.

- Reads the XI Forever launcher's config.json for the database login (nothing is copied out of it).
- Never writes while the map server (xi_map) runs: it keeps characters in memory and would overwrite the edit.
- Never writes to a character that is in the game or away visiting another world (co-op).
- Backs up a character with the launcher's own backup format before every write, so the launcher can restore it.
"""
import json
import os
import socket
import subprocess
import sys
import time

DEFAULT_KIT = r"D:\XIForeverOffline"
BOT_ACCOUNT_BASE = 21000000        # bot players' accounts start here (launcher_passport.py)


class EditorError(Exception):
    """A refusal the user should read (not a crash)."""


def load_config(kit):
    path = os.path.join(kit, "config.json")
    try:
        with open(path, "r", encoding="utf-8-sig") as handle:      # as the launcher reads it (a BOM is fine)
            cfg = json.load(handle)
    except (OSError, ValueError) as e:
        raise EditorError(f"Could not read {path}: {e}")
    for key in ("db_user", "db_pass", "db_name"):
        if key not in cfg:
            raise EditorError(f"{path} has no {key}.")
    return cfg


def _kit_modules(kit):
    if kit not in sys.path:
        sys.path.append(kit)          # appended, not first: the kit's modules never shadow this editor's


class QmarkCursor:
    """A PyMySQL cursor that takes '?' placeholders like the launcher's MariaDB driver, so the launcher's own backup
    code (launcher_passport) runs unchanged on this connection."""

    def __init__(self, cur):
        self._cur = cur

    def execute(self, sql, params=None):
        if params is not None:
            sql = sql.replace("%", "%%").replace("?", "%s")
            params = tuple(params)
        return self._cur.execute(sql, params)

    def executemany(self, sql, seq):
        return self._cur.executemany(sql.replace("%", "%%").replace("?", "%s"), [tuple(p) for p in seq])

    def __getattr__(self, name):
        return getattr(self._cur, name)

    def __iter__(self):
        return iter(self._cur)


class QmarkConnection:
    def __init__(self, conn):
        self._conn = conn

    def cursor(self):
        return QmarkCursor(self._conn.cursor())

    @property
    def autocommit(self):
        return self._conn.get_autocommit()

    @autocommit.setter
    def autocommit(self, value):
        self._conn.autocommit(bool(value))

    def __getattr__(self, name):
        return getattr(self._conn, name)


class Database:
    def __init__(self, kit=DEFAULT_KIT, port=None, backup_dir=None):
        self.kit = kit
        self.cfg = load_config(kit)
        self.port = int(port or self.cfg.get("db_port", 3306))
        self.host = self.cfg.get("db_host", "127.0.0.1")
        self.backup_dir = backup_dir or os.path.join(kit, "backups")
        self.started_db = False        # True when this editor started MariaDB (and so stops it again)
        _kit_modules(kit)

    # -- the database server --
    def reachable(self):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(0.4)
            return s.connect_ex((self.host, self.port)) == 0

    def start(self):
        """Starts the kit's portable MariaDB the way the launcher does, if it isn't running."""
        if self.reachable():
            return False
        if self.port != int(self.cfg.get("db_port", 3306)):
            raise EditorError("This editor only starts the world's own database.")
        import launcher_setup
        launcher_setup.start_portable(self.cfg)
        self.started_db = True
        return True

    def stop_if_started(self):
        """Stops MariaDB only if this editor started it and the game world isn't using it."""
        if not self.started_db or map_server_running():
            return False
        import launcher_setup
        launcher_setup.stop_portable(self.cfg)
        self.started_db = False
        return True

    def connect(self):
        import pymysql
        if not self.reachable():
            raise EditorError("The world's database is not running. Press 'Start database' (or start the world in "
                              "the launcher, then stop it).")
        # time limits: a database that takes the connection and then never answers is an error the page shows, not a
        # page that stays on "Loading..." (seen 2026-12-06 on a player's PC)
        try:
            conn = pymysql.connect(host=self.host, port=self.port, user=self.cfg["db_user"],
                                   password=self.cfg["db_pass"], database=self.cfg["db_name"], autocommit=False,
                                   charset="utf8mb4", connect_timeout=10, read_timeout=60, write_timeout=60)
        except pymysql.err.OperationalError as e:
            if "timed out" not in str(e):
                raise
            raise EditorError("The database took the editor's connection but sent nothing back within a minute. "
                              "Something on this PC may be holding that connection up: security software (antivirus "
                              "or firewall) is the usual one. Allow XIForeverCharEditor.exe in it, then start the "
                              "editor again.") from e
        return QmarkConnection(conn)

    # -- backups (the launcher's format: its Co-op page's Restore puts them back) --
    def backup(self, conn, charid, name):
        import launcher_passport as pp
        data = pp.backup_character(conn, charid)
        os.makedirs(self.backup_dir, exist_ok=True)
        path = os.path.join(self.backup_dir, f"{name}-before-editor-{time.strftime('%Y%m%d-%H%M%S')}.zip")
        n = 1
        while os.path.exists(path):
            n += 1
            path = path[:-4] + f"-{n}.zip"
        with open(path, "wb") as handle:
            handle.write(data)
        return path

    # -- the delivery box: not in the launcher's backups, so the editor keeps it in a file beside the backup it made --
    DELIVERY_COLS = ("box", "slot", "itemid", "itemsubid", "quantity", "extra", "senderid", "sender", "received", "sent")

    def backup_delivery(self, conn, charid, backup_path):
        cur = conn.cursor()
        cur.execute(f"SELECT charname, {', '.join(self.DELIVERY_COLS)} FROM delivery_box WHERE charid = ? ORDER BY box, slot",
                    (int(charid),))
        rows = []
        for row in cur.fetchall():
            rec = dict(zip(("charname",) + self.DELIVERY_COLS, row))
            rec["extra"] = None if rec["extra"] is None else bytes(rec["extra"]).hex()
            rows.append(rec)
        conn.rollback()
        with open(backup_path[:-4] + ".delivery.json", "w", encoding="utf-8") as handle:
            json.dump({"charid": int(charid), "rows": rows}, handle)

    def restore_delivery(self, conn, charid, filename):
        """Puts the delivery box back as it was, when the editor saved it with that backup. None = it didn't."""
        path = os.path.join(self.backup_dir, filename[:-4] + ".delivery.json")
        if not os.path.exists(path):
            return None
        with open(path, encoding="utf-8") as handle:
            rows = json.load(handle)["rows"]
        cur = conn.cursor()
        try:
            cur.execute("DELETE FROM delivery_box WHERE charid = ?", (int(charid),))
            for n, r in enumerate(rows):
                # the server's trigger renumbers incoming rows on INSERT: each goes in at a free number, then back to its slot
                cur.execute(f"INSERT INTO delivery_box (charid, charname, {', '.join(self.DELIVERY_COLS)}) "
                            f"VALUES (?, ?, {', '.join('?' * len(self.DELIVERY_COLS))})",
                            (int(charid), r["charname"], r["box"], 30000 + n, r["itemid"], r["itemsubid"], r["quantity"],
                             None if r["extra"] is None else bytes.fromhex(r["extra"]), r["senderid"], r["sender"],
                             r["received"], r["sent"]))
                cur.execute("UPDATE delivery_box SET slot = ? WHERE charid = ? AND box = ? AND slot < 30000",
                            (30000 + n, int(charid), r["box"]))      # the row just put in (the others are all 30000+)
            # what waits behind the 8 shown goes back in its order, numbered from 8 up: a backup from before the
            # repair may hold numbers past 255, which the server can't read
            waiting = sorted((n for n, r in enumerate(rows) if r["box"] == 1 and r["slot"] >= 8), key=lambda n: rows[n]["slot"])
            final = {n: r["slot"] for n, r in enumerate(rows)}
            final.update({n: 8 + i for i, n in enumerate(waiting)})
            for n, r in enumerate(rows):
                cur.execute("UPDATE delivery_box SET slot = ? WHERE charid = ? AND box = ? AND slot = ?",
                            (final[n], int(charid), r["box"], 30000 + n))
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        return len(rows)

    def backups(self, name=None):
        try:
            files = [f for f in os.listdir(self.backup_dir) if f.endswith(".zip") and "-before-" in f]
        except OSError:
            return []
        if name:
            files = [f for f in files if f.lower().startswith(name.lower() + "-before-")]
        files.sort(key=lambda f: os.path.getmtime(os.path.join(self.backup_dir, f)), reverse=True)
        return files

    def restore(self, conn, filename):
        import launcher_passport as pp
        if os.path.basename(filename) != filename or not filename.endswith(".zip"):
            raise EditorError("Pick a backup from the list.")
        path = os.path.join(self.backup_dir, filename)
        with open(path, "rb") as handle:
            data = handle.read()
        try:
            return pp.restore_backup(conn, data)
        except pp.PassportError as e:
            raise EditorError(str(e))


def map_server_running():
    """True while the world's map server runs (or when that can't be checked: then writing is not safe)."""
    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq xi_map.exe", "/NH", "/FO", "CSV"], capture_output=True,
                             text=True, timeout=15, creationflags=0x08000000 if os.name == "nt" else 0).stdout
        return "xi_map.exe" in out.lower()
    except Exception:
        return True


def write_blockers(conn, charid):
    """Reasons this character can't be written now ([] = it can)."""
    reasons = []
    if map_server_running():
        reasons.append("The world is running (xi_map). Press STOP in the launcher first: the server keeps characters "
                       "in memory and would overwrite any edit.")
    # (a leftover accounts_sessions row with the map server stopped is only a crash's leftover: harmless here)
    cur = conn.cursor()
    for sql, why in (("SELECT 1 FROM coop_away WHERE charid = ? AND state = 'away'",
                      "This character is away visiting another world (co-op). Bring it home first."),
                     ("SELECT 1 FROM coop_guest WHERE charid = ? AND state IN ('active', 'locker')",
                      "This is a visitor from another world (co-op): it goes back to its own world.")):
        try:
            cur.execute(sql, (charid,))
            if cur.fetchone():
                reasons.append(why)
        except Exception:
            conn.rollback()               # the co-op tables don't exist until co-op is first used
    conn.rollback()
    return reasons
