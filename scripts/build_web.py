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
    # The title picture is needed for the first screen. Music stays outside the
    # pygbag bundle and is fetched only after Tap to start.
    image_src = ASSETS_SRC / "images"
    if image_src.is_dir():
        for path in image_src.iterdir():
            if path.is_file() and path.name != ".gitkeep":
                destination = ASSETS_DST / "images" / path.name
                shutil.copy2(path, destination)
                _shrink_title_image(destination)
        _copy_dialogue_art(image_src / "dialogue", ASSETS_DST / "images" / "dialogue")
    # Drop any theme left from an earlier build so pygbag does not pack it.
    audio_dst = ASSETS_DST / "audio"
    if audio_dst.is_dir():
        for path in audio_dst.glob("*.ogg"):
            path.unlink()


def build():
    assemble()
    # Keep the published site files out of the pygbag archive.
    cdn_live = WEB / "cdn"
    cdn_stash = ROOT / "vendor" / "cdn"
    if cdn_live.is_dir():
        if cdn_stash.exists():
            shutil.rmtree(cdn_stash)
        shutil.move(str(cdn_live), str(cdn_stash))
    for name in ("web.tar.gz", "web.apk", "title.ogg", "title-pygbag.ogg", "index.html", "favicon.png", "boot.js", "sw.js"):
        path = WEB / name
        if path.is_file():
            path.unlink()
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
    _publish_sidecars(WEB)
    _publish_sidecars(DIST)
    _add_link_preview(WEB / "index.html")
    _add_link_preview(DIST / "index.html")
    print(f"Browser build written to {DIST}")


def _copy_dialogue_art(source, destination):
    """Copy dialogue paintings into the web folder, keeping the small JPEGs."""
    if not source.is_dir():
        return
    for path in source.rglob("*"):
        if not path.is_file() or path.name.startswith("."):
            continue
        relative = path.relative_to(source)
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)


def _shrink_title_image(path):
    """Make a smaller web copy of the title picture. The artist file stays unchanged."""
    if path.suffix.lower() not in {".jpg", ".jpeg"}:
        return
    try:
        from PIL import Image
    except ImportError:
        return
    image = Image.open(path).convert("RGB")
    image.save(path, quality=72, optimize=True, progressive=True)


def _build_id(folder):
    """Short id so a new publish does not reuse the previous cache."""
    import hashlib
    digest = hashlib.sha256()
    for name in ("web.tar.gz", "boot.js", "index.html"):
        path = folder / name
        if path.is_file():
            digest.update(path.read_bytes())
    source = ROOT / "scripts" / "web_sw.js"
    if source.is_file():
        digest.update(source.read_bytes())
    return digest.hexdigest()[:12]


def _patch_runtime(cdn_dst):
    """Keep the self-hosted runtime loadable in desktop Chrome."""
    vtx = cdn_dst / "vtx.js"
    if vtx.is_file():
        text = vtx.read_text(encoding="utf-8")
        text = text.replace(
            'xterm_cdn = window.Module.config.cdn+"../vt/"',
            'xterm_cdn = new URL("../vt/", new URL(window.Module.config.cdn, window.location.href)).href',
        )
        vtx.write_text(text, encoding="utf-8")
    browserfs = cdn_dst / "0.9.3" / "browserfs.min.js"
    if browserfs.is_file():
        text = browserfs.read_text(encoding="utf-8")
        if "window.BrowserFS" not in text:
            browserfs.write_text(
                text.rstrip() + "\nwindow.BrowserFS = window.BrowserFS || { unused: true };\n",
                encoding="utf-8",
            )
    main_js = cdn_dst / "0.9.3" / "cpython312" / "main.js"
    if main_js.is_file():
        text = main_js.read_text(encoding="utf-8")
        text = text.replace('console.error("PyMain: BrowserFS not found")', "void 0")
        text = text.replace('console.log("PyMain: found BrowserFS")', "void 0")
        main_js.write_text(text, encoding="utf-8")
    empty = cdn_dst / "0.9.3" / "empty.html"
    if not empty.is_file():
        empty.write_text(
            "<!DOCTYPE html><html lang=\"en\"><head><meta charset=\"utf-8\">"
            "<title>Charter &amp; Cinders</title></head><body></body></html>\n",
            encoding="utf-8",
        )


def _publish_sidecars(folder):
    """Copy the boot overlay, cache worker, music and self-hosted runtime."""
    build = _build_id(folder)
    boot = ROOT / "scripts" / "web_boot.js"
    if boot.is_file():
        text = boot.read_text(encoding="utf-8").replace("__BUILD__", build)
        (folder / "boot.js").write_text(text, encoding="utf-8")
    sw = ROOT / "scripts" / "web_sw.js"
    if sw.is_file():
        text = sw.read_text(encoding="utf-8").replace("__BUILD__", build)
        (folder / "sw.js").write_text(text, encoding="utf-8")
    theme = ASSETS_SRC / "audio" / "title.ogg"
    if theme.is_file():
        shutil.copy2(theme, folder / "title.ogg")
    cdn_src = ROOT / "vendor" / "cdn"
    if not cdn_src.is_dir():
        cdn_src = WEB / "cdn"
    cdn_dst = folder / "cdn"
    if cdn_src.is_dir() and cdn_src.resolve() != cdn_dst.resolve():
        if cdn_dst.exists():
            shutil.rmtree(cdn_dst)
        shutil.copytree(cdn_src, cdn_dst)
    if cdn_dst.is_dir():
        _patch_runtime(cdn_dst)
    index = folder / "index.html"
    if index.is_file():
        _point_index_at_local_runtime(index)


def _point_index_at_local_runtime(index_path):
    """Load pygbag from this site, and show the boot overlay first."""
    text = index_path.read_text(encoding="utf-8")
    text = text.replace("https://pygame-web.github.io/cdn/0.9.3/", "cdn/0.9.3/")
    text = text.replace('"cdn" : "cdn/0.9.3/"', '"cdn" : "cdn/0.9.3/"')
    boot_src = "boot.js?v=" + _build_id(index_path.parent)
    if "boot.js" not in text:
        text = text.replace(
            '<script src="cdn/0.9.3/pythons.js"',
            '<script src="' + boot_src + '"></script>\n<script src="cdn/0.9.3/pythons.js"',
            1,
        )
    else:
        text = text.replace('src="boot.js"', 'src="' + boot_src + '"', 1)
        text = text.replace("src='boot.js'", 'src="' + boot_src + '"', 1)
    text = text.replace(
        "padding: 12px 24px;\n /*           display: none; */",
        "padding: 12px 24px;\n            display: none;",
    )
    index_path.write_text(text, encoding="utf-8")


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
