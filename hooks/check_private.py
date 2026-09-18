"""The git hooks' side of the private-strings guard.

    python hooks/check_private.py --staged
    python hooks/check_private.py --message <file>

Exits 1 to stop the commit, 0 to let it through, and never prints the matched
text -- a hook that shouted the thing it caught would republish it into the
terminal of whoever was about to commit it.

Two modes because there are two ways in, and the test suite only ever watched
one of them. `--staged` reads what is about to be committed rather than what
is on disk. `--message` reads the commit message, which nothing watched at
all: the guard could pass while a name went into the log, and a commit
message is the part of a repo that gets quoted, pasted and read aloud.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import privacy  # noqa: E402


def refuse(what, detail):
    print("")
    print("COMMIT STOPPED: %s" % what)
    print(detail)
    print("")
    print("The matched text is deliberately not shown. Printing it here would")
    print("put it in this terminal, which is the thing being prevented.")
    print("Check them against %s" % privacy.list_path())
    print("")
    print("To commit anyway, if you are certain: git commit --no-verify")
    return 1


def main(argv):
    subs, words = privacy.load_terms()
    if not subs and not words:
        # No list, or an empty one. Silence: a copy of this repo without a
        # list must not be blocked from committing.
        return 0

    if "--message" in argv:
        path = argv[argv.index("--message") + 1]
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as fh:
                text = fh.read()
        except OSError:
            return 0
        # Everything from the first line beginning with # is git's own
        # commentary, which lists the staged file names -- and a file could
        # legitimately be named after something on the list.
        body = "\n".join(l for l in text.splitlines()
                         if not l.startswith("#"))
        if privacy.contains(body, subs, words):
            return refuse("the commit message contains a private string.",
                          "Edit the message and commit again.")
        return 0

    offenders = privacy.staged_offenders(terms=(subs, words))
    if offenders:
        return refuse(
            "%d staged file(s) contain a private string:" % len(offenders),
            "\n".join("    " + p for p in offenders))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
