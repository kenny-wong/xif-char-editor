"""Changes made at once in the running world, for a character who is logged in (removals; moves since own 0.9.0).

While the world runs the editor writes no character to the database: the server keeps logged-in characters in memory
and would write over the edit. The in-game editor's server half (ingame/server/xifedit.lua, 2.4.0 and later) can make
some changes in the running world itself, so for those the editor hands it the request instead, through files in the
server's log folder (see "the desktop app, live" in that file):

  log/xifedit-live.txt       written by the server at every tick (2.4 s): "<version> <unix time>"
  log/xifedit-live-in.txt    the editor's requests, one per line: <id> <charid> <en|ja> <action> <args...>
  log/xifedit-live-out.txt   the server's answers, one per line: <id>|ok|<text>, <id>|error|<text>, <id>|offline|<text>

The editor writes a request file only when there is none waiting (the server deletes it once read), and takes its
answers out of the answer file by moving that file aside first, so the server never adds to a file being read.
"""
import itertools
import os
import re
import threading
import time

ALIVE = "xifedit-live.txt"
REQUESTS = "xifedit-live-in.txt"
ANSWERS = "xifedit-live-out.txt"
FRESH = 15                    # seconds: an older heartbeat means the module isn't loaded or the world has stopped
WAIT = 12                     # seconds to wait for the server's answers (a tick is 2.4 s)
TOKEN = re.compile(r"\{(\w+):([^{}|]*)\|([^{}|]*)\}")

_ids = itertools.count(1)


def detokenize(text, name_of=None):
    """The server's Japanese answers carry game names as {kind:args|English} for the add-on to swap: here an item gets
    its name from name_of(item id, English), anything else the English."""
    def swap(m):
        kind, args, en = m.groups()
        if kind == "it" and name_of and args.isdigit():
            return name_of(int(args), en)
        return en
    return TOKEN.sub(swap, text or "")


class Live:
    def __init__(self, server_dir, clock=time.time, sleep=time.sleep):
        self.log = os.path.join(server_dir or "", "log")
        self.clock, self.sleep = clock, sleep
        self._lock = threading.Lock()

    def path(self, name):
        return os.path.join(self.log, name)

    def alive(self):
        """The server half's version while the world ticks with it loaded, else None."""
        try:
            with open(self.path(ALIVE), "r", encoding="utf-8") as handle:
                version, stamp = handle.read().split()[:2]
            return version if 0 <= self.clock() - int(stamp) <= FRESH else None
        except (OSError, ValueError):
            return None

    def send(self, charid, lang, requests):
        """Runs requests ([(action, [args...])]) for one character. Returns [(kind, text)] in the same order; kind is
        "ok", "error", "offline" or "timeout" (no answer in time: the server may still do it)."""
        with self._lock:
            ids = [f"{int(self.clock() * 1000)}-{next(_ids)}" for _ in requests]
            lines = [" ".join([rid, str(int(charid)), "ja" if lang == "ja" else "en", action] + [str(a) for a in args])
                     for rid, (action, args) in zip(ids, requests)]
            end = self.clock() + WAIT
            while os.path.exists(self.path(REQUESTS)):          # one the server hasn't read yet
                if self.clock() > end:
                    return [("timeout", "")] * len(requests)
                self.sleep(0.2)
            tmp = self.path(REQUESTS + ".tmp")
            with open(tmp, "w", encoding="utf-8") as handle:
                handle.write("\n".join(lines) + "\n")
            os.replace(tmp, self.path(REQUESTS))
            got = {}
            while len(got) < len(ids) and self.clock() <= end:
                self.sleep(0.3)
                got.update(self._take(set(ids) - set(got)))
            return [got.get(rid, ("timeout", "")) for rid in ids]

    def _take(self, wanted):
        """The answers to these request ids, taken out of the answer file (other answers are put back)."""
        out = self.path(ANSWERS)
        if not os.path.exists(out):
            return {}
        aside = out + f".{os.getpid()}"
        try:
            os.replace(out, aside)
            with open(aside, "r", encoding="utf-8", errors="replace") as handle:
                text = handle.read()
            os.remove(aside)
        except OSError:
            return {}
        got, others = {}, []
        for line in text.splitlines():
            rid, _, rest = line.partition("|")
            kind, _, said = rest.partition("|")
            if rid in wanted:
                got[rid] = (kind, said)
            elif line.strip():
                others.append(line)
        if others:
            with open(out, "a", encoding="utf-8") as handle:
                handle.write("\n".join(others) + "\n")
        return got
