# telearchiver

Keep your own copy of your Telegram conversations, on your own disk, at a pace
Telegram will tolerate.

**Private, and unfinished.** Nothing here is released or supported. Whole
correspondences pass through it, which is why it is private.

## Where things live, and why it matters

Two places, and the split is the point.

**The program's own state is in `~/.telearchiver`.** Settings, credentials,
checkpoints, and the sign-in. None of that belongs in a synced folder.

The sign-in especially. A Telethon session file is a *logged-in session* —
anyone holding it can read Telegram as you. The tool this replaces wrote it
next to itself, in Dropbox, where it synced to the cloud and to every linked
device. It was the single most sensitive file the program touched and the one
least looked after.

If you have one of those, **Import an existing sign-in** copies it here so it
stops living in the synced folder. It copies rather than moves — taking away
a working sign-in and then failing would be a poor trade — so delete the
original yourself afterwards. You can also end the session outright from
Telegram under Settings, then Devices.

**The archive goes wherever you say.** It gets very large — 16GB of media in
the one this replaces — and that is a real reason to put it on another drive
or in a synced folder on purpose. Nothing else goes near it.

## What it writes

Per conversation:

```
<archive>/<Name>_<Type>_<id>/messages.jsonl   the record, one message a line
<archive>/<Name>_<Type>_<id>/messages.txt     the same thing, readable
<archive>/<Name>_<Type>_<id>/media/           files, named by message id
```

The folder name ends in the conversation's id, and that is not decoration.
Named by title alone, two chats called the same thing shared one file and
accumulated into each other permanently, with nothing afterwards to say which
line came from where.

Every message is written **with its id**, which is what makes re-running safe.
The checkpoint is then only an optimisation — lose it and you lose time, not
correctness. Text logs without ids had it the other way round: a lost
checkpoint meant a second copy of everything, indistinguishable from the first.

A file that is skipped — too large, or downloads switched off — is still
written down as having been there, with its size and the reason. Never
silently turned into the words "media message".

## Pace

There are limits and Telegram does not publish them. Reading years of history
as fast as possible gets you stopped.

So: a pause between messages, a longer one between downloads, both settings.
The window says roughly how long a thousand messages will take, because
"0.05 seconds" is an abstraction and "about a minute per thousand" is a
decision.

When Telegram does say slow down, it is **announced and waited out**, and the
walk resumes from where it stopped rather than starting over. Telethon sleeps
through short waits silently by default, which is why the old tool appeared to
hang mid-archive with nothing on screen. `flood_sleep_threshold=0` here, so
nothing is ever silent. A wait longer than ten minutes stops the run instead,
and says so — that is not a pause any more.

## Running it

```
python telearchiver.pyw
```

You need an API id and hash from my.telegram.org, under API development tools.
Those two cannot read anything on their own; they identify the program, not
you.

## Tests

```
python tests/run_all.py
```

Plain Python, no pytest. Telegram is faked — a real account is somebody's whole
correspondence and a rate limit a test suite would spend. The window test runs
on an isolated desktop, where it cannot take the foreground and drag a screen
reader into itself.

## Keeping real names out

`git commit` is guarded: `hooks/pre-commit` refuses staged content carrying a
string from a private list, and `hooks/commit-msg` refuses a commit message
that does. Turn them on with `git config core.hooksPath hooks`, and copy
`docs/forbidden-strings.example.txt` to `docs/private/forbidden-strings.txt`.
Neither prints what it found.
