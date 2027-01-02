"""Phone and browser drawing for the dialogue scene.

The playable slice is not yet the browser's main loop, but this module
can draw the same conversation on a pygame surface so a phone layout
can be tested and screenshotted. Sizes follow the portrait wireframe.
"""

import pygame

from charter_and_cinders.slice.dialogue import wrap_lines
from charter_and_cinders.slice.dialogue_art import load_backdrop, load_portrait
from charter_and_cinders.slice.dialogue_ui import (
    facts_lines,
    page_counter,
    top_bar_title,
)
from charter_and_cinders.web_layout import dialogue_layout

INK = (18, 14, 12)
PLATE = (20, 18, 16)
MAIN = (236, 224, 196)
GOLD = (255, 214, 120)
SECONDARY = (200, 192, 180)
BUTTON = (42, 32, 24)
BUTTON_EDGE = (255, 214, 120)


def draw_phone_dialogue(surface, state, insets=None, font_loader=None):
    """Draw the portrait dialogue screen onto `surface`."""
    width, height = surface.get_size()
    layout = dialogue_layout(
        width,
        height,
        insets=insets,
        reply_count=len(state.get("replies") or []),
        marriage=state.get("kind") == "marriage",
        unmet=bool(state.get("marriage") and not state["marriage"].get("ready")),
    )
    surface.fill(INK)
    font_loader = font_loader or _default_font
    _draw_header(surface, layout, state, font_loader)
    _draw_art(surface, layout, state)
    _draw_location(surface, layout, state, font_loader)
    _draw_body(surface, layout, state, font_loader)
    _draw_name(surface, layout, state, font_loader)
    if state.get("kind") == "marriage" and state.get("marriage"):
        _draw_facts(surface, layout, state["marriage"], font_loader)
    _draw_replies(surface, layout, state, font_loader)
    return layout


def _default_font(size):
    from pathlib import Path
    path = Path(__file__).resolve().parents[1] / "fonts" / "DejaVuSansMono.ttf"
    try:
        return pygame.font.Font(str(path), max(16, int(size)))
    except Exception:
        return pygame.font.Font(None, max(16, int(size)))


def _draw_header(surface, layout, state, font_loader):
    font = font_loader(16)
    for button in layout["header"]:
        pygame.draw.rect(surface, BUTTON, button["rect"], border_radius=6)
        pygame.draw.rect(surface, BUTTON_EDGE, button["rect"], 2, border_radius=6)
        label = button["label"]
        if label == "Auto":
            label = "Auto: on" if state.get("auto") else "Auto: off"
        if label == "Leave" and state.get("kind") == "marriage":
            label = "Back"
        text = font.render(label, True, MAIN)
        rect = text.get_rect(center=(
            button["rect"][0] + button["rect"][2] // 2,
            button["rect"][1] + button["rect"][3] // 2,
        ))
        surface.blit(text, rect)


def _draw_art(surface, layout, state):
    # Carry the painting through the old name strip so the compact tab
    # can sit on the dialogue box instead of a full-width bar.
    art = layout["art"]
    name = layout["name"]
    x, y, w = art[0], art[1], art[2]
    h = name[1] + name[3] - art[1]
    npc = state.get("npc") or "reeve"
    backdrop, _key = load_backdrop(npc, state.get("kind"))
    painted = pygame.image.fromstring(backdrop.tobytes(), backdrop.size, "RGB")
    cropped = _cover(painted, w, h)
    surface.blit(cropped, (x, y))
    portrait = load_portrait(npc, state.get("spouse_gender") or "female")
    port = pygame.image.fromstring(portrait.tobytes(), portrait.size, "RGBA")
    scale = h / max(1, portrait.size[1])
    pw = max(1, int(portrait.size[0] * scale))
    ph = max(1, int(portrait.size[1] * scale))
    scaled = pygame.transform.smoothscale(port, (pw, ph))
    surface.blit(scaled, (x + w - pw, y + h - ph))


def _cover(image, width, height):
    """Fill the art box by cropping, keeping the centre of the painting."""
    src_w, src_h = image.get_size()
    scale = max(width / src_w, height / src_h)
    nw, nh = max(1, int(src_w * scale)), max(1, int(src_h * scale))
    scaled = pygame.transform.smoothscale(image, (nw, nh))
    left = max(0, (nw - width) // 2)
    top = max(0, (nh - height) // 2)
    cropped = pygame.Surface((width, height))
    cropped.blit(scaled, (0, 0), (left, top, width, height))
    return cropped


def _draw_location(surface, layout, state, font_loader):
    """Place and location on a solid plate under the header buttons."""
    font = font_loader(16)
    title = top_bar_title(state)
    art = layout["art"]
    max_w = max(80, art[2] - 8)
    lines = _measure_wrap(font, title, max_w - 16)
    line_h = 20
    plate_h = 8 + line_h * len(lines)
    plate_w = min(max_w, max(font.size(line)[0] for line in lines) + 16)
    plate = pygame.Rect(art[0] + 8, art[1] + 8, plate_w, plate_h)
    pygame.draw.rect(surface, PLATE, plate)
    row = plate.y + 4
    for line in lines:
        surface.blit(font.render(line, True, GOLD), (plate.x + 8, row))
        row += line_h


def name_tab_rect(layout, state, font):
    """Compact phone name tab, right-aligned for a right-side speaker."""
    speaker = state.get("speaker") or "Chronicle"
    body = layout["body"]
    text_w = font.size(speaker)[0]
    tab_w = min(body[2], text_w + 32)
    tab_h = 32
    if state.get("speaker_side") == "left":
        x = body[0] + 12
    else:
        x = body[0] + body[2] - 12 - tab_w
    y = body[1] - tab_h + 2
    return (x, y, tab_w, tab_h)


def _draw_name(surface, layout, state, font_loader):
    font = font_loader(18)
    tab = name_tab_rect(layout, state, font)
    pygame.draw.rect(surface, PLATE, tab)
    pygame.draw.rect(surface, GOLD, tab, 1)
    speaker = state.get("speaker") or "Chronicle"
    text = font.render(speaker, True, GOLD)
    surface.blit(text, (tab[0] + 16, tab[1] + (tab[3] - text.get_height()) // 2))


def _draw_body(surface, layout, state, font_loader):
    x, y, w, h = layout["body"]
    pygame.draw.rect(surface, PLATE, (x, y, w, h))
    font = font_loader(17)
    lines = []
    for line in state.get("page_lines") or []:
        lines.extend(wrap_lines(line, 40) if len(line) > 40 else [line])
    # Phone wrapping uses measured width rather than the desktop 88 cells.
    measured = []
    body = " ".join(state.get("page_lines") or [])
    measured = _measure_wrap(font, body, w - 24)
    row = y + 8
    counter = page_counter(state)
    if counter:
        surface.blit(font_loader(16).render(counter, True, SECONDARY), (x + 12, row))
        row += 24
    for line in measured:
        if row + 22 > y + h:
            break
        surface.blit(font.render(line, True, MAIN), (x + 12, row))
        row += 24
    del lines


def _draw_facts(surface, layout, facts, font_loader):
    box = layout.get("facts")
    if not box:
        return
    x, y, w, h = box
    pygame.draw.rect(surface, PLATE, (x, y, w, h), border_radius=6)
    font = font_loader(16)
    lines = []
    for line in facts_lines(facts):
        if line.startswith("─") or line == "COURT / MARRY":
            continue
        lines.extend(_measure_wrap(font, line, w - 16) if line else [""])
    row = y + 8
    for line in lines:
        if row + 18 > y + h:
            break
        surface.blit(font.render(line, True, MAIN), (x + 8, row))
        row += 20


def _draw_replies(surface, layout, state, font_loader):
    font = font_loader(16)
    replies = state.get("replies") or []
    buttons = layout.get("replies") or []
    if not replies:
        buttons = layout.get("continue") or []
        label = "Close" if state.get("page_index", 0) >= state.get("page_count", 1) - 1 else "Continue"
        if buttons:
            _button(surface, buttons[0]["rect"], label, font, selected=True)
        return
    for i, reply in enumerate(replies):
        if i >= len(buttons):
            break
        selected = i == state.get("reply_index", 0)
        _button(surface, buttons[i]["rect"], f"{i + 1}. {reply.get('label', '')}", font, selected)


def _button(surface, rect, label, font, selected=False):
    pygame.draw.rect(surface, (66, 49, 30) if selected else BUTTON, rect, border_radius=6)
    pygame.draw.rect(surface, BUTTON_EDGE, rect, 2, border_radius=6)
    text = font.render(label[:40], True, GOLD if selected else MAIN)
    surface.blit(text, (rect[0] + 12, rect[1] + (rect[3] - text.get_height()) // 2))


def _measure_wrap(font, text, width):
    words = str(text).split()
    lines = []
    current = ""
    for word in words:
        trial = word if not current else current + " " + word
        if font.size(trial)[0] <= width:
            current = trial
        else:
            if current:
                lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines or [""]
