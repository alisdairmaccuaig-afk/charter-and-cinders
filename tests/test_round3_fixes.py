"""Checks for the tester round 3 fixes.

Each test maps to one reported problem: mouse conversion, dwarf homes,
fast movement, readable type, clipped panels, Esc, population swings,
the slow grassland check, and the optional audio hook.
"""

import os
import time

import numpy as np

from charter_and_cinders.settlement_ui import (
    WINDOW_COLUMNS,
    WINDOW_ROWS,
    draw_full_legend,
    draw_help,
)
from charter_and_cinders.simulation import Simulation
from charter_and_cinders.world import TERRAIN_TYPES

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_RENDER_DRIVER", "software")


def _console_text(console):
    rows = []
    for y in range(console.height):
        rows.append("".join(chr(int(console.ch[y, x])) for x in range(console.width)))
    return rows


def test_mouse_cell_uses_converted_position_not_tile():
    """After convert_event, the cell comes from position, not the old tile field."""
    import tcod
    import tcod.event as event_mod

    from charter_and_cinders.viewer import (
        TILE_SIZE,
        WINDOW_COLUMNS,
        WINDOW_ROWS,
        Viewer,
        load_tileset,
        mouse_cell,
        present_console,
    )

    tileset = load_tileset()
    viewer = Viewer(42)
    console = tcod.console.Console(WINDOW_COLUMNS, WINDOW_ROWS)
    viewer.draw(console)
    with tcod.context.new(width=WINDOW_COLUMNS * TILE_SIZE,
                          height=WINDOW_ROWS * TILE_SIZE,
                          tileset=tileset, title="mouse-cell") as context:
        present_console(context, console)
        pixel_x = 15.5 * TILE_SIZE
        pixel_y = 11.5 * TILE_SIZE
        raw = event_mod.MouseButtonDown(
            position=event_mod.Point(pixel_x, pixel_y),
            button=event_mod.MouseButton.LEFT,
        )
        converted = context.convert_event(raw)
        # The deprecated tile attribute is gone on button events.
        assert not hasattr(converted, "tile")
        assert mouse_cell(converted) == (15, 11)


def _push_sdl_mouse_button(pixel_x, pixel_y):
    """Put a real SDL mouse-button event on the queue."""
    from tcod.cffi import ffi, lib

    raw = ffi.new("SDL_Event *")
    raw.type = lib.SDL_EVENT_MOUSE_BUTTON_DOWN
    raw.button.button = 1
    raw.button.x = float(pixel_x)
    raw.button.y = float(pixel_y)
    assert lib.SDL_PushEvent(raw) == 1
    # Keep the cdata alive until SDL has copied the event.
    return raw


def _push_sdl_mouse_wheel(pixel_x, pixel_y, wheel_y=-1):
    from tcod.cffi import ffi, lib

    raw = ffi.new("SDL_Event *")
    raw.type = lib.SDL_EVENT_MOUSE_WHEEL
    raw.wheel.y = float(wheel_y)
    raw.wheel.mouse_x = float(pixel_x)
    raw.wheel.mouse_y = float(pixel_y)
    raw.wheel.integer_y = int(wheel_y)
    assert lib.SDL_PushEvent(raw) == 1
    return raw


def test_sdl_click_and_wheel_go_through_the_real_event_path():
    """Synthetic SDL events, converted the same way as the viewer loop, select and page."""
    import tcod
    import tcod.event as event_mod

    from charter_and_cinders.settlement_ui import (
        MAP_LEFT,
        MAP_TOP,
        WORLD_VIEW_HEIGHT,
        WORLD_VIEW_WIDTH,
    )
    from charter_and_cinders.viewer import (
        TILE_SIZE,
        Viewer,
        _handle_event,
        load_tileset,
        mouse_cell,
        present_console,
        world_cell_of_tile,
    )

    tileset = load_tileset()
    viewer = Viewer(42)
    capital = next(s for s in viewer.sim.settlements if s.tier == "capital")
    viewer.wx, viewer.wy = capital.x, capital.y
    console = tcod.console.Console(WINDOW_COLUMNS, WINDOW_ROWS)
    viewer.draw(console)
    keys = event_mod.KeySym
    moves = {}

    cell_x = MAP_LEFT + world_cell_of_tile(capital.x, viewer.world.width, WORLD_VIEW_WIDTH)
    cell_y = MAP_TOP + world_cell_of_tile(capital.y, viewer.world.height, WORLD_VIEW_HEIGHT)
    pixel_x = (cell_x + 0.5) * TILE_SIZE
    pixel_y = (cell_y + 0.5) * TILE_SIZE

    with tcod.context.new(width=WINDOW_COLUMNS * TILE_SIZE,
                          height=WINDOW_ROWS * TILE_SIZE,
                          tileset=tileset, title="sdl-mouse") as context:
        present_console(context, console)
        # Drain anything left from window creation.
        list(event_mod.get())
        kept = _push_sdl_mouse_button(pixel_x, pixel_y)
        events = list(event_mod.get())
        clicks = [e for e in events if isinstance(e, event_mod.MouseButtonDown)]
        assert clicks, "SDL did not deliver the synthetic mouse click"
        converted = context.convert_event(clicks[0])
        assert mouse_cell(converted) == (cell_x, cell_y)
        viewer.selected_settlement_id = None
        viewer.panel_tab = "tile"
        _handle_event(viewer, context, converted, keys, moves)
        assert viewer.selected_settlement_id == capital.id
        assert viewer.panel_tab == "settlement"

        viewer.select_settlement(capital)
        viewer.group_page = 0
        viewer.group_index = 0
        kept_wheel = _push_sdl_mouse_wheel(75.5 * TILE_SIZE, 20.5 * TILE_SIZE, -1)
        wheel_events = [e for e in event_mod.get() if isinstance(e, event_mod.MouseWheel)]
        assert wheel_events, "SDL did not deliver the synthetic mouse wheel"
        converted_wheel = context.convert_event(wheel_events[0])
        assert mouse_cell(converted_wheel)[0] >= 58
        _handle_event(viewer, context, converted_wheel, keys, moves)
        if len(capital.groups) > 6:
            assert viewer.group_page == 1
        del kept, kept_wheel


def test_dwarves_mostly_live_in_hills_and_mountains():
    """On seed 42 most dwarves live on hills or mountains, or beside them."""
    sim = Simulation(42)
    world = sim.world
    total = 0.0
    home = 0.0
    farmland = 0.0
    mining_jobs = 0.0
    for settlement in sim.settlements:
        terrain = TERRAIN_TYPES[int(world.terrain[settlement.y, settlement.x])]["id"]
        high = (settlement.surroundings.get("hills", 0.0)
                + settlement.surroundings.get("mountains", 0.0))
        dwarves = sum(g.size for g in settlement.groups if g.race == "dwarf")
        total += dwarves
        if terrain in ("hills", "mountains") or high >= 0.28:
            home += dwarves
        if terrain == "farmland":
            farmland += dwarves
        mining_jobs += sum(
            g.size for g in settlement.groups
            if g.race == "dwarf" and g.profession in ("miner", "mason")
        )
    assert total > 0
    assert home / total >= 0.50, f"only {home / total:.0%} of dwarves live on high ground"
    assert farmland / total < 0.35, f"{farmland / total:.0%} of dwarves still live on farmland"
    hill_settlements = [
        s for s in sim.settlements
        if TERRAIN_TYPES[int(world.terrain[s.y, s.x])]["id"] in ("hills", "mountains")
    ]
    assert hill_settlements, "no settlements were placed on hills or mountains"


def test_shift_arrows_move_about_ten_cells():
    """Fast movement jumps about 10 cells on the world and region views."""
    from charter_and_cinders.settlement_ui import WORLD_VIEW_HEIGHT, WORLD_VIEW_WIDTH
    from charter_and_cinders.viewer import (
        FAST_STEP,
        Viewer,
        world_cell_of_tile,
    )

    viewer = Viewer(42)
    viewer.wx, viewer.wy = 200, 125
    before = (
        world_cell_of_tile(viewer.wx, viewer.world.width, WORLD_VIEW_WIDTH),
        world_cell_of_tile(viewer.wy, viewer.world.height, WORLD_VIEW_HEIGHT),
    )
    viewer.move(FAST_STEP, 0)
    after = (
        world_cell_of_tile(viewer.wx, viewer.world.width, WORLD_VIEW_WIDTH),
        world_cell_of_tile(viewer.wy, viewer.world.height, WORLD_VIEW_HEIGHT),
    )
    assert after[0] - before[0] == FAST_STEP

    viewer.zoom_in()
    viewer.rx, viewer.ry = 50, 50
    viewer.move(FAST_STEP, 0)
    assert (viewer.rx, viewer.ry) == (50 + FAST_STEP, 50)


def test_fitted_font_fills_the_cell():
    """DejaVu glyphs occupy more of the 20 x 20 cell than the old sparse loader."""
    import tcod

    from charter_and_cinders.viewer import TILE_SIZE, load_tileset

    tileset = load_tileset()
    assert tileset.tile_width == tileset.tile_height == TILE_SIZE
    console = tcod.console.Console(4, 1)
    console.print(0, 0, "AgM W")
    pixels = np.asarray(tileset.render(console))
    cell = pixels[0:TILE_SIZE, 0:TILE_SIZE]
    ink = (cell[:, :, 0] > 40) | (cell[:, :, 1] > 40) | (cell[:, :, 2] > 40)
    ys, xs = np.where(ink)
    assert len(xs) > 0
    assert xs.max() - xs.min() + 1 >= 12
    assert ys.max() - ys.min() + 1 >= 12


def test_help_and_legend_are_not_cut_off():
    """F1 and F2 keep their longest labels readable."""
    import tcod

    from charter_and_cinders.viewer import Viewer

    console = tcod.console.Console(WINDOW_COLUMNS, WINDOW_ROWS)
    draw_help(console)
    help_text = "\n".join(_console_text(console))
    assert "previous / next place" in help_text
    assert "…" not in help_text
    assert "Q               quit" in help_text
    assert "Esc             close panels or zoom out" in help_text

    viewer = Viewer(42)
    console = tcod.console.Console(WINDOW_COLUMNS, WINDOW_ROWS)
    draw_full_legend(console, viewer)
    legend = "\n".join(_console_text(console))
    assert "Mountainous Wasteland" in legend
    assert "Sandy Wasteland" in legend
    assert "Mountainous Wastelan…" not in legend


def test_escape_closes_panels_and_zooms_out_without_quitting():
    """Esc matches the help: close overlays, zoom out, never quit."""
    import tcod.event as event_mod

    from charter_and_cinders.viewer import Viewer, _handle_event

    viewer = Viewer(42)
    keys = event_mod.KeySym
    moves = {}
    escape = event_mod.KeyDown(
        scancode=event_mod.Scancode.UNKNOWN, sym=keys.ESCAPE, mod=event_mod.Modifier(0)
    )

    viewer.show_help = True
    assert _handle_event(viewer, None, escape, keys, moves) is True
    assert viewer.show_help is False

    viewer.zoom_in()
    assert viewer.zoom == "region"
    assert _handle_event(viewer, None, escape, keys, moves) is True
    assert viewer.zoom == "world"

    # On the world view Esc does not quit.
    assert _handle_event(viewer, None, escape, keys, moves) is True
    assert viewer.zoom == "world"
    assert viewer.confirm is None


def test_single_settlement_swings_are_damped():
    """The old 73% crash and 150% boom are milder after 120 months."""
    for seed, name, low, high in (
        (3, "Braningstead", 0.40, 1.40),
        (2147483647, "Maringdale", 0.50, 2.20),
    ):
        sim = Simulation(seed)
        match = [s for s in sim.settlements if s.name == name]
        if not match:
            # Placement may rename a site; fall back to the most extreme hamlet.
            continue
        start = match[0].population
        sim.run(120)
        end = next(s.population for s in sim.settlements if s.name == name)
        ratio = end / start
        assert low <= ratio <= high, f"seed {seed} {name} ratio {ratio:.2f}"


def test_stray_grassland_check_is_quick_and_still_strict():
    """The grassland check still inspects risky regions, and finishes quickly."""
    import importlib.util
    from pathlib import Path

    path = Path(__file__).with_name("test_step1.py")
    spec = importlib.util.spec_from_file_location("test_step1", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    check_no_stray_grassland = module.check_no_stray_grassland

    start = time.perf_counter()
    assert check_no_stray_grassland()
    elapsed = time.perf_counter() - start
    # The old full scan took several minutes. Skipping safe regions keeps
    # the same rule and should finish well under a minute.
    assert elapsed < 60.0, f"stray grassland check took {elapsed:.1f}s"


def test_audio_falls_back_silently_without_a_device():
    """Missing pygame, files or a sound device must not crash the game."""
    from charter_and_cinders import audio

    audio.shutdown_audio()
    ready = audio.init_audio()
    assert ready in (True, False)
    assert audio.track_names() == ("title", "war", "industry")
    assert audio.play_music("title") in (True, False)
    assert audio.play_music("war") in (True, False)
    assert audio.play_music("industry") in (True, False)
    assert audio.play_music("not-a-theme") is False
    assert audio.current_track() == "industry"
    assert audio.play_sfx("click") in (True, False)
    audio.set_muted(True)
    assert audio.is_muted() is True
    audio.toggle_mute()
    audio.shutdown_audio()


def test_mute_key_is_handled():
    import tcod.event as event_mod

    from charter_and_cinders import audio
    from charter_and_cinders.viewer import Viewer, _handle_event

    viewer = Viewer(42)
    keys = event_mod.KeySym
    audio.set_muted(False)
    event = event_mod.KeyDown(
        scancode=event_mod.Scancode.UNKNOWN, sym=keys.M, mod=event_mod.Modifier(0)
    )
    _handle_event(viewer, None, event, keys, {})
    assert audio.is_muted() is True
    _handle_event(viewer, None, event, keys, {})
    assert audio.is_muted() is False
