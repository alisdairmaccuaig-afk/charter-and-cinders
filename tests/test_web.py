"""Checks for the browser viewer's camera, layout and info text.

These tests do not open a window. They cover the touch and camera maths
that the pygame viewer uses.
"""

from charter_and_cinders.simulation import Simulation
from charter_and_cinders.web_assets import find_title_audio, find_title_image
from charter_and_cinders.web_camera import (
    clamp_camera,
    cluster_badges,
    fit_tile_size,
    is_tap,
    nearest_settlement,
    pan_camera,
    panel_scroll_by,
    pinch_tile_size,
    screen_to_tile,
    settlement_hit_radius,
    tile_centre,
    touch_target_px,
    zoom_at,
)
from charter_and_cinders.web_info import (
    panel_lines,
    top_groups,
    world_settlement_tiles,
    wrap_text,
)
from charter_and_cinders.web_layout import (
    choose_layout,
    hit_button,
    play_buttons,
    title_buttons,
    title_image_placement,
)


def test_pan_moves_camera_against_the_drag():
    cam_x, cam_y = pan_camera(40, 30, 10, -5, 100, 80, 400, 250, 2)
    assert cam_x == 30
    assert cam_y == 35


def test_camera_centres_a_small_map():
    cam_x, cam_y = clamp_camera(0, 0, 200, 100, 10, 10, 4)
    assert cam_x == (40 - 200) / 2
    assert cam_y == (40 - 100) / 2


def test_pinch_apart_zooms_in():
    assert pinch_tile_size(4, 50, 100, 1, 32) == 8
    assert pinch_tile_size(4, 100, 50, 1, 32) == 2


def test_zoom_keeps_the_anchor_tile():
    cam_x, cam_y, tile = zoom_at(0, 0, 4, 8, 40, 20, 200, 100, 400, 250, 1, 32)
    assert tile == 8
    # The map pixel under the anchor should stay under the anchor.
    assert abs((cam_x + 40) / 8 - (0 + 40) / 4) < 0.01
    assert abs((cam_y + 20) / 8 - (0 + 20) / 4) < 0.01


def test_screen_to_tile_and_tap_slop():
    assert screen_to_tile(10, 10, 0, 0, 4, 400, 250) == (2, 2)
    assert screen_to_tile(-1, 0, 0, 0, 4, 400, 250) is None
    assert is_tap(10, 10, 14, 12, 12)
    assert not is_tap(10, 10, 40, 10, 12)


def test_touch_target_grows_when_the_canvas_is_scaled_down():
    # A 1280 px framebuffer shown at 390 CSS px needs a larger framebuffer target.
    target = touch_target_px(1280, 390)
    assert target > 48
    assert abs(target - 48 * 1280 / 390) < 0.01


def test_tap_snaps_to_a_nearby_settlement():
    class Fake:
        def __init__(self, sid):
            self.id = sid

    settlement = Fake(1)
    positions = {1: (5, 5)}
    cx, cy = tile_centre(5, 5, 0, 0, 2)
    hit = settlement_hit_radius(2, 48)
    found = nearest_settlement([settlement], cx + 10, cy, positions, 0, 0, 2, hit)
    assert found is settlement
    missed = nearest_settlement([settlement], cx + hit + 5, cy, positions, 0, 0, 2, hit)
    assert missed is None


def test_portrait_and_landscape_layouts():
    portrait = choose_layout(390, 844, 48)
    landscape = choose_layout(844, 390, 48)
    assert portrait["portrait"] is True
    assert landscape["portrait"] is False
    assert portrait["panel"][1] >= portrait["map"][3]
    assert landscape["panel"][0] >= landscape["map"][2]
    for layout in (portrait, landscape):
        buttons = play_buttons(layout, "world", 48)
        assert len(buttons) == 6
        for button in buttons:
            assert button["rect"][2] >= 40
            assert button["rect"][3] >= 40
        mute = layout["mute"]
        legend = layout["legend"]
        assert mute[2] >= 48 and mute[3] >= 48
        assert legend[2] >= 48 and legend[3] >= 48
        # Sound and Legend sit on the panel, so they do not cover map badges.
        panel = layout["panel"]
        assert mute[0] >= panel[0] and mute[1] >= panel[1]
        assert legend[0] >= panel[0] and legend[1] >= panel[1]
        if layout["portrait"]:
            bar = layout["bar"]
            buttons = play_buttons(layout, "world", 48)
            lowest = max(button["rect"][1] + button["rect"][3] for button in buttons)
            assert bar[1] + bar[3] - lowest >= 8


def test_title_image_landscape_shows_whole_picture():
    x, y, w, h = title_image_placement(1280, 720, 844, 390)
    # The whole 16:9 picture fits inside the landscape screen.
    assert w <= 844 + 0.01
    assert h <= 390 + 0.01
    assert abs((w / h) - (1280 / 720)) < 0.01
    assert x >= -0.01 and y >= -0.01


def test_title_image_portrait_keeps_the_wordmark_visible():
    x, y, w, h = title_image_placement(1280, 720, 390, 844)
    # Portrait letterboxes the whole picture so the title text stays on screen.
    assert w <= 390 + 0.01
    assert h <= 844 + 0.01
    assert abs((w / h) - (1280 / 720)) < 0.01
    assert x >= -0.01 and y >= -0.01


def test_settlement_badges_are_large_enough_to_see():
    from charter_and_cinders.web_camera import (
        settlement_badge_radius,
        settlement_hit_radius,
    )

    for tile in (2, 8, 16):
        diameter = settlement_badge_radius(tile, 48) * 2
        assert 40 <= diameter <= 44
        assert settlement_hit_radius(tile, 48) >= 24


def test_overlapping_badges_pick_the_nearest_centre():
    class Fake:
        def __init__(self, sid):
            self.id = sid

    left = Fake(1)
    right = Fake(2)
    positions = {1: (5, 5), 2: (6, 5)}
    # A tap closer to the right badge should not select the left one.
    cx, cy = tile_centre(6, 5, 0, 0, 8)
    hit = settlement_hit_radius(8, 48)
    found = nearest_settlement([left, right], cx - 2, cy, positions, 0, 0, 8, hit)
    assert found is right


def _rects_overlap(left, right):
    ax, ay, aw, ah = left
    bx, by, bw, bh = right
    return ax < bx + bw and bx < ax + aw and ay < by + bh and by < ay + ah


def test_minigames_title_button_fits_phone_screens_at_dpr_3():
    """Portrait and landscape phone titles keep Minigames clear of the other buttons."""
    for css_w, css_h in ((390, 844), (844, 390)):
        dpr = 3
        width, height = css_w * dpr, css_h * dpr
        touch = 48 * dpr
        insets = (47 * dpr, 0, 34 * dpr, 0)
        buttons = title_buttons(
            width, height, touch, insets,
            measure=lambda label, scale=dpr: len(label) * 9 * scale,
        )
        labels = [button["label"] for button in buttons]
        assert labels == ["Tap to start", "New world", "Minigames"]
        minigames = next(button for button in buttons if button["label"] == "Minigames")
        mx, my, mw, mh = minigames["rect"]
        assert mw >= 48 * dpr and mh >= 48 * dpr
        pad = 8 * dpr
        assert mx >= insets[3] + pad - 1
        assert my >= insets[0] + pad - 1
        assert mx + mw <= width - insets[1] - pad + 1
        assert my + mh <= height - insets[2] - pad + 1
        for button in buttons:
            if button["label"] == "Minigames":
                continue
            assert not _rects_overlap(minigames["rect"], button["rect"])


def test_title_buttons_are_large_and_tappable():
    for width, height in ((390, 844), (844, 390)):
        buttons = title_buttons(width, height, 48)
        labels = [button["label"] for button in buttons]
        assert labels == ["Tap to start", "New world", "Minigames"]
        for button in buttons:
            assert button["rect"][2] >= 48
            assert button["rect"][3] >= 48
            assert hit_button(buttons, button["rect"][0] + 4, button["rect"][1] + 4) == button["label"]
        for index, button in enumerate(buttons):
            for other in buttons[index + 1:]:
                assert not _rects_overlap(button["rect"], other["rect"])


def test_buttons_fit_every_phone_size_and_pixel_ratio():
    sizes = ((320, 568), (390, 844), (412, 915), (844, 390), (915, 412), (1280, 720))
    insets_css = ((0, 0, 0, 0), (47, 0, 34, 0), (0, 47, 21, 47))
    for css_w, css_h in sizes:
        for dpr in (1, 2, 3):
            width, height = css_w * dpr, css_h * dpr
            touch = 48 * dpr
            for inset in insets_css:
                insets = tuple(value * dpr for value in inset)
                pad = 8 * dpr
                buttons = title_buttons(
                    width, height, touch, insets,
                    measure=lambda label, scale=dpr: len(label) * 9 * scale,
                )
                assert [button["label"] for button in buttons] == ["Tap to start", "New world", "Minigames"]
                for button in buttons:
                    x, y, w, h = button["rect"]
                    assert h >= 48 * dpr
                    assert w >= 48 * dpr
                    assert x >= insets[3] + pad - 1
                    assert y >= insets[0] + pad - 1
                    assert x + w <= width - insets[1] - pad + 1
                    assert y + h <= height - insets[2] - pad + 1
                    assert len(button["label"]) * 9 * dpr <= w
                for index, button in enumerate(buttons):
                    for other in buttons[index + 1:]:
                        assert not _rects_overlap(button["rect"], other["rect"])

                layout = choose_layout(width, height, touch, insets)
                play = play_buttons(layout, "world", touch)
                assert len(play) == 6
                for index, button in enumerate(play):
                    x, y, w, h = button["rect"]
                    assert h >= 48 * dpr - 1
                    assert x >= insets[3]
                    assert y >= insets[0]
                    assert x + w <= width - insets[1] + 1
                    assert y + h <= height - insets[2] - pad + 1
                    for other in play[index + 1:]:
                        assert not _rects_overlap(button["rect"], other["rect"])


def test_panel_shows_tile_and_settlement_groups():
    sim = Simulation(42)
    settlement = sim.settlements[0]
    lines = panel_lines(sim, "world", settlement.x, settlement.y, settlement=settlement)
    text = "\n".join(lines)
    assert "Terrain:" in text
    assert "Continent:" in text
    assert settlement.name in text
    assert settlement.tier_name in text
    assert "Population:" in text
    assert "Food:" in text
    assert "Top groups:" in text
    # The rebalanced simulation counts traded food in the balance.
    expected = (settlement.food_produced + settlement.food_imported - settlement.food_exported) - settlement.food_eaten
    assert settlement.food_balance == expected
    assert top_groups(settlement)
    assert world_settlement_tiles(sim.settlements)[settlement.id] == (settlement.x, settlement.y)

    # After a month, some settlements import or export food. The panel shows that trade.
    sim.run(1)
    trader = next(
        s for s in sim.settlements if s.food_imported or s.food_exported
    )
    traded = "\n".join(panel_lines(sim, "world", trader.x, trader.y, settlement=trader))
    assert "Food:" in traded
    assert "Trade:" in traded
    expected = (trader.food_produced + trader.food_imported - trader.food_exported) - trader.food_eaten
    assert trader.food_balance == expected


def test_missing_title_assets_return_none(tmp_path):
    assert find_title_audio([tmp_path], include_defaults=False) is None
    assert find_title_image([tmp_path], include_defaults=False) is None


def test_supplied_title_assets_are_found():
    audio = find_title_audio()
    image = find_title_image()
    assert audio is not None and audio.name == "title.ogg"
    assert image is not None and image.name == "title.jpg"


def test_panel_scroll_follows_the_finger_and_stops_at_the_ends():
    # A 5 px drag moves the panel by 5 px, including moves under 16 px.
    assert panel_scroll_by(10, 5, 200, 80) == 15
    assert panel_scroll_by(0, -12, 200, 80) == 0
    assert panel_scroll_by(110, 40, 200, 80) == 120
    # Content that already fits does not scroll.
    assert panel_scroll_by(0, 30, 40, 80) == 0


def test_overlapping_badges_cluster_and_keep_the_selection_alone():
    points = [("a", 10, 10), ("b", 18, 12), ("c", 80, 80)]
    clusters = cluster_badges(points, 16, keep_alone="a")
    alone = [cluster for cluster in clusters if cluster["keys"] == ["a"]]
    grouped = [cluster for cluster in clusters if "b" in cluster["keys"]]
    far = [cluster for cluster in clusters if cluster["keys"] == ["c"]]
    assert len(alone) == 1
    assert grouped and grouped[0]["keys"] == ["b"]
    assert len(far) == 1
    close = cluster_badges([("a", 10, 10), ("b", 18, 12)], 16)
    assert len(close) == 1
    assert set(close[0]["keys"]) == {"a", "b"}


def test_word_wrap_uses_measured_width():
    def measure(text):
        return len(text) * 10

    assert wrap_text("short", 80, measure) == ["short"]
    assert wrap_text("one two three", 70, measure) == ["one two", "three"]
    # Padding is the caller's job: a 10 px inset means the wrap width is smaller.
    assert wrap_text("abcdef", 40, measure) == ["abcdef"]


def test_fit_tile_size_stays_in_range():
    size = fit_tile_size(390, 500, 400, 250, 1, 28)
    assert 1 <= size <= 28
