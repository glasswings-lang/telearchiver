"""Which conversations there are, and which ones to leave out (4 Dec 2026).

The window used to have two boxes of typed names, "only these" and "skip
these", matched as fragments of a title. That asked the person to know their
chats' names exactly, could not tell two chats with the same name apart, and
could not name a deleted account at all. The program has to fetch the list of
conversations anyway, so now it shows it: one line per conversation, ticked
means archived.

What is stored is the list of conversations LEFT OUT, by their unique id
(`skip_ids`), not the ones to archive. So a conversation that is new since
the list was last looked at is archived by default: nothing new is missed
because nobody had ticked it yet.

The list itself is kept in the config folder (`conversations.json`), refreshed
by the Load button and by every archive pass, so it shows straight away when
the window opens.
"""

import json
import os

import ta_paths

KIND_WORDS = {"User": "person", "Group": "group", "Megagroup": "group",
              "Supergroup": "group", "Channel": "channel", "Chat": "chat"}


def list_file():
    return ta_paths.config_dir() / "conversations.json"


def row(key, title, kind):
    return {"key": str(key), "title": str(title or ""), "kind": str(kind or "Chat")}


def load_list():
    """The last list of conversations seen, or [] if none yet."""
    path = list_file()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    out = []
    for r in data if isinstance(data, list) else []:
        if isinstance(r, dict) and r.get("key"):
            out.append(row(r.get("key"), r.get("title"), r.get("kind")))
    return out


def save_list(rows):
    path = ta_paths.ensure_dir(list_file().parent) / list_file().name
    tmp = path.with_suffix(".json.tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump([row(r["key"], r["title"], r["kind"]) for r in rows], fh,
                  indent=2, ensure_ascii=False)
    os.replace(tmp, path)


def labels(rows):
    """How each conversation is read out: its name and what it is. Two with
    the same name get their id as well, so they can be told apart."""
    counts = {}
    for r in rows:
        k = r["title"].casefold()
        counts[k] = counts.get(k, 0) + 1
    out = []
    for r in rows:
        text = "%s, %s" % (r["title"] or "(no name)",
                           KIND_WORDS.get(r["kind"], "chat"))
        if counts[r["title"].casefold()] > 1:
            text += ", id %s" % r["key"]
        out.append(text)
    return out


def _legacy_wanted(title, values):
    """The old typed lists, still honoured until the list has been seen."""
    low = (title or "").casefold()
    only = [x.casefold() for x in (values.get("only_chats") or []) if str(x).strip()]
    skip = [x.casefold() for x in (values.get("skip_chats") or []) if str(x).strip()]
    if only and not any(x in low for x in only):
        return False
    return not any(x in low for x in skip)


def wanted(key, title, values):
    """Whether this conversation is archived: not if it's been left out by
    id, and not if the old typed lists (from before the list existed) say
    so. Anything else is, new conversations included."""
    if str(key) in set(str(k) for k in (values.get("skip_ids") or [])):
        return False
    return _legacy_wanted(title, values)


def carry_over(rows, values):
    """The skip ids the old typed lists add up to, over these conversations.

    Run once the list is known, so whatever the person had typed becomes
    unticked lines they can see, and the typed lists can go."""
    skip = set(str(k) for k in (values.get("skip_ids") or []))
    for r in rows:
        if not _legacy_wanted(r["title"], values):
            skip.add(r["key"])
    return sorted(skip)
