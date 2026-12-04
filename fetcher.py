"""The run itself: walk the conversations, save what is new, say what happened.

Safe to stop and safe to re-run, and those are the same property. Every
message is written with its id, so a second pass over ground already covered
adds nothing — which is what makes the checkpoint an optimisation rather than
the one thing standing between you and a ruined archive. The tool this
replaces had it the other way round.

The session lives in the config directory, never beside the archive. See
`ta_paths` for why that is the most important line in this project.
"""

import asyncio
import os

import archive as archive_mod
import conversations as conv_list
import resume
import settings as settings_mod
import ta_paths
import telegram_api as tg


# A file at least this big is announced before it downloads, with progress
# as it goes (4 Dec 2026: a run sat silent for over ten minutes on one file).
BIG_FILE_BYTES = 10 * 1024 * 1024
# A download that gets no new bytes for this long has stalled: it's given up
# on and tried once more, then written down as stopped partway.
STALL_SECONDS = 120


class DownloadStalled(Exception):
    """No bytes arrived for STALL_SECONDS."""


class HaltForDecision(tg.Stopped):
    """A file stalled twice and the person chose to stop the run there, so
    they can decide. The message it came in is NOT saved yet, so the next
    run starts from that same file."""

    def __init__(self, text):
        super().__init__(text)
        self.text = text


def size_words(n):
    mb = n / (1024 * 1024)
    if mb >= 1024:
        return "%.1f GB" % (mb / 1024)
    return "%d MB" % max(1, round(mb))


class Run:
    """One archiving pass. Reports through `on_status`, stops when asked."""

    def __init__(self, values=None, on_status=None, nap=None):
        self.values = values if values is not None else settings_mod.load()
        self._report = on_status or (lambda _t: None)
        self._stop = False
        # What it's doing right now, for "Still on ..." after a quiet spell
        # (4 Dec 2026: a run went quiet for ages and nobody could tell
        # whether it was working).
        self.now_doing = None
        self.quiet_seconds = 30.0
        self.quiet_check = 5.0
        self._last_said = 0.0
        self.pacer = tg.Pacer(on_status=self.on_status, nap=nap,
                              should_stop=lambda: self._stop)
        self.saved = 0
        self.media_saved = 0
        self.conversations = 0
        # How long a download may go without new bytes, and how often that's
        # checked. Settable so tests don't wait two real minutes.
        self.stall_seconds = STALL_SECONDS
        self.check_every = 5.0
        # Files that didn't come this run: kept as owed, tried again next run.
        self.still_owed = 0
        self.halted = None

    def stop(self):
        self._stop = True

    def on_status(self, text):
        """Every progress line goes through here, so the quiet-spell check
        knows when something was last said."""
        try:
            self._last_said = asyncio.get_running_loop().time()
        except RuntimeError:
            pass
        self._report(text)

    def _doing(self, title=None, saved=None, what=None):
        d = self.now_doing or {}
        if title is not None:
            d["title"] = title
        if saved is not None:
            d["saved"] = saved
        if what is not None:
            d["what"] = what
        self.now_doing = d

    async def _say_when_quiet(self):
        """If nothing has been said for quiet_seconds, say what's happening."""
        loop = asyncio.get_running_loop()
        self._last_said = loop.time()
        while True:
            await asyncio.sleep(self.quiet_check)
            d = self.now_doing
            if d and loop.time() - self._last_said >= self.quiet_seconds:
                self.on_status("Still on %s: %s message%s so far this run, now %s."
                               % (d.get("title", "?"), "{:,}".format(d.get("saved", 0)),
                                  "" if d.get("saved", 0) == 1 else "s",
                                  d.get("what", "working")))

    # --- one conversation -------------------------------------------------

    async def one_conversation(self, client, entity, checkpoints, root):
        title = tg.entity_title(entity)
        kind = tg.entity_kind(entity)
        key = tg.peer_key(entity)
        conv = archive_mod.Conversation(root, title, kind, key)

        from_id = resume.resume_point(checkpoints.get(key),
                                      conv.highest_id())
        before = len(conv.known_ids())
        kind_word = conv_list.KIND_WORDS.get(kind, "chat")
        if before:
            self.on_status("%s, %s: %s message%s already saved; looking for "
                           "new ones." % (title, kind_word, "{:,}".format(before),
                                          "" if before == 1 else "s"))
        else:
            self.on_status("%s, %s: nothing saved yet; starting from the "
                           "beginning." % (title, kind_word))
        self._doing(title=title, saved=0, what="reading the next message")

        pause_msg = float(self.values.get("pause_between_messages") or 0)
        pause_media = float(self.values.get("pause_between_media") or 0)
        want_media = bool(self.values.get("download_media", True))
        cap_mb = int(self.values.get("max_media_mb") or 0)

        added = 0
        media_here = 0
        highest = from_id

        if want_media:
            media_here += await self._retry_owed(client, entity, conv, title,
                                                 cap_mb, pause_media)

        # An outer loop, because a flood-wait almost always arrives DURING
        # the iteration rather than when it is set up -- and an async
        # generator cannot be resumed once it has raised. So the iterator is
        # rebuilt from wherever we got to, which is safe precisely because
        # every message is written with its id.
        from telethon.errors import FloodWaitError
        while True:
            if self._stop:
                raise tg.Stopped()
            batch = []
            try:
                async for message in client.iter_messages(
                        entity, min_id=highest, reverse=True):
                    if self._stop:
                        raise tg.Stopped()
                    self._doing(saved=added + len(batch),
                                what="reading the next message")
                    sender_name = await self._sender_name(client, message)
                    try:
                        media = await self._media_for(client, message, conv,
                                                      title, want_media,
                                                      cap_mb, pause_media)
                    except HaltForDecision:
                        # Everything before this message is kept; this one
                        # isn't, so the next run starts from this file.
                        if batch:
                            added += self._flush(conv, batch, checkpoints,
                                                 key, highest)
                            batch = []
                        if added and self.values.get("write_text", True):
                            conv.rebuild_text()
                        self.saved += added
                        self.media_saved += media_here
                        raise
                    if media and media.get("saved_as"):
                        media_here += 1
                    batch.append(tg.to_dict(message, sender_name, media))
                    self._doing(saved=added + len(batch),
                                what="reading the next message")
                    highest = max(highest,
                                  int(getattr(message, "id", 0) or 0))
                    if len(batch) >= 100:
                        added += self._flush(conv, batch, checkpoints, key,
                                             highest)
                        batch = []
                        self.on_status("%s: %s messages saved this run."
                                       % (title, "{:,}".format(added)))
                    await self.pacer.pause(pause_msg)
            except FloodWaitError as e:
                # Save what we have before waiting. A pause is not a reason
                # to hold a hundred messages in memory and lose them if the
                # run is stopped during it.
                if batch:
                    added += self._flush(conv, batch, checkpoints, key,
                                         highest)
                seconds = int(getattr(e, "seconds", 0) or 0)
                if seconds > self.pacer.long_wait:
                    self.on_status(
                        "Telegram wants %d minutes before it will give any "
                        "more of %s. Stopping here rather than appearing to "
                        "hang. Everything so far is saved, and starting "
                        "again picks up where this stopped."
                        % (round(seconds / 60), title))
                    return added
                self.pacer.waits += 1
                self.pacer.seconds_waited += seconds + self.pacer.margin
                self.on_status(
                    "Telegram asked us to slow down partway through %s. "
                    "Waiting %d seconds, then carrying on from message %d. "
                    "Nothing is lost." % (title, seconds, highest))
                await self.pacer.pause(seconds + self.pacer.margin)
                continue
            if batch:
                added += self._flush(conv, batch, checkpoints, key, highest)
            break

        if added:
            if self.values.get("write_text", True):
                conv.rebuild_text()
            self.on_status("%s: %d new message%s, %d file%s."
                           % (title, added, "" if added == 1 else "s",
                              media_here, "" if media_here == 1 else "s"))
        self.saved += added
        self.media_saved += media_here
        return added

    async def _media_for(self, client, message, conv, title, want_media,
                         cap_mb, pause_media):
        """What to record about an attachment, and whether to fetch it.

        A file that is not downloaded is still written down as having been
        there. The old version turned everything it skipped into the words
        "<Media Message>", which is indistinguishable from a file that failed
        and from one that was never noticed.
        """
        kindword = tg.media_kind(message)
        if not kindword:
            return None
        media = {"kind": kindword}
        size = tg.media_bytes(message)
        if size:
            media["bytes"] = size
        if not want_media:
            media["not_saved"] = "downloads are switched off"
            return media
        if kindword == "link preview":
            return await self._link_preview(client, message, conv, title,
                                            media, size, pause_media)
        if cap_mb and size and size > cap_mb * 1024 * 1024:
            media["not_saved"] = "larger than the %d MB limit" % cap_mb
            return media
        saved, why = await self._download(client, message, conv, title,
                                          size, kindword)
        if saved:
            media["saved_as"] = saved
        else:
            # Never given up on (4 Dec 2026): it's owed, and every run tries
            # owed files again before anything new.
            media["not_saved"] = ("not downloaded yet: %s; the next run "
                                  "tries it again" % (why or "download failed"))
            media["owed"] = True
            self.still_owed += 1
        await self.pacer.pause(pause_media)
        return media

    async def _retry_owed(self, client, entity, conv, title, cap_mb,
                          pause_media):
        """Try again every file this conversation still owes. Returns how
        many came this time."""
        owed = [m for m in conv.read_all()
                if isinstance(m.get("media"), dict) and m["media"].get("owed")]
        if not owed:
            return 0
        self.on_status("%s: trying %d file%s again that didn't come before."
                       % (title, len(owed), "" if len(owed) == 1 else "s"))
        ids = [int(m["id"]) for m in owed]
        found = await self.pacer.run(
            lambda: client.get_messages(entity, ids=ids),
            "fetching files owed from %s" % title)
        by_id = {int(getattr(m, "id", 0) or 0): m for m in (found or []) if m}
        updates, came = {}, 0
        for record in owed:
            mid = int(record["id"])
            message = by_id.get(mid)
            if message is None:
                media = dict(record["media"])
                media.pop("owed", None)
                media["not_saved"] = ("the message is gone from Telegram, so "
                                      "its file can't be fetched")
                updates[mid] = media
                continue
            media = await self._media_for(client, message, conv, title, True,
                                          cap_mb, pause_media)
            if media and media.get("saved_as"):
                came += 1
            if media:
                updates[mid] = media
        if updates:
            conv.update_media(updates)
            if self.values.get("write_text", True):
                conv.rebuild_text()
        if came:
            self.on_status("%s: %d owed file%s came this time."
                           % (title, came, "" if came == 1 else "s"))
        return came

    def _flush(self, conv, batch, checkpoints, key, highest):
        added, _skipped = conv.add(batch)
        # The checkpoint moves only after the messages are on disk. The other
        # order loses whatever was in flight, silently, and looks like success.
        if highest:
            checkpoints.set(key, highest)
        return added

    async def _sender_name(self, client, message):
        try:
            sender = await self.pacer.run(message.get_sender,
                                          "finding out who spoke")
        except Exception:
            return None
        if sender is None:
            return None
        return tg.entity_title(sender)

    async def _link_preview(self, client, message, conv, title, media, size,
                            pause_media):
        """A link someone posted. Its preview picture is saved; the file the
        link points to is fetched only with "Download files that links point
        to" ticked, and otherwise written down with its size."""
        web = getattr(message, "web_preview", None)
        url = getattr(web, "url", None)
        if url:
            media["url"] = url
        linked = getattr(web, "document", None)
        picture = getattr(web, "photo", None)
        cap_mb = int(self.values.get("max_media_mb") or 0)
        too_big = bool(cap_mb and size and size > cap_mb * 1024 * 1024)
        if (linked is not None and self.values.get("download_linked_files")
                and not too_big):
            saved, why = await self._download(client, message, conv, title,
                                              size, "file a link points to")
            if saved:
                media["saved_as"] = saved
            else:
                media["not_saved"] = ("not downloaded yet: %s; the next run "
                                      "tries it again"
                                      % (why or "download failed"))
                media["owed"] = True
                self.still_owed += 1
            await self.pacer.pause(pause_media)
            return media
        if linked is not None and too_big:
            media["linked_not_saved"] = (
                "the file this link points to (%s) isn't downloaded: it's "
                "larger than the %d MB limit" % (size_words(size), cap_mb))
        elif linked is not None:
            media["linked_not_saved"] = (
                "the file this link points to%s isn't downloaded, because "
                "Download files that links point to is off"
                % ((" (%s)" % size_words(size)) if size else ""))
        if picture is not None:
            saved, _why = await self._download(client, message, conv, title,
                                               0, "link preview picture",
                                               what=picture)
            if saved:
                media["saved_as"] = saved
            await self.pacer.pause(pause_media)
        if not media.get("saved_as") and not media.get("linked_not_saved"):
            media["not_saved"] = "nothing to save but the link itself"
        return media

    async def _download(self, client, message, conv, title, size=0,
                        kind="file", what=None):
        """Fetch one file. Returns (saved name, None) or (None, why not).

        Never silent (4 Dec 2026): a big file is announced with its size,
        then a quarter, half and three quarters done; a download that gets
        no new bytes for STALL_SECONDS is given up on and tried once more,
        and if it stalls again it's written down as stopped partway and the
        run carries on. Before this, one stalled file hung a run for as long
        as anyone waited, with nothing said and nothing saved.
        """
        name = "msg_%s" % getattr(message, "id", "unknown")
        big = bool(size and size >= BIG_FILE_BYTES)
        article = "an" if kind[:1] in "aeiou" else "a"
        self._doing(what="downloading %s %s%s" % (
            article, kind, (", %s" % size_words(size)) if size else ""))
        if big:
            self.on_status("Downloading a %s %s from %s. Progress follows."
                           % (size_words(size), kind, title))
        minutes = max(1, round(self.stall_seconds / 60))
        for attempt in (1, 2):
            try:
                path = await self.pacer.run(
                    lambda: self._watched_download(client, what or message,
                                                   conv, name, title, big),
                    "downloading a file from %s" % title)
            except tg.Stopped:
                raise
            except DownloadStalled:
                self._remove_partial(conv, name)
                if attempt == 1:
                    self.on_status(
                        "A %s from %s stopped coming in: nothing for %d "
                        "minute%s. Trying it once more."
                        % (kind, title, minutes, "" if minutes == 1 else "s"))
                    continue
                if self.values.get("on_stall") == "stop":
                    text = ("A %s from %s stalled twice, so the run stops "
                            "here, as you chose, for you to decide. Everything "
                            "before it is saved, and the next run starts from "
                            "this file." % (kind, title))
                    self.on_status(text)
                    self.halted = text
                    raise HaltForDecision(text)
                self.on_status(
                    "It stalled again. That %s is kept as owed and tried again "
                    "next run, and the archive carries on." % kind)
                return None, ("it stalled twice (no progress for %d minute%s)"
                              % (minutes, "" if minutes == 1 else "s"))
            except Exception as e:
                self.on_status("A file from %s could not be downloaded: %s"
                               % (title, e))
                return None, "download failed: %s" % e
            if not path:
                return None, "download failed"
            if big:
                self.on_status("Done: the %s from %s." % (kind, title))
            return os.path.basename(path), None
        return None, "download failed"

    async def _watched_download(self, client, message, conv, name, title,
                                big):
        """download_media, watched: progress said for a big file, and a stall
        (no new bytes for stall_seconds) raises DownloadStalled. A request to
        stop is answered within check_every seconds, mid-file."""
        loop = asyncio.get_running_loop()
        state = {"last": loop.time(), "said": 0}
        words = ["", "a quarter", "half", "three quarters"]

        def progress(done, total):
            state["last"] = loop.time()
            if big and total:
                q = int(done * 4 / total)
                if 1 <= q <= 3 and q > state["said"]:
                    state["said"] = q
                    self.on_status("%s: %s of the %s done."
                                   % (title, words[q], size_words(total)))

        task = asyncio.ensure_future(client.download_media(
            message, file=str(conv.media_dir / name),
            progress_callback=progress))
        try:
            while True:
                done, _ = await asyncio.wait({task}, timeout=self.check_every)
                if task in done:
                    return task.result()
                if self._stop:
                    raise tg.Stopped()
                if loop.time() - state["last"] > self.stall_seconds:
                    raise DownloadStalled()
        finally:
            if not task.done():
                task.cancel()
                try:
                    await task
                except BaseException:
                    pass

    @staticmethod
    def _remove_partial(conv, name):
        """A stalled download can leave part of a file behind; it must not
        look like a saved one."""
        for p in conv.media_dir.glob(name + "*"):
            try:
                p.unlink()
            except OSError:
                pass

    # --- the whole run ----------------------------------------------------

    async def go(self, client):
        quiet = asyncio.ensure_future(self._say_when_quiet())
        try:
            return await self._go(client)
        finally:
            quiet.cancel()
            try:
                await quiet
            except BaseException:
                pass

    async def _go(self, client):
        root = settings_mod.archive_dir(self.values)
        checkpoints = archive_mod.Checkpoints(ta_paths.checkpoint_file())
        self.on_status("Asking Telegram what conversations there are...")
        dialogs = await self.pacer.run(client.get_dialogs,
                                       "listing your conversations")
        pause_chat = float(self.values.get("pause_between_chats") or 0)
        # Every pass refreshes the list the window shows, since it has it.
        rows = [conv_list.row(tg.peer_key(d.entity), tg.entity_title(d.entity),
                              tg.entity_kind(d.entity)) for d in dialogs]
        try:
            conv_list.save_list(rows)
        except OSError:
            pass
        wanted = [d for d in dialogs
                  if conv_list.wanted(tg.peer_key(d.entity),
                                      tg.entity_title(d.entity), self.values)]
        self.on_status("%d conversation%s to go through, of %d."
                       % (len(wanted), "" if len(wanted) == 1 else "s",
                          len(dialogs)))
        for dialog in wanted:
            if self._stop:
                break
            try:
                await self.one_conversation(client, dialog.entity,
                                            checkpoints, root)
            except HaltForDecision:
                break
            except tg.Stopped:
                break
            except Exception as e:
                # Named, never swallowed. The old version printed that it had
                # saved a conversation it had in fact given up on.
                self.on_status("Stopped on %s: %s. Moving to the next one; "
                               "this one resumes where it left off."
                               % (tg.entity_title(dialog.entity), e))
            self.conversations += 1
            await self.pacer.pause(pause_chat)
        return self.summary()

    def summary(self):
        bits = ["Done. %d message%s saved across %d conversation%s, and %d "
                "file%s."
                % (self.saved, "" if self.saved == 1 else "s",
                   self.conversations, "" if self.conversations == 1 else "s",
                   self.media_saved, "" if self.media_saved == 1 else "s")]
        if self.pacer.waits:
            bits.append("Telegram asked us to slow down %d time%s, costing "
                        "about %d seconds of waiting."
                        % (self.pacer.waits,
                           "" if self.pacer.waits == 1 else "s",
                           round(self.pacer.seconds_waited)))
        if self.still_owed:
            bits.append("%d file%s didn't come this time; the next run tries "
                        "%s again." % (self.still_owed,
                                       "" if self.still_owed == 1 else "s",
                                       "it" if self.still_owed == 1 else "them"))
        if self.halted:
            bits.append(self.halted)
        elif self._stop:
            bits.append("Stopped early, at your request. Nothing is lost.")
        return " ".join(bits)


async def run_with_client(values, on_status, should_stop=None):
    """Connect, sign in if needed, and archive. Returns the summary line."""
    from telethon import TelegramClient
    api_id, api_hash = settings_mod.load_credentials()
    if not api_id or not api_hash:
        return ("No Telegram API credentials yet. They come from "
                "my.telegram.org and go in the two boxes above.")
    run = Run(values, on_status)
    if should_stop is not None:
        run.pacer.should_stop = should_stop
    client = TelegramClient(
        str(ta_paths.session_path()), int(api_id), api_hash,
        # Never sleep through a flood-wait silently. The whole point.
        flood_sleep_threshold=0)
    async with client:
        return await run.go(client)


def run_blocking(values, on_status, should_stop=None):
    """For calling from a worker thread."""
    return asyncio.run(run_with_client(values, on_status, should_stop))
