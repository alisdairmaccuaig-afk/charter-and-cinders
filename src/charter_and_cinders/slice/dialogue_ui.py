"""Draw the full dialogue scene and the light bark.

Desktop uses a 96 x 54 grid of 20 x 20 cells. Painted scenes are composed
with Pillow so the close-up can sit on the backdrop. If a picture cannot
be shown, the same text is drawn on a solid tcod plate.
"""

from PIL import ImageDraw, ImageFont

from charter_and_cinders.settlement_ui import HEADING, LABEL_BG, TEXT
from charter_and_cinders.slice.dialogue import BODY_WIDTH, wrap_lines
from charter_and_cinders.slice.dialogue_art import (
    DARK_BACKDROPS,
    load_backdrop,
    load_portrait,
)
from charter_and_cinders.viewer import FONT_PATH, TILE_SIZE

MAIN_TEXT = (236, 224, 196)
SECONDARY = (200, 192, 180)
GOLD = (255, 214, 120)
SELECTED_REPLY = (66, 49, 30)
PLATE = LABEL_BG
WINDOW_W = 96 * TILE_SIZE
WINDOW_H = 54 * TILE_SIZE

# Wireframe rectangles in cells: (x, y, w, h)
BACKDROP_CELLS = (0, 0, 96, 54)
PORTRAIT_RIGHT = (50, 2, 44, 45)
BOX_WITH_REPLIES = (2, 38, 92, 15)
BOX_WITHOUT_REPLIES = (2, 46, 92, 7)
# Wider than the old 44-cell plate so a requirement can sit on one line.
FACTS_PLATE = (2, 3, 48, 21)
BOX_RIGHT = 93
BOX_LEFT = 2


def draw_dialogue(console, state):
    """Draw dialogue plates and text onto the 96 x 54 console."""
    console.clear()
    _fill(console, 0, 0, 96, 54, PLATE)
    _draw_top_bar(console, state)
    replies = state.get("replies") or []
    if state.get("kind") == "marriage" and state.get("marriage"):
        _draw_facts_console(console, state["marriage"])
    box = BOX_WITH_REPLIES if replies else BOX_WITHOUT_REPLIES
    _draw_box_console(console, box, state)
    name_box = name_tab_box(state.get("speaker") or "Chronicle", state.get("speaker_side"), box)
    _draw_name_console(console, name_box, state.get("speaker") or "Chronicle")
    _draw_bottom_bar(console, state)
    if state.get("history_open"):
        draw_dialogue_history(console, state)


def draw_bark(console, bark, player_cell=None, npc_cell=None):
    """Light bark over the local map. Does not hide the side panel."""
    if not bark:
        return
    left, top, width, height = bark_rect(player_cell, npc_cell)
    _fill(console, left, top, width, height, PLATE)
    _frame(console, left, top, width, height)
    console.print(left + 2, top + 1, ("> " + bark.get("speaker", ""))[: width - 4], fg=GOLD, bg=PLATE)
    lines = wrap_lines(bark.get("text", ""), 52)[:3]
    for i, line in enumerate(lines):
        console.print(left + 2, top + 2 + i, line[:52], fg=MAIN_TEXT, bg=PLATE)
    console.print(left + 2, top + 5, "Click to dismiss", fg=SECONDARY, bg=PLATE)


def bark_rect(player_cell=None, npc_cell=None):
    """Default bark at the bottom of the map, or the top if it would cover someone."""
    default = (1, 40, 56, 7)
    alternate = (1, 1, 56, 7)
    if _covers(default, player_cell) or _covers(default, npc_cell):
        if _covers(alternate, player_cell):
            return default
        return alternate
    return default


def draw_dialogue_history(console, state):
    """Solid transcript modal."""
    left, top, width, height = 4, 3, 88, 49
    _fill(console, left, top, width, height, PLATE)
    _frame(console, left, top, width, height)
    console.print(left + 2, top + 1, "HISTORY", fg=HEADING, bg=PLATE)
    entries = list(state.get("history") or [])
    rows = []
    for entry in entries:
        rows.append(str(entry.get("speaker") or "Chronicle"))
        rows.extend(wrap_lines(entry.get("text") or "", 82))
        rows.append("")
    visible = rows[-42:]
    for i, line in enumerate(visible):
        colour = GOLD if i % 1 == 0 and line and not line.startswith(" ") else MAIN_TEXT
        # Speaker lines are the ones that match a stored speaker name.
        console.print(left + 4, top + 3 + i, line[:82], fg=MAIN_TEXT if line else SECONDARY, bg=PLATE)
        del colour
    console.print(left + 2, top + height - 2, "L / Esc Close", fg=SECONDARY, bg=PLATE)


def compose_dialogue_image(state, tileset=None):
    """Paint the 1920 x 1080 dialogue scene, including missing-art fallbacks."""
    npc = state.get("npc") or "reeve"
    kind = state.get("kind")
    backdrop, backdrop_name = load_backdrop(npc, kind)
    canvas = backdrop.convert("RGBA")
    portrait = load_portrait(npc, state.get("spouse_gender") or "female")
    if portrait is not None:
        canvas.alpha_composite(portrait, (PORTRAIT_RIGHT[0] * TILE_SIZE, PORTRAIT_RIGHT[1] * TILE_SIZE))
    draw = ImageDraw.Draw(canvas, "RGBA")
    # A light scrim keeps the text box readable on dark paintings.
    box = BOX_WITH_REPLIES if state.get("replies") else BOX_WITHOUT_REPLIES
    _scrim(draw, box, dark=backdrop_name in DARK_BACKDROPS)
    font = _font()
    _paint_top_bar(draw, font, state)
    if kind == "marriage" and state.get("marriage"):
        _paint_facts(draw, font, state["marriage"])
    _paint_box(draw, font, box, state)
    name_box = name_tab_box(state.get("speaker") or "Chronicle", state.get("speaker_side"), box)
    _paint_plate(draw, name_box)
    _paint_text(draw, font, name_box[0] + 2, name_box[1], state.get("speaker") or "Chronicle", GOLD)
    _paint_bottom_bar(draw, font, state)
    if state.get("history_open"):
        _paint_history(draw, font, state)
    return canvas.convert("RGB")


def present_dialogue(context, console, state):
    """Show the painted scene, letterboxed like present_console.

    If the SDL renderer cannot upload a picture, fall back to the console.
    """
    try:
        image = compose_dialogue_image(state)
        renderer = getattr(context, "sdl_renderer", None)
        if renderer is None:
            from charter_and_cinders.viewer import present_console
            present_console(context, console)
            return
        texture = _upload(renderer, image)
        window = context.sdl_window
        win_w, win_h = window.size
        scale = min(win_w / WINDOW_W, win_h / WINDOW_H)
        dest_w = max(1, int(WINDOW_W * scale))
        dest_h = max(1, int(WINDOW_H * scale))
        dest_x = (win_w - dest_w) // 2
        dest_y = (win_h - dest_h) // 2
        renderer.clear()
        renderer.copy(texture, dest=(dest_x, dest_y, dest_w, dest_h))
        renderer.present()
        # Keep a reference so SDL does not free the texture too soon.
        context._dialogue_texture = texture
    except Exception:
        from charter_and_cinders.viewer import present_console
        draw_dialogue(console, state)
        present_console(context, console)


def _upload(renderer, image):
    """Upload a Pillow image as an SDL texture."""
    import numpy as np
    import tcod

    pixels = np.asarray(image.convert("RGBA"))
    texture = renderer.upload_texture(pixels)
    del tcod
    return texture


def _font():
    try:
        # 16 px fits inside a 20 px cell. The tcod tileset uses a larger
        # source font, but Pillow would otherwise spill into the next row.
        return ImageFont.truetype(FONT_PATH, 16)
    except OSError:
        return ImageFont.load_default()


def _fill(console, x, y, w, h, bg):
    console.draw_rect(x, y, w, h, ord(" "), bg=bg)


def _frame(console, x, y, w, h):
    console.draw_frame(x, y, w, h, fg=HEADING, bg=PLATE)


def dialogue_box(state):
    """Dialogue box for the current reply or linear page."""
    return BOX_WITH_REPLIES if state.get("replies") else BOX_WITHOUT_REPLIES


def name_tab_box(speaker, side, box):
    """Compact name tab sitting on the dialogue box top border.

    Width is the name plus 4 cells. A right speaker lines up with column 93;
    a left speaker starts at column 2. The tab is 2 rows tall.
    """
    name = str(speaker or "Chronicle")
    width = min(box[2], max(5, len(name) + 4))
    if side == "left":
        x = BOX_LEFT
    else:
        x = BOX_RIGHT - width + 1
    y = box[1] - 1
    return (x, y, width, 2)


def page_counter(state):
    """'Page 1 of 2' when the text runs to more than one page."""
    count = int(state.get("page_count") or 1)
    if count <= 1:
        return ""
    index = int(state.get("page_index") or 0) + 1
    return f"Page {index} of {count}"


def top_bar_title(state):
    """Mode, settlement and location for the top bar."""
    return f"[DIALOGUE] {state.get('settlement', '')} - {state.get('location', '')}"


def _draw_top_bar(console, state):
    _fill(console, 0, 0, 96, 1, PLATE)
    console.print(1, 0, top_bar_title(state)[:94], fg=HEADING, bg=PLATE)


def _draw_bottom_bar(console, state):
    _fill(console, 0, 53, 96, 1, PLATE)
    if state.get("kind") == "marriage":
        hint = "1/Y Confirm marriage  2/Esc/B Back  ↑/↓ Move  Enter Select"
        if state.get("marriage") and not state["marriage"].get("ready"):
            hint = "1/Enter/Esc/B Close"
    elif state.get("replies"):
        hint = "1-4 Choose  ↑/↓ Move  Enter Select  L History  A Auto  X Skip seen  Esc Leave"
    else:
        hint = "Enter/Space Continue  L History  A Auto  X Skip seen  Esc Leave"
    console.print(1, 53, hint[:94], fg=TEXT, bg=PLATE)


def _draw_name_console(console, box, speaker):
    x, y, w, h = box
    _fill(console, x, y, w, h, PLATE)
    _frame(console, x, y, w, h)
    console.print(x + 2, y, str(speaker)[: max(1, w - 4)], fg=GOLD, bg=PLATE)


def _draw_box_console(console, box, state):
    x, y, w, h = box
    _fill(console, x, y, w, h, PLATE)
    _frame(console, x, y, w, h)
    lines = state.get("page_lines") or [""]
    for i, line in enumerate(lines[:3]):
        console.print(4, y + 1 + i, str(line)[:BODY_WIDTH], fg=MAIN_TEXT, bg=PLATE)
    replies = state.get("replies") or []
    counter = page_counter(state)
    if replies:
        header = "Choose a reply" if not counter else f"{counter}   Choose a reply"
        console.print(4, y + 4, header[:88], fg=SECONDARY, bg=PLATE)
        for i, reply in enumerate(replies[:4]):
            selected = i == state.get("reply_index", 0)
            mark = ">" if selected else " "
            label = f"{mark} {i + 1}. {reply.get('label', '')}"
            bg = SELECTED_REPLY if selected else PLATE
            fg = GOLD if selected else MAIN_TEXT
            row = y + 5 + i * 2
            _fill(console, 3, row, 90, 2, bg)
            console.print(4, row, label[:88], fg=fg, bg=bg)
    else:
        more = "v Close [Enter]" if state.get("page_index", 0) >= state.get("page_count", 1) - 1 else "v More [Enter]"
        note = state.get("skip_note") or ""
        parts = [part for part in (note, counter, more) if part]
        footer = "   ".join(parts)
        console.print(4, y + 4, footer.rjust(88)[:88], fg=SECONDARY, bg=PLATE)


def _draw_facts_console(console, facts):
    x, y, w, h = FACTS_PLATE
    _fill(console, x, y, w, h, PLATE)
    _frame(console, x, y, w, h)
    lines = _facts_lines(facts)
    for i, line in enumerate(lines[: h - 2]):
        colour = GOLD if i == 0 else MAIN_TEXT
        console.print(x + 2, y + 1 + i, line[: w - 4], fg=colour, bg=PLATE)


def requirement_line(ok, label, have, need, short):
    """One confirmation line, for example '+ Coin: have 18 / need 14 - met'."""
    mark = "+" if ok else "x"
    status = "met" if ok else f"short by {short}"
    return f"{mark} {label}: have {have} / need {need} - {status}"


def facts_lines(facts):
    """Marriage confirmation plate text, shared by desktop and phone."""
    lines = [
        "COURT / MARRY",
        "────────────────────────────",
        facts["name"],
        f"Age {facts['age']} | Trait: {facts['trait']}",
        (facts.get("effect") or "")[:44],
        "────────────────────────────",
        requirement_line(
            facts["coin_ok"], "Coin", facts["coin"], facts["coin_need"], facts["coin_short"]
        ),
        requirement_line(
            facts["reputation_ok"],
            "Reputation",
            facts["reputation"],
            facts["reputation_need"],
            facts["reputation_short"],
        ),
        "────────────────────────────",
    ]
    if facts["ready"]:
        lines.append(f"After marriage: {facts['after_coin']} coin")
        lines.append(f"The wedding takes {facts['hours']} hours.")
    else:
        lines.append("Cannot marry yet.")
        lines.append("Closing costs nothing.")
    lines.append("Marriage cannot be undone.")
    if facts.get("charming"):
        lines.append("Charming: reputation need -30%")
    return lines


def _facts_lines(facts):
    return facts_lines(facts)


def _covers(rect, cell):
    if not cell:
        return False
    x, y, w, h = rect
    cx, cy = cell
    return x <= cx < x + w and y <= cy < y + h


def _scrim(draw, box, dark=False):
    x, y, w, h = [v * TILE_SIZE for v in box]
    alpha = 90 if dark else 50
    draw.rectangle((x - 8, y - 12, x + w + 8, WINDOW_H), fill=(8, 6, 6, alpha))


def _paint_plate(draw, box):
    x, y, w, h = [v * TILE_SIZE for v in box]
    draw.rectangle((x, y, x + w - 1, y + h - 1), fill=PLATE + (255,), outline=GOLD + (255,))


def _paint_text(draw, font, col, row, text, colour):
    draw.text((col * TILE_SIZE + 2, row * TILE_SIZE + 2), str(text), font=font, fill=colour)


def _paint_top_bar(draw, font, state):
    draw.rectangle((0, 0, WINDOW_W, TILE_SIZE), fill=PLATE + (255,))
    draw.text((TILE_SIZE, 1), top_bar_title(state), font=font, fill=GOLD)


def _paint_bottom_bar(draw, font, state):
    draw.rectangle((0, 53 * TILE_SIZE, WINDOW_W, WINDOW_H), fill=PLATE + (255,))
    if state.get("kind") == "marriage":
        hint = "1/Y Confirm marriage  2/Esc/B Back  ↑/↓ Move  Enter Select"
        if state.get("marriage") and not state["marriage"].get("ready"):
            hint = "1/Enter/Esc/B Close"
    elif state.get("replies"):
        hint = "1-4 Choose  ↑/↓ Move  Enter Select  L History  A Auto  X Skip seen  Esc Leave"
    else:
        hint = "Enter/Space Continue  L History  A Auto  X Skip seen  Esc Leave"
    draw.text((TILE_SIZE, 53 * TILE_SIZE + 1), hint, font=font, fill=MAIN_TEXT)


def _paint_box(draw, font, box, state):
    _paint_plate(draw, box)
    x, y, w, h = box
    lines = state.get("page_lines") or [""]
    for i, line in enumerate(lines[:3]):
        _paint_text(draw, font, 4, y + 1 + i, str(line)[:BODY_WIDTH], MAIN_TEXT)
    replies = state.get("replies") or []
    counter = page_counter(state)
    if replies:
        header = "Choose a reply" if not counter else f"{counter}   Choose a reply"
        _paint_text(draw, font, 4, y + 4, header, SECONDARY)
        for i, reply in enumerate(replies[:4]):
            selected = i == state.get("reply_index", 0)
            mark = ">" if selected else " "
            label = f"{mark} {i + 1}. {reply.get('label', '')}"
            row = y + 5 + i * 2
            if selected:
                draw.rectangle(
                    (3 * TILE_SIZE, row * TILE_SIZE, 93 * TILE_SIZE, (row + 2) * TILE_SIZE),
                    fill=SELECTED_REPLY + (255,),
                )
            _paint_text(draw, font, 4, row, label[:88], GOLD if selected else MAIN_TEXT)
    else:
        more = "v Close [Enter]" if state.get("page_index", 0) >= state.get("page_count", 1) - 1 else "v More [Enter]"
        footer = f"{counter}   {more}" if counter else more
        _paint_text(draw, font, 50, y + 4, footer, SECONDARY)


def _paint_facts(draw, font, facts):
    _paint_plate(draw, FACTS_PLATE)
    x, y, w, h = FACTS_PLATE
    for i, line in enumerate(facts_lines(facts)[: h - 2]):
        colour = GOLD if i == 0 else MAIN_TEXT
        _paint_text(draw, font, x + 2, y + 1 + i, line[: w - 4], colour)


def _paint_history(draw, font, state):
    box = (4, 3, 88, 49)
    _paint_plate(draw, box)
    _paint_text(draw, font, 6, 4, "HISTORY", GOLD)
    entries = list(state.get("history") or [])
    rows = []
    for entry in entries:
        rows.append(str(entry.get("speaker") or "Chronicle"))
        rows.extend(wrap_lines(entry.get("text") or "", 82))
        rows.append("")
    for i, line in enumerate(rows[-42:]):
        _paint_text(draw, font, 8, 6 + i, line[:82], MAIN_TEXT)
    _paint_text(draw, font, 6, 49, "L / Esc Close", SECONDARY)
