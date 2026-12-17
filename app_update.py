"""Checks GitHub for a newer release of this app and installs it.

The app cannot overwrite itself while it is running, so installing happens in
three steps:

1. Ask the GitHub releases API for the latest tag and compare it to
   APP_VERSION. Anything that fails here (no network, rate limit, odd JSON) is
   swallowed: an update check must never get in the way of using the app.
2. Download that platform's asset and unpack it into a staging folder. This
   runs in the background right after the check, so by the time the user
   notices the "update ready" button the bytes are already on disk. The check
   runs at startup and again whenever the user clicks "Check for updates".
3. On the user's go-ahead, write a tiny helper script, hand it the app's PID,
   and exit. The helper waits for this process to die, swaps the new app over
   the old one, and relaunches it.

Only frozen release builds update themselves. Running from source updates
through git, and a dev build must not be replaced by a release build.
"""

import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import zipfile
from urllib.request import Request

from net import urlopen

from version import APP_VERSION

REPO = "happylife10201020/youtube-guitar-tab-parser"
LATEST_RELEASE_URL = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES_PAGE_URL = f"https://github.com/{REPO}/releases/latest"

# Which release asset belongs to this platform. The CI names them
# GuitarTabParser-mac-v1.6.0.zip / GuitarTabParser-win64-v1.6.0.zip.
# Windows must not go back to "-windows-": releases up to 1.5.2 look for that
# name, and would take the bare exe out of a folder zip as their new version.
ASSET_MARKER = {"darwin": "-mac-", "win32": "-win64-"}

USER_AGENT = f"GuitarTabParser/{APP_VERSION}"
CHECK_TIMEOUT = 15
DOWNLOAD_TIMEOUT = 120


def version_key(version):
    """Sortable key for 'v1.2.10' / '1.2.10'. Unparseable sorts lowest."""
    return tuple(int(n) for n in re.findall(r"\d+", version or "")) or (0,)


def is_newer(candidate, current=APP_VERSION):
    return version_key(candidate) > version_key(current)


def onedir_app_folder(exe):
    """The app's own folder holding `exe`, or None when there is not one.

    A PyInstaller --onedir app is a folder named after the exe with an
    _internal beside it. Nothing else may be claimed as the app's own
    folder: code that replaces the app, or writes next to it, would
    otherwise act on whatever folder the exe happened to land in -- the
    Desktop, if someone unzipped it loose there.
    """
    folder = os.path.dirname(os.path.abspath(exe))
    name = os.path.splitext(os.path.basename(exe))[0]
    if (os.path.basename(folder).lower() == name.lower()
            and os.path.isdir(os.path.join(folder, "_internal"))):
        return folder
    return None


def installed_app_path():
    """The folder a new version has to replace, or None when running from
    source or from a layout we must not touch.

    Both platforms ship a folder (PyInstaller --onedir): on macOS the
    GuitarTabParser.app bundle around sys.executable, on Windows the
    GuitarTabParser folder holding the exe and PyInstaller's _internal.

    Windows has no bundle marker, so the folder is claimed only when it is
    named after the app and holds _internal. Someone who unzipped the app
    loose into their Desktop would otherwise have the Desktop itself taken
    for the app -- and replaced. There this returns None, and the app offers
    a download link instead of updating itself.
    """
    if not getattr(sys, "frozen", False):
        return None
    exe = os.path.abspath(sys.executable)
    if sys.platform == "darwin":
        parts = exe.split(os.sep)
        for i, part in enumerate(parts):
            if part.endswith(".app"):
                return os.sep.join(parts[:i + 1])
        return None
    return onedir_app_folder(exe)


def can_self_update():
    """True when this build can replace itself in place.

    Needs a frozen build and write access to the install location *and* its
    parent (the swap deletes and recreates the bundle, which is a write to the
    parent folder). An app in /Applications usually qualifies for an admin
    user; one inside a read-only mount or App Translocation copy does not.
    """
    target = installed_app_path()
    if not target or not os.path.exists(target):
        return False
    if "/AppTranslocation/" in target:
        return False
    return os.access(os.path.dirname(target), os.W_OK) and os.access(target, os.W_OK)


def fetch_latest(timeout=CHECK_TIMEOUT):
    """{'version', 'url', 'name'} for the newest release, or None.

    Returns None rather than raising: a failed check is not an app error.
    """
    marker = ASSET_MARKER.get(sys.platform)
    if not marker:
        return None
    try:
        request = Request(LATEST_RELEASE_URL, headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/vnd.github+json",
        })
        with urlopen(request, timeout=timeout) as response:
            release = json.load(response)
        version = (release.get("tag_name") or "").lstrip("v")
        if not version:
            return None
        for asset in release.get("assets", []):
            name = asset.get("name", "")
            if marker in name and name.endswith(".zip"):
                return {"version": version,
                        "url": asset["browser_download_url"],
                        "name": name}
        if not is_newer(version):
            # Nothing to download, so a missing asset is not a failed check.
            return {"version": version, "url": None, "name": None}
    except Exception:
        return None
    return None


def _download(url, dest_path, on_progress=None, timeout=DOWNLOAD_TIMEOUT):
    request = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(request, timeout=timeout) as response:
        total = int(response.headers.get("Content-Length") or 0)
        done = 0
        last_pct = -1
        with open(dest_path, "wb") as out:
            while True:
                chunk = response.read(256 * 1024)
                if not chunk:
                    break
                out.write(chunk)
                done += len(chunk)
                if total and on_progress:
                    pct = int(done * 100 / total)
                    if pct > last_pct:
                        last_pct = pct
                        on_progress(pct)
    return dest_path


def stage_update(release, on_progress=None, log=print):
    """Downloads and unpacks `release`; returns the new app's path on disk.

    The staging folder is deliberately left behind: the helper script that runs
    after this process exits still needs it.
    """
    staging = tempfile.mkdtemp(prefix="gtp_update_")
    archive = os.path.join(staging, release["name"])
    log(f"Downloading version {release['version']}...")
    _download(release["url"], archive, on_progress=on_progress)

    unpacked = os.path.join(staging, "unpacked")
    os.makedirs(unpacked, exist_ok=True)
    if sys.platform == "darwin" and shutil.which("ditto"):
        # ditto keeps bundle metadata and symlinks that zipfile flattens.
        subprocess.run(["ditto", "-x", "-k", archive, unpacked], check=True)
    else:
        with zipfile.ZipFile(archive) as zf:
            zf.extractall(unpacked)

    wanted = os.path.basename(installed_app_path() or "")
    for root, dirs, files in os.walk(unpacked):
        for entry in list(dirs) + list(files):
            if entry == wanted:
                return os.path.join(root, entry)
        if sys.platform == "darwin":
            for entry in dirs:
                if entry.endswith(".app"):
                    return os.path.join(root, entry)
        else:
            for entry in dirs:
                if os.path.isdir(os.path.join(root, entry, "_internal")):
                    return os.path.join(root, entry)
    raise RuntimeError("The downloaded update did not contain the app.")


_MAC_HELPER = """#!/bin/sh
# Waits for the running app to exit, swaps in the new one, relaunches it.
PID="$1"; TARGET="$2"; NEW="$3"; STAGING="$4"
i=0
while kill -0 "$PID" 2>/dev/null && [ $i -lt 150 ]; do sleep 0.2; i=$((i+1)); done
BACKUP="${TARGET}.old-$$"
mv "$TARGET" "$BACKUP" || exit 1
if ditto "$NEW" "$TARGET"; then
    xattr -cr "$TARGET" 2>/dev/null
    rm -rf "$BACKUP"
else
    rm -rf "$TARGET"
    mv "$BACKUP" "$TARGET"   # put the working app back
fi
open "$TARGET"
rm -rf "$STAGING"
"""

_WIN_HELPER = r"""@echo off
rem Waits for the running app to exit, swaps in the new one, relaunches it.
rem Only the exe and _internal are replaced. Anything else in the app folder
rem may be the user's (saved PDFs, say) and is never touched.
set "PID=%~1"
set "TARGET=%~2"
set "NEW=%~3"
set "STAGING=%~4"
set "EXE=%~5"
set "SYS=%SystemRoot%\System32"
set /a tries=0
:wait
"%SYS%\tasklist.exe" /FI "PID eq %PID%" 2>nul | "%SYS%\find.exe" "%PID%" >nul
if errorlevel 1 goto swap
set /a tries+=1
if %tries% GEQ 60 goto swap
"%SYS%\PING.EXE" -n 2 127.0.0.1 >nul
goto wait
:swap
del /q "%TARGET%\%EXE%.old" >nul 2>&1
if exist "%TARGET%\_internal.old" rmdir /s /q "%TARGET%\_internal.old"
move "%TARGET%\%EXE%" "%TARGET%\%EXE%.old" >nul 2>&1
if errorlevel 1 goto launch
move "%TARGET%\_internal" "%TARGET%\_internal.old" >nul 2>&1
if errorlevel 1 goto restore_exe
"%SYS%\xcopy.exe" /e /i /y /q "%NEW%\_internal" "%TARGET%\_internal" >nul
if errorlevel 1 goto restore_all
copy /y "%NEW%\%EXE%" "%TARGET%\%EXE%" >nul
if errorlevel 1 goto restore_all
del /q "%TARGET%\%EXE%.old" >nul 2>&1
rmdir /s /q "%TARGET%\_internal.old" >nul 2>&1
goto launch
:restore_all
if exist "%TARGET%\_internal" rmdir /s /q "%TARGET%\_internal"
move "%TARGET%\_internal.old" "%TARGET%\_internal" >nul 2>&1
:restore_exe
move /y "%TARGET%\%EXE%.old" "%TARGET%\%EXE%" >nul 2>&1
:launch
set PYINSTALLER_RESET_ENVIRONMENT=1
start "" "%TARGET%\%EXE%"
rmdir /s /q "%STAGING%" >nul 2>&1
"""


def apply_update(new_app_path, log=print):
    """Spawns the swap helper and returns; the caller should exit right after.

    The helper outlives this process on purpose -- it cannot replace the app
    until the app is gone.
    """
    target = installed_app_path()
    if not target:
        raise RuntimeError("This build cannot update itself.")
    staging = os.path.dirname(os.path.dirname(os.path.abspath(new_app_path)))

    if sys.platform == "win32":
        helper = os.path.join(staging, "apply_update.bat")
        with open(helper, "w", encoding="utf-8") as handle:
            handle.write(_WIN_HELPER)
        # "call" first: cmd /c strips the outer quotes off a command line that
        # starts with a quoted path, which a temp folder with a space gives.
        command = ["cmd", "/c", "call", helper, str(os.getpid()), target,
                   new_app_path, staging, os.path.basename(sys.executable)]
        # CREATE_NO_WINDOW alone. With DETACHED_PROCESS added, cmd has no
        # console and the script dies before it swaps anything.
        subprocess.Popen(command, close_fds=True, cwd=tempfile.gettempdir(),
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    else:
        helper = os.path.join(staging, "apply_update.sh")
        with open(helper, "w", encoding="utf-8") as handle:
            handle.write(_MAC_HELPER)
        os.chmod(helper, os.stat(helper).st_mode | stat.S_IXUSR)
        command = ["/bin/sh", helper, str(os.getpid()), target, new_app_path, staging]
        subprocess.Popen(command, close_fds=True, start_new_session=True)
    log("Restarting to finish the update...")


# One check at a time: the startup check and a click on "Check for updates"
# must not download the same release twice.
_check_lock = threading.Lock()


def check_for_update(on_status, on_ready, log=print, allow_install=True):
    """Checks GitHub for a newer release off the UI thread, reporting each step.

    ``on_status(kind, message)`` is called with kind "checking", "uptodate",
    "available" (newer, but this copy cannot replace itself), "downloading",
    "error" or "busy" (another check is running). ``on_ready(version,
    new_app_path)`` runs once a downloaded update is ready to install. Both are
    called from a worker thread. Returns False if a check was already running.
    """
    if not _check_lock.acquire(blocking=False):
        on_status("busy", "Already checking for updates...")
        return False
    install = allow_install and can_self_update()

    def work():
        try:
            on_status("checking", "Checking for updates...")
            release = fetch_latest()
            if not release:
                log("Update check failed: could not read the latest release.")
                on_status("error", "Could not check for updates. Try again later.")
                return
            version = release["version"]
            if not is_newer(version):
                log(f"Up to date (v{APP_VERSION}).")
                on_status("uptodate", f"Up to date (v{APP_VERSION}).")
                return
            log(f"Version {version} is available.")
            if not install:
                on_status("available", f"Version {version} is available.")
                return
            on_status("downloading", f"Downloading version {version}...")
            new_app = stage_update(
                release, log=log,
                on_progress=lambda pct: on_status(
                    "downloading", f"Downloading version {version}... {pct}%"))
            log(f"Version {version} is ready to install.")
            on_ready(version, new_app)
        except Exception as exc:
            log(f"Update failed: {exc}")
            on_status("error", "Could not download the update. Try again later.")
        finally:
            _check_lock.release()

    threading.Thread(target=work, daemon=True).start()
    return True


def start_background_check(on_ready, log=print, enabled=True, on_status=None):
    """The automatic check at startup: only for copies that can update themselves."""
    if not enabled or not can_self_update():
        return
    check_for_update(on_status or (lambda kind, message: None), on_ready, log=log)
