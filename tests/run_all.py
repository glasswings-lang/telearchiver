"""Run every test file. No pytest, same convention as the sibling projects.

Each tests/test_*.py also runs standalone. This runs them all and gives one
answer, because "is everything fine" should be one command.

Run:  python tests/run_all.py
"""

import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    files = sorted(f for f in os.listdir(HERE)
                   if f.startswith("test_") and f.endswith(".py"))
    if not files:
        print("No tests found.")
        return 1
    failed = []
    isolated = []
    runner = os.path.join(HERE, "_gui_runner.py")
    for name in files:
        path = os.path.join(HERE, name)
        print("\n===== %s =====" % name)
        # A test that imports wx builds real windows, and on Windows a window
        # takes the foreground even unshown -- which drags a screen reader
        # into it mid-task. Those run through the isolated-desktop runner
        # instead. Detected by reading the source rather than by asking each
        # test to opt in: a rule every new file has to remember is the rule
        # that gets forgotten, and forgetting it lands on the person rather
        # than on whoever reads the exit code.
        try:
            source = open(path, encoding="utf-8", errors="replace").read()
        except OSError:
            source = ""
        if "import wx" in source and os.path.exists(runner):
            cmd = [sys.executable, runner, path]
            isolated.append(name)
        else:
            cmd = [sys.executable, path]
        result = subprocess.run(cmd)
        if result.returncode != 0:
            failed.append(name)
    print("\n" + "=" * 50)
    if isolated:
        print("Ran %d widget test(s) on an isolated desktop, where their "
              "windows cannot reach your foreground: %s"
              % (len(isolated), ", ".join(isolated)))
    if failed:
        print("SUITE RED - %d of %d file(s) failed: %s"
              % (len(failed), len(files), ", ".join(failed)))
        return 1
    print("SUITE GREEN - %d test file(s) passed" % len(files))
    return 0


if __name__ == "__main__":
    sys.exit(main())
