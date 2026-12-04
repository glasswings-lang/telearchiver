"""Talking to Telegram, at a pace it will tolerate, out loud.

The tool this replaces went as fast as Telethon would let it and then hung.
That hang was not a bug in the obvious sense: Telethon sleeps through a
flood-wait shorter than its threshold *silently*, so the program sat there
with nothing on screen, mid-archive, looking dead. And a longer wait raised
an exception that a catch-all swallowed, so that conversation stopped early
and the program still printed that it had saved.

Both are the same failure: the program knew what was happening and did not
say. So here:

  * `flood_sleep_threshold=0` -- Telethon never sleeps silently. Every wait
    comes back as an exception, which this module reports and then honours.
  * Pauses between messages, between downloads, and between conversations,
    all of them settings. Going slower on purpose beats going fast and
    stopping.
  * Every wait is announced with how long it will be. A silent pause and a
    crash look identical, and more so when the screen is read aloud.

Nothing here decides what to keep. It hands whole messages up as plain dicts
and lets the archive be the judge of that.
"""

import asyncio

DEFAULT_MARGIN = 2.0

# Telegram sometimes asks for a wait long enough that it is not a pause any
# more. Past this, stop and say so rather than appearing to hang for an hour.
LONG_WAIT = 600


class Stopped(Exception):
    """Raised to unwind when the operator asks the run to stop."""


def entity_kind(entity):
    """User, Group, Megagroup, Channel -- whichever it is."""
    from telethon.tl.types import Channel, Chat, User
    if isinstance(entity, User):
        return "User"
    if isinstance(entity, Chat):
        return "Group"
    if isinstance(entity, Channel):
        if getattr(entity, "megagroup", False):
            return "Megagroup"
        if getattr(entity, "broadcast", False):
            return "Channel"
        return "Supergroup"
    return "Chat"


def entity_title(entity):
    """What to call it on screen and on disk."""
    title = getattr(entity, "title", None)
    if title:
        return str(title)
    first = getattr(entity, "first_name", "") or ""
    last = getattr(entity, "last_name", "") or ""
    both = ("%s %s" % (first, last)).strip()
    if both:
        return both
    username = getattr(entity, "username", None)
    if username:
        return "@%s" % username
    return "Unknown %s" % getattr(entity, "id", "")


def peer_key(entity):
    """A globally unique id for this conversation.

    Telethon's `get_peer_id` returns the marked form, which does not collide
    between users, chats and channels. The raw `entity.id` does, and two
    conversations sharing one checkpoint means one of them silently skips the
    other's messages.
    """
    from telethon import utils
    return str(utils.get_peer_id(entity))


def media_kind(message):
    """A word for what the attachment is, or None.

    A link preview comes first (4 Dec 2026): Telethon reports a preview's
    little picture as the message's `photo` and the linked file as its
    `document`, so a link to a 400 MB video was announced as "a photo" and
    the whole linked file was fetched. Nobody sent that file; a link did.
    """
    if getattr(message, "web_preview", None) is not None:
        return "link preview"
    if getattr(message, "sticker", None):
        return "sticker"
    if getattr(message, "photo", None):
        return "photo"
    if getattr(message, "video", None):
        return "video"
    if getattr(message, "voice", None):
        return "voice"
    if getattr(message, "audio", None):
        return "audio"
    if getattr(message, "gif", None):
        return "gif"
    if getattr(message, "document", None):
        return "document"
    if getattr(message, "media", None):
        return "media"
    return None


def media_bytes(message):
    """Size in bytes if Telegram said, else 0. For a link preview, the size
    of the file the link points to, if it carries one."""
    doc = getattr(message, "document", None)
    if doc is not None and getattr(doc, "size", None):
        return int(doc.size)
    return 0


def to_dict(message, sender_name=None, media=None):
    """One Telegram message as a plain dict, keeping what a record needs.

    Deliberately wide. The old text logs kept a timestamp, a name and the
    text, which is enough to read and not enough to reconcile, correct or
    re-render. Anything cheap to keep is kept.
    """
    date = getattr(message, "date", None)
    out = {
        "id": int(getattr(message, "id", 0) or 0),
        "date": date.isoformat() if date is not None else None,
        "text": getattr(message, "text", None) or "",
        "sender_id": (str(getattr(message, "sender_id", "") or "")
                      or None),
        "sender_name": sender_name,
        "reply_to": getattr(getattr(message, "reply_to", None),
                            "reply_to_msg_id", None),
        "edited": (message.edit_date.isoformat()
                   if getattr(message, "edit_date", None) else None),
        "fwd_from": bool(getattr(message, "fwd_from", None)),
        "views": getattr(message, "views", None),
    }
    if media:
        out["media"] = media
    return {k: v for k, v in out.items() if v not in (None, "")
            or k in ("text",)}


class Pacer:
    """Sleeps between things, and waits out a flood limit out loud.

    `nap` is injectable so tests never actually wait, and `should_stop` is
    checked around every sleep: a run paused for three minutes has to still
    answer a request to stop.
    """

    def __init__(self, on_status=None, nap=None, should_stop=None,
                 margin=DEFAULT_MARGIN, long_wait=LONG_WAIT):
        self.on_status = on_status or (lambda _t: None)
        self.nap = nap or asyncio.sleep
        self.should_stop = should_stop or (lambda: False)
        self.margin = margin
        self.long_wait = long_wait
        self.waits = 0
        self.seconds_waited = 0.0

    async def pause(self, seconds):
        if self.should_stop():
            raise Stopped()
        if seconds and seconds > 0:
            await self.nap(seconds)

    async def run(self, coro_factory, what):
        """Do a thing, honouring any flood-wait Telegram answers with.

        `coro_factory` is a callable rather than a coroutine because a
        coroutine cannot be awaited twice, and a retry has to make a fresh
        one.
        """
        from telethon.errors import FloodWaitError
        while True:
            if self.should_stop():
                raise Stopped()
            try:
                return await coro_factory()
            except FloodWaitError as e:
                seconds = int(getattr(e, "seconds", 0) or 0)
                if seconds > self.long_wait:
                    self.on_status(
                        "Telegram wants a wait of %d minutes before %s. That "
                        "is too long to sit through, so this run is stopping "
                        "here. Nothing is lost -- everything fetched is "
                        "already saved, and starting again picks up where it "
                        "stopped." % (round(seconds / 60), what))
                    raise
                self.waits += 1
                self.seconds_waited += seconds + self.margin
                self.on_status(
                    "Telegram asked us to slow down before %s. Waiting %d "
                    "seconds, then carrying on. Nothing is lost."
                    % (what, seconds))
                await self.pause(seconds + self.margin)
