"""Updates: the editor asks GitHub for its latest release and, in the packaged app, installs it itself.

The check is one request to api.github.com (the editor's name and version as User-Agent, nothing about the user).
Installing downloads the release's zip from github.com, checks it against the size and SHA-256 GitHub lists for it,
unpacks it beside the temp folder, and starts a small PowerShell helper. The helper waits for the editor to close,
swaps its files for the new ones (putting the old ones back if that fails) and starts the editor again. Setting
XIF_UPDATE_URL points the check somewhere else (a local test release).
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.request
import zipfile

from . import __version__, i18n

REPO = "NaturalGhast/xif-char-editor"
LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
DOWNLOADS = f"https://github.com/{REPO}/releases/download/"
ASSET = re.compile(r"^XIForeverCharEditor-(\d+)\.(\d+)\.(\d+)\.zip$")
EXE = "XIForeverCharEditor.exe"
AGENT = f"XIForeverCharEditor/{__version__}"

HELPER = r"""param([int]$AppPid, [string]$From, [string]$To, [string]$Log, [string]$Temp)
function Say($t) { Add-Content -LiteralPath $Log -Value ("{0:s} {1}" -f (Get-Date), $t) -Encoding UTF8 }
$exe = Join-Path $To 'XIForeverCharEditor.exe'
$int = Join-Path $To '_internal'; $old = Join-Path $To '_internal.old'; $oldExe = Join-Path $To 'XIForeverCharEditor.exe.old'
try {
    Say "Update: waiting for the editor (process $AppPid) to close"
    $p = Get-Process -Id $AppPid -ErrorAction SilentlyContinue
    if ($p -and -not $p.WaitForExit(120000)) { throw 'the editor did not close' }
    Start-Sleep -Milliseconds 700
    foreach ($x in @($old, $oldExe)) { if (Test-Path -LiteralPath $x) { Remove-Item -LiteralPath $x -Recurse -Force } }
    $moved = $false
    for ($i = 0; $i -lt 20 -and -not $moved; $i++) {
        try { Rename-Item -LiteralPath $int '_internal.old' -ErrorAction Stop; Rename-Item -LiteralPath $exe 'XIForeverCharEditor.exe.old' -ErrorAction Stop; $moved = $true }
        catch { if ((Test-Path -LiteralPath $old) -and -not (Test-Path -LiteralPath $int)) { Rename-Item -LiteralPath $old '_internal' }; Start-Sleep -Milliseconds 500 }
    }
    if (-not $moved) { throw 'the old files stayed in use' }
    try {
        Copy-Item -LiteralPath (Join-Path $From '_internal') -Destination $int -Recurse -Force -ErrorAction Stop
        Copy-Item -LiteralPath (Join-Path $From 'XIForeverCharEditor.exe') -Destination $exe -Force -ErrorAction Stop
    } catch {
        foreach ($x in @($int, $exe)) { if (Test-Path -LiteralPath $x) { Remove-Item -LiteralPath $x -Recurse -Force } }
        Rename-Item -LiteralPath $old '_internal'; Rename-Item -LiteralPath $oldExe 'XIForeverCharEditor.exe'
        throw
    }
    Get-ChildItem -LiteralPath $From -File | Where-Object { $_.Name -ne 'XIForeverCharEditor.exe' } | Copy-Item -Destination $To -Force -ErrorAction SilentlyContinue
    $docs = Join-Path $From 'docs'
    if (Test-Path -LiteralPath $docs) { New-Item -ItemType Directory -Force (Join-Path $To 'docs') | Out-Null; Copy-Item -Path (Join-Path $docs '*') -Destination (Join-Path $To 'docs') -Recurse -Force -ErrorAction SilentlyContinue }
    Remove-Item -LiteralPath $old, $oldExe -Recurse -Force -ErrorAction SilentlyContinue
    Say 'Update: done'
} catch {
    Say "Update failed: $_"
} finally {
    Start-Process -FilePath $exe -WorkingDirectory $To
    Set-Location -LiteralPath $env:TEMP
    Remove-Item -LiteralPath $Temp -Recurse -Force -ErrorAction SilentlyContinue
}
"""


def version_tuple(text):
    m = re.search(r"(\d+)\.(\d+)\.(\d+)", str(text or ""))
    return tuple(int(x) for x in m.groups()) if m else (0, 0, 0)


def packaged():
    return bool(getattr(sys, "frozen", False))


def app_dir():
    return os.path.dirname(os.path.abspath(sys.executable))


def _writable(path):
    try:
        probe = os.path.join(path, ".update-probe")
        with open(probe, "w") as handle:
            handle.write("x")
        os.remove(probe)
        return True
    except OSError:
        return False


def _get(url, timeout):
    req = urllib.request.Request(url, headers={"User-Agent": AGENT, "Accept": "application/vnd.github+json"})
    return urllib.request.urlopen(req, timeout=timeout)


class Updater:
    """The page's update bar: check() (cached for the session), install(), and the on/off setting."""

    def __init__(self, settings_get=None, settings_set=None, on_ready=None, log_dir=None):
        self._get_setting = settings_get or (lambda key, default=None: default)
        self._set_setting = settings_set or (lambda key, value: None)
        self.on_ready = on_ready                       # closes the app once the helper waits for it
        self.log_dir = log_dir or tempfile.gettempdir()
        self.source = os.environ.get("XIF_UPDATE_URL") or LATEST
        self._lock = threading.Lock()
        self._release = None
        self.installing = False

    # -- the setting --
    def enabled(self):
        return bool(self._get_setting("check_updates", True))

    def set_enabled(self, on):
        self._set_setting("check_updates", bool(on))
        return self.check(force=bool(on))

    # -- check --
    def _latest(self, force):
        with self._lock:
            if self._release is None or force:
                with _get(self.source, 10) as resp:
                    data = json.load(resp)
                asset = next((a for a in data.get("assets") or [] if ASSET.match(a.get("name", ""))), None)
                self._release = {"tag": data.get("tag_name", ""), "url": data.get("html_url", ""), "asset": asset}
            return self._release

    def check(self, force=False):
        out = {"enabled": self.enabled(), "current": __version__, "packaged": packaged()}
        if not out["enabled"] and not force:
            return out
        try:
            rel = self._latest(force)
        except Exception as e:                         # offline, rate-limited...: just no update bar
            out["error"] = i18n.L(f"Couldn't reach GitHub ({type(e).__name__}).", f"GitHub に接続できませんでした（{type(e).__name__}）。")
            return out
        latest = ".".join(map(str, version_tuple(rel["tag"])))
        out.update({"latest": latest, "notes_url": rel["url"],
                    "newer": version_tuple(latest) > version_tuple(__version__) and rel["asset"] is not None})
        if out["newer"]:
            out["size"] = int(rel["asset"].get("size") or 0)
            why = None
            if not packaged():
                why = i18n.L("This copy runs from the source: update it with git pull, or download the release.",
                             "ソースから動かしているため自動では更新しません。git pull で更新するか、リリースをダウンロードしてください。")
            elif not _writable(app_dir()):
                why = i18n.L(f"The editor's folder ({app_dir()}) can't be written to: download the release and unzip it yourself.",
                             f"エディターのフォルダー（{app_dir()}）に書き込めません。リリースをダウンロードして、ご自分で展開してください。")
            out["can_install"], out["why_not"] = why is None, why
        return out

    # -- install --
    def install(self):
        info = self.check(force=True)
        if not info.get("newer"):
            raise UpdateError(i18n.L("There is no newer version to install.", "新しいバージョンはありません。"))
        if not info.get("can_install"):
            raise UpdateError(info.get("why_not") or i18n.L("This copy can't update itself.", "このコピーは自動更新できません。"))
        if self.installing:
            raise UpdateError(i18n.L("The update is already being installed.", "更新はすでにインストール中です。"))
        self.installing = True
        try:
            asset = self._release["asset"]
            url = asset.get("browser_download_url", "")
            if self.source == LATEST and not url.startswith(DOWNLOADS):
                raise UpdateError(i18n.L("The release's download isn't on the editor's GitHub page: not installing it.",
                                         "ダウンロード先がエディターの GitHub ページではないため、インストールしません。"))
            work = tempfile.mkdtemp(prefix="xifedit-update-")
            try:
                staged = self._download_and_unpack(url, asset, work)
                self._start_helper(staged, work)
            except Exception:
                shutil.rmtree(work, ignore_errors=True)
                raise
        except Exception:
            self.installing = False
            raise
        if self.on_ready:
            threading.Timer(0.8, self.on_ready).start()     # let the page get its answer first
        return {"restarting": True, "version": info["latest"]}

    def _download_and_unpack(self, url, asset, work):
        size, digest = int(asset.get("size") or 0), str(asset.get("digest") or "")
        path = os.path.join(work, asset["name"])
        sha = hashlib.sha256()
        got = 0
        with _get(url, 30) as resp, open(path, "wb") as out:
            while True:
                chunk = resp.read(1 << 16)
                if not chunk:
                    break
                got += len(chunk)
                if size and got > size:
                    raise UpdateError(i18n.L("The download is bigger than GitHub says it is: not installing it.",
                                                 "ダウンロードが GitHub の示すサイズより大きいため、インストールしません。"))
                sha.update(chunk)
                out.write(chunk)
        if size and got != size:
            raise UpdateError(i18n.L("The download is incomplete: try again later.",
                                     "ダウンロードが途中で切れました。しばらくしてからもう一度お試しください。"))
        if digest.startswith("sha256:"):
            if sha.hexdigest() != digest.split(":", 1)[1].lower():
                raise UpdateError(i18n.L("The download doesn't match GitHub's checksum: not installing it.",
                                         "ダウンロードが GitHub のチェックサムと一致しないため、インストールしません。"))
        elif self.source == LATEST:
            raise UpdateError(i18n.L("GitHub lists no checksum for the download: not installing it.",
                                     "GitHub にチェックサムが載っていないため、インストールしません。"))
        unpacked = os.path.join(work, "new")
        root = os.path.realpath(unpacked)
        with zipfile.ZipFile(path) as z:
            for name in z.namelist():
                target = os.path.realpath(os.path.join(unpacked, name))
                if not (target == root or target.startswith(root + os.sep)):
                    raise UpdateError(i18n.L("The download holds a file outside its folder: not installing it.",
                                                 "ダウンロードにフォルダー外のファイルが含まれているため、インストールしません。"))
            z.extractall(unpacked)
        os.remove(path)
        for dirpath, _, files in os.walk(unpacked):
            if EXE in files and os.path.isdir(os.path.join(dirpath, "_internal")):
                return dirpath
        raise UpdateError(i18n.L("The download doesn't hold the editor: not installing it.",
                                 "ダウンロードにエディターが入っていないため、インストールしません。"))

    def _start_helper(self, staged, work):
        script = os.path.join(work, "update.ps1")
        with open(script, "w", encoding="utf-8-sig") as handle:
            handle.write(HELPER)
        os.makedirs(self.log_dir, exist_ok=True)
        args = ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", script,
                "-AppPid", str(os.getpid()), "-From", staged, "-To", app_dir(),
                "-Log", os.path.join(self.log_dir, "update.log"), "-Temp", work]
        # a console of its own, never shown (PowerShell needs one), in a group of its own; and out of this process's
        # job where Windows allows it, so the helper outlives the editor
        flags = 0x08000000 | 0x00000200                     # CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP
        print("Update: starting the helper")
        try:
            subprocess.Popen(args, creationflags=flags | 0x01000000, close_fds=True, cwd=os.path.dirname(work),     # CREATE_BREAKAWAY_FROM_JOB
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            subprocess.Popen(args, creationflags=flags, close_fds=True, cwd=os.path.dirname(work),
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class UpdateError(Exception):
    pass
