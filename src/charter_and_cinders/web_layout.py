"""Screen layout for the browser viewer, in portrait and landscape."""

from charter_and_cinders.web_camera import MIN_TOUCH_CSS_PX


def choose_layout(width, height, touch_px=MIN_TOUCH_CSS_PX, insets=None):
    """Split the screen into a map, an info panel and a button bar.

    Portrait phones put the panel under the map. Landscape phones and desktop
    windows put the panel on the right. Buttons stay large enough to tap.
    `insets` is (top, right, bottom, left) in the same pixels as the screen,
    so the layout can sit inside a phone's safe area.
    """
    width = max(1, int(width))
    height = max(1, int(height))
    touch_px = max(float(touch_px), float(MIN_TOUCH_CSS_PX))
    top, right, bottom, left = insets or (0, 0, 0, 0)
    top, right, bottom, left = (max(0, int(v)) for v in (top, right, bottom, left))
    portrait = height >= width
    # touch_px is already in screen pixels, so it carries the device pixel ratio.
    scale = max(1.0, float(touch_px) / float(MIN_TOUCH_CSS_PX))

    button_h = int(max(touch_px, 48 * scale))
    gap = max(int(round(8 * scale)), 8)
    # Keep at least 8 CSS px under the bottom button row, inside the safe area.
    bottom_pad = gap + bottom
    mute_size = int(max(touch_px, 48))
    inner_w = max(80, width - left - right)

    if portrait:
        # Two rows of buttons keep the labels readable on a narrow phone.
        bar_h = button_h * 2 + gap * 3 + bottom_pad
        panel_h = int(max(180 * scale, min(height * 0.34, 280 * scale)))
        map_h = max(80, height - top - panel_h - bar_h)
        panel_y = top + map_h
        return {
            "portrait": True,
            "map": (left, top, inner_w, map_h),
            "panel": (left, panel_y, inner_w, panel_h),
            "bar": (left, panel_y + panel_h, inner_w, bar_h),
            # Sound and Legend sit on the panel, so they never cover a badge.
            "mute": (left + inner_w - mute_size - gap, panel_y + gap, mute_size, mute_size),
            "legend": (left + gap, panel_y + gap, max(mute_size, int(88 * scale)), mute_size),
            "tiles": (
                left + gap + max(mute_size, int(88 * scale)) + gap,
                panel_y + gap,
                mute_size,
                mute_size,
            ),
            "button_h": button_h,
            "gap": gap,
            "bottom_pad": bottom_pad,
        }

    bar_h = button_h + gap * 2 + bottom + gap
    panel_w = int(max(220 * scale, min(inner_w * 0.34, 360 * scale)))
    map_w = max(80, inner_w - panel_w)
    map_h = max(80, height - top - bar_h)
    return {
        "portrait": False,
        "map": (left, top, map_w, map_h),
        "panel": (left + map_w, top, panel_w, map_h),
        "bar": (left, top + map_h, inner_w, bar_h),
        "mute": (left + map_w + panel_w - mute_size - gap, top + gap, mute_size, mute_size),
        "legend": (left + map_w + gap, top + gap, max(mute_size, int(88 * scale)), mute_size),
        "tiles": (
            left + map_w + gap + max(mute_size, int(88 * scale)) + gap,
            top + gap,
            mute_size,
            mute_size,
        ),
        "button_h": button_h,
        "gap": gap,
        "bottom_pad": bottom + gap,
    }


def button_row(bar, labels, touch_px, gap=8, bottom_pad=None):
    """Place a row of buttons inside the bar. Each button is at least fingertip size."""
    x, y, w, h = bar
    count = max(1, len(labels))
    gap = max(1, int(gap))
    touch_px = max(1, int(touch_px))
    pad = gap if bottom_pad is None else max(gap, int(bottom_pad))
    inner_w = max(count, w - gap * (count + 1))
    button_w = max(touch_px, inner_w // count)
    button_h = max(touch_px, h - gap - pad)
    # Keep the row inside the bar. Prefer smaller gaps over overlapping buttons.
    total = button_w * count + gap * (count + 1)
    if total > w and count:
        gap = max(1, (w - touch_px * count) // (count + 1))
        button_w = max(1, (w - gap * (count + 1)) // count)
    buttons = []
    cursor = x + gap
    top = y + max(0, h - pad - button_h)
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
    pad = int(layout.get("bottom_pad", layout["gap"]))
    if not layout["portrait"]:
        return button_row(layout["bar"], labels, touch_px, layout["gap"], pad)

    x, y, w, h = layout["bar"]
    gap = layout["gap"]
    usable = max(gap, h - pad)
    row_h = (usable - gap) // 2
    top = button_row((x, y, w, row_h), labels[:3], touch_px, gap, gap)
    bottom = button_row((x, y + row_h + gap, w, row_h), labels[3:], touch_px, gap, gap)
    return top + bottom


def title_image_placement(src_w, src_h, dst_w, dst_h):
    """Where to draw the 16:9 title picture.

    The whole picture is fitted on screen, with dark bars if the screen is a
    different shape. That keeps the Charter & Cinders wordmark visible in
    both portrait and landscape.
    The result is (x, y, width, height) in screen pixels.
    """
    src_w = max(1, float(src_w))
    src_h = max(1, float(src_h))
    dst_w = max(1, float(dst_w))
    dst_h = max(1, float(dst_h))
    scale = min(dst_w / src_w, dst_h / src_h)
    draw_w = src_w * scale
    draw_h = src_h * scale
    return (dst_w - draw_w) / 2.0, (dst_h - draw_h) / 2.0, draw_w, draw_h


def title_buttons(width, height, touch_px=MIN_TOUCH_CSS_PX, insets=None, measure=None):
    """Real title-screen buttons. They sit at the bottom, clear of the painted menu.

    Sizes are framebuffer pixels. `touch_px` is already scaled by the device
    pixel ratio, so a 48 CSS px target stays 48 CSS px at every ratio.
    The painted menu is in the lower left of the artwork, so landscape puts
    the real buttons towards the lower right. Portrait stacks them in the
    centre of a dimmed band at the bottom. Minigames sits with the other
    title buttons so it can be tapped before numpy has loaded.
    """
    width = max(1, int(width))
    height = max(1, int(height))
    touch_px = max(float(touch_px), float(MIN_TOUCH_CSS_PX))
    scale = max(1.0, float(touch_px) / float(MIN_TOUCH_CSS_PX))
    top, right, bottom, left = insets or (0, 0, 0, 0)
    top, right, bottom, left = (max(0, int(v)) for v in (top, right, bottom, left))
    pad = max(int(round(8 * scale)), 8)
    gap = max(int(round(12 * scale)), 8)
    button_h = int(max(touch_px, 48 * scale))
    labels = ("Tap to start", "New world", "Minigames")

    def text_width(label):
        if measure is None:
            return int(len(label) * 11 * scale)
        return int(measure(label))

    def width_for(label):
        return max(int(touch_px), text_width(label) + pad * 2)

    safe_left = left + pad
    safe_right = width - right - pad
    safe_bottom = height - bottom - pad
    safe_top = top + pad
    avail_w = max(1, safe_right - safe_left)
    portrait = height >= width
    widths = [min(avail_w, width_for(label)) for label in labels]
    row_w = sum(widths) + gap * (len(labels) - 1)

    if portrait or row_w > avail_w:
        button_w = min(avail_w, max(width_for(label) for label in labels))
        x = safe_left + max(0, (avail_w - button_w) // 2)
        total_h = button_h * len(labels) + gap * (len(labels) - 1)
        start_y = max(safe_top, safe_bottom - total_h)
        buttons = []
        for index, label in enumerate(labels):
            y = start_y + index * (button_h + gap)
            buttons.append({"label": label, "rect": (x, y, button_w, button_h)})
        return buttons

    x = max(safe_left, safe_right - row_w)
    y = max(safe_top, safe_bottom - button_h)
    buttons = []
    cursor = x
    for label, button_w in zip(labels, widths):
        buttons.append({"label": label, "rect": (cursor, y, button_w, button_h)})
        cursor += button_w + gap
    return buttons


def dialogue_layout(width, height, insets=None, reply_count=0, marriage=False, unmet=False,
                    touch_px=MIN_TOUCH_CSS_PX):
    """Portrait phone layout for a full dialogue scene.

    Measurements follow the dialogue wireframe at 390 x 844 CSS px, then
    scale with the framebuffer. Buttons stay at least 48 px high.
    """
    width = max(1, int(width))
    height = max(1, int(height))
    top, right, bottom, left = insets or (0, 0, 0, 0)
    top, right, bottom, left = (max(0, int(v)) for v in (top, right, bottom, left))
    scale = max(1.0, float(touch_px) / float(MIN_TOUCH_CSS_PX))
    pad = int(round(12 * scale)) + left
    pad_r = int(round(12 * scale)) + right
    inner_w = max(80, width - pad - pad_r)
    button_h = int(max(touch_px, 48 * scale))
    gap = max(int(round(8 * scale)), 8)
    header_y = top
    header_h = button_h
    art_y = header_y + header_h + gap
    art_h = int(round((240 if marriage else 320) * scale))
    # Shrink the painting first on a short screen, but keep a face visible.
    min_art = int(round(160 * scale))
    reserved = header_h + gap + int(round(48 * scale)) + button_h + bottom + gap * 3
    if art_y + art_h + reserved > height:
        art_h = max(min_art, height - art_y - reserved)
    name_y = art_y + art_h
    name_h = int(round(48 * scale))
    body_y = name_y + name_h
    n = max(0, int(reply_count))
    if marriage and unmet:
        n = 1
    elif marriage:
        n = 2
    if n <= 0:
        reply_area = button_h + gap * 2
        reply_count_draw = 0
    else:
        reply_area = gap + n * button_h + (n - 1) * gap + gap
        reply_count_draw = n
    reply_y = height - bottom - reply_area
    body_h = max(int(round(96 * scale)), reply_y - body_y)
    facts = None
    if marriage:
        # Room for one-line requirements, the wedding time and the warning.
        facts_h = min(int(round(220 * scale)), max(160, body_h - int(round(56 * scale))))
        facts = (pad, body_y + body_h - facts_h, inner_w, facts_h)
        body_h = max(40, body_h - facts_h - gap)
    header = _dialogue_header_buttons(pad, header_y, inner_w, button_h, gap, width)
    replies = []
    cursor = reply_y + gap
    for index in range(reply_count_draw):
        replies.append({
            "index": index,
            "rect": (pad, cursor, inner_w, button_h),
        })
        cursor += button_h + gap
    continue_btn = [{"label": "Continue", "rect": (pad, height - bottom - gap - button_h, inner_w, button_h)}]
    return {
        "header": header,
        "art": (0, art_y, width, art_h),
        "name": (0, name_y, width, name_h),
        "body": (0, body_y, width, body_h),
        "facts": facts,
        "replies": replies,
        "continue": continue_btn,
        "button_h": button_h,
    }


def _dialogue_header_buttons(pad, y, inner_w, button_h, gap, width):
    """History, Auto, Skip and Leave across the top of a phone dialogue."""
    labels = ("History", "Auto", "Skip", "Leave")
    if width <= int(360 * 1.05):
        widths = (84, 102, 60, 74)
    else:
        widths = (92, 109, 61, 80)
    scale = inner_w / 366.0 if inner_w else 1.0
    buttons = []
    x = pad
    for label, raw_w in zip(labels, widths):
        w = max(48, int(raw_w * scale))
        buttons.append({"label": label, "rect": (x, y, w, button_h)})
        x += w + gap
    return buttons


def painted_menu_cover(width, height):
    """A dimmed rectangle over the painted menu in the lower left of the art."""
    width = max(1, int(width))
    height = max(1, int(height))
    if height >= width:
        # Portrait fits the whole picture, so the painted menu stays in the lower left.
        return (0, int(height * 0.62), int(width * 0.55), int(height * 0.28))
    return (0, int(height * 0.58), int(width * 0.42), int(height * 0.42))
