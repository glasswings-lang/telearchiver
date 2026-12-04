"""Saying things out loud, because a status box nobody is looking at is silent.

This module exists because of one bug, and the bug is worth writing down.

Pressing Test connection did this: the button disabled itself while the
request ran, a screen reader announced the focused control's new state --
"unavailable" -- and the actual answer went into a status box further down the
window that nothing pointed at. The request had *succeeded*. The only word
spoken was "unavailable", which reads as a broken connection and is in fact
the button describing itself.

Two things had to change. The buttons no longer disable themselves while
working, so nothing spurious is announced. And every line that reaches the
status box is spoken here, so the answer arrives without having to be hunted
for.

How it works: a running NVDA can be asked to say something through NV Access's
controller client DLL. The DLL is carried in `vendor/nvda/` rather than looked
for in an install directory -- on the machine this was written for, NVDA is
running and none of the usual install paths exist, so searching for it would
mean silence on exactly the machine that needs speech. See that folder's
README for the licence and the replacement mechanism.

Everything here is best-effort and never raises. Speech failing must not take
a window down with it: the program is still usable read-by-navigation, and a
traceback from a `.pyw` goes nowhere.
"""

import ctypes
import os
import sys

_ENV_OVERRIDE = "TELEARCHIVER_NVDA_DLL"

_dll = None
_detail = "not loaded yet"


def _running_a_test():
    """True during a test run. Same argv check, and the same reasoning, as
    ta_paths: a rule each test has to remember is the rule that gets
    forgotten -- and here forgetting means a suite that talks over whatever
    the person is actually reading."""
    # Only a test file's own name counts, never the folder it was run from
    # (4 Dec 2026): "test" anywhere in the command line caught folders like
    # "telearchiver-latest" or "Contest", and the program then kept a real
    # person's settings and sign-in in a throwaway folder deleted on close,
    # and said nothing aloud. The built program is never a test.
    if getattr(sys, "frozen", False):
        return False
    names = [os.path.basename(str(a)).lower() for a in sys.argv[:2]]
    return any(n.startswith("test_") or n in ("run_all.py", "_gui_runner.py")
               or "pytest" in n for n in names)


def _candidate_paths():
    """Where to look for the controller client, in order of preference.

    The environment override comes FIRST, so a replacement build always wins
    over the carried copy -- that is the LGPL 2.1 6(b) mechanism, and an
    override that could lose to the bundled file would not be one.
    """
    name = ("nvdaControllerClient64.dll"
            if ctypes.sizeof(ctypes.c_void_p) == 8
            else "nvdaControllerClient32.dll")
    here = os.path.dirname(os.path.abspath(__file__))
    paths = []
    override = (os.environ.get(_ENV_OVERRIDE) or "").strip()
    if override:
        paths.append(override)
    paths.append(os.path.join(here, "vendor", "nvda", name))
    paths.extend([
        os.path.join(r"C:\Program Files (x86)\NVDA", name),
        os.path.join(r"C:\Program Files\NVDA", name),
    ])
    appdata = os.environ.get("APPDATA")
    if appdata:
        paths.append(os.path.join(appdata, "NVDA", name))
    return paths


def _load():
    global _dll, _detail
    if _dll is not None:
        return _dll
    tried = []
    for path in _candidate_paths():
        if not os.path.exists(path):
            tried.append(path)
            continue
        try:
            _dll = ctypes.windll.LoadLibrary(path)
            _detail = "loaded from " + path
            return _dll
        except Exception as e:
            tried.append("%s (%s)" % (path, e))
    _detail = "no controller client found. Tried: " + "; ".join(tried)
    return None


def speak(text):
    """Ask a running NVDA to say this. Silent if there isn't one, and during
    tests. Never raises."""
    if not text or _running_a_test():
        return False
    dll = _load()
    if dll is None:
        return False
    try:
        # Returns 0 on success. Anything else means NVDA is not running, which
        # is not an error here -- it is somebody using the program by sight.
        return dll.nvdaController_speakText(str(text)) == 0
    except Exception:
        return False


def status():
    """(working, explanation) — for saying in words why nothing is being said.

    A silent accessibility feature is indistinguishable from a broken one, so
    there has to be a way to ask.
    """
    dll = _load()
    if dll is None:
        return False, _detail
    try:
        alive = dll.nvdaController_testIfRunning() == 0
    except Exception as e:
        return False, "%s, but could not ask whether NVDA is running (%s)" % (
            _detail, e)
    if not alive:
        return False, _detail + ", but NVDA does not appear to be running"
    return True, _detail + ", and NVDA is running"
