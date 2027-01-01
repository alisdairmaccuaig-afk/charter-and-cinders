"""Build the browser version of Charter & Cinders with pygbag.

The pygbag folder must contain main.py and every file the game needs.
This script copies the package, data, font and optional assets into web/,
then asks pygbag to write a static site into web-dist/.
"""

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
PACKAGE_SRC = ROOT / "src" / "charter_and_cinders"
PACKAGE_DST = WEB / "charter_and_cinders"
ASSETS_SRC = ROOT / "assets"
ASSETS_DST = WEB / "assets"
DIST = ROOT / "web-dist"


def copy_tree(source, destination):
    if destination.exists():
        shutil.rmtree(destination)
    shutil.copytree(source, destination, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))


def assemble():
    """Copy the game package and optional art/audio into the pygbag folder."""
    copy_tree(PACKAGE_SRC, PACKAGE_DST)
    ASSETS_DST.mkdir(parents=True, exist_ok=True)
    (ASSETS_DST / "audio").mkdir(exist_ok=True)
    (ASSETS_DST / "images").mkdir(exist_ok=True)
    # Copy the title theme and title picture only when they have been supplied.
    for folder in ("audio", "images"):
        source = ASSETS_SRC / folder
        if not source.is_dir():
            continue
        for path in source.iterdir():
            if path.is_file() and path.name != ".gitkeep":
                shutil.copy2(path, ASSETS_DST / folder / path.name)


def build():
    assemble()
    template = WEB / "template.tmpl"
    command = [
        sys.executable, "-m", "pygbag",
        "--build",
        "--ume_block", "0",
        "--title", "Charter & Cinders",
        "--width", "960",
        "--height", "640",
    ]
    if template.is_file():
        command.extend(["--template", str(template)])
    command.append(str(WEB))
    print(" ".join(command))
    subprocess.check_call(command, cwd=ROOT)

    built = WEB / "build" / "web"
    if DIST.exists():
        shutil.rmtree(DIST)
    shutil.copytree(built, DIST)
    print(f"Browser build written to {DIST}")


if __name__ == "__main__":
    build()
