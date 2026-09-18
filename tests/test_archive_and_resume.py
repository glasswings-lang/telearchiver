"""The archive must not lose anything, must not merge two conversations, and
must be safe to re-run. And the resume point must never skip.

These are the four ways the tool this replaces could quietly ruin an archive,
so they are the four things checked hardest.

Run:  python tests/test_archive_and_resume.py
"""

import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("TELEARCHIVER_HOME",
                      tempfile.mkdtemp(prefix="ta-test-"))

import archive as archive_mod  # noqa: E402
import resume  # noqa: E402

_fails = []


def say(text):
    """Print without assuming the console can encode it.

    This project archives conversations full of emoji, so test labels carry
    them too -- and a Windows console in a legacy code page raises on the
    first one. A test run that dies while PRINTING is the most annoying
    possible false alarm.
    """
    try:
        print(text)
    except UnicodeEncodeError:
        enc = getattr(sys.stdout, "encoding", None) or "ascii"
        print(text.encode(enc, "replace").decode(enc, "replace"))


def check(label, cond):
    say(("PASS " if cond else "FAIL ") + label)
    if not cond:
        _fails.append(label)


def root():
    return tempfile.mkdtemp(prefix="ta-arc-")


def msgs(n, start=1):
    return [{"id": start + i, "date": "2026-01-0%dT10:00:00" % ((i % 9) + 1),
             "sender_name": "Someone", "text": "message %d" % (start + i)}
            for i in range(n)]


def test_two_chats_with_the_same_name_cannot_share_a_folder():
    """The failure this project exists to stop. The old tool named files
    after the title alone and opened them in append mode, so two groups both
    called Family accumulated into one file, permanently interleaved, with
    nothing afterwards to say which line came from where."""
    r = root()
    a = archive_mod.Conversation(r, "Family", "Group", "-100111")
    b = archive_mod.Conversation(r, "Family", "Group", "-100222")
    check("the two folders are different", a.dir != b.dir)
    check("...and both still say Family, so they can be found",
          "Family" in a.dir.name and "Family" in b.dir.name)
    a.add(msgs(3))
    b.add(msgs(2, start=500))
    check("each holds only its own", len(a.read_all()) == 3)
    check("...and the other only its own", len(b.read_all()) == 2)


def test_a_name_that_windows_refuses_still_gets_a_folder():
    r = root()
    for awkward in ('a/b\\c:d*e?f"g<h>i|j', "   ", "...", "CON", "🌙 moon"):
        conv = archive_mod.Conversation(r, awkward, "User", abs(hash(awkward)))
        check("%r gets a real folder" % awkward[:12], conv.dir.is_dir())
    check("a blank name does not become a blank folder",
          archive_mod.safe_name("   ") == "conversation")
    check("a Windows reserved name is replaced",
          archive_mod.safe_name("con") == "conversation")


def test_re_running_adds_nothing_the_second_time():
    """The property that makes the checkpoint an optimisation rather than the
    only thing between you and a ruined archive."""
    r = root()
    conv = archive_mod.Conversation(r, "Somebody", "User", "42")
    added, skipped = conv.add(msgs(10))
    check("the first pass saves everything", (added, skipped) == (10, 0))
    again = archive_mod.Conversation(r, "Somebody", "User", "42")
    added, skipped = again.add(msgs(10))
    check("the second pass saves nothing and says so",
          (added, skipped) == (0, 10))
    check("...and the file has not grown", len(again.read_all()) == 10)
    overlap = archive_mod.Conversation(r, "Somebody", "User", "42")
    added, skipped = overlap.add(msgs(10, start=6))
    check("an overlapping pass keeps only what is new",
          (added, skipped) == (5, 5))


def test_the_readable_copy_is_rebuilt_and_cannot_drift():
    r = root()
    conv = archive_mod.Conversation(r, "Somebody", "User", "42")
    conv.add(msgs(3))
    conv.rebuild_text()
    first = conv.text_path.read_text(encoding="utf-8")
    check("it names the conversation", "Somebody" in first)
    check("every message is in it",
          all(("message %d" % i) in first for i in (1, 2, 3)))
    conv.text_path.write_text("nonsense", encoding="utf-8")
    conv.rebuild_text()
    check("a mangled readable copy is repaired from the record",
          "message 2" in conv.text_path.read_text(encoding="utf-8"))
    check("...and deleting it costs nothing",
          (conv.text_path.unlink() or conv.rebuild_text()) == 3)


def test_media_that_was_not_downloaded_is_still_written_down():
    """The old version turned everything it skipped into "<Media Message>",
    which reads the same as a file that failed and as one never noticed."""
    r = root()
    conv = archive_mod.Conversation(r, "Somebody", "User", "42")
    conv.add([{"id": 1, "date": "2026-01-01T10:00:00", "text": "",
               "media": {"kind": "video", "not_saved": "larger than 50 MB"}},
              {"id": 2, "date": "2026-01-01T10:01:00", "text": "here",
               "media": {"kind": "photo", "saved_as": "msg_2.jpg"}}])
    conv.rebuild_text()
    text = conv.text_path.read_text(encoding="utf-8")
    check("a skipped file says what it was and why it is missing",
          "video" in text and "larger than 50 MB" in text)
    check("a saved file says where it went", "msg_2.jpg" in text)


def test_the_checkpoint_survives_being_corrupted():
    """It holds every conversation's position, so losing it used to mean
    losing all of them. It is written atomically, and a corrupt one is set
    aside rather than deleted -- and costs only time, because the ids on disk
    make a re-run safe."""
    d = tempfile.mkdtemp(prefix="ta-cp-")
    path = os.path.join(d, "checkpoints.json")
    cp = archive_mod.Checkpoints(path)
    cp.set("-100111", 500)
    cp.set("42", 90)
    check("what was set comes back",
          archive_mod.Checkpoints(path).get("42") == 90)
    check("...for each conversation separately",
          archive_mod.Checkpoints(path).get("-100111") == 500)
    check("an unknown conversation starts at zero",
          archive_mod.Checkpoints(path).get("nobody") == 0)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("{not json at all")
    fresh = archive_mod.Checkpoints(path)
    check("a corrupt file does not raise", fresh.get("42") == 0)
    check("...and is kept aside rather than deleted",
          os.path.exists(path + ".bad") or
          os.path.exists(path.replace(".json", ".json.bad")))
    check("...and writing still works afterwards",
          (fresh.set("42", 5), archive_mod.Checkpoints(path).get("42"))[1] == 5)
    check("no temp file is left behind",
          not any(f.endswith(".tmp") for f in os.listdir(d)))


def test_the_resume_point_never_skips():
    """Too far forward and messages are lost for good, with nothing showing
    they are missing. The files are the truth; the checkpoint may only agree
    with them."""
    check("nothing archived means start at the beginning",
          resume.resume_point(0, 0) == 0)
    check("a checkpoint with nothing behind it is not trusted",
          resume.resume_point(9999, 0) == 0)
    check("a lost checkpoint falls back to what the files prove",
          resume.resume_point(0, 400) == 400)
    check("a checkpoint AHEAD of the files is not followed",
          resume.resume_point(900, 400) == 400)
    check("a checkpoint behind the files is followed, costing a re-read",
          resume.resume_point(200, 400) == 200)
    check("agreement is agreement", resume.resume_point(400, 400) == 400)
    check("rubbish in the checkpoint does not raise",
          resume.resume_point("nonsense", 400) == 400)
    check("a negative is treated as nothing",
          resume.resume_point(-5, 400) == 400)


def test_a_message_without_an_id_is_kept_anyway():
    """Losing a message is worse than being unable to deduplicate it."""
    r = root()
    conv = archive_mod.Conversation(r, "Somebody", "User", "42")
    added, _ = conv.add([{"date": "2026-01-01T10:00:00", "text": "no id"}])
    check("it is still written", added == 1)
    check("...and reads back", conv.read_all()[0]["text"] == "no id")


def test_every_line_is_valid_json():
    r = root()
    conv = archive_mod.Conversation(r, "Somebody", "User", "42")
    conv.add([{"id": 1, "text": "a \"quoted\" line\nwith a newline"},
              {"id": 2, "text": "emoji 🌙 and ünïcode"}])
    with open(conv.jsonl_path, "r", encoding="utf-8") as fh:
        lines = [l for l in fh if l.strip()]
    check("one line per message, whatever is in them", len(lines) == 2)
    for line in lines:
        json.loads(line)
    check("...and every line parses", True)
    check("a newline in the text does not become a new record",
          conv.read_all()[0]["text"].count("\n") == 1)


def main():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            print("\n--- %s" % name)
            fn()
    if _fails:
        print("\nFAILED %d: %s" % (len(_fails), ", ".join(_fails)))
        return 1
    print("\ntest_archive_and_resume: all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
