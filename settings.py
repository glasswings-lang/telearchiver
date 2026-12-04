"""What the program knows, and where the credentials are not.

Everything except `api_id` and `api_hash` lives in `settings.json`. Those two
live in their own file for the same reason the Kindroid key does in the
sibling project: `settings.json` is the file that gets pasted into a chat when
asking for help.

The pacing settings are here and they are the point of the rewrite. The tool
this replaces sprinted at Telegram until Telegram stopped it, and then hung
with nothing on screen -- Telethon sleeps through a short flood-wait silently
by default, so the program looked dead. Going slower on purpose and saying so
out loud is better than going fast and stopping.

Reads are forgiving: a settings file that will not parse is quarantined aside
rather than deleted. Losing the pacing numbers is annoying; losing the line
that says where 16GB of archive lives, silently, is worse.
"""

import json
import os
import time

import ta_paths

DEFAULTS = {
    # Where the archive goes. Big on purpose, so this one MAY be a synced or
    # external drive -- unlike anything in the config directory.
    "archive_dir": "",
    # Pacing. Deliberately cautious.
    "pause_between_messages": 0.05,   # seconds
    "pause_between_media": 0.5,
    "pause_between_chats": 2.0,
    "download_media": True,
    # A link preview's picture is saved; the file a link points to (a whole
    # video behind a link, say) only when this is on. Off, it's written down
    # with its size.
    "download_linked_files": False,
    # Media above this is recorded but not downloaded. 0 means no limit.
    "max_media_mb": 0,
    # Conversations left out, by unique id (conversations.py). Everything
    # else is archived, including conversations new since the list was seen.
    "skip_ids": [],
    # The old typed name lists, from before the window listed conversations.
    # Still honoured, and turned into skip_ids once the list is known.
    "only_chats": [],
    "skip_chats": [],
    # When a file stalls twice: "later" keeps it as owed and carries on (the
    # next run tries it again); "stop" ends the run there so the person can
    # decide. Nothing is ever given up on without the person choosing it.
    "on_stall": "later",
    # Behaviour
    "write_text": True,
    "speak_status": True,
}


def _atomic_write_json(path, data):
    """Write via a temp file in the same directory, then replace.

    The tool this replaces rewrote a single checkpoint file, holding every
    conversation's position, in place on every batch. A crash mid-write would
    have corrupted all of them at once -- and the text logs carry no message
    ids, so re-running after that would have appended a second copy of
    everything with no way to tell which was which.
    """
    path = ta_paths.ensure_dir(path.parent) / path.name
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


def load():
    """Current settings, defaults filled in for anything missing."""
    path = ta_paths.config_file()
    out = dict(DEFAULTS)
    if not path.exists():
        return out
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        # Unreadable is not the same as invalid. An antivirus hold or a
        # transient lock is no reason to move someone's settings aside.
        return out
    try:
        data = json.loads(text)
    except Exception:
        try:
            path.replace(path.with_suffix(".json.bad-%d" % int(time.time())))
        except OSError:
            pass
        return out
    if isinstance(data, dict):
        out.update({k: v for k, v in data.items() if k in DEFAULTS})
    return out


def save(values):
    """Persist settings. Unknown keys are dropped rather than stored."""
    data = {k: v for k, v in (values or {}).items() if k in DEFAULTS}
    merged = dict(DEFAULTS)
    merged.update(data)
    for key in ("pause_between_messages", "pause_between_media",
                "pause_between_chats"):
        try:
            merged[key] = max(0.0, float(merged[key]))
        except (TypeError, ValueError):
            merged[key] = DEFAULTS[key]
    try:
        merged["max_media_mb"] = max(0, int(merged["max_media_mb"]))
    except (TypeError, ValueError):
        merged["max_media_mb"] = 0
    merged["only_chats"] = _clean_list(merged.get("only_chats"))
    merged["skip_chats"] = _clean_list(merged.get("skip_chats"))
    merged["skip_ids"] = _clean_list(merged.get("skip_ids"))
    if merged.get("on_stall") not in ("later", "stop"):
        merged["on_stall"] = "later"
    _atomic_write_json(ta_paths.config_file(), merged)
    return merged


def _clean_list(raw):
    out, seen = [], set()
    for item in (raw or []):
        value = str(item).strip()
        if value and value.casefold() not in seen:
            seen.add(value.casefold())
            out.append(value)
    return out


def load_credentials():
    """(api_id, api_hash). Environment first, then their own file."""
    env_id = (os.environ.get("TELEGRAM_API_ID") or "").strip()
    env_hash = (os.environ.get("TELEGRAM_API_HASH") or "").strip()
    if env_id and env_hash:
        return env_id, env_hash
    path = ta_paths.credentials_file()
    if not path.exists():
        return "", ""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return "", ""
    return (str(data.get("api_id") or "").strip(),
            str(data.get("api_hash") or "").strip())


def save_credentials(api_id, api_hash):
    _atomic_write_json(ta_paths.credentials_file(),
                       {"api_id": str(api_id or "").strip(),
                        "api_hash": str(api_hash or "").strip()})


def archive_dir(values=None):
    values = values if values is not None else load()
    chosen = (values.get("archive_dir") or "").strip()
    return ta_paths.ensure_dir(chosen or ta_paths.default_archive_dir())


def wanted(name, values=None):
    """Whether a conversation should be archived, by its typed name alone.

    The old rule, for the typed lists from before the window listed
    conversations; the archive pass uses conversations.wanted, which goes
    by id first.

    Both lists apply: `only_chats`, when it has anything, narrows to those;
    `skip_chats` then takes out any that match it. (Until 4 Dec 2026 the
    skip list was silently ignored whenever the only list had anything in
    it; nothing said so but a hint, and nothing tested either list.)
    Matching is case-insensitive substring, so a fragment of a title is
    enough and nobody has to type it exactly.
    """
    values = values if values is not None else load()
    low = (name or "").casefold()
    only = [x.casefold() for x in (values.get("only_chats") or []) if x.strip()]
    skip = [x.casefold() for x in (values.get("skip_chats") or []) if x.strip()]
    if only and not any(x in low for x in only):
        return False
    return not any(x in low for x in skip)
