"""Where this program keeps its things, and where it deliberately does not.

Two locations, and the split is the whole point.

**Its own state lives in `~/.telearchiver`.** The Telegram session, the
checkpoints, the settings, the credentials. None of it belongs in a synced
folder. The session in particular is a logged-in session: anyone holding that
file can read Telegram as you, and the previous version of this tool wrote it
next to itself, in Dropbox, where it synced to the cloud and to every linked
device. That is the single most sensitive file this program touches and it
was the one least looked after.

**The archive lives wherever you say**, because it is enormous -- 16GB of
media in the archive this replaces -- and a big archive is exactly the thing
you want on another drive, or in Dropbox on purpose. That is a real reason to
put files in a synced folder, and it does not extend to the session.

Lifted in spirit from hearthkin_paths.py and k2t_paths.py, including the one
decision that matters: a test run that forgot to set the environment override
gets a throwaway directory instead of the real one. Deciding that here means
no test has to remember, which is the only arrangement that has ever held.
"""

import atexit
import os
import shutil
import sys
import tempfile
from pathlib import Path

_DIRNAME = ".telearchiver"
_HOME_ENV = "TELEARCHIVER_HOME"
_AUTO_SANDBOX = None


def _running_a_test():
    """True when this process is a test run.

    Checked by argv rather than by a flag a test sets, for the same reason
    the other projects do it: a check each test has to remember to apply is
    the check that gets forgotten, and forgetting means writing into the real
    archive -- or worse here, touching the real session.
    """
    # Only a test file's own name counts, never the folder it was run from
    # (4 Dec 2026): "test" anywhere in the command line caught folders like
    # "telearchiver-latest" or "Contest", and the program then kept a real
    # person's settings and sign-in in a throwaway folder deleted on close,
    # and said nothing aloud. The built program is never a test.
    if getattr(sys, "frozen", False):
        return False
    names = [os.path.basename(str(a)).lower() for a in sys.argv[:2]]
    return any(n.startswith("test_") or n in ("run_all.py", "_gui_runner.py")
               or "pytest" in n for n in names)


def home_override():
    return (os.environ.get(_HOME_ENV) or "").strip()


def config_dir():
    """`~/.telearchiver`. Never a synced folder."""
    override = home_override()
    if override:
        return Path(override).expanduser()
    global _AUTO_SANDBOX
    if _running_a_test():
        if _AUTO_SANDBOX is None:
            _AUTO_SANDBOX = tempfile.mkdtemp(prefix="telearchiver-test-")
            atexit.register(shutil.rmtree, _AUTO_SANDBOX, ignore_errors=True)
        return Path(_AUTO_SANDBOX)
    return Path.home() / _DIRNAME


def config_file():
    return config_dir() / "settings.json"


def credentials_file():
    """api_id and api_hash, kept apart from settings.json.

    Not because they are dangerous on their own -- an api_hash without a
    login reads nothing -- but because settings.json is the file that gets
    pasted into a chat when asking for help, and credentials should never be
    in the file that has that habit.
    """
    return config_dir() / "telegram_credentials.json"


def session_dir():
    """Where Telethon's session file lives. NOT next to the archive.

    This is the file that can read your Telegram. It is kept here, outside
    any synced folder, and `telegram_session` below is the path Telethon is
    handed.
    """
    return ensure_dir(config_dir() / "session")


def session_path():
    return session_dir() / "telearchiver"


def checkpoint_file():
    """Where each conversation was last read up to.

    Here rather than in the archive folder because it is program state, not
    record -- and because a checkpoint in a syncing folder can be rewritten
    underneath a running fetch by another machine.
    """
    return config_dir() / "checkpoints.json"


def default_archive_dir():
    return Path.home() / "Telegram Archive"


def ensure_dir(path):
    path = Path(path)
    path.mkdir(parents=True, exist_ok=True)
    return path
