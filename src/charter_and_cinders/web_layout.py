"""Screen layout for the browser viewer, in portrait and landscape."""

from charter_and_cinders.web_camera import MIN_TOUCH_CSS_PX


def choose_layout(width, height, touch_px=MIN_TOUCH_CSS_PX):
    """Split the screen into a map, an info panel and a button bar.

    Portrait phones put the panel under the map. Landscape phones and desktop
    windows put the panel on the right. Buttons stay large enough to tap.
    """
    width = max(1, int(width))
    height = max(1, int(height))
    touch_px = max(float(touch_px), float(MIN_TOUCH_CSS_PX))
    portrait = height >= width

    button_h = int(max(touch_px, 48))
    gap = 8
    bar_h = button_h + gap * 2
    mute_size = int(max(touch_px, 48))

    if portrait:
        # Two rows of buttons keep the labels readable on a narrow phone.
        bar_h = button_h * 2 + gap * 3
        panel_h = int(max(180, min(height * 0.34, 280)))
        map_h = max(80, height - panel_h - bar_h)
        return {
            "portrait": True,
            "map": (0, 0, width, map_h),
            "panel": (0, map_h, width, panel_h),
            "bar": (0, map_h + panel_h, width, bar_h),
            "mute": (width - mute_size - gap, gap, mute_size, mute_size),
            "button_h": button_h,
            "gap": gap,
        }

    panel_w = int(max(220, min(width * 0.34, 360)))
    map_w = max(80, width - panel_w)
    map_h = max(80, height - bar_h)
    return {
        "portrait": False,
        "map": (0, 0, map_w, map_h),
        "panel": (map_w, 0, panel_w, map_h),
        "bar": (0, map_h, width, bar_h),
        # Keep mute on the map, not over the side panel.
        "mute": (map_w - mute_size - gap, gap, mute_size, mute_size),
        "button_h": button_h,
        "gap": gap,
    }


def button_row(bar, labels, touch_px, gap=8):
    """Place a row of buttons inside the bar. Each button is at least fingertip size."""
    x, y, w, h = bar
    count = max(1, len(labels))
    inner_w = w - gap * (count + 1)
    button_w = max(int(touch_px), inner_w // count)
    button_h = max(int(touch_px), h - gap * 2)
    # If the buttons would overflow, shrink the gaps rather than the tap targets
    # until there is no room left.
    total = button_w * count + gap * (count + 1)
    if total > w and count:
        button_w = max(int(touch_px * 0.85), (w - gap * (count + 1)) // count)
    buttons = []
    cursor = x + gap
    top = y + max(gap, (h - button_h) // 2)
    for label in labels:
        buttons.append({"label": label, "rect": (cursor, top, button_w, button_h)})
        cursor += button_w + gap
    return buttons


def hit_button(buttons, x, y):
    """Return the label of the button under a point, or None."""
    for button in buttons:
        bx, by, bw, bh = button["rect"]
        if bx <= x <= bx + bw and by <= y <= by + bh:
            return button["label"]
    return None


def play_buttons(layout, zoom, touch_px):
    """Buttons for the game screen. Portrait uses two rows so the labels fit."""
    if zoom == "world":
        labels = ["Next month", "+12 months", "Region", "New world", "-", "+"]
    else:
        labels = ["Next month", "+12 months", "World", "New world", "-", "+"]
    if not layout["portrait"]:
        return button_row(layout["bar"], labels, touch_px, layout["gap"])

    x, y, w, h = layout["bar"]
    gap = layout["gap"]
    row_h = (h - gap) // 2
    top = button_row((x, y, w, row_h), labels[:3], touch_px, gap)
    bottom = button_row((x, y + row_h + gap, w, row_h), labels[3:], touch_px, gap)
    return top + bottom


def title_image_placement(src_w, src_h, dst_w, dst_h):
    """Where to draw the 16:9 title picture.

    Landscape shows the whole picture, with dark bars if the screen is a
    different shape. Portrait fills the screen and crops equally from the
    left and right, so the middle of the painting stays in view.
    The result is (x, y, width, height) in screen pixels. x or y may be
    negative when the picture is cropped.
    """
    src_w = max(1, float(src_w))
    src_h = max(1, float(src_h))
    dst_w = max(1, float(dst_w))
    dst_h = max(1, float(dst_h))
    portrait = dst_h >= dst_w
    if portrait:
        scale = max(dst_w / src_w, dst_h / src_h)
    else:
        scale = min(dst_w / src_w, dst_h / src_h)
    draw_w = src_w * scale
    draw_h = src_h * scale
    return (dst_w - draw_w) / 2.0, (dst_h - draw_h) / 2.0, draw_w, draw_h


def title_buttons(width, height, touch_px=MIN_TOUCH_CSS_PX):
    """Real title-screen buttons. They sit at the bottom, clear of the painted menu.

    The painted menu is in the lower left of the artwork, so landscape puts
    the real buttons towards the lower right. Portrait stacks them in the
    centre of a dimmed band at the bottom.
    """
    width = max(1, int(width))
    height = max(1, int(height))
    touch_px = max(float(touch_px), float(MIN_TOUCH_CSS_PX))
    button_h = int(max(touch_px, 48))
    gap = 12
    portrait = height >= width
    if portrait:
        button_w = int(min(width - 32, max(touch_px * 4, width * 0.72)))
        x = (width - button_w) // 2
        start_y = height - (button_h * 2 + gap + 20)
        return [
            {"label": "Tap to start", "rect": (x, start_y, button_w, button_h)},
            {"label": "New world", "rect": (x, start_y + button_h + gap, button_w, button_h)},
        ]

    button_w = int(min(240, max(touch_px * 3.2, width * 0.22)))
    total = button_w * 2 + gap
    # Keep the pair on the right half, away from the painted menu.
    x = max(int(width * 0.46), width - total - 24)
    y = height - button_h - 20
    return [
        {"label": "Tap to start", "rect": (x, y, button_w, button_h)},
        {"label": "New world", "rect": (x + button_w + gap, y, button_w, button_h)},
    ]


def painted_menu_cover(width, height):
    """A dimmed rectangle over the painted menu in the lower left of the art."""
    width = max(1, int(width))
    height = max(1, int(height))
    if height >= width:
        # Portrait crops the sides, so less of the painted menu remains.
        return (0, int(height * 0.62), int(width * 0.55), int(height * 0.38))
    return (0, int(height * 0.58), int(width * 0.42), int(height * 0.42))
