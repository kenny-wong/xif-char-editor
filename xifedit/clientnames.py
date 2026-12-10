"""Game names in Japanese, as the real game shows them, read from the player's own FFXI client (read-only).

The editor ships no game files: like everything else it reads, these names come from the player's XI: Forever Offline
folder (config.json "ffxi_client_dir"). The client holds every name in English and in Japanese, in separate files:

  d_msg string tables (file ids below, English / Japanese): a 0x40-byte header (b"d_msg", an "encrypted" byte at
  0x0A, header size at 0x18, table size at 0x1C, entry size at 0x20, data size at 0x24, entry count at 0x28). With a
  table, entry i is at (offset, length) = table[i]; without one, at i * entry size. Encrypted files have every byte of
  table and data inverted. An entry is a field count, then (offset, type) per field; a type 0 field is text at
  entry + offset + 0x1C, NUL-terminated, Shift JIS. The entry number is the game's id (job, spell, key item...).

  item files: 0x1400-byte records, every byte rotated right by 5 bits; uint32 item id at 0, then a string table whose
  place depends on the kind of item (found by its shape): uint32 count, (offset, type) pairs, text at table + offset
  + 0x1C. In the Japanese files the first text is the name.

File ids are FTABLE / VTABLE indices (see dat_path). They are the ones Windower's ResourceExtractor uses.
"""
import os
import re
import struct
import threading

# (English file id, Japanese file id) of each d_msg table
DMSG = {
    "zones": (55465, 55535),
    "jobs": (55467, 55536),
    "regions": (55654, 55534),
    "key_items": (55695, 55575),
    "titles": (55704, 55584),
    "spells": (55702, 55582),
    "actions": (55701, 55581),     # weapon skills (0-0x1FF), job abilities (0x200+)...
    "merits": (55686, 55566),      # entry = merit id (name; the next entry is its help text), category id // 32
}
# English / Japanese pairs read by entry number, for words the editor shows by their English text: menus (bags,
# expansions), the auction house's and search's categories, zones and regions
TERM_FILES = ((55652, 55532), (55653, 55533), (55465, 55535), (55654, 55534))
# the quest log's names, one table per log (each entry carries its quest id): rules.QUEST_LOG_KEYS order, San d'Oria ..
# Crystal War
QUEST_FILES = {0: (55706, 55586), 1: (55707, 55587), 2: (55708, 55588), 3: (55709, 55589), 4: (55710, 55590),
               5: (55711, 55591), 6: (55712, 55592), 7: (55722, 55602)}
# the mission log's names (entry = mission id), by the editor's mission log (gamedata.MISSION_LOGS)
MISSION_FILES = {0: (55715, 55595), 1: (55716, 55596), 2: (55717, 55597), 3: (55718, 55598), 4: (55721, 55601),
                 6: (55719, 55599)}
# Chains of Promathia's list marks a chapter's missions with "__" and writes the first one as 第1章＜...＞
_MISSION_MARKS = re.compile(r"_*(?:第\d+章＜)?(.+?)＞?")
# Japanese item files: general, usable, weapons, armour, automaton, gil, armour 2, general 2, general 3
ITEM_FILES_JA = (4, 5, 6, 7, 8, 9, 0xD8FC, 0xD8FF, 0xD903)
ITEM_RECORD = 0x1400
_ROTATE = bytes(((b >> 5) | (b << 3)) & 0xFF for b in range(256))
# placeholder entries the client keeps for unused ids
_PLACEHOLDERS = frozenset(("(Empty)", "none", "None", "unknown", "."))
_PLACEHOLDER_PREFIXES = ("メリポ名", "MeripoName")


def dat_path(game, file_id):
    """The DAT file of a file id in the client folder (VTABLE says which ROM folder, FTABLE where in it), or None."""
    for rom in range(1, 10):
        folder = "ROM" if rom == 1 else f"ROM{rom}"
        vt = "VTABLE.DAT" if rom == 1 else os.path.join(folder, f"VTABLE{rom}.DAT")
        ft = "FTABLE.DAT" if rom == 1 else os.path.join(folder, f"FTABLE{rom}.DAT")
        try:
            with open(os.path.join(game, vt), "rb") as f:
                f.seek(file_id)
                b = f.read(1)
            if not b or b[0] != rom:
                continue
            with open(os.path.join(game, ft), "rb") as f:
                f.seek(file_id * 2)
                v = struct.unpack("<H", f.read(2))[0]
        except (OSError, struct.error):
            continue
        return os.path.join(game, folder, str(v >> 7), f"{v & 0x7F}.DAT")
    return None


def _text(raw):
    return raw.decode("cp932", errors="replace").replace("\r", "").strip()


def dmsg_entries(data):
    """Each entry of a d_msg file as a list of its text fields (None for a field that isn't text)."""
    if len(data) < 0x40 or not data.startswith(b"d_msg"):
        return []
    encrypted = data[10]
    hsize, tsize, esize, dsize, count = struct.unpack_from("<IIIiI", data, 0x18)
    body = data[hsize + tsize:hsize + tsize + max(0, dsize)]
    if encrypted:
        body = bytes(b ^ 0xFF for b in body)
    if tsize:
        table = data[hsize:hsize + tsize]
        if encrypted:
            table = bytes(b ^ 0xFF for b in table)
        spans = [struct.unpack_from("<II", table, i * 8) for i in range(min(count, len(table) // 8))]
    else:
        spans = [(i * esize, esize) for i in range(count)] if esize else []
    out = []
    for off, length in spans:
        rec = body[off:off + length]
        fields = []
        n = struct.unpack_from("<i", rec, 0)[0] if len(rec) >= 4 else 0
        for j in range(max(0, min(n, 64))):
            if 4 + 8 * j + 8 > len(rec):
                break
            rel, kind = struct.unpack_from("<ii", rec, 4 + 8 * j)
            if kind == 0 and 0 <= rel + 0x1C < len(rec):
                start = rel + 0x1C
                end = rec.find(b"\x00", start)
                fields.append(_text(rec[start:end if end >= 0 else len(rec)]))
            elif kind == 1 and 0 <= rel <= len(rec) - 4:
                fields.append(struct.unpack_from("<i", rec, rel)[0])
            else:
                fields.append(None)
        out.append(fields)
    return out


def item_strings(record):
    """The texts of an (un-rotated) item record's string table, or [] when none is found."""
    for at in range(0x08, 0x100, 4):
        count = struct.unpack_from("<I", record, at)[0]
        if not 1 <= count <= 10:
            continue
        texts, ok = [], True
        for k in range(count):
            if at + 4 + k * 8 + 8 > len(record):
                ok = False
                break
            off, kind = struct.unpack_from("<II", record, at + 4 + k * 8)
            if off < 4 + count * 8:          # texts come after the table: a "table" pointing into itself is not one
                ok = False                   # (gear with level 30 and 2 races looked like one at 0x18: names "\x14")
                break
            if kind == 0:
                start = at + off + 0x1C
                if not at < start < len(record):
                    ok = False
                    break
                end = record.find(b"\x00", start)
                texts.append(_text(record[start:end if end >= 0 else len(record)]))
            elif kind != 1:
                ok = False
                break
        if ok and texts and texts[0]:
            return texts
    return []


def _usable(text):
    return bool(text) and text not in _PLACEHOLDERS and not text.startswith(_PLACEHOLDER_PREFIXES)


class ClientNames:
    """The Japanese names of one client folder, read once on first use: {kind: {id: name}}. Empty without a client."""

    def __init__(self, game_dir):
        self.game = game_dir or ""
        self._data = None
        self._lock = threading.Lock()

    def available(self):
        return bool(self.game) and os.path.isfile(os.path.join(self.game, "VTABLE.DAT"))

    def _read(self, file_id):
        path = dat_path(self.game, file_id) if self.game else None
        try:
            with open(path, "rb") as f:
                return f.read()
        except (OSError, TypeError):
            return b""

    def data(self):
        with self._lock:
            if self._data is None:
                self._data = self._load() if self.available() else {}
            return self._data

    def _table(self, file_id, kind, info=None):
        """{id: name} of a table: an entry's first non-empty text is its name; info (a dict) gets the next one. An entry
        whose field 0 is a number carries its own id there (key items, quests: the quest log lists them in its own
        order); otherwise the entry number is the id."""
        names = {}
        for i, fields in enumerate(dmsg_entries(self._read(file_id))):
            key = fields[0] if fields and isinstance(fields[0], int) else i     # own id (key items, quests)
            texts = [f for f in fields if isinstance(f, str) and f]
            if texts and _usable(texts[0]):
                names[key] = texts[0]
                if info is not None and len(texts) > 1:
                    info[key] = texts[1]
        return names

    def _missions(self, file_id):
        return {i: _MISSION_MARKS.fullmatch(n).group(1) for i, n in self._table(file_id, "missions").items()}

    def _load(self):
        out, info = {}, {"key_items": {}, "quests": {}}
        for kind, (_en, ja) in DMSG.items():
            out[kind] = self._table(ja, kind, info.get(kind))
        out["quests"] = {}
        for log, (_en, ja) in QUEST_FILES.items():
            info["quests"][log] = {}
            out["quests"][log] = self._table(ja, "quests", info["quests"][log])
        out["missions"] = {log: self._missions(ja) for log, (_en, ja) in MISSION_FILES.items()}
        out["info"] = info
        terms = {}
        for en_id, ja_id in TERM_FILES:
            en, ja = dmsg_entries(self._read(en_id)), dmsg_entries(self._read(ja_id))
            for e, j in zip(en, ja):
                e_text = next((f for f in e if isinstance(f, str) and f), None)
                j_text = next((f for f in j if isinstance(f, str) and f), None)
                if e_text and j_text and _usable(j_text) and len(e_text) <= 40:
                    terms.setdefault(e_text, j_text)
        out["terms"] = terms
        items = {}
        for fid in ITEM_FILES_JA:
            data = self._read(fid)
            for at in range(0, len(data) - 4, ITEM_RECORD):
                rec = data[at:at + 0x300].translate(_ROTATE)
                item_id = struct.unpack_from("<I", rec, 0)[0]
                if not item_id or item_id in items:
                    continue
                texts = item_strings(rec)
                if texts and _usable(texts[0]):
                    items[item_id] = texts[0]
        out["items"] = items
        return out

    def term(self, english):
        """The client's Japanese for a menu word, category, zone or region given in English, or None."""
        return self.data().get("terms", {}).get(english)

    def get(self, kind, key, sub=None):
        """A Japanese name, or None. sub: the log, for "quests" and "missions"."""
        table = self.data().get(kind, {})
        if sub is not None:
            table = table.get(sub, {})
        return table.get(key)

    def info(self, kind, key, sub=None):
        """The Japanese description of a key item, or a quest's client and summary, or None."""
        table = self.data().get("info", {}).get(kind, {})
        if sub is not None:
            table = table.get(sub, {})
        return table.get(key)

    def english(self, kind, sub=None):
        """{id: name} as the client's English files have them (for checks: the editor's English comes from the server)."""
        if kind == "quests":
            file_id = QUEST_FILES.get(sub, (None,))[0]
        elif kind == "missions":
            file_id = MISSION_FILES.get(sub, (None,))[0]
            return self._missions(file_id) if file_id is not None and self.available() else {}
        else:
            file_id = DMSG.get(kind, (None,))[0]
        return self._table(file_id, kind) if file_id is not None and self.available() else {}
