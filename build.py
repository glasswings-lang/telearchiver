"""Build the ready-to-run program: a folder with telearchiver.exe, its
licences beside it, zipped for a release.

Run from the project folder, with the clean build environment:

    .venv\\Scripts\\python.exe build.py 1.0.0

Makes:
    dist/telearchiver/telearchiver.exe      the program
    dist/telearchiver/licenses/             every bundled piece's licence
    dist/telearchiver-<version>-windows.zip what goes on the release page

Everything shipped here allows shipping it as long as its licence travels
with it: Telethon (MIT) and its helpers, wxPython (wxWindows Library
Licence), Python itself (PSF), and NVDA's controller client (LGPL 2.1, whose
replacement mechanism is the NVDA_CONTROLLER_CLIENT override in speech.py).
The licences are collected from the build environment itself, so a new
dependency can't ship without its text: anything installed there is bundled
or not, and either way its licence comes along.
"""

import importlib.metadata
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
DIST = HERE / "dist"
APP = DIST / "telearchiver"
# Build tools and pip itself are not shipped.
NOT_SHIPPED = {"pip", "setuptools", "wheel"}


def build_exe():
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
           "--windowed", "--name", "telearchiver",
           "--distpath", str(DIST), "--workpath", str(HERE / "build"),
           "--specpath", str(HERE / "build"),
           "--add-data", "%s;vendor/nvda" % (HERE / "vendor" / "nvda"),
           # Telethon loads its message types by name.
           "--collect-submodules", "telethon",
           # wxPython can use numpy if it's there; this program never does.
           "--exclude-module", "numpy",
           str(HERE / "telearchiver.pyw")]
    subprocess.run(cmd, check=True, cwd=HERE)


def licence_text(dist):
    for f in dist.files or []:
        base = f.name.upper().split(".")[0]
        if base in ("LICENSE", "LICENCE", "COPYING", "NOTICE"):
            try:
                return Path(dist.locate_file(f)).read_text(encoding="utf-8",
                                                           errors="replace")
            except OSError:
                continue
    meta = dist.metadata
    text = meta.get("License-Expression") or meta.get("License")
    if text and text.strip():
        return "%s %s\nLicence (from its package metadata): %s\n" % (
            meta.get("Name"), meta.get("Version"), text.strip())
    return None


def collect_licences():
    out = APP / "licenses"
    out.mkdir(parents=True, exist_ok=True)
    missing = []
    for dist in importlib.metadata.distributions():
        name = dist.metadata.get("Name") or ""
        if not name or name.lower() in NOT_SHIPPED:
            continue
        text = licence_text(dist)
        if text is None:
            missing.append(name)
            continue
        (out / ("%s.txt" % name)).write_text(text, encoding="utf-8")
    python_licence = Path(sys.base_prefix) / "LICENSE.txt"
    if python_licence.exists():
        shutil.copy2(python_licence, out / "Python.txt")
    else:
        missing.append("Python")
    shutil.copy2(HERE / "vendor" / "nvda" / "license.txt",
                 out / "NVDA-controller-client.txt")
    shutil.copy2(HERE / "LICENSE", out / "telearchiver.txt")
    shutil.copy2(HERE / "README.md", APP / "README.md")
    if missing:
        sys.exit("No licence text found for: %s. Not shipping without it."
                 % ", ".join(missing))
    return sorted(p.name for p in out.iterdir())


def zip_it(version):
    target = DIST / ("telearchiver-%s-windows.zip" % version)
    if target.exists():
        target.unlink()
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(APP.rglob("*")):
            if p.is_file():
                z.write(p, Path("telearchiver") / p.relative_to(APP))
    return target


def main():
    version = sys.argv[1] if len(sys.argv) > 1 else "dev"
    build_exe()
    names = collect_licences()
    target = zip_it(version)
    print("Licences shipped: %s" % ", ".join(names))
    print("Built %s (%d MB)" % (target, target.stat().st_size // (1024 * 1024)))


if __name__ == "__main__":
    main()
