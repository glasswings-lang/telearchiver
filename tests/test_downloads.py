"""Downloads are never silent, and a stalled one can't hang a run
(4 Dec 2026).

A real run sat for well over ten minutes on one file with nothing said and
nothing saved, until it was closed. Now a big file is announced with its
size and progress; a download that gets no new bytes for a while is given up
on and tried once more; and if it stalls again it's written down as stopped
partway, any partial file is removed, and the run carries on.

Telegram is faked, and the stall time is shortened so nothing waits two real
minutes.

Run:  python tests/test_downloads.py
"""

import asyncio
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("TELEARCHIVER_HOME", tempfile.mkdtemp(prefix="ta-dl-"))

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
    def __init__(self, size):
        self.size = size
        self.mime_type = "video/mp4"
        self.attributes = []


class Msg:
    def __init__(self, mid, size):
        self.id = mid
        self.text = ""
        self.date = None
        self.sender_id = 7
        self.media = object()
        self.sticker = None
        self.document = Doc(size)
        self.video = True
        self.photo = None
        self.voice = None
        self.reply_to = None
        self.edit_date = None

    async def get_sender(self):
        return None


class Client:
    """download_media plays a script: 'ok' finishes with progress, 'stall'
    sends a little then nothing, writing part of a file first."""

    def __init__(self, script):
        self.script = list(script)
        self.calls = 0

    async def download_media(self, message, file=None, progress_callback=None):
        self.calls += 1
        how = self.script.pop(0)
        total = message.document.size
        if how == "stall":
            Path(file + ".mp4").write_bytes(b"part")
            if progress_callback:
                progress_callback(total // 10, total)
            await asyncio.sleep(3600)
        for step in (1, 2, 3, 4):
            if progress_callback:
                progress_callback(total * step // 4, total)
            await asyncio.sleep(0)
        Path(file + ".mp4").write_bytes(b"whole")
        return file + ".mp4"


def go(script, size):
    said = []
    run = fetcher.Run({"pause_between_media": 0}, on_status=said.append,
                      nap=lambda s: asyncio.sleep(0))
    run.stall_seconds = 0.3
    run.check_every = 0.05
    root = tempfile.mkdtemp(prefix="ta-dl-arc-")
    conv = archive_mod.Conversation(root, "Family", "Group", "-5")
    client = Client(script)
    media = asyncio.run(run._media_for(client, Msg(42, size), conv, "Family",
                                       True, 0, 0))
    return media, said, client, conv


BIG = 300 * 1024 * 1024
media, said, client, conv = go(["ok"], BIG)
check("a big file is announced with its size first",
      said and said[0].startswith("Downloading a 300 MB") and "Family" in said[0],
      said)
check("...then a quarter, half and three quarters",
      [s for s in said if "done." in s] == [
          "Family: a quarter of the 300 MB done.",
          "Family: half of the 300 MB done.",
          "Family: three quarters of the 300 MB done."], said)
check("...and that it's done", said[-1].startswith("Done: the"), said)
check("...and it's saved", media.get("saved_as") == "msg_42.mp4", media)

media, said, client, conv = go(["ok"], 2 * 1024 * 1024)
check("a small file says nothing, and is saved",
      said == [] and media.get("saved_as") == "msg_42.mp4", (said, media))

media, said, client, conv = go(["stall", "ok"], BIG)
check("a stall is said out loud, and tried once more",
      any("stopped coming in" in s and "once more" in s for s in said)
      and client.calls == 2, said)
check("...and the second try is saved", media.get("saved_as") == "msg_42.mp4",
      media)

media, said, client, conv = go(["stall", "stall"], BIG)
check("stalling twice is said out loud, and the archive carries on",
      any("stalled again" in s and "owed" in s for s in said), said)
check("...the file is kept as owed, never dropped",
      media.get("owed") is True
      and "not downloaded yet" in (media.get("not_saved") or "")
      and "next run tries it again" in media["not_saved"], media)
check("...and leaves no partial file behind",
      list(conv.media_dir.glob("msg_42*")) == [])
check("...and it shows in the readable copy with that reason",
      "next run tries it again" in archive_mod.as_line(
          {"date": None, "sender_name": "Sam", "text": "", "media": media}))


def go_stop(script):
    said = []
    run = fetcher.Run({"pause_between_media": 0, "on_stall": "stop"},
                      on_status=said.append, nap=lambda s: asyncio.sleep(0))
    run.stall_seconds = 0.3
    run.check_every = 0.05
    conv = archive_mod.Conversation(tempfile.mkdtemp(), "Family", "Group", "-5")
    try:
        asyncio.run(run._media_for(Client(script), Msg(42, BIG), conv,
                                   "Family", True, 0, 0))
        return False, said, run
    except fetcher.HaltForDecision:
        return True, said, run


halted, said, run = go_stop(["stall", "stall"])
check("with 'stop the run there' chosen, two stalls stop the run",
      halted and any("stops here, as you chose" in s for s in said), said)
check("...and the summary says why", run.halted and "as you chose" in run.summary())

# Stopping mid-file is answered, instead of waiting for the file.
said = []
run = fetcher.Run({"pause_between_media": 0}, on_status=said.append,
                  nap=lambda s: asyncio.sleep(0))
run.stall_seconds = 60
run.check_every = 0.05
conv = archive_mod.Conversation(tempfile.mkdtemp(), "Family", "Group", "-5")


async def stop_soon():
    task = asyncio.ensure_future(run._media_for(
        Client(["stall"]), Msg(42, BIG), conv, "Family", True, 0, 0))
    await asyncio.sleep(0.2)
    run.stop()
    try:
        await task
        return False
    except tg.Stopped:
        return True
check("Stop is answered partway through a file", asyncio.run(stop_soon()))

print()
if _fails:
    print("FAILED %d: %s" % (len(_fails), ", ".join(_fails)))
    sys.exit(1)
print("test_downloads: all checks passed")
