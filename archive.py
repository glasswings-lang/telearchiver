"""The archive: one folder per conversation, a record and a reading copy.

    <archive>/<Name>_<Type>_<id>/messages.jsonl   the record. Never loses
                                                  anything, one message a line.
    <archive>/<Name>_<Type>_<id>/messages.txt     the same thing, readable.
    <archive>/<Name>_<Type>_<id>/media/           files, named by message id.

**The folder name ends in the conversation's id, and that is not decoration.**
The tool this replaces named folders and files after the chat title alone, in
append mode. Two chats with the same title -- two groups both called Family,
a person and a channel sharing a name -- wrote into one file, permanently
interleaved, with no way afterwards to say which line came from where. Append
made that worse than truncation would have: it accumulated.

**Every message is written with its id.** The old text logs recorded none, so
a lost or corrupted checkpoint meant re-running appended a second copy of
everything, indistinguishable from the first. Ids on disk mean a re-run is
always safe, which is what makes the checkpoint an optimisation rather than
the only thing standing between you and a ruined archive.

The JSONL is the truth. The text is a view, rebuilt from it, so it can never
drift -- and deleting it costs nothing.
"""

import json
import os
import re
from datetime import datetime
from pathlib import Path

JSONL_NAME = "messages.jsonl"
TEXT_NAME = "messages.txt"
MEDIA_DIR = "media"

_UNSAFE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
# Windows refuses these as filenames whatever the extension.
_RESERVED = {"con", "prn", "aux", "nul"} | {
    "%s%d" % (p, i) for p in ("com", "lpt") for i in range(1, 10)}


def safe_name(name, fallback="conversation"):
    """A folder name that survives Windows, without becoming unreadable."""
    out = _UNSAFE.sub("_", str(name or "")).strip().strip(". ")
    out = re.sub(r"\s+", " ", out)[:80].strip()
    if not out or out.casefold() in _RESERVED:
        return fallback
    return out


def folder_name(title, kind, peer_id):
    """`Name_Type_id`. The id is what makes it unique, the name is what makes
    it findable, and both are needed."""
    return "%s_%s_%s" % (safe_name(title), safe_name(kind or "Chat", "Chat"),
                         peer_id)


class Conversation:
    """One conversation's folder on disk."""

    def __init__(self, root, title, kind, peer_id):
        self.peer_id = str(peer_id)
        self.title = title
        self.dir = Path(root) / folder_name(title, kind, peer_id)
        self.dir.mkdir(parents=True, exist_ok=True)
        self._ids = None

    @property
    def jsonl_path(self):
        return self.dir / JSONL_NAME

    @property
    def text_path(self):
        return self.dir / TEXT_NAME

    @property
    def media_dir(self):
        d = self.dir / MEDIA_DIR
        d.mkdir(parents=True, exist_ok=True)
        return d

    def known_ids(self):
        """Every message id already on disk.

        Read once and kept, because a long fetch asks this per message. A
        line that will not parse costs one message's deduplication, not the
        run.
        """
        if self._ids is not None:
            return self._ids
        seen = set()
        if self.jsonl_path.exists():
            try:
                with open(self.jsonl_path, "r", encoding="utf-8",
                          errors="replace") as fh:
                    for line in fh:
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            mid = json.loads(line).get("id")
                        except Exception:
                            continue
                        if mid is not None:
                            seen.add(int(mid))
            except OSError:
                pass
        self._ids = seen
        return seen

    def highest_id(self):
        ids = self.known_ids()
        return max(ids) if ids else 0

    def add(self, messages):
        """Append messages that are not already here. Returns (added, skipped).

        Ids are the whole basis of this being safe to re-run, so a message
        without one is still written -- losing it would be worse -- but it
        cannot be deduplicated, and the caller should not offer it twice.
        """
        seen = self.known_ids()
        added = skipped = 0
        with open(self.jsonl_path, "a", encoding="utf-8") as fh:
            for msg in messages:
                mid = msg.get("id")
                if mid is not None:
                    mid = int(mid)
                    if mid in seen:
                        skipped += 1
                        continue
                    seen.add(mid)
                fh.write(json.dumps(msg, ensure_ascii=False) + "\n")
                added += 1
        return added, skipped

    def read_all(self):
        out = []
        if not self.jsonl_path.exists():
            return out
        with open(self.jsonl_path, "r", encoding="utf-8",
                  errors="replace") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    out.append(json.loads(line))
                except Exception:
                    continue
        return out

    def update_media(self, updates):
        """Replace the media note on these messages ({id: media}), e.g. when
        a file that was owed has now come. Rewritten whole through a temp
        file, so an interruption leaves the old record, never half of one."""
        if not updates or not self.jsonl_path.exists():
            return 0
        changed = 0
        tmp = self.jsonl_path.with_suffix(".jsonl.tmp")
        with open(self.jsonl_path, "r", encoding="utf-8",
                  errors="replace") as src, open(tmp, "w",
                                                 encoding="utf-8") as out:
            for line in src:
                stripped = line.strip()
                if stripped:
                    try:
                        msg = json.loads(stripped)
                    except Exception:
                        out.write(line)
                        continue
                    mid = msg.get("id")
                    if mid is not None and int(mid) in updates:
                        msg["media"] = updates[int(mid)]
                        changed += 1
                        out.write(json.dumps(msg, ensure_ascii=False) + "\n")
                        continue
                out.write(line)
        os.replace(tmp, self.jsonl_path)
        return changed

    def rebuild_text(self):
        """Rewrite the readable copy from the record.

        Rebuilt wholesale rather than appended, so it cannot drift from the
        JSONL -- and written to a temp file first, so an interrupted rebuild
        never leaves a half-written conversation where a whole one was.
        """
        messages = sorted(self.read_all(),
                          key=lambda m: (m.get("date") or "", m.get("id") or 0))
        tmp = self.text_path.with_suffix(".txt.tmp")
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write("# %s\n# %d messages\n\n" % (self.title, len(messages)))
            for m in messages:
                fh.write(as_line(m) + "\n")
        os.replace(tmp, self.text_path)
        return len(messages)


def as_line(msg):
    """One message, readable. Media is named, never silently dropped."""
    when = msg.get("date") or ""
    try:
        when = datetime.fromisoformat(when).strftime("%Y-%m-%d %H:%M")
    except (TypeError, ValueError):
        when = when or "(no date)"
    who = msg.get("sender_name") or msg.get("sender_id") or "?"
    text = (msg.get("text") or "").replace("\n", "\n    ")
    bits = ["[%s] %s: %s" % (when, who, text or "")]
    media = msg.get("media")
    if media:
        saved = media.get("saved_as")
        if saved:
            bits.append("[%s: %s]" % (media.get("kind") or "media", saved))
        else:
            why = media.get("not_saved") or "not downloaded"
            bits.append("[%s, %s]" % (media.get("kind") or "media", why))
        if media.get("linked_not_saved"):
            bits.append("[%s]" % media["linked_not_saved"])
    return " ".join(b for b in bits if b).rstrip()


class Checkpoints:
    """Where each conversation was read up to, keyed by its unique peer id.

    Keyed by the marked peer id rather than the raw `entity.id`: raw ids are
    drawn from separate spaces for users, chats and channels, so two
    different conversations can share one number -- and sharing a checkpoint
    means one of them silently skips the other's messages.

    Written atomically. The file holds every conversation's position, so a
    half-written one loses all of them at once.
    """

    def __init__(self, path):
        self.path = Path(path)
        self._data = {}
        if self.path.exists():
            try:
                loaded = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    self._data = loaded
            except Exception:
                # Corrupt is survivable here, because the ids on disk make a
                # re-run safe. Kept aside rather than deleted all the same.
                try:
                    self.path.replace(self.path.with_suffix(".json.bad"))
                except OSError:
                    pass

    def get(self, peer_id):
        try:
            return int(self._data.get(str(peer_id), 0))
        except (TypeError, ValueError):
            return 0

    def set(self, peer_id, message_id):
        self._data[str(peer_id)] = int(message_id)
        self.save()

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".json.tmp")
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(self._data, fh, indent=2)
        os.replace(tmp, self.path)
