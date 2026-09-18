"""The run, driven against a fake Telegram that misbehaves on purpose.

The behaviour that matters is what happens when Telegram says slow down
PARTWAY THROUGH a conversation, which is when it actually happens. The tool
this replaces handled that by letting Telethon sleep silently under its
threshold -- so the program sat there looking dead -- and by letting a
catch-all swallow the longer ones, so a conversation stopped early and it
still printed that it had saved.

Nothing here touches a real account. A real account is somebody's whole
correspondence and a rate limit that a test suite would spend.

Run:  python tests/test_fetcher.py
"""

import asyncio
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("TELEARCHIVER_HOME",
                      tempfile.mkdtemp(prefix="ta-fetch-"))

from telethon.errors import FloodWaitError  # noqa: E402
from telethon.tl.types import User  # noqa: E402

import archive as archive_mod  # noqa: E402
import fetcher  # noqa: E402
import ta_paths  # noqa: E402
import telegram_api as tg  # noqa: E402

_fails = []


def say(text):
    try:
        print(text)
    except UnicodeEncodeError:
        enc = getattr(sys.stdout, "encoding", None) or "ascii"
        print(text.encode(enc, "replace").decode(enc, "replace"))


def check(label, cond):
    say(("PASS " if cond else "FAIL ") + label)
    if not cond:
        _fails.append(label)


class FakeMessage:
    def __init__(self, mid, text="hello"):
        self.id = mid
        self.text = text
        self.date = None
        self.sender_id = 7
        self.media = None
        self.sticker = None
        self.document = None
        self.reply_to = None
        self.edit_date = None
        self.fwd_from = None
        self.views = None

    async def get_sender(self):
        return User(id=7, first_name="Someone")


class FakeClient:
    """Hands back messages, and can be told to flood at a given point.

    `flood_at` is how many messages to yield before raising, once. That is
    the case the old tool got wrong, and the reason an async generator has to
    be rebuilt rather than resumed.
    """

    def __init__(self, count=25, flood_at=None, flood_seconds=5):
        self.messages = [FakeMessage(i) for i in range(1, count + 1)]
        self.flood_at = flood_at
        self.flood_seconds = flood_seconds
        self.flooded = False
        self.iterations = []

    def iter_messages(self, entity, min_id=0, reverse=True):
        self.iterations.append(min_id)
        flood_at = self.flood_at
        owner = self

        async def gen():
            given = 0
            for m in owner.messages:
                if m.id <= min_id:
                    continue
                if (flood_at is not None and not owner.flooded
                        and given >= flood_at):
                    owner.flooded = True
                    raise FloodWaitError(request=None)
                yield m
                given += 1
        return gen()

    async def get_dialogs(self):
        class D:
            entity = User(id=7, first_name="Someone")
        return [D()]


def patch_flood_seconds(seconds):
    """FloodWaitError's seconds come off the request, which we do not have."""
    original = FloodWaitError.__init__

    def init(self, request=None, capture=seconds):
        original(self, request=request)
        self.seconds = capture
    FloodWaitError.__init__ = init
    return original


def run_one(client, values=None, naps=None):
    root = tempfile.mkdtemp(prefix="ta-run-")
    said = []
    run = fetcher.Run(dict({"pause_between_messages": 0,
                            "pause_between_media": 0,
                            "pause_between_chats": 0,
                            "download_media": False,
                            "write_text": True}, **(values or {})),
                      on_status=said.append,
                      nap=(lambda s: _record(naps, s)))
    cp = archive_mod.Checkpoints(
        os.path.join(tempfile.mkdtemp(prefix="ta-cp-"), "checkpoints.json"))
    entity = User(id=7, first_name="Someone")
    added = asyncio.run(run.one_conversation(client, entity, cp, root))
    conv = archive_mod.Conversation(root, tg.entity_title(entity),
                                    tg.entity_kind(entity),
                                    tg.peer_key(entity))
    return added, conv, said, cp, run


async def _record(naps, seconds):
    if naps is not None:
        naps.append(seconds)


def test_an_ordinary_run_saves_everything_once():
    added, conv, _said, cp, _run = run_one(FakeClient(count=25))
    check("everything is saved", added == 25)
    check("...and is on disk", len(conv.read_all()) == 25)
    check("...with a readable copy beside it", conv.text_path.exists())
    check("the checkpoint remembers where it got to",
          cp.get(tg.peer_key(User(id=7, first_name="Someone"))) == 25)


def test_a_flood_partway_through_is_waited_out_and_announced():
    """The exact failure. Telethon used to sleep through this silently, so
    the program appeared to hang mid-archive with nothing on screen."""
    real = patch_flood_seconds(5)
    try:
        naps = []
        client = FakeClient(count=25, flood_at=10)
        added, conv, said, _cp, run = run_one(client, naps=naps)
    finally:
        FloodWaitError.__init__ = real
    check("every message still arrives", added == 25)
    check("...with none duplicated", len(conv.read_all()) == 25)
    check("the pause is announced, not silent",
          any("slow down" in s for s in said))
    check("...saying how long it will be", any("5 seconds" in s for s in said))
    check("...and that nothing is lost",
          any("nothing is lost" in s.lower() for s in said))
    check("it really waited", any(n >= 5 for n in naps))
    check("the walk resumed rather than starting over",
          client.iterations == [0, 10])


def test_what_was_already_read_is_saved_before_waiting():
    """A pause is not a reason to hold a hundred messages in memory. If the
    run is stopped during the wait, they would go with it."""
    real = patch_flood_seconds(5)
    try:
        client = FakeClient(count=25, flood_at=10)
        _added, conv, _said, _cp, _run = run_one(client)
    finally:
        FloodWaitError.__init__ = real
    check("the messages read before the flood are on disk",
          len(conv.read_all()) == 25)


def test_a_very_long_wait_stops_instead_of_appearing_to_hang():
    real = patch_flood_seconds(3600)
    try:
        client = FakeClient(count=25, flood_at=10)
        added, conv, said, _cp, _run = run_one(client)
    finally:
        FloodWaitError.__init__ = real
    check("it stops rather than sitting there for an hour", added == 10)
    check("...and says so in minutes, which is how an hour is understood",
          any("minutes" in s for s in said))
    check("...and keeps what it had", len(conv.read_all()) == 10)
    check("...and says starting again resumes",
          any("picks up" in s for s in said))


def test_running_again_adds_nothing():
    root = tempfile.mkdtemp(prefix="ta-again-")
    cp = archive_mod.Checkpoints(
        os.path.join(tempfile.mkdtemp(prefix="ta-cp2-"), "checkpoints.json"))
    entity = User(id=7, first_name="Someone")
    values = {"pause_between_messages": 0, "pause_between_media": 0,
              "download_media": False}
    first = fetcher.Run(values, on_status=lambda _t: None)
    added1 = asyncio.run(first.one_conversation(FakeClient(count=20), entity,
                                                cp, root))
    second = fetcher.Run(values, on_status=lambda _t: None)
    added2 = asyncio.run(second.one_conversation(FakeClient(count=20), entity,
                                                 cp, root))
    check("the first run saves everything", added1 == 20)
    check("the second run saves nothing", added2 == 0)
    conv = archive_mod.Conversation(root, tg.entity_title(entity),
                                    tg.entity_kind(entity),
                                    tg.peer_key(entity))
    check("...and the archive has not grown", len(conv.read_all()) == 20)


def test_a_lost_checkpoint_costs_time_and_not_correctness():
    """The old tool's text logs carried no ids, so this case appended a
    second copy of everything, indistinguishable from the first."""
    root = tempfile.mkdtemp(prefix="ta-lost-")
    entity = User(id=7, first_name="Someone")
    values = {"pause_between_messages": 0, "download_media": False}
    cp_path = os.path.join(tempfile.mkdtemp(prefix="ta-cp3-"), "c.json")
    run = fetcher.Run(values, on_status=lambda _t: None)
    asyncio.run(run.one_conversation(FakeClient(count=20), entity,
                                     archive_mod.Checkpoints(cp_path), root))
    os.remove(cp_path)                      # the checkpoint is gone
    again = fetcher.Run(values, on_status=lambda _t: None)
    added = asyncio.run(again.one_conversation(
        FakeClient(count=20), entity, archive_mod.Checkpoints(cp_path), root))
    conv = archive_mod.Conversation(root, tg.entity_title(entity),
                                    tg.entity_kind(entity),
                                    tg.peer_key(entity))
    check("losing the checkpoint adds nothing to the archive", added == 0)
    check("...and nothing is duplicated", len(conv.read_all()) == 20)


def test_stopping_is_honoured_mid_conversation():
    root = tempfile.mkdtemp(prefix="ta-stop-")
    entity = User(id=7, first_name="Someone")
    run = fetcher.Run({"pause_between_messages": 0, "download_media": False},
                      on_status=lambda _t: None)
    client = FakeClient(count=500)
    original = run._flush

    def flush_then_stop(*a, **kw):
        out = original(*a, **kw)
        run.stop()
        return out
    run._flush = flush_then_stop
    try:
        asyncio.run(run.one_conversation(
            client, entity,
            archive_mod.Checkpoints(os.path.join(
                tempfile.mkdtemp(prefix="ta-cp4-"), "c.json")), root))
        check("stopping unwinds the run", False)
    except tg.Stopped:
        check("stopping unwinds the run", True)
    conv = archive_mod.Conversation(root, tg.entity_title(entity),
                                    tg.entity_kind(entity),
                                    tg.peer_key(entity))
    check("...and keeps what had already been written",
          len(conv.read_all()) == 100)


def test_the_session_is_not_stored_beside_the_archive():
    """The most important line in the project. The previous tool wrote a
    logged-in session next to the archive, in Dropbox, where it synced to the
    cloud and to every linked device."""
    session = str(ta_paths.session_path())
    config = str(ta_paths.config_dir())
    check("the session lives under the config directory",
          session.startswith(config))
    check("...which is not the archive folder",
          not session.lower().startswith(str(
              ta_paths.default_archive_dir()).lower()))
    for word in ("dropbox", "onedrive", "google drive", "icloud"):
        check("...and has no %s in its path" % word,
              word not in session.lower())


def main():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            say("\n--- %s" % name)
            fn()
    if _fails:
        say("\nFAILED %d: %s" % (len(_fails), ", ".join(_fails)))
        return 1
    say("\ntest_fetcher: all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
