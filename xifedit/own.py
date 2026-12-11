"""This copy's own version line, on top of NaturalGhast's editor.

Upstream's version stays as upstream writes it (__version__ in __init__.py, VERSION / addon.version in the two Lua
halves), so merging upstream never conflicts on version numbers. Kenny Wong's changes count on their own line here,
0.x.y (they were numbered 2.1.0 .. 2.10.0 before).

The editor and the two Lua halves have a version each. A half's OWN_VERSION goes up only when that file changes, to the
editor's VERSION of that day, so a change to the editor alone asks for no update or restart in the game. The editor
needs the halves it ships (ingame.Install.status()["bundled"]) or newer ones: older() compares.

FULL is upstream's version with ours as semver build metadata ("2.0.6+0.11.0"). Updates from GitHub still compare
upstream's part only (update.py), and are not installed over this copy.
"""
import re

from . import __author__, __version__

VERSION = "0.13.0"
AUTHOR = "Kenny Wong"
FULL = f"{__version__}+{VERSION}"
LABEL = f"v{__version__} by {__author__} + v{VERSION} by {AUTHOR}"

_FULL = re.compile(r"^\s*(\d+)\.(\d+)\.(\d+)\+(\d+)\.(\d+)\.(\d+)\s*$")
_PLAIN = re.compile(r"^\s*(\d+)\.(\d+)\.(\d+)\s*$")


def full(upstream, own):
    """'2.0.6' and '0.11.0' -> '2.0.6+0.11.0'; just upstream's when there is no own part."""
    if not upstream:
        return None
    return f"{upstream}+{own}" if own else upstream


def own_part(version):
    """Our version inside a version string, as a tuple: '2.0.6+0.11.0' -> (0, 11, 0). A copy from before the split
    said '2.N.x' for our N-th version (2.9.0 -> (0, 9, 0)); upstream's own 2.0.x has none of ours: (0, 0, 0)."""
    m = _FULL.match(str(version or ""))
    if m:
        return tuple(int(x) for x in m.groups()[3:])
    m = _PLAIN.match(str(version or ""))
    if m and int(m.group(1)) == 2 and int(m.group(2)) >= 1:
        return (0, int(m.group(2)), int(m.group(3)))
    return (0, 0, 0)


def older(version, needed):
    """Is an installed half's version older than the one needed? None (not known, not there) is older than any. The
    own part decides after upstream's; a copy from before the split ("2.9.0") counts as older."""
    def parts(v):
        m = _FULL.match(str(v or ""))
        return tuple(int(x) for x in m.groups()) if m else (-1,) * 6
    return parts(version) < parts(needed)
