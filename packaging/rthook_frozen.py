"""Runtime hook for the frozen Windows build.

PyInstaller windowed apps set stdout and stderr to None. The game's
--simulate and --export modes print, so restore those streams first.

When frozen, also point the working directory at the folder that holds
the .exe. Double-clicking already does that; this keeps command-line
runs consistent. Package JSON and fonts still load through
importlib.resources from the bundled package data.
"""

import os
import sys


def _ensure_stdio():
    for name in ("stdout", "stderr"):
        if getattr(sys, name, None) is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8", errors="replace"))
    if getattr(sys, "stdin", None) is None:
        sys.stdin = open(os.devnull, encoding="utf-8", errors="replace")


def _frozen_cwd():
    if not getattr(sys, "frozen", False):
        return
    exe_dir = os.path.dirname(os.path.abspath(sys.executable))
    try:
        os.chdir(exe_dir)
    except OSError:
        pass


_ensure_stdio()
_frozen_cwd()
