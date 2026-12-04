"""Progress you can follow (4 Dec 2026).

A run went quiet for ages and nobody could tell whether it was working, and
the numbers it said were two different kinds ("9,200 saved so far", then
"after message 9,800", one a count and one Telegram's own message number).
Pinned with a fake Telegram:

  * every count is messages saved, said as such, with thousands separated;
  * a conversation starts by saying how many are already saved, not a
    Telegram message number;
  * after a quiet spell it says what it's doing right now: reading
    messages, or downloading a file with its kind and size.

Run:  python tests/test_progress.py
"""

import asyncio
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("TELEARCHIVER_HOME", tempfile.mkdtemp(prefix="ta-prog-"))

from telethon.tl.types import User  # noqa: E402

import archive as archive_mod  # noqa: E402
import fetcher  # noqa: E402

_fails = []


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        if detail:
            print("     " + str(detail))
        _fails.append(label)


class Doc:
    size = 40 * 1024 * 1024
    mime_type = "video/mp4"
    attributes = []


class Msg:
    def __init__(self, mid, video=False):
        self.id = mid
        self.text = "m%d" % mid
        self.date = None
        self.sender_id = 7
        self.media = object() if video else None
        self.document = Doc() if video else None
        self.video = True if video else None
        self.sticker = self.photo = self.voice = None
        self.reply_to = None
        self.edit_date = None

    async def get_sender(self):
        return None


class Client:
    def __init__(self, count, slow_at=None, video_at=None, wait=0.0):
        self.count = count
        self.slow_at = slow_at
        self.video_at = video_at
        self.wait = wait

    def iter_messages(self, entity, min_id=0, reverse=True):
        async def gen():
            for i in range(min_id + 1, self.count + 1):
                if i == self.slow_at:
                    await asyncio.sleep(self.wait)
                yield Msg(i, video=(i == self.video_at))
        return gen()

    async def get_dialogs(self):
        class D:
            entity = User(id=7, first_name="Sam")
        return [D()]

    async def download_media(self, message, file=None, progress_callback=None):
        await asyncio.sleep(self.wait)
        open(file + ".mp4", "wb").close()
        return file + ".mp4"


def run(client, root=None):
    said = []
    root = root or tempfile.mkdtemp(prefix="ta-prog-arc-")
    os.environ["TELEARCHIVER_HOME"] = tempfile.mkdtemp(prefix="ta-prog-home-")
    r = fetcher.Run({"archive_dir": root, "pause_between_messages": 0,
                     "pause_between_media": 0, "pause_between_chats": 0,
                     "download_media": True, "write_text": False},
                    on_status=said.append, nap=lambda s: asyncio.sleep(0))
    r.quiet_seconds = 0.3
    r.quiet_check = 0.05
    r.stall_seconds = 60
    asyncio.run(r.go(client))
    return said, root


said, root = run(Client(1200))
check("a new conversation says it's starting from the beginning",
      any("Sam, person: nothing saved yet" in s for s in said), said[:4])
check("counts are messages saved, with thousands separated",
      "Sam: 1,000 messages saved this run." in said, said)
check("no Telegram message numbers are said",
      not any("after message" in s for s in said), said)

said, _ = run(Client(1250), root)
check("the next run says how many are already saved, as a count",
      any("Sam, person: 1,200 messages already saved; looking for new ones."
          in s for s in said), said[:4])

said, _ = run(Client(5, slow_at=3, wait=0.8))
check("a quiet spell while reading says so",
      any(s == "Still on Sam: 2 messages so far this run, now reading the "
                "next message." for s in said), said)

said, _ = run(Client(5, video_at=3, wait=0.8))
check("a quiet spell while downloading says what, and how big",
      any("Still on Sam:" in s and "now downloading a video, 40 MB" in s
          for s in said), said)

print()
if _fails:
    print("FAILED %d: %s" % (len(_fails), ", ".join(_fails)))
    sys.exit(1)
print("test_progress: all checks passed")
