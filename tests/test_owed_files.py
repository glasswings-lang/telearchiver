"""Files that didn't come are owed, not dropped (4 Dec 2026).

Its person: "I'd really appreciate it if things weren't just skipped without
me having a choice." Pinned over whole runs with a fake Telegram:

  * a file that fails is kept as owed; the next run tries it again first,
    and when it comes the record and the readable copy are updated;
  * a file whose message is gone from Telegram says so, instead of being
    retried for ever;
  * the summary says how many are still owed;
  * with "stop the run there" chosen, a file that stalls twice stops the
    run with everything before it saved, and the next run starts from that
    same file.

Run:  python tests/test_owed_files.py
"""

import asyncio
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("TELEARCHIVER_HOME", tempfile.mkdtemp(prefix="ta-owed-"))

from telethon.tl.types import User  # noqa: E402

import archive as archive_mod  # noqa: E402
import fetcher  # noqa: E402
import telegram_api as tg  # noqa: E402

_fails = []


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        if detail:
            print("     " + str(detail))
        _fails.append(label)


class Doc:
    def __init__(self):
        self.size = 1000
        self.mime_type = "image/jpeg"
        self.attributes = []


class Msg:
    def __init__(self, mid, with_file):
        self.id = mid
        self.text = "message %d" % mid
        self.date = None
        self.sender_id = 7
        self.media = object() if with_file else None
        self.document = Doc() if with_file else None
        self.photo = True if with_file else None
        self.sticker = self.video = self.voice = None
        self.reply_to = None
        self.edit_date = None

    async def get_sender(self):
        return None


ENTITY = User(id=7, first_name="Sam")


class Client:
    """Messages 1..5, files on 2 and 4. `fail` says which ids fail ('x') or
    stall ('s') on download, consumed one attempt at a time."""

    def __init__(self, fail=None, gone=()):
        self.msgs = [Msg(i, i in (2, 4)) for i in range(1, 6)]
        self.fail = {k: list(v) for k, v in (fail or {}).items()}
        self.gone = set(gone)

    def iter_messages(self, entity, min_id=0, reverse=True):
        async def gen():
            for m in self.msgs:
                if m.id > min_id:
                    yield m
        return gen()

    async def get_messages(self, entity, ids=None):
        return [None if i in self.gone else
                next((m for m in self.msgs if m.id == i), None) for i in ids]

    async def download_media(self, message, file=None, progress_callback=None):
        plan = self.fail.get(message.id) or []
        how = plan.pop(0) if plan else "ok"
        if how == "x":
            raise RuntimeError("connection reset")
        if how == "s":
            await asyncio.sleep(3600)
        Path(file + ".jpg").write_bytes(b"img")
        return file + ".jpg"


ROOT = tempfile.mkdtemp(prefix="ta-owed-arc-")


def run(client, values=None):
    said = []
    r = fetcher.Run(dict({"pause_between_messages": 0, "pause_between_media": 0,
                          "download_media": True, "write_text": True},
                         **(values or {})),
                    on_status=said.append, nap=lambda s: asyncio.sleep(0))
    r.stall_seconds = 0.3
    r.check_every = 0.05
    cp = archive_mod.Checkpoints(os.path.join(ROOT, "cp.json"))
    try:
        asyncio.run(r.one_conversation(client, ENTITY, cp, ROOT))
    except fetcher.HaltForDecision:
        pass
    conv = archive_mod.Conversation(ROOT, tg.entity_title(ENTITY),
                                    tg.entity_kind(ENTITY), tg.peer_key(ENTITY))
    return r, said, conv, cp


def media_of(conv, mid):
    return next(m for m in conv.read_all() if m["id"] == mid).get("media") or {}


# A file fails: kept as owed.
r, said, conv, cp = run(Client(fail={4: ["x"]}))
check("every message is saved even when a file fails",
      [m["id"] for m in conv.read_all()] == [1, 2, 3, 4, 5])
check("the failed file is kept as owed", media_of(conv, 4).get("owed") is True,
      media_of(conv, 4))
check("the summary says one file is still owed",
      "1 file didn't come this time; the next run tries it again"
      in r.summary(), r.summary())

# Next run: tried again first, and it comes.
r, said, conv, cp = run(Client())
check("the next run says it's trying owed files again",
      any("trying 1 file again" in s for s in said), said)
check("...and when it comes, the record says so",
      media_of(conv, 4).get("saved_as") == "msg_4.jpg"
      and not media_of(conv, 4).get("owed"), media_of(conv, 4))
check("...the readable copy too",
      "msg_4.jpg" in conv.text_path.read_text(encoding="utf-8"))
check("...and nothing is saved twice",
      [m["id"] for m in conv.read_all()] == [1, 2, 3, 4, 5])
check("...and nothing is owed any more", r.still_owed == 0)

# A message deleted from Telegram before its file came.
ROOT = tempfile.mkdtemp(prefix="ta-owed-arc-")
run(Client(fail={2: ["x"]}))
r, said, conv, cp = run(Client(gone={2}))
check("a file whose message is gone says so, and isn't owed any more",
      "gone from Telegram" in (media_of(conv, 2).get("not_saved") or "")
      and not media_of(conv, 2).get("owed"), media_of(conv, 2))

# Stop the run there, as chosen.
ROOT = tempfile.mkdtemp(prefix="ta-owed-arc-")
r, said, conv, cp = run(Client(fail={4: ["s", "s"]}), {"on_stall": "stop"})
check("with 'stop the run there', two stalls stop the run",
      r.halted and "as you chose" in r.halted, said)
check("...everything before that message is saved, and not that message",
      [m["id"] for m in conv.read_all()] == [1, 2, 3],
      [m["id"] for m in conv.read_all()])
r, said, conv, cp = run(Client(), {"on_stall": "stop"})
check("...and the next run starts from that same file, and gets it",
      [m["id"] for m in conv.read_all()] == [1, 2, 3, 4, 5]
      and media_of(conv, 4).get("saved_as") == "msg_4.jpg")

print()
if _fails:
    print("FAILED %d: %s" % (len(_fails), ", ".join(_fails)))
    sys.exit(1)
print("test_owed_files: all checks passed")
