"""A list with a tick box beside each line, that NVDA reads.

Copied from Hearthkin (dialogs/_shared.py, same author, CC0). wx.CheckListBox
draws its own ticks, so a screen reader hears the names but never whether
they're ticked. This is the ordinary Windows list with checkboxes switched
on, which says "checked" / "not checked" on every line and when Space flips
one.

It takes the CheckListBox calls, and sends EVT_CHECKLISTBOX (index in
GetInt) when a PERSON ticks or unticks. Ticks the program makes send
nothing, so setting the initial ticks can't trip its own handlers.
"""

import wx


class TickList(wx.ListCtrl):
    def __init__(self, parent, title, choices=()):
        super().__init__(parent, style=wx.LC_REPORT | wx.LC_SINGLE_SEL
                         | wx.LC_NO_HEADER)
        self.InsertColumn(0, title)
        self.EnableCheckBoxes(True)
        self._quiet = False
        self.Bind(wx.EVT_LIST_ITEM_CHECKED, self._on_tick)
        self.Bind(wx.EVT_LIST_ITEM_UNCHECKED, self._on_tick)
        self.Bind(wx.EVT_SIZE, self._on_size)
        self.Set(list(choices))

    def _on_size(self, event):
        self.SetColumnWidth(0, max(self.GetClientSize().width - 4, 50))
        event.Skip()

    def _on_tick(self, event):
        if self._quiet:
            return
        out = wx.CommandEvent(wx.wxEVT_CHECKLISTBOX, self.GetId())
        out.SetEventObject(self)
        out.SetInt(event.GetIndex())
        self.GetEventHandler().ProcessEvent(out)

    def Set(self, names):
        """Replace every line. Ticks are cleared."""
        self.Freeze()
        try:
            self.DeleteAllItems()
            for i, name in enumerate(names):
                self.InsertItem(i, str(name))
        finally:
            self.Thaw()
        if names:
            self.SetSelection(0)

    def GetCount(self):
        return self.GetItemCount()

    def GetString(self, i):
        return self.GetItemText(i)

    def GetSelection(self):
        return self.GetFirstSelected()

    def SetSelection(self, i):
        self.Select(i)
        self.Focus(i)

    def IsChecked(self, i):
        return self.IsItemChecked(i)

    def Check(self, i, ticked=True):
        if self.IsItemChecked(i) == ticked:
            return
        self._quiet = True
        try:
            self.CheckItem(i, ticked)
        finally:
            self._quiet = False
