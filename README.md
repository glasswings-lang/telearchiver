# telearchiver

Keep your own copy of your Telegram conversations, on your own disk, at a pace
Telegram will tolerate.

It's a small Windows program with one window. Choose a folder, press Start,
and it saves every conversation you're in: the messages, who sent them and
when, and the files. Run it again later and it picks up only what's new.

Built by a blind person, for screen reader users first: everything is
reachable by keyboard, every control is labelled, and if NVDA is running it
speaks progress as it goes.

## Getting it running

1. **Download** the latest release from the Releases page, unzip it anywhere,
   and run `telearchiver.exe`.
2. **Get your own API id and hash.** Sign in at my.telegram.org, choose API
   development tools, and create an app. Any name and short name will do. The
   page then shows an `api_id` (a number) and an `api_hash`. Put them in the
   two boxes at the top of the window. Every person uses their own; never
   share yours, and never use someone else's.
   (The same page lists a "Test configuration" and a "Production
   configuration". That's reference information. telearchiver uses ordinary
   Telegram.)
3. **Choose an archive folder** and press **Start archiving**. The first time,
   it asks for your phone number and the code Telegram sends you, and your
   two-step password if you have one. The password is never stored.

To leave some conversations out, press **Load my conversations**. Your
conversations appear in a list, one per line, read as their name and what
they are ("Family, group"). Ticked means archived; untick any you don't want,
with Space, then Save. Deleted accounts are in the list too, and two
conversations with the same name show their ids so you can tell them apart.
A conversation that's new since you last looked is archived by default, so
nothing new is missed; it shows up in the list after the next run, to untick
if you want.

That's it. Press the same button to stop; nothing is lost, and the next run
carries on from where this one stopped.

## While it runs

- **Everything it says is kept in the Status box,** newest at the top, each
  line with its time. NVDA stops speaking when you press a key, so anything
  you missed is there to read back. It keeps the last 500 lines.
- **Counts are always messages saved:** "Family, group: 9,214 messages
  already saved; looking for new ones", then "Family: 1,000 messages saved
  this run".
- **It's never quiet for long.** If 30 seconds pass with nothing said, it
  says what it's doing right now, for example "Still on Family: 9,214
  messages so far this run, now downloading a video, 300 MB."
- **Big files are announced,** 10 MB and up, with progress at a quarter,
  half and three quarters.
- **Links:** when someone posts a link, Telegram adds a preview, and some
  previews carry the whole file the link points to. The preview's picture is
  saved; the linked file is only fetched if you tick **Download files that
  links point to**, and is otherwise written down with its size.
- **No file is given up on without you choosing.** A file that fails is
  kept as owed, and every run tries owed files again first. A file that
  gets nothing for two minutes is tried once more; if it stalls again, it
  does what you chose under **When a file keeps stalling**: carry on and
  come back to it next run (the default), or stop the run there so you can
  decide, with everything before it saved.

## Where things live, and why it matters

Two places, and the split is the point.

**The program's own state is in a `.telearchiver` folder in your home
folder.** Settings, your API id and hash, how far each conversation has been
read, and the sign-in. None of that belongs in a synced folder (so not in dropbox or something else in the cloud).

The sign-in especially. It's a *logged-in session*: anyone holding that file
can read your Telegram as you. Some tools write it next to themselves, which
often means a synced folder, where it travels to the cloud and every linked
device. telearchiver never puts it anywhere near the archive.

If you already have a Telethon session file from another tool, **Import an
existing sign-in** copies it into the program's own folder. It copies rather
than moves, so delete the original yourself afterwards. You can also end any
session from Telegram, under Settings, then Devices.

**The archive goes wherever you say.** It can get very large, many gigabytes
once files are included, so think about the drive. If you choose a synced
folder (Dropbox, OneDrive), everything downloaded will be uploaded too. If you
don't want the files, untick **Download files as well**, or set a size limit:
a file skipped that way is still noted, with its size and the reason.

## What it writes

Each conversation gets its own folder inside your archive folder. The
folder's name is the conversation's name, what kind it is, and its id, joined
by underscores. For example:

- a chat with a person called Sam Lee: `Sam Lee_User_123456789`
- a group called Family: `Family_Group_-987654321`
- a channel called Daily News: `Daily News_Channel_-1001234567890`

The id on the end is what keeps two chats with the same name apart, so they
never end up mixed into one file.

Inside each folder:

- `messages.txt`: the conversation, readable, one message a line, like
  `[2026-12-04 05:30] Sam Lee: see you tomorrow`.
- `messages.jsonl`: the same messages as data, for programs. This is the
  real record; the readable copy is rebuilt from it.
- a `media` folder: the files people sent, named by the message they came
  in, like `msg_4821.jpg`.

Every message is written with its id, which is what makes running it again
safe: anything already saved is skipped, never saved twice. A file that isn't
downloaded is still written down as having been there, never silently turned
into the words "media message".

## Pace

Telegram has limits and doesn't publish them. Reading years of history as
fast as possible gets you stopped.

So there's a pause between messages and a longer one between downloads, both
adjustable, and the window says roughly how long a thousand messages will
take. When Telegram does say slow down, telearchiver says so, waits, and
carries on from where it was. A wait longer than ten minutes stops the run
instead, and says so; starting again later picks up where it stopped.

## Running from source

You need Python 3.10 or newer, then:

```
pip install telethon wxPython
python telearchiver.pyw
```

`.pyw` runs without a console window, so errors also have nowhere to go. Any
problem during a run is said in the window's Status box; to see everything,
run `python telearchiver.pyw` from a terminal.

## Tests

```
python tests/run_all.py
```

Plain Python, no pytest. Telegram is faked: a real account is somebody's whole
correspondence, and a test suite would spend its rate limit. Window tests run
on an isolated desktop, where they can't take the foreground and drag a screen
reader into them.

## For contributors: keeping real names out

`git commit` is guarded: `hooks/pre-commit` refuses staged content carrying a
string from a private list, and `hooks/commit-msg` refuses a commit message
that does. Turn them on with `git config core.hooksPath hooks`, and copy
`docs/forbidden-strings.example.txt` to `docs/private/forbidden-strings.txt`.
Neither prints what it found.

## Licence

CC0: no rights reserved. Do what you like with it. The ready-made program
bundles other people's work under their own licences (Telethon, wxPython,
Python, and NVDA's controller client); those are in the `licenses` folder
that comes with it.
