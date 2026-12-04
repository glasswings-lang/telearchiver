"""Only these conversations, and Skip these (4 Dec 2026).

Nothing tested either list, and the skip list was silently ignored whenever
the only list had anything in it. Now both apply: "only" narrows, "skip" takes
out of what's left. Pinned two ways: the rule itself, and a whole archive
pass over a fake Telegram with several conversations, checking which ones
actually get a folder on disk.

Nothing here touches a real account.

Run:  python tests/test_choosing_conversations.py
"""

import asyncio
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("TELEARCHIVER_HOME",
                      tempfile.mkdtemp(prefix="ta-choose-"))

from telethon.tl.types import Channel, User  # noqa: E402

import fetcher  # noqa: E402
import settings as settings_mod  # noqa: E402

_fails = []


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        if detail:
            print("     " + str(detail))
        _fails.append(label)


w = settings_mod.wanted
check("with both empty, everything is saved", w("Anyone", {}))
check("skip leaves a match out", not w("Noisy Channel", {"skip_chats": ["noisy"]}))
check("...and keeps the rest", w("Family", {"skip_chats": ["noisy"]}))
check("only keeps a match", w("Family", {"only_chats": ["family"]}))
check("...and leaves the rest out", not w("Work", {"only_chats": ["family"]}))
check("both apply: only Family, skip Family old",
      w("Family", {"only_chats": ["Family"], "skip_chats": ["Family old"]})
      and not w("Family old", {"only_chats": ["Family"],
                               "skip_chats": ["Family old"]}))
check("capitals don't matter", not w("NOISY channel", {"skip_chats": ["Noisy"]}))
check("a blank line in a list matches nothing",
      w("Anyone", {"skip_chats": ["", "  "]})
      and w("Anyone", {"only_chats": ["", " "]}))


class Msg:
    def __init__(self, mid):
        self.id = mid
        self.text = "hello"
        self.date = None
        self.sender_id = 7
        self.media = None
        self.sticker = None
        self.document = None
        self.reply_to = None
        self.edit_date = None

    async def get_sender(self):
        return None


def chat(i, title):
    if i % 2:
        return User(id=i, first_name=title)
    return Channel(id=i, title=title, photo=None, date=None)


TITLES = ["Family", "Family old", "Work", "Noisy Channel"]


class FakeClient:
    async def get_dialogs(self):
        out = []
        for i, t in enumerate(TITLES, 1):
            class D:
                entity = chat(i, t)
            out.append(D())
        return out

    def iter_messages(self, entity, min_id=0, reverse=True):
        async def gen():
            for m in (Msg(1), Msg(2)):
                if m.id > min_id:
                    yield m
        return gen()


def run_pass(only, skip):
    root = tempfile.mkdtemp(prefix="ta-choose-run-")
    os.environ["TELEARCHIVER_HOME"] = tempfile.mkdtemp(prefix="ta-choose-home-")
    run = fetcher.Run({"archive_dir": root, "only_chats": only,
                       "skip_chats": skip, "pause_between_messages": 0,
                       "pause_between_media": 0, "pause_between_chats": 0,
                       "download_media": False, "write_text": False},
                      on_status=lambda t: None,
                      nap=lambda s: asyncio.sleep(0))
    asyncio.run(run.go(FakeClient()))
    return sorted(p.name.split("_")[0] for p in Path(root).iterdir()
                  if (p / "messages.jsonl").exists())


import conversations as conv_list  # noqa: E402


def run_ids(skip_ids, only=(), skip=()):
    root = tempfile.mkdtemp(prefix="ta-choose-run-")
    os.environ["TELEARCHIVER_HOME"] = tempfile.mkdtemp(prefix="ta-choose-home-")
    run = fetcher.Run({"archive_dir": root, "skip_ids": list(skip_ids),
                       "only_chats": list(only), "skip_chats": list(skip),
                       "pause_between_messages": 0, "pause_between_media": 0,
                       "pause_between_chats": 0, "download_media": False,
                       "write_text": False},
                      on_status=lambda t: None, nap=lambda s: asyncio.sleep(0))
    asyncio.run(run.go(FakeClient()))
    got = sorted(p.name.split("_")[0] for p in Path(root).iterdir()
                 if (p / "messages.jsonl").exists())
    return got, conv_list.load_list()


import telegram_api as tg  # noqa: E402
keys = {t: tg.peer_key(chat(i, t)) for i, t in enumerate(TITLES, 1)}
got, listed = run_ids([keys["Family old"], keys["Noisy Channel"]])
check("a real pass leaves out what was unticked, by id",
      got == ["Family", "Work"], got)
check("...and refreshes the list the window shows",
      [r["title"] for r in listed] == TITLES, listed)
got, _ = run_ids([])
check("nothing unticked: everything, new conversations included",
      got == sorted(TITLES), got)
check("the old typed lists are still honoured until they carry over",
      run_ids([], skip=["noisy"])[0] == ["Family", "Family old", "Work"])
check("carry-over turns typed lists into ids over the known list",
      conv_list.carry_over([conv_list.row(keys[t], t, "User") for t in TITLES],
                           {"only_chats": ["family"], "skip_chats": ["old"]})
      == sorted([keys["Family old"], keys["Work"], keys["Noisy Channel"]]))

got = run_pass([], ["noisy"])
check("a real pass skips what Skip names", got == ["Family", "Family old", "Work"], got)
got = run_pass(["family"], [])
check("a real pass keeps only what Only names", got == ["Family", "Family old"], got)
got = run_pass(["family"], ["family old"])
check("a real pass with both: Family, not Family old", got == ["Family"], got)

print()
if _fails:
    print("FAILED %d: %s" % (len(_fails), ", ".join(_fails)))
    sys.exit(1)
print("test_choosing_conversations: all checks passed")
