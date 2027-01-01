"""Checks for step 1 of Charter & Cinders.

Run with:  pytest tests/test_step1.py
"""

import os
import subprocess
import sys

import numpy as np

from charter_and_cinders.region import generate_region, region_grid_size
from charter_and_cinders.world import (
    NEIGHBOURS,
    TERRAIN_INDEX,
    TERRAIN_TYPES,
    World,
    find_landmasses,
)

SEEDS = [1, 2, 3, 7, 42, 100, 2027]
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def check_worlds():
    all_ok = True
    for seed in SEEDS:
        world = World(seed)
        again = World(seed)
        same_world = np.array_equal(world.terrain, again.terrain) and np.array_equal(world.continent, again.continent)

        labels, sizes = find_landmasses(world.is_land())
        big = [s for s in sizes[1:] if s >= 150]
        missing = [t["name"] for i, t in enumerate(TERRAIN_TYPES) if not (world.terrain == i).any()]

        farmland = world.terrain == TERRAIN_INDEX["farmland"]
        developed_ids = [c["id"] for c in world.continents if c["kind"] == "developed"]
        farmland_ok = all(c in developed_ids for c in np.unique(world.continent[farmland]))
        developed_count = len(developed_ids)

        columns, rows = region_grid_size(world)
        region_ok = True
        for rx, ry in [(0, 0), (10, 7), (columns - 1, rows - 1), (20, 12)]:
            a = generate_region(world, rx, ry)
            b = generate_region(again, rx, ry)
            region_ok &= (np.array_equal(a.terrain, b.terrain) and np.array_equal(a.river, b.river)
                          and a.terrain.shape == (100, 100))

        ok = (len(big) == 7 and not missing and same_world and region_ok and farmland_ok and developed_count == 3)
        all_ok &= ok
        print(f"seed {seed:>4}: landmasses={len(big)}  missing terrains={missing or 'none'}  "
              f"same seed same world={same_world}  regions deterministic={region_ok}  "
              f"developed={developed_count}  farmland only on developed={farmland_ok}  -> {'OK' if ok else 'FAIL'}")

    different = not np.array_equal(World(1).terrain, World(2).terrain)
    print("different seeds differ:", different)
    return all_ok and different


def check_river_endpoints():
    """Every river tile that does not flow into another river tile must flow into the sea or a lake."""
    ok = True
    for seed in SEEDS:
        world = World(seed)
        ocean = world.terrain == TERRAIN_INDEX["ocean"]
        lake = world.terrain == TERRAIN_INDEX["lake"]
        ends = bad = 0
        for y, x in zip(*np.nonzero(world.river)):
            y, x = int(y), int(x)
            nxt = world.downstream(y, x)
            if nxt is not None and world.river[nxt]:
                continue
            ends += 1
            if nxt is None or not (ocean[nxt] or lake[nxt]):
                bad += 1
        print(f"seed {seed:>4}: river ends={ends}  ends not in sea or lake={bad}  -> {'OK' if bad == 0 else 'FAIL'}")
        ok &= bad == 0 and ends > 0
    return ok


def _region_pixel_of_world_tile(region, wy, wx):
    """Centre of a world tile inside a region picture, in region-tile coordinates."""
    local_y = wy - region.region_y * 10
    local_x = wx - region.region_x * 10
    return local_y * 10 + 5, local_x * 10 + 5


def _stitched_region(world, rx, ry, cache):
    """A region plus its neighbours, so rivers that cross a region edge can be followed."""
    columns, rows = region_grid_size(world)
    tiles_t = []
    tiles_r = []
    for yy in range(ry - 1, ry + 2):
        row_t = []
        row_r = []
        for xx in range(rx - 1, rx + 2):
            if 0 <= xx < columns and 0 <= yy < rows:
                if (xx, yy) not in cache:
                    cache[xx, yy] = generate_region(world, xx, yy)
                q = cache[xx, yy]
                row_t.append(q.terrain)
                row_r.append(q.river)
            else:
                row_t.append(np.zeros((100, 100), dtype=np.int16))
                row_r.append(np.zeros((100, 100), dtype=bool))
        tiles_t.append(np.concatenate(row_t, axis=1))
        tiles_r.append(np.concatenate(row_r, axis=1))
    return np.concatenate(tiles_t, axis=0), np.concatenate(tiles_r, axis=0)


def check_region_rivers_reach_sea():
    """Where a world river flows into the sea, the region river must touch the sea too."""
    world = World(42)
    checked = failed = 0
    cache = {}
    ocean = world.terrain == TERRAIN_INDEX["ocean"]
    for y, x in zip(*np.nonzero(world.river)):
        y, x = int(y), int(x)
        nxt = world.downstream(y, x)
        if nxt is None or not ocean[nxt]:
            continue
        rx, ry = x // 10, y // 10
        terrain, river = _stitched_region(world, rx, ry, cache)
        # Position of this world tile's centre inside the stitched 3 x 3 block of regions.
        cy = 100 + (y % 10) * 10 + 5
        cx = 100 + (x % 10) * 10 + 5
        h, w = river.shape
        start = None
        for dy in range(-2, 4):
            for dx in range(-2, 4):
                yy, xx = cy + dy, cx + dx
                if 0 <= yy < h and 0 <= xx < w and river[yy, xx]:
                    start = (yy, xx)
        touches = False
        if start is not None:
            seen = {start}
            stack = [start]
            while stack:
                yy, xx = stack.pop()
                for dy, dx in NEIGHBOURS:
                    ny, nx = yy + dy, xx + dx
                    if 0 <= ny < h and 0 <= nx < w:
                        if terrain[ny, nx] == TERRAIN_INDEX["ocean"]:
                            touches = True
                        if river[ny, nx] and (ny, nx) not in seen:
                            seen.add((ny, nx))
                            stack.append((ny, nx))
        checked += 1
        if not touches:
            failed += 1
            print("  mouth not reaching sea:", (x, y))
    print(f"region river mouths checked={checked}  not reaching the sea={failed}  -> {'OK' if failed == 0 and checked else 'FAIL'}")
    return failed == 0 and checked > 0


def check_no_diamond_loops():
    """Region 7,2 of seed 42 used to show diamond-shaped river loops.

    Rivers are drawn only along downstream links, so the drawn river should be
    a set of paths, not closed loops. A loop shows up as a river pixel whose
    removal does not split its neighbours... simpler: count river pixels that
    sit in the middle of a hollow diamond. We check that no  river pixel is
    part of a small closed ring with an empty middle, by looking for the old
    diamond pattern: a river pixel with river neighbours in a ring around a
    non-river centre.
    """
    world = World(42)
    region = generate_region(world, 7, 2)
    river = region.river
    h, w = river.shape
    diamonds = 0
    # A diamond loop has an empty centre surrounded by river pixels on all sides
    # at a short distance, with the diagonals also river. Look for empty tiles
    # fully enclosed by river in a small window.
    for y in range(2, h - 2):
        for x in range(2, w - 2):
            if river[y, x]:
                continue
            # Flood from this empty tile, staying inside a 9x9 window, without crossing river.
            window = 30
            seen = set()
            stack = [(y, x)]
            enclosed = True
            while stack:
                cy, cx = stack.pop()
                if (cy, cx) in seen:
                    continue
                seen.add((cy, cx))
                if abs(cy - y) > window or abs(cx - x) > window:
                    enclosed = False
                    break
                for dy, dx in [(-1, 0), (1, 0), (0, -1), (0, 1)]:
                    ny, nx = cy + dy, cx + dx
                    if not (0 <= ny < h and 0 <= nx < w):
                        enclosed = False
                        break
                    if not river[ny, nx]:
                        stack.append((ny, nx))
            if enclosed and len(seen) >= 4:
                diamonds += 1
    print(f"region (7, 2): enclosed empty pockets inside rivers (diamond loops)={diamonds}  -> {'OK' if diamonds == 0 else 'FAIL'}")
    return diamonds == 0


def check_cli():
    """Bad command-line options should give a short error, not a crash."""
    cases = [
        ["--export", "--seed", "-1"],
        ["--export", "--region", "bad"],
        ["--export", "--region", "1,2,3"],
        ["--export", "--region", "40,0"],
    ]
    ok = True
    for args in cases:
        result = subprocess.run([sys.executable, os.path.join(HERE, "main.py"), *args],
                                cwd=HERE, capture_output=True, text=True)
        friendly = result.returncode == 2 and "Traceback" not in result.stderr and "error:" in result.stderr
        print(f"cli {' '.join(args)}: exit={result.returncode}  friendly error={friendly}  -> {'OK' if friendly else 'FAIL'}")
        ok &= friendly
    return ok


def check_viewer_window():
    """The viewer window must fit within 1920 x 1080 and use square cells."""
    os.environ["SDL_VIDEODRIVER"] = "dummy"
    os.environ["SDL_RENDER_DRIVER"] = "software"
    from contextlib import contextmanager

    import tcod

    from charter_and_cinders import viewer

    sizes = []
    original = tcod.context.new

    @contextmanager
    def wrapped(**kwargs):
        with original(**kwargs) as context:
            real_present = context.present

            def present(console, **present_kwargs):
                real_present(console, **present_kwargs)
                tileset = kwargs.get("tileset")
                sizes.append((tuple(context.sdl_window.size), tileset.tile_width, tileset.tile_height))
                raise StopIteration

            context.present = present
            yield context

    tcod.context.new = wrapped
    try:
        viewer.run_viewer(42, max_frames=1)
    except StopIteration:
        pass
    finally:
        tcod.context.new = original

    if not sizes:
        print("viewer window: no frame drawn  -> FAIL")
        return False
    (width, height), tile_w, tile_h = sizes[0]
    ok = width <= 1920 and height <= 1080 and tile_w == tile_h
    print(f"viewer window: {width} x {height}  cell {tile_w} x {tile_h}  -> {'OK' if ok else 'FAIL'}")
    return ok


def check_lake_continents():
    """Lakes in the region view keep the continent of the land around them."""
    from charter_and_cinders.region import region_tile_info
    ok = True
    for seed in SEEDS:
        world = World(seed)
        columns, rows = region_grid_size(world)
        lakes = wrong = 0
        for ry in range(rows):
            for rx in range(columns):
                region = generate_region(world, rx, ry)
                lake = region.terrain == TERRAIN_INDEX["lake"]
                lakes += int(lake.sum())
                wrong += int((lake & (region.continent < 0)).sum())
        good = wrong == 0
        ok &= good
        print(f"seed {seed:>4}: lake region tiles={lakes}  lakes with no continent={wrong}  -> {'OK' if good else 'FAIL'}")
    # The lake the tester reported: world (293, 44), seed 42, in Norenmoor.
    world = World(42)
    region = generate_region(world, 29, 4)
    info = region_tile_info(world, region, 33, 45)
    good = info["terrain"] == "Lake" and info["continent"] == world.tile_info(293, 44)["continent"]
    print(f"seed 42 lake at world (293, 44): region says {info['terrain']}, continent {info['continent']}  -> {'OK' if good else 'FAIL'}")
    return ok and good


def check_no_stray_grassland():
    """Inland region tiles never become grassland unless the world tile or a neighbour is grassland."""
    from charter_and_cinders.world import dilate
    ok = True
    for seed in SEEDS:
        world = World(seed)
        columns, rows = region_grid_size(world)
        grassland = world.terrain == TERRAIN_INDEX["grassland"]
        near = dilate(grassland) | grassland
        land = world.is_land()
        stray = 0
        for ry in range(rows):
            for rx in range(columns):
                y0, x0 = ry * 10, rx * 10
                y1, x1 = min(world.height, y0 + 10), min(world.width, x0 + 10)
                region_land = land[y0:y1, x0:x1]
                # Ocean-only blocks cannot fail this check. Land that already
                # sits next to grassland is allowed to stay grassland, so those
                # regions do not need generating either.
                if not region_land.any():
                    continue
                if np.all(near[y0:y1, x0:x1] | ~region_land):
                    continue
                region = generate_region(world, rx, ry)
                h, w = region.terrain.shape
                yy, xx = np.mgrid[0:h, 0:w]
                wy = np.minimum(ry * 10 + yy // 10, world.height - 1)
                wx = np.minimum(rx * 10 + xx // 10, world.width - 1)
                bad = (region.terrain == TERRAIN_INDEX["grassland"]) & ~near[wy, wx] & land[wy, wx]
                stray += int(bad.sum())
        good = stray == 0
        ok &= good
        print(f"seed {seed:>4}: inland region grassland with no grassland on the world tile or neighbours={stray}  -> {'OK' if good else 'FAIL'}")
    return ok


def check_missing_font():
    """If fonts/ is missing, the viewer uses another font or exits with a clear message."""
    import shutil
    import tempfile
    folder = tempfile.mkdtemp()
    try:
        package_src = os.path.join(HERE, "src", "charter_and_cinders")
        shutil.copytree(
            package_src,
            os.path.join(folder, "charter_and_cinders"),
            ignore=shutil.ignore_patterns("fonts", "__pycache__"),
        )
        env = dict(
            os.environ,
            SDL_VIDEODRIVER="dummy",
            SDL_RENDER_DRIVER="software",
            PYTHONPATH=folder,
        )
        code = "\n".join([
            "from charter_and_cinders import viewer",
            "try:",
            "    viewer.run_viewer(42, max_frames=1)",
            "    print('RAN')",
            "except SystemExit as e:",
            "    print('EXIT', e)",
        ])
        result = subprocess.run([sys.executable, "-c", code], cwd=folder, env=env,
                                capture_output=True, text=True, timeout=120)
        crashed = "Traceback" in result.stderr
        ran = "RAN" in result.stdout
        clear_exit = "EXIT" in result.stdout and "DejaVuSansMono.ttf" in result.stdout
        good = not crashed and (ran or clear_exit)
        print(f"missing fonts/: crashed={crashed}  ran with another font={ran}  clear exit={clear_exit}  -> {'OK' if good else 'FAIL'}")
        return good
    finally:
        shutil.rmtree(folder)


def test_worlds():
    assert check_worlds()


def test_river_endpoints():
    assert check_river_endpoints()


def test_region_rivers_reach_sea():
    assert check_region_rivers_reach_sea()


def test_no_diamond_loops():
    assert check_no_diamond_loops()


def test_cli():
    assert check_cli()


def test_viewer_window():
    assert check_viewer_window()


def test_lake_continents():
    assert check_lake_continents()


def test_no_stray_grassland():
    assert check_no_stray_grassland()


def test_missing_font():
    assert check_missing_font()


def test_layout_console_is_96_by_54():
    """The new window layout is a fixed 96 x 54 console."""
    import tcod

    from charter_and_cinders.viewer import (
        TILE_SIZE,
        WINDOW_COLUMNS,
        WINDOW_ROWS,
        Viewer,
    )

    assert WINDOW_COLUMNS == 96
    assert WINDOW_ROWS == 54
    assert TILE_SIZE == 20
    viewer = Viewer(42)
    console = tcod.console.Console(WINDOW_COLUMNS, WINDOW_ROWS)
    viewer.draw(console)
    # Row 0 is the status bar, row 53 is the control hints.
    status = "".join(chr(int(console.ch[0, x])) for x in range(WINDOW_COLUMNS))
    footer = "".join(chr(int(console.ch[53, x])) for x in range(WINDOW_COLUMNS))
    assert "WORLD" in status
    assert "Overlay:" in status
    assert "WASD" in footer
    assert "Esc Back" in footer
    # The side panel divider sits in column 58 on the map rows.
    assert chr(int(console.ch[1, 58])) == "│"


def test_window_scales_down_to_fit_smaller_sizes():
    """A smaller window keeps the 96 x 54 console and scales the picture down."""
    os.environ["SDL_VIDEODRIVER"] = "dummy"
    os.environ["SDL_RENDER_DRIVER"] = "software"
    import tcod

    from charter_and_cinders.viewer import (
        WINDOW_COLUMNS,
        WINDOW_ROWS,
        load_tileset,
        present_console,
        starting_window_size,
    )

    tileset = load_tileset()
    assert tileset.tile_width == tileset.tile_height == 20
    start_w, start_h = starting_window_size()
    # Dummy desktops are often smaller than 1080p; the start size must still fit.
    assert start_w <= 1920 and start_h <= 1080

    console = tcod.console.Console(WINDOW_COLUMNS, WINDOW_ROWS)
    console.print(0, 0, "Charter")
    for width, height in ((1920, 1080), (1280, 720), (800, 600)):
        with tcod.context.new(width=width, height=height, tileset=tileset,
                              title="layout-test") as context:
            present_console(context, console)
            win_w, win_h = context.sdl_window.size
            assert win_w <= width
            assert win_h <= height
            # The console itself never changes size.
            assert console.width == 96 and console.height == 54


def main():
    results = {
        "worlds": check_worlds(),
        "river endpoints": check_river_endpoints(),
        "region rivers reach the sea": check_region_rivers_reach_sea(),
        "no diamond loops": check_no_diamond_loops(),
        "cli": check_cli(),
        "viewer window": check_viewer_window(),
        "lake continents": check_lake_continents(),
        "no stray grassland": check_no_stray_grassland(),
        "missing font": check_missing_font(),
    }
    for name, ok in results.items():
        print(f"{name}: {'OK' if ok else 'FAIL'}")
    print("ALL OK" if all(results.values()) else "SOME CHECKS FAILED")


if __name__ == "__main__":
    main()
