"""The window builds, reads back what was saved, and is navigable.

A window that throws on construction is the worst thing to hand someone: they
open the program and nothing happens, with the traceback going nowhere because
`.pyw` has no console. So this builds the real thing.

Run it safely on an isolated desktop, where its window cannot reach the
foreground and a screen reader cannot be dragged into it:

    python tests/_gui_runner.py tests/test_window_builds.py
"""

import os
import sys
import tempfile

os.environ.setdefault("TELEARCHIVER_HOME",
                      tempfile.mkdtemp(prefix="ta-build-"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

_fails = []


def check(label, cond):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        _fails.append(label)


# Building a top-level window takes the foreground on Windows even unshown,
# and a screen reader follows focus rather than visibility.
if os.environ.get("TA_GUI_TESTS", "").strip() not in ("1", "true", "yes"):
    print("SKIP -- builds a real window, which takes the foreground on the "
          "live desktop, and a screen reader follows focus. Run it with:")
    print("    python tests/_gui_runner.py " + __file__)
    sys.exit(0)

try:
    import wx
except Exception as e:                                    # pragma: no cover
    print("SKIP wxPython unavailable (%s)" % e)
    sys.exit(0)

import settings as settings_mod  # noqa: E402
import ta_paths  # noqa: E402

app = wx.App()

settings_mod.save({"archive_dir": tempfile.mkdtemp(prefix="ta-arc-"),
                   "pause_between_messages": 0.25,
                   "pause_between_media": 1.5,
                   "download_media": False,
                   "max_media_mb": 50,
                   # The old typed lists, from before the window listed
                   # conversations: they must carry over as unticked lines.
                   "only_chats": [],
                   "skip_chats": ["Noisy Channel"]})
settings_mod.save_credentials("12345", "abc123hash")

# A list of conversations as the Load button (or a run) leaves it: two with
# the same name, and a deleted account.
import conversations as conv_list  # noqa: E402
conv_list.save_list([
    conv_list.row("111", "Someone", "User"),
    conv_list.row("-222", "A Group", "Group"),
    conv_list.row("-1003", "Noisy Channel", "Channel"),
    conv_list.row("444", "Deleted Account", "User"),
    conv_list.row("555", "Deleted Account", "User"),
])

import settings_window as sw  # noqa: E402

frame = sw.SettingsFrame()
check("the window builds at all", frame is not None)

panel = frame.GetChildren()[0]
focusable = [c for c in panel.GetChildren() if c.CanAcceptFocusFromKeyboard()]
check("there is a tab order to move through", len(focusable) >= 10)

# --- stored values actually appear ---------------------------------------
check("the api id is shown", frame.id_field.GetValue() == "12345")
check("the api hash is shown", frame.hash_field.GetValue() == "abc123hash")
check("the pause is shown", frame.pause_field.GetValue() == "0.25")
check("the download switch is shown off", frame.media_box.GetValue() is False)
check("the size cap is shown", frame.cap_field.GetValue() == "50")
lines = [frame.conv_list.GetString(i) for i in range(frame.conv_list.GetCount())]
check("each conversation reads as its name and what it is",
      lines[:3] == ["Someone, person", "A Group, group", "Noisy Channel, channel"])
check("two with the same name get their ids, so they can be told apart",
      lines[3:] == ["Deleted Account, person, id 444",
                    "Deleted Account, person, id 555"])
ticks = [frame.conv_list.IsChecked(i) for i in range(len(lines))]
check("the old Skip list carried over as an unticked line",
      ticks == [True, True, False, True, True])
check("the list is in the tab order, with Load right after it",
      frame.conv_list in focusable and frame.load_btn in focusable
      and focusable.index(frame.load_btn) == focusable.index(frame.conv_list) + 1)
check("the hint says how many are left out, and that new ones are archived",
      "1 left out" in frame.conv_hint.GetValue()
      and "new since" in frame.conv_hint.GetValue())

# Untick a deleted account, as a person would (Space sends the event).
frame.conv_list.Check(3, False)
evt = wx.CommandEvent(wx.wxEVT_CHECKLISTBOX, frame.conv_list.GetId())
evt.SetInt(3)
frame._on_conv_tick(evt)
check("the archive folder is filled in, never blank",
      frame.dir_field.GetValue().strip() != "")

# --- the window says where the sign-in lives -----------------------------
# The single most important fact about this program, so it is on screen
# rather than only in a README nobody opens.
hint_text = " ".join(c.GetValue() for c in panel.GetChildren()
                     if isinstance(c, wx.TextCtrl)
                     and (c.GetWindowStyle() & wx.TE_READONLY))
check("the window says where the sign-in is kept",
      str(ta_paths.session_dir()) in hint_text)
check("...and that it is not beside the archive",
      "beside the archive" in hint_text.lower())

# --- every hint is reachable and named -----------------------------------
hints = [c for c in panel.GetChildren()
         if isinstance(c, wx.TextCtrl) and (c.GetWindowStyle() & wx.TE_READONLY)
         and c is not frame.status]
check("hints exist as read-only text, not StaticText", len(hints) >= 6)
unnamed = [h for h in hints if not h.GetName() or h.GetName() == "text"]
check("every hint has its own accessible name: %r"
      % ([h.GetValue()[:25] for h in unnamed],), not unnamed)

# --- accelerators ---------------------------------------------------------
labels = [c.GetLabel() for c in panel.GetChildren()
          if isinstance(c, (wx.StaticText, wx.Button, wx.CheckBox))]
with_accel = [l for l in labels if "&" in l]
check("labels and buttons carry Alt accelerators", len(with_accel) >= 10)
keys = [l.split("&", 1)[1][:1].lower() for l in with_accel]
dupes = sorted({k for k in keys if keys.count(k) > 1})
check("no two accelerators collide: %r" % (dupes,), not dupes)

# --- saving round-trips ---------------------------------------------------
frame.pause_field.SetValue("nonsense")
frame.cap_field.SetValue("-5")
frame._on_save(None)
saved = settings_mod.load()
check("a pause that is not a number falls back rather than breaking",
      saved["pause_between_messages"] == settings_mod.DEFAULTS[
          "pause_between_messages"])
check("a negative size cap becomes no cap", saved["max_media_mb"] == 0)
check("left-out conversations are saved by id, deleted accounts included",
      saved["skip_ids"] == ["-1003", "444"])
check("...and the old typed lists are gone once they've carried over",
      saved["only_chats"] == [] and saved["skip_chats"] == [])
check("...and the boxes are rewritten to what was actually stored",
      frame.pause_field.GetValue() == str(saved["pause_between_messages"]))
check("the status says where the archive goes",
      str(settings_mod.archive_dir(saved)) in frame.status.GetValue())
check("...and where the sign-in goes, which is the point",
      str(ta_paths.session_dir()) in frame.status.GetValue())

# --- the credentials never land in settings.json -------------------------
raw = ta_paths.config_file().read_text(encoding="utf-8")
check("the api hash is not in settings.json", "abc123hash" not in raw)
check("...nor the api id", '"12345"' not in raw)

# --- starting with no credentials explains rather than crashing ----------
settings_mod.save_credentials("", "")
frame.id_field.SetValue("")
frame.hash_field.SetValue("")
frame._on_start(None)
check("starting with no credentials explains itself",
      "my.telegram.org" in frame.status.GetValue())
check("...and no run was started", frame._run is None)
check("...and the button still offers to start",
      "start" in frame.start_btn.GetLabel().lower())

# --- the pace is described in something a person can decide with ---------
check("no pause is described as fastest and riskiest",
      "fast" in sw.describe_pace({"pause_between_messages": 0}).lower())
check("a small pause is described in seconds per thousand",
      "seconds" in sw.describe_pace({"pause_between_messages": 0.05}))
check("a large one is described in minutes",
      "minutes" in sw.describe_pace({"pause_between_messages": 1.0}))

# --- Download files that links point to: off to start, and saved ------------
check("Download files that links point to starts unticked",
      frame.linked_box.GetValue() is False)
check("...and is in the tab order, with its hint", frame.linked_box in focusable)
frame.linked_box.SetValue(True)
frame._on_save(None)
check("...and ticking it is saved", settings_mod.load()["download_linked_files"] is True)

# --- the Status box keeps what was said, newest first ---------------------
frame._say("first line", speak=False)
frame._say("second line", speak=False)
st = frame.status.GetValue().split(chr(10))
check("the Status box keeps earlier lines, newest at the top",
      st[0].endswith("second line") and st[1].endswith("first line"))
check("...each with its time", st[0][:2].isdigit() and st[0][2] == ":")
check("...and the cursor starts on the newest", frame.status.GetInsertionPoint() == 0)
for i in range(600):
    frame._add_status_line("line %d" % i)
check("...keeping the last 500, so it can't grow for ever",
      len(frame.status.GetValue().split(chr(10))) == 500)

frame.Destroy()

if _fails:
    print("\nFAILED %d: %s" % (len(_fails), ", ".join(_fails)))
    sys.exit(1)
print("\ntest_window_builds: all checks passed")
sys.exit(0)
