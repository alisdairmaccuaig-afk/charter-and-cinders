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
    # Keep the playable site next to the pygbag entry point so it can be published.
    for name in ("index.html", "favicon.png", "web.apk", "web.tar.gz"):
        shutil.copy2(built / name, WEB / name)
    _add_link_preview(WEB / "index.html")
    print(f"Browser build written to {DIST}")


def _add_link_preview(index_path):
    """Put the share-card tags back after pygbag rewrites index.html."""
    if not (WEB / "og.jpg").is_file():
        return
    text = index_path.read_text(encoding="utf-8")
    if 'property="og:image"' in text:
        return
    tags = """    <meta property="og:title" content="Charter & Cinders">
    <meta property="og:image" content="/og.jpg">
    <meta property="og:image:type" content="image/jpeg">
    <meta property="og:image:width" content="1200">
    <meta property="og:image:height" content="630">
    <meta name="twitter:card" content="summary_large_image">
"""
    text = text.replace("    <title>Charter & Cinders</title>\n", "    <title>Charter & Cinders</title>\n" + tags, 1)
    index_path.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    build()
