"""The window. This is the whole program as far as anyone using it is
concerned.

Accessibility rules, carried from Hearthkin and kindroid-to-telegram because
they were learned the hard way and none of them are optional:

  * A StaticText immediately before a control is the only thing wxMSW takes an
    accessible name from. SetName() on the control does nothing.
  * Which means a StaticText used as a *hint* is read as the name of whatever
    follows it, and its own words reach nobody. Hints go in read-only
    multiline TextCtrls, which are tab-reachable and read as their own thing.
  * Every control gets an Alt accelerator, and no two collide.
  * Nothing steals focus. Long work happens on a thread.
  * **No button disables itself while working.** A disabled control announces
    itself as "unavailable" on the control you are standing on, at the moment
    you are waiting to hear what happened -- which reads as failure. A
    successful connection test once reported itself as exactly that one word.
  * Every line written to the status box is spoken, because a box further
    down the tab order that nothing sends you to has stored the answer, not
    delivered it.
"""

import os
import shutil
import threading

import wx

import conversations as conv_list
import settings as settings_mod
import speech
import ta_paths
from ticklist import TickList


def describe_pace(values):
    """Roughly how long a thousand messages will take, in words.

    A pause in seconds is an abstraction; "about four minutes per thousand
    messages" is a decision someone can actually make.
    """
    per = float(values.get("pause_between_messages") or 0)
    if per <= 0:
        return ("No pause between messages. Fastest, and the most likely to "
                "be told to slow down.")
    seconds = per * 1000
    if seconds < 90:
        return "About %d seconds per thousand messages." % round(seconds)
    return "About %d minutes per thousand messages." % round(seconds / 60)


class SignInDialog(wx.Dialog):
    """Phone, then the code Telegram sends, then a password if there is one.

    Only needed once. The session it produces lives in the config directory,
    never beside the archive.
    """

    def __init__(self, parent, prompt, title, password=False):
        super().__init__(parent, title=title)
        panel = wx.Panel(self)
        outer = wx.BoxSizer(wx.VERTICAL)
        outer.Add(SettingsFrame._hint(panel, prompt, name="What is needed",
                                      height=72),
                  flag=wx.EXPAND | wx.ALL, border=8)
        label = wx.StaticText(panel, label="&Answer:")
        outer.Add(label, flag=wx.LEFT | wx.RIGHT | wx.TOP, border=8)
        style = wx.TE_PASSWORD if password else 0
        self.field = wx.TextCtrl(panel, style=style)
        outer.Add(self.field, flag=wx.EXPAND | wx.LEFT | wx.RIGHT, border=8)
        row = wx.BoxSizer(wx.HORIZONTAL)
        row.Add(wx.Button(panel, wx.ID_OK, label="&Continue"),
                flag=wx.RIGHT, border=6)
        row.Add(wx.Button(panel, wx.ID_CANCEL, label="Ca&ncel"))
        outer.Add(row, flag=wx.ALL, border=8)
        panel.SetSizer(outer)
        outer.SetSizeHints(self)
        self.Fit()
        self.field.SetFocus()

    def answer(self):
        return self.field.GetValue().strip()


class SettingsFrame(wx.Frame):
    def __init__(self, parent=None):
        super().__init__(parent, title="Telegram Archiver",
                         style=wx.DEFAULT_FRAME_STYLE)
        self._values = settings_mod.load()
        self._run = None
        self._thread = None
        panel = wx.Panel(self)
        outer = wx.BoxSizer(wx.VERTICAL)

        outer.Add(self._hint(
            panel,
            "Keeps a copy of your Telegram conversations on your own disk: "
            "one folder each, the messages as a record and as something "
            "readable, and the files people sent. Safe to stop at any time "
            "and safe to run again — it only ever fetches what is new.",
            name="About this window", height=80),
            flag=wx.EXPAND | wx.ALL, border=8)

        api_id, api_hash = settings_mod.load_credentials()
        self.id_field = self._field(
            panel, outer, "API &id:", api_id,
            "From my.telegram.org, under API development tools. A number. "
            "Kept in its own file, away from the settings.")
        self.hash_field = self._field(
            panel, outer, "API &hash:", api_hash,
            "From the same page. This cannot read anything on its own — it "
            "identifies the program, not you. The thing that can read your "
            "messages is the sign-in, and that is kept in "
            + str(ta_paths.session_dir()) + ", never beside the archive.")

        row = wx.BoxSizer(wx.HORIZONTAL)
        lbl = wx.StaticText(panel, label="Archive &folder:")
        outer.Add(lbl, flag=wx.LEFT | wx.RIGHT | wx.TOP, border=8)
        self.dir_field = wx.TextCtrl(
            panel, value=self._values.get("archive_dir", "")
            or str(ta_paths.default_archive_dir()))
        browse = wx.Button(panel, label="&Browse…")
        browse.Bind(wx.EVT_BUTTON, self._on_browse)
        row.Add(self.dir_field, proportion=1,
                flag=wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, border=6)
        row.Add(browse, flag=wx.ALIGN_CENTER_VERTICAL)
        outer.Add(row, flag=wx.EXPAND | wx.LEFT | wx.RIGHT, border=8)
        outer.Add(self._hint(
            panel,
            "Where the conversations go. This one CAN be a synced or "
            "external drive — an archive with files in it gets very large, "
            "and that is a real reason to put it elsewhere. Nothing else "
            "this program keeps goes anywhere near it.",
            name="Archive folder hint", height=64),
            flag=wx.EXPAND | wx.ALL, border=8)

        self.pause_field = self._field(
            panel, outer, "&Pause between messages, in seconds:",
            str(self._values.get("pause_between_messages", 0.05)),
            "Going slower on purpose beats going fast and being stopped. "
            "Telegram's limits are not published and they are not generous "
            "to a program reading years of history as fast as it can.")
        self.media_pause_field = self._field(
            panel, outer, "Pause between file &downloads, in seconds:",
            str(self._values.get("pause_between_media", 0.5)),
            "Downloads count against the limits far more heavily than "
            "reading text does.")

        self.media_box = wx.CheckBox(panel, label="Download files as we&ll "
                                                 "as text")
        self.media_box.SetValue(bool(self._values.get("download_media", True)))
        outer.Add(self.media_box, flag=wx.ALL, border=8)

        self.linked_box = wx.CheckBox(
            panel, label="Download files that links poin&t to")
        self.linked_box.SetValue(
            bool(self._values.get("download_linked_files", False)))
        outer.Add(self.linked_box, flag=wx.LEFT | wx.RIGHT, border=8)
        outer.Add(self._hint(
            panel,
            "When someone posts a link, Telegram adds a preview, and some "
            "previews carry the whole file the link points to, a video say. "
            "The preview's picture is always saved. The linked file is only "
            "fetched with this ticked; otherwise it's written down with its "
            "size, so you can see it was there.",
            name="Download files that links point to hint", height=80),
            flag=wx.EXPAND | wx.ALL, border=8)

        self.cap_field = self._field(
            panel, outer, "S&kip files larger than, in MB:",
            str(self._values.get("max_media_mb", 0)),
            "0 means no limit. A file that is skipped is still written down "
            "as having been there, with its size and the reason — never "
            "silently turned into the words 'media message'.")

        # What happens when a file keeps stalling (4 Dec 2026): the person's
        # choice, never the program's. Nothing is given up on for good.
        stall_lbl = wx.StaticText(panel, label="&When a file keeps stalling:")
        outer.Add(stall_lbl, flag=wx.LEFT | wx.RIGHT | wx.TOP, border=8)
        self.stall_choice = wx.Choice(panel, choices=[
            "Come back to it next run, and carry on",
            "Stop the run there, so I can decide"])
        self.stall_choice.SetSelection(
            1 if self._values.get("on_stall") == "stop" else 0)
        outer.Add(self.stall_choice, flag=wx.LEFT | wx.RIGHT, border=8)
        outer.Add(self._hint(
            panel,
            "A file that gets nothing for two minutes is tried once more. If "
            "it stalls again: either the archive carries on and that file is "
            "kept as owed, tried again at the start of the next run; or the "
            "run stops there, with everything before it saved, and starts "
            "from that file next time. Files that fail for any other reason "
            "are kept as owed too. Nothing is dropped for good.",
            name="When a file keeps stalling hint", height=80),
            flag=wx.EXPAND | wx.ALL, border=8)

        # Which conversations (4 Dec 2026): a list of the real ones to tick,
        # in place of two boxes of typed names. Ticked means archived.
        conv_lbl = wx.StaticText(
            panel, label="Con&versations to archive (Space ticks or unticks):")
        outer.Add(conv_lbl, flag=wx.LEFT | wx.RIGHT | wx.TOP, border=8)
        self.conv_list = TickList(panel, "Conversations")
        self.conv_list.SetMinSize((-1, 160))
        self.conv_list.Bind(wx.EVT_CHECKLISTBOX, self._on_conv_tick)
        outer.Add(self.conv_list, flag=wx.EXPAND | wx.LEFT | wx.RIGHT,
                  border=8)
        self.load_btn = wx.Button(panel, label="L&oad my conversations")
        self.load_btn.Bind(wx.EVT_BUTTON, self._on_load_list)
        outer.Add(self.load_btn, flag=wx.LEFT | wx.RIGHT | wx.TOP, border=8)
        self.conv_hint = self._hint(
            panel, "", name="Conversations hint", height=64)
        outer.Add(self.conv_hint, flag=wx.EXPAND | wx.ALL, border=8)
        self._rows = []
        self._skip = set(str(k) for k in (self._values.get("skip_ids") or []))
        self._fill_conversations(conv_list.load_list())

        btn_row = wx.BoxSizer(wx.HORIZONTAL)
        save_btn = wx.Button(panel, label="&Save")
        save_btn.Bind(wx.EVT_BUTTON, self._on_save)
        self.import_btn = wx.Button(panel, label="I&mport an existing sign-in")
        self.import_btn.Bind(wx.EVT_BUTTON, self._on_import_session)
        self.start_btn = wx.Button(panel, label="Start &archiving")
        self.start_btn.Bind(wx.EVT_BUTTON, self._on_start)
        close_btn = wx.Button(panel, label="&Close")
        close_btn.Bind(wx.EVT_BUTTON, lambda _e: self.Close())
        for b in (save_btn, self.import_btn, self.start_btn):
            btn_row.Add(b, flag=wx.RIGHT, border=6)
        btn_row.Add(close_btn)
        outer.Add(btn_row, flag=wx.ALL, border=8)

        status_lbl = wx.StaticText(
            panel, label="Stat&us, newest first:")
        outer.Add(status_lbl, flag=wx.LEFT | wx.RIGHT, border=8)
        self.status = wx.TextCtrl(
            panel, value="",
            style=wx.TE_READONLY | wx.TE_MULTILINE | wx.TE_WORDWRAP)
        self.status.SetMinSize((-1, 160))
        outer.Add(self.status, flag=wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM,
                  border=8)

        panel.SetSizer(outer)
        outer.SetSizeHints(self)
        self.Fit()
        self.Bind(wx.EVT_CLOSE, self._on_window_close)
        if not api_id or not api_hash:
            self._say("First run. Put the API id and hash from my.telegram.org "
                      "in the two boxes at the top, then press Save.")
            self.id_field.SetFocus()
        else:
            self._say("Ready. " + describe_pace(self._values))

    # --- small builders --------------------------------------------------

    @staticmethod
    def _hint(parent, text, *, name, height=48):
        ctrl = wx.TextCtrl(
            parent, value=text,
            style=wx.TE_READONLY | wx.TE_MULTILINE | wx.TE_NO_VSCROLL
            | wx.TE_WORDWRAP)
        ctrl.SetName(name)
        ctrl.SetMinSize((-1, height))
        return ctrl

    def _field(self, panel, sizer, label, value, hint):
        lbl = wx.StaticText(panel, label=label)
        sizer.Add(lbl, flag=wx.LEFT | wx.RIGHT | wx.TOP, border=8)
        field = wx.TextCtrl(panel, value=str(value or ""))
        sizer.Add(field, flag=wx.EXPAND | wx.LEFT | wx.RIGHT, border=8)
        sizer.Add(self._hint(panel, hint,
                             name=label.replace("&", "") + " hint", height=64),
                  flag=wx.EXPAND | wx.ALL, border=8)
        return field

    def _say(self, text, speak=True):
        """Status box, from any thread, and said aloud.

        CallAfter only from a worker: from the UI thread it defers to the next
        event loop turn, so a message written in a button handler is not there
        when the handler returns.
        """
        if wx.IsMainThread():
            self._add_status_line(text)
        else:
            wx.CallAfter(self._add_status_line, text)
        if speak and self._values.get("speak_status", True):
            speech.speak(text)

    STATUS_KEEP = 500

    def _add_status_line(self, text):
        """The Status box keeps what was said, newest first, each with its
        time (4 Dec 2026): NVDA stops speaking at a keypress, so a line said
        while the person was typing was lost, and the box only ever held the
        latest one. Now it's all there to read back. The last 500 lines."""
        import time
        lines = getattr(self, "_status_lines", [])
        lines.insert(0, "%s  %s" % (time.strftime("%H:%M"), text))
        del lines[self.STATUS_KEEP:]
        self._status_lines = lines
        self.status.SetValue(chr(10).join(lines))
        self.status.SetInsertionPoint(0)

    # --- handlers --------------------------------------------------------

    # --- the conversation list --------------------------------------------

    def _fill_conversations(self, rows):
        """Show these conversations, ticked unless left out. The old typed
        lists, if any, become unticked lines the first time."""
        if rows and (self._values.get("only_chats")
                     or self._values.get("skip_chats")):
            self._skip = set(conv_list.carry_over(
                rows, dict(self._values, skip_ids=sorted(self._skip))))
        self._rows = list(rows)
        self.conv_list.Set(conv_list.labels(self._rows))
        for i, r in enumerate(self._rows):
            self.conv_list.Check(i, r["key"] not in self._skip)
        if self._rows:
            left = sum(1 for r in self._rows if r["key"] in self._skip)
            self.conv_hint.SetValue(
                "%d conversations; %d left out. Ticked ones are archived. "
                "A conversation that's new since this list was loaded is "
                "archived too, so nothing new is missed; it appears here "
                "after the next run or Load, to untick if you want."
                % (len(self._rows), left))
        else:
            self.conv_hint.SetValue(
                "No list yet. Press Load my conversations to fetch it from "
                "Telegram (it signs in first if it needs to). Until then, "
                "every conversation is archived.")

    def _on_conv_tick(self, event):
        i = event.GetInt()
        if not 0 <= i < len(self._rows):
            return
        key = self._rows[i]["key"]
        if self.conv_list.IsChecked(i):
            self._skip.discard(key)
        else:
            self._skip.add(key)

    def _on_load_list(self, _event):
        if self._run is not None:
            self._say("A run is going. The list refreshes itself when it "
                      "finishes.")
            return
        self._values = settings_mod.save(self._gather())
        api_id = self.id_field.GetValue().strip()
        api_hash = self.hash_field.GetValue().strip()
        if api_id or api_hash:
            settings_mod.save_credentials(api_id, api_hash)
        if not all(settings_mod.load_credentials()):
            self._say("No API id and hash yet. They come from my.telegram.org, "
                      "under API development tools.")
            return
        self._say("Asking Telegram for your conversations...")
        self._thread = threading.Thread(target=self._list_work, daemon=True)
        self._thread.start()

    def _list_work(self):
        import telegram_api as tg

        async def job(client):
            dialogs = await client.get_dialogs()
            return [conv_list.row(tg.peer_key(d.entity),
                                  tg.entity_title(d.entity),
                                  tg.entity_kind(d.entity)) for d in dialogs]
        result = self._with_client(job)
        if isinstance(result, list):
            try:
                conv_list.save_list(result)
            except OSError:
                pass
            wx.CallAfter(self._fill_conversations, result)
            self._say("Found %d conversations. Untick any you don't want "
                      "archived, then Save." % len(result))
        elif result:
            self._say(result)

    def _on_browse(self, _event):
        dlg = wx.DirDialog(self, "Where should the archive be kept?",
                           defaultPath=self.dir_field.GetValue() or "")
        try:
            if dlg.ShowModal() == wx.ID_OK:
                self.dir_field.SetValue(dlg.GetPath())
        finally:
            dlg.Destroy()

    def _gather(self):
        values = dict(self._values)
        values["archive_dir"] = self.dir_field.GetValue().strip()
        values["pause_between_messages"] = self.pause_field.GetValue().strip()
        values["pause_between_media"] = self.media_pause_field.GetValue().strip()
        values["download_media"] = bool(self.media_box.GetValue())
        values["download_linked_files"] = bool(self.linked_box.GetValue())
        values["max_media_mb"] = self.cap_field.GetValue().strip()
        values["on_stall"] = ("stop" if self.stall_choice.GetSelection() == 1
                              else "later")
        values["skip_ids"] = sorted(self._skip)
        if self._rows:
            # The typed lists have become unticked lines; they can go.
            values["only_chats"] = []
            values["skip_chats"] = []
        return values

    def _on_save(self, _event):
        self._values = settings_mod.save(self._gather())
        api_id = self.id_field.GetValue().strip()
        api_hash = self.hash_field.GetValue().strip()
        if api_id or api_hash:
            settings_mod.save_credentials(api_id, api_hash)
        # Read back what was actually stored, so the window shows the truth
        # rather than what was typed at it.
        self.pause_field.SetValue(str(self._values["pause_between_messages"]))
        self.media_pause_field.SetValue(
            str(self._values["pause_between_media"]))
        self.cap_field.SetValue(str(self._values["max_media_mb"]))
        where = settings_mod.archive_dir(self._values)
        self._say("Saved. The archive goes in %s. %s The sign-in is kept in "
                  "%s, which is deliberately not in there."
                  % (where, describe_pace(self._values),
                     ta_paths.session_dir()))

    def _on_import_session(self, _event):
        """Adopt an existing Telethon session rather than signing in again.

        Chiefly so the one sitting in a synced folder can be moved out of it.
        The file is copied rather than moved: taking someone's working
        sign-in away and then failing would be a poor trade.
        """
        dlg = wx.FileDialog(
            self, "Choose an existing .session file", wildcard=
            "Telethon session (*.session)|*.session|All files (*.*)|*.*",
            style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
        try:
            if dlg.ShowModal() != wx.ID_OK:
                self._say("Nothing imported.")
                return
            source = dlg.GetPath()
        finally:
            dlg.Destroy()
        target = str(ta_paths.session_path()) + ".session"
        try:
            ta_paths.session_dir()
            shutil.copy2(source, target)
        except OSError as e:
            self._say("Could not copy that sign-in: %s" % e)
            return
        self._say(
            "Imported. That sign-in now lives in %s and this program will "
            "use it, so there is no need to sign in again.\n\nThe original is "
            "still where it was — nothing has been deleted. If it is in a "
            "synced folder, that is the copy worth removing, and you can end "
            "the session itself from Telegram under Settings then Devices."
            % ta_paths.session_dir())

    def _on_start(self, _event):
        """Start or stop a run. The button never disables itself."""
        if self._run is not None:
            self._run.stop()
            self._say("Stopping after the message being handled. Nothing is "
                      "lost.")
            return
        self._values = settings_mod.save(self._gather())
        api_id = self.id_field.GetValue().strip()
        api_hash = self.hash_field.GetValue().strip()
        if api_id or api_hash:
            settings_mod.save_credentials(api_id, api_hash)
        if not all(settings_mod.load_credentials()):
            self._say("No API id and hash yet. They come from my.telegram.org, "
                      "under API development tools.")
            return

        import fetcher
        self._run = fetcher.Run(self._values, on_status=self._say)
        self.start_btn.SetLabel("Stop &archiving")
        self._say("Starting. " + describe_pace(self._values))

        self._thread = threading.Thread(target=self._work, daemon=True)
        self._thread.start()

    def _work(self):
        """The run, on its own thread."""
        async def job(client):
            return await self._run.go(client)
        summary = self._with_client(job)
        if summary:
            self._say(summary)
        self._finished()

    def _with_client(self, job):
        """Connect, sign in if needed, run `job(client)`, disconnect.
        Returns what the job returned, or a sentence saying what stopped it.

        The Telegram client is made INSIDE the event loop that uses it, and
        disconnected in that same loop. Made outside one, on a worker thread,
        Telethon 1.38 on Python 3.12 raises "There is no current event loop"
        at once (4 Dec 2026): the thread died before connecting, the window
        has no console to show it, and a run looked as if it had started and
        done nothing. Every failure is now said.
        """
        import asyncio
        stored_id, stored_hash = settings_mod.load_credentials()
        try:
            api_id = int(stored_id)
        except (TypeError, ValueError):
            return ("The API id has to be a number. Check it against "
                    "my.telegram.org.")

        async def go():
            from telethon import TelegramClient
            client = TelegramClient(
                str(ta_paths.session_path()), api_id, stored_hash,
                # Never sleep through a rate limit silently. The whole
                # reason this program exists in this shape.
                flood_sleep_threshold=0)
            try:
                await client.connect()
                if not await client.is_user_authorized():
                    self._say("This sign-in has not been done yet. Use "
                              "Import an existing sign-in, or sign in when "
                              "asked.")
                    ok = await self._sign_in(client)
                    if not ok:
                        return "Not signed in, so nothing was done."
                return await job(client)
            finally:
                try:
                    await client.disconnect()
                except Exception:
                    pass

        try:
            return asyncio.run(go())
        except Exception as e:
            return "Stopped: %s" % e

    def _finished(self):
        self._run = None
        wx.CallAfter(self.start_btn.SetLabel, "Start &archiving")
        # The run refreshed the list of conversations; show it.
        wx.CallAfter(self._fill_conversations, conv_list.load_list())

    async def _sign_in(self, client):
        """Phone, code, and a password if there is one. Asked on the UI
        thread, because a dialog built on a worker thread is a crash."""
        phone = self._ask("Telegram needs the phone number this account uses, "
                          "with its country code, for example +44...",
                          "Sign in to Telegram")
        if not phone:
            return False
        await client.send_code_request(phone)
        code = self._ask("Telegram has sent a code to that number, or to "
                         "another device you are signed in on. Type it here.",
                         "The code Telegram sent")
        if not code:
            return False
        try:
            await client.sign_in(phone, code)
        except Exception as e:
            if "password" not in str(e).lower():
                self._say("Signing in did not work: %s" % e)
                return False
            password = self._ask(
                "This account has two-step verification. Type its password. "
                "It is not stored anywhere by this program.",
                "Two-step verification", password=True)
            if not password:
                return False
            await client.sign_in(password=password)
        self._say("Signed in. That sign-in is kept in %s, never beside the "
                  "archive." % ta_paths.session_dir())
        return True

    def _ask(self, prompt, title, password=False):
        holder = {}
        done = threading.Event()

        def show():
            dlg = SignInDialog(self, prompt, title, password=password)
            try:
                holder["value"] = (dlg.answer()
                                   if dlg.ShowModal() == wx.ID_OK else "")
            finally:
                dlg.Destroy()
                done.set()
        wx.CallAfter(show)
        done.wait()
        return holder.get("value") or ""

    def _on_window_close(self, event):
        if self._run is not None:
            self._run.stop()
        event.Skip()
