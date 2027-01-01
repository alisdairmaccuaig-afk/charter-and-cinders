"""Shared drawing, input and sound helpers for the minigames.

The games use pygame-ce only. Layout is worked out from the current
window size, so a phone in portrait and a wide desktop window both work.
"""

from __future__ import annotations

import json
import os
import sys
import time
from importlib.resources import files

import pygame

# Palette taken from the settlement art: dark ground, parchment, ember, crimson.
BG = (30, 25, 20)
BG_DEEP = (18, 14, 12)
PARCHMENT = (240, 232, 210)
PARCHMENT_DIM = (205, 185, 135)
AMBER = (255, 190, 70)
EMBER = (255, 140, 50)
GOLD = (255, 215, 0)
CRIMSON = (160, 32, 42)
CRIMSON_DARK = (110, 20, 30)
INK = (40, 32, 24)
MUTED = (170, 155, 130)
WHITE = (255, 250, 240)
WOOD = (92, 58, 32)
WOOD_DARK = (58, 36, 20)
IRON = (120, 118, 112)
GRASS = (62, 92, 48)
ROAD = (118, 92, 58)
WATER = (70, 130, 170)

FONT_PATH = str(files("charter_and_cinders").joinpath("fonts", "DejaVuSansMono.ttf"))

_fonts = {}
_ignore_mouse_after_touch = False


def prepare_pygame():
    """Start pygame. Dummy drivers keep the tests quiet."""
    if os.environ.get("SDL_VIDEODRIVER") == "dummy":
        os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
    pygame.init()
    pygame.font.init()
    pygame.display.set_caption("Charter & Cinders — Minigames")


def font(size):
    """Return a cached DejaVu Sans Mono font at `size` pixels."""
    size = max(12, int(size))
    cached = _fonts.get(size)
    if cached is None:
        try:
            cached = pygame.font.Font(FONT_PATH, size)
        except Exception:
            cached = pygame.font.SysFont("dejavusansmono", size)
        _fonts[size] = cached
    return cached


def play_named_sfx(name):
    """Play a one-shot effect if the audio module and a matching file exist."""
    try:
        from charter_and_cinders.audio import play_sfx
    except Exception:
        return False
    try:
        return bool(play_sfx(name))
    except Exception:
        return False


def clamp(value, low, high):
    return low if value < low else high if value > high else value


def mix(a, b, t):
    """Blend two RGB colours. t=0 gives a, t=1 gives b."""
    t = clamp(t, 0.0, 1.0)
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def is_portrait(size):
    width, height = size
    return height > width * 1.05


def ui_scale(size):
    """A readable scale based on the shorter window side."""
    return max(0.55, min(size) / 540.0)


class Button:
    """A large tappable rectangle with a label."""

    def __init__(self, rect, label, fill=CRIMSON, text_colour=PARCHMENT):
        self.rect = pygame.Rect(rect)
        self.label = label
        self.fill = fill
        self.text_colour = text_colour
        self.enabled = True

    def hit(self, pos):
        return self.enabled and self.rect.collidepoint(pos)

    def draw(self, surface, hover=False):
        fill = mix(self.fill, AMBER, 0.25) if hover and self.enabled else self.fill
        if not self.enabled:
            fill = mix(self.fill, BG, 0.45)
        pygame.draw.rect(surface, fill, self.rect, border_radius=10)
        pygame.draw.rect(surface, AMBER, self.rect, width=2, border_radius=10)
        face = font(max(16, int(self.rect.height * 0.38)))
        image = face.render(self.label, True, self.text_colour)
        surface.blit(image, image.get_rect(center=self.rect.center))


class Pointer:
    """Mouse and touch, treated as one pointer.

    Finger positions arrive as 0-1 fractions of the window. Some systems
    also send a mouse event for the same tap, so mouse clicks are ignored
    while a finger is down.
    """

    def __init__(self):
        self.pos = (0, 0)
        self.down = False
        self.pressed = False
        self.released = False
        self._finger = False

    def begin_frame(self):
        self.pressed = False
        self.released = False

    def handle(self, event, size):
        width, height = size
        if event.type == pygame.FINGERDOWN:
            self._finger = True
            self.pos = (event.x * width, event.y * height)
            self.down = True
            self.pressed = True
        elif event.type == pygame.FINGERMOTION:
            self.pos = (event.x * width, event.y * height)
        elif event.type == pygame.FINGERUP:
            self.pos = (event.x * width, event.y * height)
            self.down = False
            self.released = True
            self._finger = False
        elif event.type == pygame.MOUSEMOTION:
            if not self._finger:
                self.pos = event.pos
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if self._finger:
                return
            self.pos = event.pos
            self.down = True
            self.pressed = True
        elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            if self._finger:
                return
            self.pos = event.pos
            self.down = False
            self.released = True

    def consume_press(self):
        """Return True once for a tap, then clear it.

        A press stays true for the rest of the frame unless it is consumed.
        Without this, a later mouse-up in the same frame would count as a
        second click and, for example, throw the dice twice.
        """
        if not self.pressed:
            return False
        self.pressed = False
        return True


def draw_text(surface, text, pos, size, colour=PARCHMENT, centre=False, shadow=True):
    """Draw one line of text. `pos` is the top-left, or the centre if asked."""
    face = font(size)
    image = face.render(str(text), True, colour)
    rect = image.get_rect(center=pos) if centre else image.get_rect(topleft=pos)
    if shadow:
        shade = face.render(str(text), True, BG_DEEP)
        surface.blit(shade, rect.move(2, 2))
    surface.blit(image, rect)
    return rect


def wrap_text(text, size, max_width):
    """Split a paragraph into lines that fit `max_width` pixels."""
    face = font(size)
    words = str(text).split()
    lines = []
    current = ""
    for word in words:
        trial = word if not current else current + " " + word
        if face.size(trial)[0] <= max_width:
            current = trial
        else:
            if current:
                lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines or [""]


def draw_wrapped(surface, text, rect, size, colour=PARCHMENT, line_gap=6):
    """Draw wrapped text inside `rect` and return the height used."""
    lines = wrap_text(text, size, rect.width)
    y = rect.top
    for line in lines:
        draw_text(surface, line, (rect.left, y), size, colour, shadow=False)
        y += size + line_gap
    return y - rect.top


def draw_panel(surface, rect, fill=BG_DEEP, border=AMBER):
    pygame.draw.rect(surface, fill, rect, border_radius=12)
    pygame.draw.rect(surface, border, rect, width=2, border_radius=12)


def draw_title_card(surface, title, subtitle, buttons, pointer):
    """Title screen used by the launcher and by each minigame."""
    width, height = surface.get_size()
    scale = ui_scale((width, height))
    surface.fill(BG)
    # A simple ember banner behind the title.
    banner = pygame.Rect(0, int(height * 0.08), width, int(height * 0.28))
    pygame.draw.rect(surface, CRIMSON_DARK, banner)
    pygame.draw.rect(surface, AMBER, banner, width=3)
    draw_text(surface, "CHARTER & CINDERS", (width // 2, int(height * 0.14)),
              int(22 * scale), AMBER, centre=True)
    draw_text(surface, title, (width // 2, int(height * 0.22)),
              int(40 * scale), GOLD, centre=True)
    draw_text(surface, subtitle, (width // 2, int(height * 0.30)),
              int(18 * scale), PARCHMENT, centre=True)

    hovered = None
    for button in buttons:
        if button.hit(pointer.pos):
            hovered = button
        button.draw(surface, hover=button is hovered)
    hint = "Tap a button, or press Enter"
    draw_text(surface, hint, (width // 2, height - int(28 * scale)),
              int(16 * scale), MUTED, centre=True)


def stack_buttons(size, labels, top_ratio=0.46):
    """Place large buttons in a column that fits portrait and landscape."""
    width, height = size
    scale = ui_scale(size)
    btn_w = min(int(width * 0.82), int(420 * scale))
    btn_h = max(52, int(58 * scale))
    gap = max(12, int(14 * scale))
    total = len(labels) * btn_h + (len(labels) - 1) * gap
    top = int(height * top_ratio)
    if top + total > height - 40:
        top = max(int(height * 0.38), height - 40 - total)
    left = (width - btn_w) // 2
    buttons = []
    fills = (CRIMSON, WOOD, CRIMSON_DARK, WOOD_DARK)
    for i, label in enumerate(labels):
        rect = pygame.Rect(left, top + i * (btn_h + gap), btn_w, btn_h)
        buttons.append(Button(rect, label, fill=fills[i % len(fills)]))
    return buttons


def open_window(size=(960, 640)):
    """Open a resizable window. Tests may pass a dummy driver."""
    flags = pygame.RESIZABLE
    screen = pygame.display.set_mode(size, flags)
    return screen


class FrameClock:
    """Frame timer that works on the desktop and in pygbag.

    pygbag's pygame has no pygame.time module, so this uses the ordinary clock.
    """

    def __init__(self):
        self._last = time.monotonic()

    def tick(self, _fps=60):
        now = time.monotonic()
        dt = now - self._last
        self._last = now
        if dt < 0:
            return 0.0
        if dt > 0.1:
            return 0.1
        return dt


def ticks_ms():
    """Milliseconds for simple animation. Avoids pygame.time in the browser."""
    return int(time.monotonic() * 1000)


def drain_browser_touches(pointer, size):
    """Turn the page's touch queue into pointer taps.

    The browser pygame build does not deliver finger events reliably, so the
    page stores each touch. Desktop play does not use this queue.
    """
    global _ignore_mouse_after_touch
    if sys.platform != "emscripten":
        return False
    try:
        import platform
        queue = platform.window.ccTouchQueue
        if queue is None:
            return False
        raw = platform.window.JSON.stringify(queue)
        items = json.loads(str(raw))
        queue.length = 0
    except Exception:
        return False
    if not items:
        return False
    _ignore_mouse_after_touch = True
    width, height = size
    for item in items:
        kind = str(item.get("kind", ""))
        x = float(item.get("x", 0))
        y = float(item.get("y", 0))
        # The queue already stores framebuffer pixels.
        _ = (width, height)
        if kind == "down":
            pointer.pos = (x, y)
            pointer.down = True
            pointer.pressed = True
            pointer._finger = True
        elif kind == "move":
            pointer.pos = (x, y)
        elif kind == "up":
            pointer.pos = (x, y)
            pointer.down = False
            pointer.released = True
            pointer._finger = False
    return True


def handle_pointer_event(pointer, event, size):
    """Mouse and finger events, skipping duplicates after a browser touch."""
    if sys.platform == "emscripten" and event.type in (
        pygame.FINGERDOWN, pygame.FINGERMOTION, pygame.FINGERUP,
    ):
        return
    if _ignore_mouse_after_touch and event.type in (
        pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP, pygame.MOUSEMOTION,
    ):
        return
    pointer.handle(event, size)


def metal_colour(heat):
    """Colour of hot metal, from dull iron to white-yellow."""
    heat = clamp(heat, 0.0, 1.0)
    if heat < 0.25:
        return mix(IRON, (90, 40, 30), heat / 0.25)
    if heat < 0.5:
        return mix((90, 40, 30), CRIMSON, (heat - 0.25) / 0.25)
    if heat < 0.75:
        return mix(CRIMSON, EMBER, (heat - 0.5) / 0.25)
    if heat < 0.9:
        return mix(EMBER, AMBER, (heat - 0.75) / 0.15)
    return mix(AMBER, (255, 245, 200), (heat - 0.9) / 0.1)
