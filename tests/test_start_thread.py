"""Start archiving, on the thread the window uses (4 Dec 2026).

The window ran the archive on a worker thread and made the Telegram client
there, outside any event loop. Telethon 1.38 on Python 3.12 refuses that at
once ("There is no current event loop in thread"), the window has no console,
and the run died silently: the archive folder was there and nothing went
into it. Pinned, with the REAL TelegramClient (only its network calls are
stood in for), on a real worker thread:

  * the client is made and used without that error;
  * the run is reached, and its summary is said;
  * the client is disconnected, in the same loop;
  * any failure is said out loud and the Start button comes back.

Nothing here touches a real account or the network.

Run:  python tests/test_start_thread.py
"""

import os
import sys
import tempfile
import threading

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("TELEARCHIVER_HOME",
                      tempfile.mkdtemp(prefix="ta-start-"))

import telethon  # noqa: E402

import settings as settings_mod  # noqa: E402
import settings_window  # noqa: E402  (imports wx; builds no window here)

_fails = []


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        if detail:
            print("     " + str(detail))
        _fails.append(label)


events = []


class OfflineClient(telethon.TelegramClient):
    """The real client, with its network calls stood in for."""

    async def connect(self):
        events.append("connect")

    async def is_user_authorized(self):
        return True

    async def disconnect(self):
        events.append("disconnect")
        # The real disconnect closes the sign-in file; so must this, or the
        # next run finds it locked.
        self.session.close()


class FakeRun:
    def __init__(self, fail=False):
        self.fail = fail

    async def go(self, client):
        events.append("run")
        if self.fail:
            raise RuntimeError("the network went away")
        return "Done. 3 messages saved across 1 conversation, and 0 files."


class Stub:
    """Just what _work needs from the window (defined after the import)."""

    def __init__(self, run):
        self._run = run
        self.said = []
        self.finished = False

    def _say(self, text, speak=True):
        self.said.append(text)

    def _finished(self):
        self.finished = True

    async def _sign_in(self, client):
        return False

    # The real connecting code, which Start and Load share.
    _with_client = settings_window.SettingsFrame._with_client


settings_mod.save_credentials("12345", "0123456789abcdef0123456789abcdef")
telethon.TelegramClient = OfflineClient


def run_on_thread(stub):
    t = threading.Thread(target=settings_window.SettingsFrame._work,
                         args=(stub,))
    t.start()
    t.join(30)
    return not t.is_alive()


stub = Stub(FakeRun())
check("the run finishes on a worker thread", run_on_thread(stub))
check("the client is made without the event-loop error",
      not any("event loop" in s for s in stub.said), stub.said)
check("it connects, runs and disconnects, in that order",
      events == ["connect", "run", "disconnect"], events)
check("the summary is said", any(s.startswith("Done. 3 messages") for s in stub.said),
      stub.said)
check("the Start button comes back", stub.finished)

events.clear()
stub = Stub(FakeRun(fail=True))
run_on_thread(stub)
check("a failure is said out loud",
      any("Stopped: the network went away" in s for s in stub.said), stub.said)
check("...still disconnects", events[-1:] == ["disconnect"], events)
check("...and the Start button still comes back", stub.finished)

# --- Load my conversations runs the same way, on its own thread ----------
import conversations as conv_list  # noqa: E402
from telethon.tl.types import Channel, User  # noqa: E402


class ListingClient(OfflineClient):
    async def get_dialogs(self):
        class A:
            entity = User(id=444, first_name="Deleted Account")

        class B:
            entity = Channel(id=1003, title="Noisy Channel", photo=None,
                             date=None, broadcast=True)
        return [A(), B()]


telethon.TelegramClient = ListingClient
filled = []
stub = Stub(FakeRun())
stub._fill_conversations = filled.append
settings_window.wx.CallAfter = lambda fn, *a: fn(*a)   # no event loop here
t = threading.Thread(target=settings_window.SettingsFrame._list_work,
                     args=(stub,))
t.start()
t.join(30)
check("Load fetches the conversations on a worker thread",
      filled and [r["title"] for r in filled[0]]
      == ["Deleted Account", "Noisy Channel"], filled)
check("...keyed by unique id, with what each one is",
      filled and [(r["key"], r["kind"]) for r in filled[0]]
      == [("444", "User"), ("-1000000001003", "Channel")], filled)
check("...kept on disk so the window shows it next time",
      [r["title"] for r in conv_list.load_list()]
      == ["Deleted Account", "Noisy Channel"])
check("...and says how many it found",
      any("Found 2 conversations" in s for s in stub.said), stub.said)
telethon.TelegramClient = OfflineClient

settings_mod.save_credentials("not-a-number", "x")
stub = Stub(FakeRun())
run_on_thread(stub)
check("a non-number API id is said plainly",
      any("has to be a number" in s for s in stub.said) and stub.finished,
      stub.said)

print()
if _fails:
    print("FAILED %d: %s" % (len(_fails), ", ".join(_fails)))
    sys.exit(1)
print("test_start_thread: all checks passed")
