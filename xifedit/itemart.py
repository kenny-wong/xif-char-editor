"""Item icons and help texts as the game shows them, read from the player's own FFXI client (read-only).

Like the Japanese names (clientnames.py), nothing here ships with the editor: it is read from the client in the
player's XI: Forever Offline folder (config.json "ffxi_client_dir").

Each item record (0x1400 bytes, every byte rotated right by 5 bits, see clientnames) holds:
  0x000  uint32 item id, then the item's data (see RACES_AT) and its string table: in the English files name, singular, plural and
         the help text; in the Japanese files name and help text. The help text is what the game's item window shows
         under the name (for gear: its stats, "DEF:10 HP+5").
  0x280  the icon: uint32 size, a type byte, a 16-byte name, a 40-byte BITMAPINFOHEADER (32 x 32, 8 bits), a 256-colour
         palette (B, G, R, A with A from 0 to 0x80 = opaque) and the pixels, bottom row first. Some icons are 32-bit
         (B, G, R, A each pixel) with no palette.
"""
import os
import struct
import threading
import zlib

from .clientnames import ITEM_FILES_JA, ITEM_RECORD, _ROTATE, dat_path, item_strings

# English item files: general, usable, weapons, armour, automaton, gil, armour 2, general 2, general 3 (the same items
# as ITEM_FILES_JA), then the maze items (Moblin Maze Mongers) in both languages
ITEM_FILES_EN = (73, 74, 75, 76, 77, 91, 0xD974, 0xD977, 0xD97B, 0xD973)
ITEM_FILES_JA_ALL = ITEM_FILES_JA + (0xD8FB,)
ICON_AT = 0x280
# a weapon's or armour's record: uint16 flags at 0x04, stack 0x08, type 0x0A, level 0x10, slots 0x12, races 0x14
# (bit n = race n: 1 Hume male ... 8 Galka), jobs uint32 0x18
RACES_AT = 0x14
ICON_MAX = 0x1400 - ICON_AT - 4


def png(width, height, rgba):
    """A PNG file of RGBA pixels (top row first)."""
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    stride = width * 4
    raw = b"".join(b"\x00" + rgba[y * stride:(y + 1) * stride] for y in range(height))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def _alpha(a):
    return min(255, a * 2)


def icon_rgba(record):
    """(width, height, RGBA top row first) of an un-rotated item record's icon, or None when it has none."""
    if len(record) < ICON_AT + 4 + 17 + 40:
        return None
    size = struct.unpack_from("<I", record, ICON_AT)[0]
    if not 17 + 40 < size <= ICON_MAX:
        return None
    bmp = ICON_AT + 4 + 17                       # past the size, the type byte and the 16-byte name
    hsize, width, height, _planes, bits = struct.unpack_from("<IiiHH", record, bmp)
    if hsize != 40 or not (0 < width <= 64 and 0 < abs(height) <= 64):
        return None
    h = abs(height)
    at = bmp + hsize
    out = bytearray(width * h * 4)
    if bits == 8:
        pal = record[at:at + 1024]
        px = record[at + 1024:at + 1024 + width * h]
        if len(pal) < 1024 or len(px) < width * h:
            return None
        colours = [bytes((pal[i * 4 + 2], pal[i * 4 + 1], pal[i * 4], _alpha(pal[i * 4 + 3]))) for i in range(256)]
        for y in range(h):
            src = (h - 1 - y) if height > 0 else y
            row = px[src * width:(src + 1) * width]
            out[y * width * 4:(y + 1) * width * 4] = b"".join(colours[p] for p in row)
    elif bits == 32:
        px = record[at:at + width * h * 4]
        if len(px) < width * h * 4:
            return None
        for y in range(h):
            src = (h - 1 - y) if height > 0 else y
            for x in range(width):
                b, g, r, a = px[(src * width + x) * 4:(src * width + x) * 4 + 4]
                out[(y * width + x) * 4:(y * width + x) * 4 + 4] = bytes((r, g, b, _alpha(a)))
    else:
        return None
    if not any(out[3::4]):                       # an empty icon (unused ids)
        return None
    return width, h, bytes(out)


def help_text(record, english):
    """The help text of an un-rotated item record (the last text of its string table), or None."""
    texts = item_strings(record[:ICON_AT])
    if len(texts) < (4 if english else 2):
        return None
    text = texts[-1].strip()
    return text if text and text not in (".", "none") else None


class ItemArt:
    """Icons and help texts of one client folder, read when first asked for. Empty without a client."""

    def __init__(self, game_dir):
        self.game = game_dir or ""
        self._lock = threading.Lock()
        self._where = {}                         # "en" / "ja": {item id: (path, offset)}
        self._icons = {}
        self._help = {}

    def available(self):
        return bool(self.game) and os.path.isfile(os.path.join(self.game, "VTABLE.DAT"))

    def _index(self, lang):
        with self._lock:
            if lang not in self._where:
                where = {}
                if self.available():
                    for fid in (ITEM_FILES_JA_ALL if lang == "ja" else ITEM_FILES_EN):
                        path = dat_path(self.game, fid)
                        try:
                            with open(path, "rb") as f:
                                size = os.fstat(f.fileno()).st_size
                                for at in range(0, size - 4, ITEM_RECORD):
                                    f.seek(at)
                                    item_id = struct.unpack("<I", f.read(4).translate(_ROTATE))[0]
                                    if item_id and item_id not in where:
                                        where[item_id] = (path, at)
                        except (OSError, TypeError, struct.error):
                            continue
                self._where[lang] = where
            return self._where[lang]

    def _record(self, item_id, lang):
        spot = self._index(lang).get(int(item_id))
        if not spot:
            return None
        try:
            with open(spot[0], "rb") as f:
                f.seek(spot[1])
                return f.read(ITEM_RECORD).translate(_ROTATE)
        except OSError:
            return None

    def icon(self, item_id):
        """The item's icon as PNG bytes, or None."""
        item_id = int(item_id)
        if item_id not in self._icons:
            rec = self._record(item_id, "en") or self._record(item_id, "ja")
            pic = icon_rgba(rec) if rec else None
            self._icons[item_id] = png(*pic) if pic else None
        return self._icons[item_id]

    def en_name(self, item_id):
        """The item's English name as the game writes it ("Beastmen's Seal"; the world's own name drops the
        apostrophe), or None without a client."""
        rec = self._record(item_id, "en")
        texts = item_strings(rec[:ICON_AT]) if rec else []
        return texts[0].strip() or None if texts else None

    def help(self, item_id, lang):
        """The item's help text in "en" or "ja", or None."""
        key = (int(item_id), lang)
        if key not in self._help:
            rec = self._record(item_id, lang)
            self._help[key] = help_text(rec, lang != "ja") if rec else None
        return self._help[key]
