"""Start the archiver.

`.pyw` so Windows opens it without a console window, which also means errors
go nowhere in normal use -- run it as `python telearchiver.pyw` from a
terminal when you want to see them.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def main():
    import wx
    import settings_window
    app = wx.App()
    frame = settings_window.SettingsFrame()
    frame.Show()
    app.MainLoop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
