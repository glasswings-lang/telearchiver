"""The program only thinks it's under test when it really is (4 Dec 2026).

It used to look for "test" anywhere in the command line, folder included, so
someone who unzipped it into "telearchiver-latest" or a folder under
"Contest" got a program that kept their settings and sign-in in a throwaway
folder, deleted them on close, and stayed silent. Now only a test file's own
name counts, and the built program never counts.

Run:  python tests/test_not_a_test.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import speech  # noqa: E402
import ta_paths  # noqa: E402

_fails = []


def check(label, cond):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        _fails.append(label)


real = list(sys.argv)
try:
    for mod in (ta_paths, speech):
        name = mod.__name__
        sys.argv = [r"C:\Users\Someone\Downloads\telearchiver-latest\telearchiver.pyw"]
        check("%s: a folder with 'latest' in it is not a test" % name,
              not mod._running_a_test())
        sys.argv = [r"C:\Contest\telearchiver\telearchiver.exe"]
        check("%s: nor one under 'Contest'" % name, not mod._running_a_test())
        sys.argv = [r"C:\git\telearchiver\tests\test_fetcher.py"]
        check("%s: a test file is a test" % name, mod._running_a_test())
        sys.argv = [r"C:\git\telearchiver\tests\run_all.py"]
        check("%s: so is the test runner" % name, mod._running_a_test())
        sys.argv = [r"C:\git\telearchiver\tests\test_fetcher.py"]
        sys.frozen = True
        try:
            check("%s: the built program never is" % name,
                  not mod._running_a_test())
        finally:
            del sys.frozen
finally:
    sys.argv = real

print()
if _fails:
    print("FAILED %d: %s" % (len(_fails), ", ".join(_fails)))
    sys.exit(1)
print("test_not_a_test: all checks passed")
