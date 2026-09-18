"""Matching against the private list, in one place.

Three things need this and must agree: the test suite, the pre-commit hook,
and the commit-message hook. Two copies of "is this string in there" would
eventually disagree, and the disagreement would show up as something getting
committed.

The list itself lives at `docs/private/forbidden-strings.txt` and is never
tracked -- a list of exactly what must not be published is the worst possible
file to publish. `TELEARCHIVER_FORBIDDEN_LIST` overrides the path, which is how the
tests drive this without touching the real one.

Nothing here ever returns the matched text. Callers get counts and paths. A
guard that prints what it found republishes it into a terminal scrollback, a
CI log, or a screenshot of the failure.
"""

import os
import subprocess

_HERE = os.path.dirname(os.path.abspath(__file__))


def repo_root():
    """The repository being committed to, asked of git rather than assumed.

    A hook runs inside whatever checkout invoked it, which is not necessarily
    the one this file was read from -- and while that is usually the same
    place, a guard that inspects the wrong repository would pass while the
    wrong thing went in.
    """
    try:
        out = subprocess.run(["git", "rev-parse", "--show-toplevel"],
                             capture_output=True)
        found = out.stdout.decode("utf-8", "replace").strip()
        if found:
            return found
    except Exception:
        pass
    return _HERE


def default_list():
    return os.path.join(repo_root(), "docs", "private",
                        "forbidden-strings.txt")


# Cannot hold prose, and some are large enough to slow a commit noticeably.
SKIP_SUFFIXES = (".ico", ".png", ".jpg", ".jpeg", ".gif", ".pdf", ".zip",
                 ".exe", ".dll", ".wav", ".mp3")


def list_path():
    return ((os.environ.get("TELEARCHIVER_FORBIDDEN_LIST") or "").strip()
            or default_list())


def load_terms(path=None):
    """(substrings, whole_words), both lowercased. Empty if there is no list."""
    path = path or list_path()
    subs, words = [], []
    if not os.path.exists(path):
        return subs, words
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        for raw in fh:
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("="):
                term = line[1:].strip()
                if term:
                    words.append(term.lower())
            else:
                subs.append(line.lower())
    return subs, words


def word_hit(haystack, term):
    """True when `term` appears with no letter, digit or underscore either
    side -- the whole-word form, for a name that is also an ordinary word."""
    start = 0
    while True:
        i = haystack.find(term, start)
        if i < 0:
            return False
        before = haystack[i - 1] if i > 0 else " "
        after = (haystack[i + len(term)]
                 if i + len(term) < len(haystack) else " ")
        if not (before.isalnum() or before == "_") and \
           not (after.isalnum() or after == "_"):
            return True
        start = i + 1


def contains(text, subs, words):
    """Whether this text carries any listed term. Never says which."""
    low = (text or "").lower()
    return any(s in low for s in subs) or any(word_hit(low, w) for w in words)


def skipped(path):
    return path.lower().endswith(SKIP_SUFFIXES)


def _git(args, repo=None, binary=False):
    out = subprocess.run(["git", "-C", repo or repo_root()] + args,
                         capture_output=True)
    if binary:
        return out.stdout
    return out.stdout.decode("utf-8", errors="replace")


def staged_offenders(repo=None, terms=None):
    """Which STAGED files carry a listed term. Paths only.

    Staged content, not the working tree: what is about to be committed is
    not always what is on disk, and the version that matters is the one going
    into the commit.
    """
    subs, words = terms if terms is not None else load_terms()
    if not subs and not words:
        return []
    names = _git(["diff", "--cached", "--name-only", "--diff-filter=ACM"],
                 repo).splitlines()
    out = []
    for path in names:
        path = path.strip()
        if not path or skipped(path):
            continue
        blob = _git(["show", ":" + path], repo, binary=True).decode(
            "utf-8", errors="ignore")
        if contains(blob, subs, words):
            out.append(path)
    return out


def tracked_offenders(repo=None, terms=None):
    """Which tracked files on disk carry a listed term. Paths only."""
    subs, words = terms if terms is not None else load_terms()
    if not subs and not words:
        return []
    out = []
    for path in _git(["ls-files"], repo).splitlines():
        path = path.strip()
        if not path or skipped(path):
            continue
        try:
            with open(os.path.join(repo or repo_root(), path), "r",
                      encoding="utf-8", errors="ignore") as fh:
                body = fh.read()
        except OSError:
            continue
        if contains(body, subs, words):
            out.append(path)
    return out
