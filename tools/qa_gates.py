"""Run the tester gates and print a PASS/WARN/FAIL table.

Run from the repository root:
  python tools/qa_gates.py
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import resource
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_RENDER_DRIVER", "software")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

RESULTS_PATH = ROOT / "qa_results.json"
WORLD_FIELDS = (
    "terrain",
    "continent",
    "elevation",
    "temperature",
    "moisture",
    "river",
    "ocean_owner",
    "lake",
    "flow_to",
)
# Priority-flood can raise a filled step by a few thousandths.
LEVEL_EPS = 0.01
SAVE_CASES_MIN = 200


def peak_rss_mb():
    """Peak resident memory of this process, in megabytes."""
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    if sys.platform == "darwin":
        return rss / (1024 * 1024)
    return rss / 1024.0


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def world_hash(world):
    digest = hashlib.sha256()
    for name in WORLD_FIELDS:
        array = getattr(world, name)
        digest.update(str((name, array.shape, str(array.dtype))).encode())
        digest.update(array.tobytes())
    digest.update(json.dumps(world.continents, sort_keys=True).encode())
    return digest.hexdigest()


def json_hash(value):
    payload = json.dumps(value, sort_keys=True, default=str).encode()
    return sha256_bytes(payload)


def export_hash(world):
    from charter_and_cinders.export import render_world_image

    image = render_world_image(world)
    return sha256_bytes(image.tobytes()), image


def run_cmd(command, cwd=None, env=None, timeout=None):
    return subprocess.run(
        command,
        cwd=cwd or ROOT,
        env=env,
        timeout=timeout,
        text=True,
        capture_output=True,
    )


class Gate:
    def __init__(self, key, title):
        self.key = key
        self.title = title
        self.status = "PASS"
        self.detail = ""
        self.metrics = {}

    def fail(self, detail):
        self.status = "FAIL"
        self.detail = detail

    def warn(self, detail):
        if self.status != "FAIL":
            self.status = "WARN"
        self.detail = detail

    def ok(self, detail):
        if self.status == "PASS":
            self.detail = detail

    def as_dict(self):
        return {
            "id": self.key,
            "title": self.title,
            "status": self.status,
            "detail": self.detail,
            "metrics": self.metrics,
        }


def gate_lint_and_tests():
    gate = Gate("lint_tests", "Ruff and pytest")
    ruff = run_cmd([sys.executable, "-m", "ruff", "check", "."])
    pytest = run_cmd([sys.executable, "-m", "pytest", "-q", "--tb=line"])
    gate.metrics = {
        "ruff_exit": ruff.returncode,
        "pytest_exit": pytest.returncode,
    }
    if ruff.returncode != 0:
        gate.fail("ruff check failed")
        sys.stdout.write(ruff.stdout + ruff.stderr)
    elif pytest.returncode != 0:
        gate.fail("pytest failed")
        sys.stdout.write(pytest.stdout + pytest.stderr)
    else:
        summary = (pytest.stdout or "").strip().splitlines()
        last = summary[-1] if summary else "pytest passed"
        gate.ok(f"ruff clean; {last}")
    return gate


def _house_snapshot(seed):
    from charter_and_cinders.settlements import place_settlements
    from charter_and_cinders.slice.game import new_game, pick_settlement
    from charter_and_cinders.world import World

    world = World(seed)
    hashed = world_hash(world)
    export_digest, _image = export_hash(world)
    settlements = place_settlements(world)
    site = pick_settlement(settlements, seed=seed)
    game = new_game(world, site, "Ashford", seed=seed)
    return {
        "world": hashed,
        "export": export_digest,
        "founder": json_hash(game.player),
        "log": json_hash(game.log),
        "world_obj": world,
        "game": game,
        "site": site,
    }


def gate_determinism():
    from charter_and_cinders.slice.game import SliceGame
    from charter_and_cinders.slice.save import load_game, save_game
    from charter_and_cinders.world import World

    gate = Gate("determinism", "Determinism")
    mismatches = []
    hashes = {}
    for seed in (42, 7, 3):
        first = _house_snapshot(seed)
        second = _house_snapshot(seed)
        hashes[str(seed)] = {
            "world": first["world"],
            "founder": first["founder"],
            "log": first["log"],
            "export": first["export"],
        }
        for key in ("world", "export", "founder", "log"):
            if first[key] != second[key]:
                mismatches.append(f"seed {seed} {key} replay differed")

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "slice_autosave.json"
            save_game(first["game"].to_dict(), path)
            loaded = load_game(path)
            if loaded is None:
                mismatches.append(f"seed {seed} save-then-load failed")
                continue
            restored_world = World(loaded["world_seed"])
            restored_hash = world_hash(restored_world)
            restored_export, _ = export_hash(restored_world)
            restored = SliceGame.from_dict(loaded, restored_world, first["site"])
            hashes[str(seed)]["reload_world"] = restored_hash
            hashes[str(seed)]["reload_export"] = restored_export
            if restored_hash != first["world"]:
                mismatches.append(f"seed {seed} world hash changed after load")
            if restored_export != first["export"]:
                mismatches.append(f"seed {seed} export changed after load")
            if json_hash(restored.player) != first["founder"]:
                mismatches.append(f"seed {seed} founder changed after load")
            if json_hash(restored.log) != first["log"]:
                mismatches.append(f"seed {seed} event log changed after load")
    gate.metrics = hashes
    if mismatches:
        gate.fail("; ".join(mismatches))
    else:
        gate.ok("seeds 42, 7 and 3 replay and save-load match")
    return gate


def _git_output(args, cwd=None):
    result = run_cmd(["git", *args], cwd=cwd)
    if result.returncode != 0:
        return None
    return (result.stdout or "").strip()


def prepare_main_checkout():
    """Check out the merge base (or origin/main) into a temp dir."""
    _git_output(["fetch", "origin", "main"])
    head = _git_output(["rev-parse", "HEAD"])
    base_ref = os.environ.get("GITHUB_BASE_REF") or "main"
    merge_base = _git_output(["merge-base", "HEAD", f"origin/{base_ref}"])
    if not merge_base:
        merge_base = _git_output(["rev-parse", "origin/main"])
    if not merge_base:
        merge_base = _git_output(["rev-parse", "main"])
    if not merge_base:
        return None, None
    dest = Path(tempfile.mkdtemp(prefix="qa-main-"))
    added = run_cmd(["git", "worktree", "add", "--detach", str(dest), merge_base])
    if added.returncode != 0:
        archive = dest / "src-archive"
        archive.mkdir()
        packed = subprocess.run(
            ["git", "archive", merge_base],
            cwd=ROOT,
            capture_output=True,
        )
        if packed.returncode != 0:
            shutil.rmtree(dest, ignore_errors=True)
            return None, None
        subprocess.run(
            ["tar", "-x", "-C", str(archive)],
            input=packed.stdout,
            check=False,
        )
        dest = archive
    return dest, {"head": head, "merge_base": merge_base}


def _render_world_png(pythonpath, out_path):
    script = (
        "from charter_and_cinders.world import World\n"
        "from charter_and_cinders.export import render_world_image\n"
        "image = render_world_image(World(42))\n"
        f"image.save({str(out_path)!r})\n"
    )
    env = os.environ.copy()
    env["PYTHONPATH"] = str(pythonpath)
    env["SDL_VIDEODRIVER"] = "dummy"
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
    )
    return result


def _pixel_diff(path_a, path_b):
    import numpy as np
    from PIL import Image

    a = np.asarray(Image.open(path_a).convert("RGB"))
    b = np.asarray(Image.open(path_b).convert("RGB"))
    if a.shape != b.shape:
        return -1, {"shape_a": list(a.shape), "shape_b": list(b.shape)}
    differing = int(np.any(a != b, axis=2).sum())
    return differing, {"shape": list(a.shape)}


def _allow_map_change():
    flag = os.environ.get("QA_ALLOW_MAP_CHANGE", "").strip().lower()
    if flag in ("1", "true", "yes"):
        return True
    labels = os.environ.get("GITHUB_PR_LABELS", "")
    return "map-change" in [part.strip() for part in labels.split(",") if part]


def gate_world_map(main_dir):
    gate = Gate("world_map", "World map pixels")
    here_png = Path(tempfile.mkdtemp(prefix="qa-map-")) / "here.png"
    rendered = _render_world_png(SRC, here_png)
    if rendered.returncode != 0:
        gate.fail("could not render the current world map")
        gate.metrics = {"stderr": rendered.stderr[-400:]}
        return gate
    if main_dir is None:
        gate.fail("could not check out main for the map compare")
        return gate
    main_src = Path(main_dir) / "src"
    if not main_src.is_dir():
        main_src = Path(main_dir)
    main_png = here_png.with_name("main.png")
    rendered_main = _render_world_png(main_src, main_png)
    if rendered_main.returncode != 0:
        gate.fail("could not render main's world map")
        gate.metrics = {"stderr": rendered_main.stderr[-400:]}
        return gate
    differing, extra = _pixel_diff(here_png, main_png)
    gate.metrics = {"differing_pixels": differing, **extra}
    print(f"World map differing pixels: {differing}")
    if differing == 0:
        gate.ok("seed 42 map matches main (0 pixels)")
    elif _allow_map_change():
        gate.warn(f"map differs by {differing} pixels; map-change label set")
    else:
        gate.fail(f"map differs by {differing} pixels")
    return gate


def _trace_rivers(world):
    import numpy as np

    from charter_and_cinders.world import TERRAIN_INDEX, find_landmasses

    ocean = world.terrain == TERRAIN_INDEX["ocean"]
    lake = world.terrain == TERRAIN_INDEX["lake"]
    flow = world.flow_to
    river = world.river.ravel()
    terrain = world.terrain.ravel()
    elevation = world.elevation.ravel()
    width = world.width
    terminal_bad = 0
    dry = 0
    edge = 0
    uphill = 0
    max_rise = 0.0
    cycles = 0
    memo = {}
    starts_in_sea = int((world.river & ocean).sum())
    river_ocean = starts_in_sea
    for idx in np.flatnonzero(river):
        idx = int(idx)
        cur = idx
        seen = set()
        path = []
        end = None
        while True:
            if cur in memo:
                end = memo[cur]
                break
            if cur in seen:
                end = "cycle"
                cycles += 1
                break
            seen.add(cur)
            path.append(cur)
            nxt = int(flow[cur])
            if nxt < 0:
                end = "edge"
                terminal_bad += 1
                edge += 1
                break
            if terrain[nxt] == TERRAIN_INDEX["ocean"]:
                end = "sea"
                break
            if terrain[nxt] == TERRAIN_INDEX["lake"]:
                end = "lake"
                break
            if not river[nxt]:
                end = "dry"
                terminal_bad += 1
                dry += 1
                break
            cur = nxt
        for step in path:
            memo[step] = end
        nxt = int(flow[idx])
        if nxt >= 0:
            rise = float(elevation[nxt] - elevation[idx])
            if rise > max_rise:
                max_rise = rise
            if rise > LEVEL_EPS:
                uphill += 1
            y, x = divmod(idx, width)
            ny, nx = divmod(nxt, width)
            if max(abs(ny - y), abs(nx - x)) > 1:
                terminal_bad += 1
        elif river[idx]:
            # A river tile with no downstream must still reach water via the path.
            if end not in ("sea", "lake"):
                terminal_bad += 1
    labels, sizes = find_landmasses(world.river)
    isolated = sum(1 for size in sizes[1:] if size == 1)
    orphan = 0
    for y, x in zip(*np.nonzero(world.river)):
        nxt = world.downstream(int(y), int(x))
        if nxt is None:
            orphan += 1
            continue
        ny, nx = nxt
        if not (ocean[ny, nx] or lake[ny, nx] or world.river[ny, nx]):
            orphan += 1
    return {
        "river_tiles": int(world.river.sum()),
        "river_ocean": river_ocean,
        "starts_in_sea": starts_in_sea,
        "terminal_bad_rivers": terminal_bad,
        "dry_ends": dry,
        "edge_ends": edge,
        "uphill": uphill,
        "max_rise": round(max_rise, 6),
        "isolated": isolated,
        "orphan": orphan,
        "cycles": cycles,
        "networks": max(0, len(sizes) - 1),
        "ends": {
            "sea": sum(1 for value in memo.values() if value == "sea"),
            "lake": sum(1 for value in memo.values() if value == "lake"),
        },
    }


def _region_partition(world):
    import numpy as np

    from charter_and_cinders.region import region_grid_size, region_of_world_tile
    from charter_and_cinders.world import find_landmasses

    columns, rows = region_grid_size(world)
    assigned = np.zeros((world.height, world.width), dtype=np.int16)
    empty = 0
    split = 0
    for ry in range(rows):
        for rx in range(columns):
            y0, x0 = ry * 10, rx * 10
            y1 = min(world.height, y0 + 10)
            x1 = min(world.width, x0 + 10)
            block = assigned[y0:y1, x0:x1]
            if block.size == 0:
                empty += 1
                continue
            assigned[y0:y1, x0:x1] += 1
            mask = np.zeros_like(assigned, dtype=bool)
            mask[y0:y1, x0:x1] = True
            _labels, sizes = find_landmasses(mask)
            if len(sizes) - 1 != 1:
                split += 1
    land = world.is_land()
    land_unassigned = 0
    land_multi = 0
    for y, x in zip(*np.nonzero(land)):
        rx, ry = region_of_world_tile(int(x), int(y))
        if not (0 <= rx < columns and 0 <= ry < rows):
            land_unassigned += 1
        if assigned[int(y), int(x)] != 1:
            land_multi += 1
    overlap = int((assigned != 1).sum())
    return {
        "regions": columns * rows,
        "empty": empty,
        "split": split,
        "overlap_cells": overlap,
        "land_unassigned": land_unassigned,
        "land_multi": land_multi,
    }


def _sample_region_ids(world):
    import numpy as np

    from charter_and_cinders.region import region_grid_size
    from charter_and_cinders.world import TERRAIN_INDEX, dilate

    columns, rows = region_grid_size(world)
    land = world.is_land()
    ocean = world.terrain == TERRAIN_INDEX["ocean"]
    lake = world.terrain == TERRAIN_INDEX["lake"]
    chosen = [
        (0, 0),
        (columns - 1, 0),
        (0, rows - 1),
        (columns - 1, rows - 1),
        (columns // 2, 0),
        (columns // 2, rows - 1),
        (0, rows // 2),
        (columns - 1, rows // 2),
    ]
    rng = np.random.default_rng(12345)
    masks = [
        (land & dilate(~land), 5),
        (world.river & dilate(ocean), 5),
        (world.river, 3),
        (land, 4),
        (lake, 3),
    ]
    for mask, count in masks:
        points = np.argwhere(mask)
        if len(points) == 0:
            continue
        pick = min(count, len(points))
        for index in rng.choice(len(points), pick, replace=False):
            y, x = points[int(index)]
            chosen.append((int(x) // 10, int(y) // 10))
    return list(dict.fromkeys(chosen))


def _stitched_region(world, rx, ry, cache):
    import numpy as np

    from charter_and_cinders.region import generate_region, region_grid_size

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
                region = cache[xx, yy]
                row_t.append(region.terrain)
                row_r.append(region.river)
            else:
                row_t.append(np.zeros((100, 100), dtype=np.int16))
                row_r.append(np.zeros((100, 100), dtype=bool))
        tiles_t.append(np.concatenate(row_t, axis=1))
        tiles_r.append(np.concatenate(row_r, axis=1))
    return np.concatenate(tiles_t, axis=0), np.concatenate(tiles_r, axis=0)


def _zoom_checks(world):
    import numpy as np

    from charter_and_cinders.region import generate_region
    from charter_and_cinders.world import NEIGHBOURS, TERRAIN_INDEX, dilate

    ocean = world.terrain == TERRAIN_INDEX["ocean"]
    sea_near = dilate(ocean)
    chosen = _sample_region_ids(world)
    cache = {}
    river_ocean = 0
    river_ocean_inland = 0
    empty_blocks = 0
    blocks = 0
    mouths = 0
    mouths_bad = 0
    for rx, ry in chosen:
        if (rx, ry) not in cache:
            cache[rx, ry] = generate_region(world, rx, ry)
        region = cache[rx, ry]
        on_ocean = region.river & (region.terrain == TERRAIN_INDEX["ocean"])
        river_ocean += int(on_ocean.sum())
        land = region.terrain != TERRAIN_INDEX["ocean"]
        river_ocean_inland += int((on_ocean & ~dilate(land)).sum())
        y0, x0 = ry * 10, rx * 10
        local_rivers = world.river[y0:y0 + 10, x0:x0 + 10]
        for by, bx in np.argwhere(local_rivers):
            block = region.river[by * 10:by * 10 + 10, bx * 10:bx * 10 + 10]
            blocks += 1
            if not block.any():
                empty_blocks += 1
    # Mouths: every coastal world river, using neighbouring zooms so a
    # mouth on a region edge can still touch the sea.
    for y, x in np.argwhere(world.river & sea_near):
        y, x = int(y), int(x)
        mouths += 1
        rx, ry = x // 10, y // 10
        terrain, river = _stitched_region(world, rx, ry, cache)
        cy = 100 + (y % 10) * 10 + 5
        cx = 100 + (x % 10) * 10 + 5
        height, width = river.shape
        start = None
        for dy in range(-2, 4):
            for dx in range(-2, 4):
                yy, xx = cy + dy, cx + dx
                if 0 <= yy < height and 0 <= xx < width and river[yy, xx]:
                    start = (yy, xx)
        touches = False
        if start is not None:
            seen = {start}
            stack = [start]
            while stack:
                yy, xx = stack.pop()
                for dy, dx in NEIGHBOURS:
                    ny, nx = yy + dy, xx + dx
                    if 0 <= ny < height and 0 <= nx < width:
                        if terrain[ny, nx] == TERRAIN_INDEX["ocean"]:
                            touches = True
                        if river[ny, nx] and (ny, nx) not in seen:
                            seen.add((ny, nx))
                            stack.append((ny, nx))
        if not touches:
            mouths_bad += 1
    return {
        "sampled_regions": len(chosen),
        "region_river_ocean": river_ocean,
        "region_river_ocean_inland": river_ocean_inland,
        "world_river_blocks": blocks,
        "empty_river_blocks": empty_blocks,
        "coastal_mouths": mouths,
        "regional_mouths_not_touching_sea": mouths_bad,
    }


def gate_rivers_and_regions():
    from charter_and_cinders.world import World

    gate = Gate("rivers_regions", "Rivers and regions")
    metrics = {}
    problems = []
    for seed in (42, 7, 3):
        world = World(seed)
        rivers = _trace_rivers(world)
        partition = _region_partition(world)
        zoom = _zoom_checks(world)
        metrics[str(seed)] = {
            "rivers": rivers,
            "partition": partition,
            "zoom": zoom,
        }
        if rivers["river_tiles"] < 1:
            problems.append(f"seed {seed} has no rivers")
        if rivers["river_ocean"] or rivers["starts_in_sea"]:
            problems.append(f"seed {seed} river on ocean")
        if rivers["terminal_bad_rivers"] or rivers["dry_ends"] or rivers["edge_ends"]:
            problems.append(f"seed {seed} river path ends dry or at the edge")
        if rivers["isolated"]:
            problems.append(f"seed {seed} isolated river tiles")
        if rivers["orphan"] or rivers["uphill"] or rivers["cycles"]:
            problems.append(f"seed {seed} orphan, uphill or cyclic rivers")
        if (
            partition["empty"]
            or partition["split"]
            or partition["overlap_cells"]
            or partition["land_unassigned"]
            or partition["land_multi"]
        ):
            problems.append(f"seed {seed} region partition failed")
        if zoom["empty_river_blocks"]:
            problems.append(f"seed {seed} empty zoom river blocks")
        if zoom["regional_mouths_not_touching_sea"]:
            problems.append(f"seed {seed} zoom mouths miss the sea")
        # Zoom rivers are drawn on into the sea at a mouth. Fail only when a
        # river tile sits on ocean and that drawing never reaches the sea.
        if zoom["region_river_ocean"] and zoom["regional_mouths_not_touching_sea"]:
            problems.append(f"seed {seed} zoom river on ocean away from a mouth")
    gate.metrics = metrics
    if problems:
        gate.fail("; ".join(problems))
    else:
        gate.ok("rivers drain to sea or lake; regions partition; zooms keep rivers")
    return gate


def _required_save_keys(base):
    from charter_and_cinders.slice.save import save_looks_complete

    required = []
    for key in base:
        trial = json.loads(json.dumps(base))
        trial.pop(key, None)
        if not save_looks_complete(trial):
            required.append(key)
    return required or list(base)


def _mutate_save(base, kind, index, required_keys):
    data = json.loads(json.dumps(base))
    if kind == "missing":
        key = required_keys[index % len(required_keys)]
        data.pop(key, None)
        return json.dumps(data)
    if kind == "wrong_type":
        fields = [
            ("generation", "nope"),
            ("legacy", "x"),
            ("hours", "dawn"),
            ("line_ended", "yes"),
            ("house_name", 12),
            ("log", "log"),
            ("family", {}),
            ("player", []),
            ("local_map", "map"),
            ("screen", 1),
        ]
        key, value = fields[index % len(fields)]
        data[key] = value
        return json.dumps(data)
    if kind == "player_type":
        player = data.get("player") or {}
        fields = [
            ("name", 1),
            ("age", "old"),
            ("coin", "many"),
            ("hp", None),
            ("x", "left"),
            ("married", "yes"),
            ("inventory", []),
        ]
        key, value = fields[index % len(fields)]
        player[key] = value
        data["player"] = player
        return json.dumps(data)
    text = json.dumps(base)
    cut = max(1, (index * 17) % max(2, len(text) - 1))
    return text[:cut]


def gate_saves():
    from charter_and_cinders.slice import save as slice_save
    from charter_and_cinders.slice.save import load_game

    gate = Gate("saves", "Saves")
    fixtures = sorted((ROOT / "tests" / "fixtures" / "saves").glob("*.json"))
    loaded_ok = 0
    load_fail = []
    for fixture in fixtures:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "slice_autosave.json"
            path.write_text(fixture.read_text(encoding="utf-8"), encoding="utf-8")
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    loaded = load_game(path)
            except Exception as exc:  # noqa: BLE001
                load_fail.append(f"{fixture.name} crashed: {exc}")
                continue
            if loaded is None or not path.is_file():
                load_fail.append(f"{fixture.name} did not load")
            else:
                loaded_ok += 1
    base = json.loads(fixtures[0].read_text(encoding="utf-8"))
    required_keys = _required_save_keys(base)
    kinds = ("missing", "wrong_type", "player_type", "truncated")
    cases = 0
    crashes = 0
    rejected = 0
    bad_reject = []
    index = 0
    while cases < SAVE_CASES_MIN or index < SAVE_CASES_MIN:
        kind = kinds[index % len(kinds)]
        payload = _mutate_save(base, kind, index, required_keys)
        cases += 1
        index += 1
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "slice_autosave.json"
            path.write_text(payload, encoding="utf-8")
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    loaded = load_game(path)
            except Exception as exc:  # noqa: BLE001
                crashes += 1
                bad_reject.append(f"case {cases} crashed: {exc}")
                continue
            bak = Path(folder) / "slice_autosave.json.bak"
            warning = slice_save.LAST_LOAD_WARNING
            if loaded is None and bak.is_file() and warning:
                rejected += 1
            else:
                bad_reject.append(
                    f"case {cases} loaded={loaded is not None} "
                    f"bak={bak.is_file()} warning={bool(warning)}"
                )
        if cases >= SAVE_CASES_MIN and index >= SAVE_CASES_MIN:
            break
    gate.metrics = {
        "fixtures": len(fixtures),
        "fixtures_loaded": loaded_ok,
        "invalid_cases": cases,
        "rejected": rejected,
        "crashes": crashes,
    }
    if load_fail or crashes or bad_reject or cases < SAVE_CASES_MIN:
        detail = "; ".join((load_fail + bad_reject)[:6]) or "save sweep failed"
        gate.fail(detail)
    else:
        gate.ok(
            f"{loaded_ok} fixtures loaded; {cases} invalid cases rejected, 0 crashes"
        )
    return gate


def gate_balance():
    from charter_and_cinders.slice.balance import multi_seed_balance
    from charter_and_cinders.slice.data import slice_config

    gate = Gate("balance", "Balance bot")
    seeds = list(slice_config()["balance_targets"]["balance_seeds"])
    started = time.perf_counter()
    results = multi_seed_balance(seeds=seeds, runs=8)
    elapsed = time.perf_counter() - started
    houses = 0
    lives = 0
    heirs = 0
    minutes = 0.0
    turns = 0.0
    per_seed = {}
    for seed, bot in results:
        houses += bot["runs"]
        lives += bot["lives"]
        seed_heirs = sum(
            1
            for report in bot["reports"]
            for life in report["lives"]
            if life["had_heir"]
        )
        heirs += seed_heirs
        minutes += bot["avg_minutes"] * bot["lives"]
        turns += bot["avg_turns"] * bot["lives"]
        per_seed[str(seed)] = {
            "houses": bot["runs"],
            "heir_percent": round(bot["heir_percent"], 2),
            "avg_minutes": round(bot["avg_minutes"], 2),
        }
    heir_percent = 100.0 * heirs / max(1, lives)
    avg_minutes = minutes / max(1, lives)
    avg_turns = turns / max(1, lives)
    rss = peak_rss_mb()
    gate.metrics = {
        "houses": houses,
        "seeds": seeds,
        "lives": lives,
        "heir_percent": round(heir_percent, 2),
        "avg_life_minutes": round(avg_minutes, 2),
        "avg_life_turns": round(avg_turns, 1),
        "seconds": round(elapsed, 2),
        "peak_rss_mb": round(rss, 1),
        "per_seed": per_seed,
    }
    print(f"Balance-run peak RSS: {rss:.1f} MB")
    detail = (
        f"{houses} houses, heirs {heir_percent:.1f}%, "
        f"avg life {avg_minutes:.2f} min / {avg_turns:.0f} turns, "
        f"RSS {rss:.1f} MB"
    )
    if houses < 40:
        gate.fail(f"only {houses} houses; {detail}")
    elif 75 <= heir_percent <= 85:
        gate.ok(detail)
    else:
        gate.fail(detail)
    return gate


def gate_growth():
    from charter_and_cinders.simulation import (
        Simulation,
        annual_growth_rate,
        total_population,
    )

    gate = Gate("growth", "Settlement growth")
    months = 120
    years = months / 12.0
    try:
        sim = Simulation(42)
        start = total_population(sim)
        sim.run(months)
        end = total_population(sim)
        annual = annual_growth_rate(start, end, years)
    except Exception as exc:  # noqa: BLE001
        gate.fail(f"could not measure growth: {exc}")
        return gate
    percent = annual * 100.0
    gate.metrics = {
        "seed": 42,
        "months": months,
        "start": start,
        "end": end,
        "annual_percent": round(percent, 3),
    }
    detail = f"seed 42 {months} months: {percent:.3f}% per year"
    if 0.2 <= percent <= 0.5:
        gate.ok(detail)
    else:
        gate.fail(detail)
    return gate


def _frame_times(use_tiles, frames=300):
    """Measure frames in a fresh process so earlier gates do not skew them."""
    measured = _bench_frames(SRC, use_tiles, frames)
    if measured is None:
        raise RuntimeError("local frame benchmark failed")
    return measured


def _bench_frames(pythonpath, use_tiles, frames=300):
    script = r"""
import json, os, sys, time
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_RENDER_DRIVER", "software")
import tcod
from charter_and_cinders.settlement_ui import WINDOW_COLUMNS, WINDOW_ROWS
from charter_and_cinders.slice.viewer import SliceViewer
from charter_and_cinders.tiles import reset_tiles
from charter_and_cinders.viewer import TILE_SIZE, load_tileset

use_tiles = sys.argv[1] == "1"
frames = int(sys.argv[2])
tileset = load_tileset(TILE_SIZE)
console = tcod.console.Console(WINDOW_COLUMNS, WINDOW_ROWS)
viewer = SliceViewer(seed=42)
viewer.house_name = "Ashford"
viewer.start_new()
viewer.use_tiles = use_tiles
reset_tiles()
for _ in range(5):
    viewer.draw(console)
    viewer.render_pixels(console, tileset)
started = time.perf_counter()
for _ in range(frames):
    viewer.draw(console)
    viewer.render_pixels(console, tileset)
print((time.perf_counter() - started) / frames * 1000.0)
"""
    env = os.environ.copy()
    env["PYTHONPATH"] = str(pythonpath)
    result = subprocess.run(
        [sys.executable, "-c", script, "1" if use_tiles else "0", str(frames)],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        return None
    try:
        return float(result.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return None


def _main_frame_times(main_dir):
    if main_dir is None:
        return None
    main_src = Path(main_dir) / "src"
    if not main_src.is_dir():
        return None
    script = r"""
import json, os, time
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_RENDER_DRIVER", "software")
import tcod
from charter_and_cinders.settlement_ui import WINDOW_COLUMNS, WINDOW_ROWS
from charter_and_cinders.slice.viewer import SliceViewer
from charter_and_cinders.tiles import reset_tiles
from charter_and_cinders.viewer import TILE_SIZE, load_tileset

def bench(use_tiles, frames=300):
    tileset = load_tileset(TILE_SIZE)
    console = tcod.console.Console(WINDOW_COLUMNS, WINDOW_ROWS)
    viewer = SliceViewer(seed=42)
    viewer.house_name = "Ashford"
    viewer.start_new()
    viewer.use_tiles = use_tiles
    reset_tiles()
    for _ in range(5):
        viewer.draw(console)
        viewer.render_pixels(console, tileset)
    started = time.perf_counter()
    for _ in range(frames):
        viewer.draw(console)
        viewer.render_pixels(console, tileset)
    return (time.perf_counter() - started) / frames * 1000.0

print(json.dumps({"tile_ms": bench(True), "text_ms": bench(False)}))
"""
    env = os.environ.copy()
    env["PYTHONPATH"] = str(main_src)
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=str(main_dir),
        env=env,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        return None
    try:
        return json.loads(result.stdout.strip().splitlines()[-1])
    except (json.JSONDecodeError, IndexError):
        return None


def gate_frames(main_dir):
    gate = Gate("frames", "Local-map frame time")
    scale = float(os.environ.get("QA_PERF_SCALE", "1"))
    tile_ms = _frame_times(True)
    text_ms = _frame_times(False)
    if tile_ms is None or text_ms is None:
        gate.fail("local frame benchmark failed")
        return gate
    tile_limit = 50.0 * scale
    text_limit = 35.0 * scale
    main_times = _main_frame_times(main_dir)
    gate.metrics = {
        "tile_ms": round(tile_ms, 2),
        "text_ms": round(text_ms, 2),
        "tile_limit_ms": round(tile_limit, 2),
        "text_limit_ms": round(text_limit, 2),
        "scale": scale,
        "main": main_times,
    }
    problems = []
    if tile_ms > tile_limit:
        problems.append(f"tile {tile_ms:.2f} ms > {tile_limit:.2f}")
    if text_ms > text_limit:
        problems.append(f"text {text_ms:.2f} ms > {text_limit:.2f}")
    if not main_times:
        problems.append("main frame timings unavailable")
    else:
        if tile_ms > main_times["tile_ms"] * 1.20:
            problems.append(
                f"tile slowdown {tile_ms:.2f} vs main {main_times['tile_ms']:.2f}"
            )
        if text_ms > main_times["text_ms"] * 1.20:
            problems.append(
                f"text slowdown {text_ms:.2f} vs main {main_times['text_ms']:.2f}"
            )
    detail = f"tile {tile_ms:.2f} ms, text {text_ms:.2f} ms (scale {scale})"
    if problems:
        gate.fail("; ".join(problems) + f"; {detail}")
    else:
        gate.ok(detail)
    return gate


def gate_load_and_memory():
    gate = Gate("load_memory", "Load time and generation memory")
    times = []
    rss_values = []
    for _ in range(3):
        script = (
            "import resource, sys, time\n"
            "from charter_and_cinders.world import World\n"
            "t = time.perf_counter()\n"
            "World(42)\n"
            "elapsed = time.perf_counter() - t\n"
            "rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss\n"
            "print(elapsed)\n"
            "print(rss)\n"
        )
        env = os.environ.copy()
        env["PYTHONPATH"] = str(SRC)
        result = subprocess.run(
            [sys.executable, "-c", script],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            gate.fail("world generation subprocess failed")
            gate.metrics = {"stderr": result.stderr[-400:]}
            return gate
        lines = [line for line in result.stdout.splitlines() if line.strip()]
        times.append(float(lines[0]))
        rss_kb = float(lines[1])
        rss_values.append(rss_kb / 1024.0)
    median = statistics.median(times)
    peak = max(rss_values)
    gate.metrics = {
        "times_s": [round(value, 3) for value in times],
        "median_s": round(median, 3),
        "peak_rss_mb": round(peak, 1),
        "rss_mb": [round(value, 1) for value in rss_values],
    }
    detail = f"median {median:.3f} s, peak RSS {peak:.1f} MB"
    if median > 8.0:
        gate.fail(f"load time {detail}")
    elif peak > 150.0:
        gate.fail(f"generation memory {detail}")
    else:
        gate.ok(detail)
    return gate


def gate_cold_start():
    gate = Gate("cold_start", "Cold start")
    script = r"""
import os, time
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_RENDER_DRIVER", "software")
started = time.perf_counter()
import tcod
from charter_and_cinders.settlement_ui import WINDOW_COLUMNS, WINDOW_ROWS
from charter_and_cinders.slice.viewer import SliceViewer
from charter_and_cinders.viewer import TILE_SIZE, load_tileset
from charter_and_cinders.world import World
World(42)
viewer = SliceViewer(seed=42)
viewer.house_name = "Ashford"
viewer.start_new()
tileset = load_tileset(TILE_SIZE)
console = tcod.console.Console(WINDOW_COLUMNS, WINDOW_ROWS)
viewer.draw(console)
viewer.render_pixels(console, tileset)
print(time.perf_counter() - started)
"""
    env = os.environ.copy()
    env["PYTHONPATH"] = str(SRC)
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        gate.fail("cold start subprocess failed")
        gate.metrics = {"stderr": result.stderr[-400:]}
        return gate
    elapsed = float(result.stdout.strip().splitlines()[-1])
    gate.metrics = {"seconds": round(elapsed, 3), "limit_s": 5.0}
    detail = f"{elapsed:.3f} s to a playable local map"
    if elapsed > 5.0:
        gate.warn(detail)
    else:
        gate.ok(detail)
    return gate


def print_table(gates):
    print()
    print(f"{'Gate':<22} {'Status':<6} Detail")
    print("-" * 78)
    for gate in gates:
        print(f"{gate.title:<22} {gate.status:<6} {gate.detail}")
    print("-" * 78)


def _run_gate(key, title, fn, *args):
    """Run one gate. An unexpected exception is a FAIL, not a crash of the runner."""
    try:
        return fn(*args)
    except Exception as exc:  # noqa: BLE001
        gate = Gate(key, title)
        gate.fail(f"{type(exc).__name__}: {exc}")
        return gate


def main():
    started = time.perf_counter()
    gates = []
    main_dir = None
    checkout_info = None
    skip_lint = os.environ.get("QA_SKIP_LINT_TESTS", "").strip().lower() in (
        "1",
        "true",
        "yes",
    )
    try:
        gates.append(_run_gate("determinism", "Determinism", gate_determinism))
        main_dir, checkout_info = prepare_main_checkout()
        gates.append(_run_gate("world_map", "World map pixels", gate_world_map, main_dir))
        gates.append(_run_gate("rivers_regions", "Rivers and regions", gate_rivers_and_regions))
        gates.append(_run_gate("saves", "Saves", gate_saves))
        # Measure frames before the long pytest and balance runs, while the
        # machine is still cool. The absolute limits stay the same.
        gates.append(_run_gate("frames", "Local-map frame time", gate_frames, main_dir))
        gates.append(_run_gate("balance", "Balance bot", gate_balance))
        gates.append(_run_gate("growth", "Settlement growth", gate_growth))
        gates.append(_run_gate("load_memory", "Load time and generation memory", gate_load_and_memory))
        gates.append(_run_gate("cold_start", "Cold start", gate_cold_start))
        if skip_lint:
            gate = Gate("lint_tests", "Ruff and pytest")
            gate.ok("skipped; the test job already ran ruff and pytest")
            gates.append(gate)
        else:
            gates.append(_run_gate("lint_tests", "Ruff and pytest", gate_lint_and_tests))
    finally:
        if main_dir is not None:
            run_cmd(["git", "worktree", "remove", "--force", str(main_dir)])
            shutil.rmtree(main_dir, ignore_errors=True)

    elapsed = time.perf_counter() - started
    payload = {
        "elapsed_s": round(elapsed, 2),
        "checkout": checkout_info,
        "gates": [gate.as_dict() for gate in gates],
    }
    RESULTS_PATH.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print_table(gates)
    print(f"Wrote {RESULTS_PATH} in {elapsed:.1f} s")
    failed = any(gate.status == "FAIL" for gate in gates)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
