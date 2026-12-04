"""Link previews (4 Dec 2026).

A run announced "a 400 MB photo" and spent ages on it. It was a link
preview: Telethon reports a preview's little picture as the message's photo
and the linked file as its document, so the archiver called it a photo and
fetched the whole linked file. Pinned:

  * a link preview is called a link preview;
  * by default its picture is saved and the linked file is not, but is
    written down with its size, in the record and the readable copy;
  * with "Download files that links point to" ticked, the linked file is
    fetched (within the size limit, if one is set);
  * a link preview with no linked file just saves its picture.

Run:  python tests/test_link_previews.py
"""

import asyncio
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("TELEARCHIVER_HOME", tempfile.mkdtemp(prefix="ta-link-"))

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


class Photo:
    pass


class Web:
    def __init__(self, doc, photo):
        self.url = "https://example.org/video"
        self.document = doc
        self.photo = photo


class Msg:
    """Shaped like Telethon's: a preview shows up as photo AND document."""

    def __init__(self, mid, size=400 * 1024 * 1024, picture=True):
        self.id = mid
        self.text = "look at this https://example.org/video"
        self.date = None
        self.sender_id = 7
        doc = Doc(size) if size else None
        pic = Photo() if picture else None
        self.web_preview = Web(doc, pic)
        self.media = object()
        self.document = doc
        self.photo = pic
        self.sticker = self.video = self.voice = None
        self.reply_to = None
        self.edit_date = None


class Client:
    def __init__(self):
        self.fetched = []

    async def download_media(self, what, file=None, progress_callback=None):
        if isinstance(what, Photo):
            self.fetched.append("picture")
            Path(file + ".jpg").write_bytes(b"jpg")
            return file + ".jpg"
        self.fetched.append("linked file")
        Path(file + ".mp4").write_bytes(b"mp4")
        return file + ".mp4"


def go(msg, **values):
    said = []
    run = fetcher.Run(dict({"pause_between_media": 0}, **values),
                      on_status=said.append, nap=lambda s: asyncio.sleep(0))
    conv = archive_mod.Conversation(tempfile.mkdtemp(), "Family", "Group", "-5")
    client = Client()
    media = asyncio.run(run._media_for(client, msg, conv, "Family", True, 0, 0))
    return media, client, said


check("a link preview is called a link preview",
      tg.media_kind(Msg(1)) == "link preview")

media, client, said = go(Msg(1))
check("by default only the preview's picture is fetched",
      client.fetched == ["picture"], client.fetched)
check("...and nothing about a 400 MB 'photo' is announced",
      not any("400 MB" in s and "Downloading" in s for s in said), said)
check("...the picture is saved", media.get("saved_as") == "msg_1.jpg", media)
check("...and the linked file is written down with its size",
      "the file this link points to (400 MB) isn't downloaded"
      in (media.get("linked_not_saved") or "")
      and "Download files that links point to is off" in media["linked_not_saved"],
      media)
check("...and isn't owed, since nobody chose to fetch it",
      not media.get("owed"), media)
line = archive_mod.as_line({"date": None, "sender_name": "Sam",
                            "text": "look", "media": media})
check("the readable copy shows both the picture and the linked file's note",
      "[link preview: msg_1.jpg]" in line and "400 MB" in line, line)
check("...and the link is kept", media.get("url") == "https://example.org/video")

media, client, said = go(Msg(2), download_linked_files=True)
check("with the box ticked, the linked file is fetched",
      client.fetched == ["linked file"] and media.get("saved_as") == "msg_2.mp4",
      (client.fetched, media))
check("...announced as a file a link points to, with its size",
      any("Downloading a 400 MB file a link points to" in s for s in said), said)

media, client, said = go(Msg(3), download_linked_files=True, max_media_mb=50)
check("ticked but over the size limit: just the picture, and why",
      client.fetched == ["picture"]
      and "larger than the 50 MB limit" in (media.get("linked_not_saved") or ""),
      (client.fetched, media))

media, client, said = go(Msg(4, size=0))
check("a preview with no linked file just saves its picture",
      client.fetched == ["picture"] and "linked_not_saved" not in media, media)

print()
if _fails:
    print("FAILED %d: %s" % (len(_fails), ", ".join(_fails)))
    sys.exit(1)
print("test_link_previews: all checks passed")
