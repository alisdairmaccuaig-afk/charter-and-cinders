# /// script
# dependencies = [
#   "numpy",
# ]
# ///

"""Web entry point for Charter & Cinders.

pygbag looks for this file. Numpy is imported first so the browser build can
download the WebAssembly wheel before the game starts.
"""

# pygbag needs numpy imported before the other modules. The path is set next
# so the game package can be found beside this file or in ../src.
# ruff: noqa: E402, I001
import numpy  # noqa: F401
import pygame  # noqa: F401  # imported early so the browser build binds pygame
import asyncio
import sys
from pathlib import Path

# When this file is run from the repository, the package lives in ../src.
# When pygbag packs the game, the package is copied next to this file.
HERE = Path(__file__).resolve().parent
SRC = HERE.parent / "src"
if (HERE / "charter_and_cinders").is_dir():
    sys.path.insert(0, str(HERE))
elif SRC.is_dir():
    sys.path.insert(0, str(SRC))

from charter_and_cinders.web_viewer import run_web


async def main():
    pygame.init()
    await run_web(seed=42, extra_roots=[HERE, HERE.parent])


asyncio.run(main())
