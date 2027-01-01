"""The Forge: heat the metal, strike on the beat, then quench the blade."""

from __future__ import annotations

import asyncio
import math

import pygame

from charter_and_cinders.minigames import forge_logic as logic
from charter_and_cinders.minigames.common import (
    AMBER,
    BG,
    BG_DEEP,
    CRIMSON,
    EMBER,
    GOLD,
    IRON,
    MUTED,
    PARCHMENT,
    WATER,
    WOOD,
    Button,
    FrameClock,
    Pointer,
    drain_browser_touches,
    draw_panel,
    draw_text,
    draw_title_card,
    draw_wrapped,
    handle_pointer_event,
    is_portrait,
    metal_colour,
    open_window,
    play_named_sfx,
    prepare_pygame,
    stack_buttons,
    ticks_ms,
    ui_scale,
)

HOWTO = (
    "Heat the billet until it glows in the amber band, and hold it there. "
    "Then strike when the beat marker sits on the anvil. Last, quench while "
    "the steel is in the blue band. Three rounds, each harder. Space or the "
    "big button does the work of your hands."
)


class ForgeGame:
    """Screens and drawing for The Forge."""

    def __init__(self):
        self.screen_name = "title"
        self.pointer = Pointer()
        self.round_index = 0
        self.round_scores = []
        self.message = ""
        self._reset_round()

    def _reset_round(self):
        self.rules = logic.round_rules(self.round_index)
        self.phase = "heat"
        self.heat = 0.18
        self.heating = False
        self.heat_time = 0.0
        self.in_band_time = 0.0
        self.overheated = False
        self.heat_score = 0
        self.strike_marker = 0.0
        self.strike_dir = 1
        self.strikes_done = 0
        self.strike_errors = []
        self.strike_flash = 0.0
        self.hammer_swing = 0.0
        self.quench_temp = 0.92
        self.quench_score = 0
        self.round_score = 0
        self.round_quality = logic.QUALITY_CRUDE

    def start_match(self):
        self.round_index = 0
        self.round_scores = []
        self._reset_round()
        self.screen_name = "play"
        play_named_sfx("click")

    def _finish_heat(self):
        self.heat_score = logic.score_heat(
            self.in_band_time, self.rules["heat_needed"], self.overheated
        )
        self.phase = "strike"
        self.message = "Strike on the beat!"
        play_named_sfx("click")

    def _try_strike(self):
        if self.phase != "strike":
            return
        # The beat sits at the middle of the bar.
        error = abs(self.strike_marker - 0.5)
        self.strike_errors.append(error)
        self.strikes_done += 1
        self.hammer_swing = 0.18
        self.strike_flash = 0.2
        play_named_sfx("click")
        if self.strikes_done >= self.rules["strikes"]:
            self.phase = "quench"
            self.quench_temp = 0.95
            self.message = "Quench in the blue band!"

    def _try_quench(self):
        if self.phase != "quench":
            return
        self.quench_score = logic.score_quench(self.quench_temp, self.rules["quench_band"])
        strike_score = logic.score_strikes(self.strike_errors, self.rules["strike_window"])
        self.round_score = logic.phase_average(self.heat_score, strike_score, self.quench_score)
        self.round_quality = logic.quality_from_score(self.round_score)
        self.round_scores.append(self.round_score)
        play_named_sfx("click")
        if self.round_index >= 2:
            self.screen_name = "result"
        else:
            self.screen_name = "round_result"

    def handle_event(self, event, size):
        if event.type == pygame.KEYDOWN:
            if event.key in (pygame.K_ESCAPE, pygame.K_BACKSPACE):
                if self.screen_name == "title":
                    return "back"
                self.screen_name = "title"
                return None
            if event.key in (pygame.K_RETURN, pygame.K_SPACE):
                if self.screen_name == "title" and event.key == pygame.K_RETURN:
                    self.start_match()
                elif self.screen_name == "howto" and event.key == pygame.K_RETURN:
                    self.start_match()
                elif self.screen_name == "play":
                    self._action_down()
                elif self.screen_name == "round_result":
                    self._next_round()
                elif self.screen_name == "result" and event.key == pygame.K_RETURN:
                    self.start_match()
            if event.key == pygame.K_SPACE and self.screen_name == "play":
                pass
        if event.type == pygame.KEYUP and event.key == pygame.K_SPACE:
            self.heating = False
        if self.pointer.consume_press():
            return self._click(size)
        if self.pointer.released:
            self.heating = False
        return None

    def _action_down(self):
        if self.phase == "heat":
            self.heating = True
        elif self.phase == "strike":
            self._try_strike()
        elif self.phase == "quench":
            self._try_quench()

    def _next_round(self):
        self.round_index += 1
        self._reset_round()
        self.screen_name = "play"

    def _click(self, size):
        buttons = self._buttons(size)
        for button in buttons:
            if button.hit(self.pointer.pos):
                play_named_sfx("click")
                if button.label in ("Play", "Play again"):
                    self.start_match()
                elif button.label == "How to play":
                    self.screen_name = "howto"
                elif button.label == "Back":
                    if self.screen_name == "title":
                        return "back"
                    self.screen_name = "title"
                elif button.label == "Start":
                    self.start_match()
                elif button.label == "Next round":
                    self._next_round()
                elif button.label in ("Heat", "Strike", "Quench"):
                    self._action_down()
                return None
        if self.screen_name == "play" and self.phase == "heat":
            self.heating = True
        return None

    def update(self, dt):
        if self.screen_name != "play":
            self.heating = False
            return
        if self.hammer_swing > 0:
            self.hammer_swing = max(0.0, self.hammer_swing - dt)
        if self.strike_flash > 0:
            self.strike_flash = max(0.0, self.strike_flash - dt)

        if self.phase == "heat":
            holding = self.heating or self.pointer.down
            self.heat, just_over = logic.heat_step(self.heat, holding, dt, self.rules)
            if just_over:
                self.overheated = True
            self.heat_time += dt
            if logic.in_band(self.heat, self.rules["heat_band"]):
                self.in_band_time += dt
            if self.in_band_time >= self.rules["heat_needed"] or self.heat_time >= self.rules["heat_limit"]:
                self._finish_heat()
        elif self.phase == "strike":
            speed = self.rules["strike_speed"]
            self.strike_marker += self.strike_dir * speed * dt
            if self.strike_marker >= 1.0:
                self.strike_marker = 1.0
                self.strike_dir = -1
            elif self.strike_marker <= 0.0:
                self.strike_marker = 0.0
                self.strike_dir = 1
        elif self.phase == "quench":
            self.quench_temp -= self.rules["quench_cool"] * dt
            if self.quench_temp <= 0.08:
                # Too late: the steel cooled in the air.
                self.quench_temp = 0.08
                self._try_quench()

    def _buttons(self, size):
        width, height = size
        if self.screen_name == "title":
            return stack_buttons(size, ["Play", "How to play", "Back"])
        if self.screen_name == "howto":
            return stack_buttons(size, ["Start", "Back"], top_ratio=0.72)
        if self.screen_name == "round_result":
            return stack_buttons(size, ["Next round", "Back"], top_ratio=0.68)
        if self.screen_name == "result":
            return stack_buttons(size, ["Play again", "Back"], top_ratio=0.68)
        # Play: one large action button at the bottom.
        scale = ui_scale(size)
        label = {"heat": "Heat", "strike": "Strike", "quench": "Quench"}[self.phase]
        btn_h = max(56, int(64 * scale))
        btn_w = min(int(width * 0.7), int(360 * scale))
        rect = pygame.Rect((width - btn_w) // 2, height - btn_h - int(16 * scale), btn_w, btn_h)
        return [Button(rect, label, fill=CRIMSON)]

    def draw(self, surface):
        size = surface.get_size()
        buttons = self._buttons(size)
        if self.screen_name == "title":
            draw_title_card(surface, "THE FORGE", "A smithing timing game", buttons, self.pointer)
            return
        surface.fill(BG)
        if self.screen_name == "howto":
            self._draw_howto(surface, buttons)
        elif self.screen_name == "play":
            self._draw_play(surface, buttons)
        elif self.screen_name == "round_result":
            self._draw_round_result(surface, buttons)
        elif self.screen_name == "result":
            self._draw_result(surface, buttons)

    def _draw_howto(self, surface, buttons):
        width, height = surface.get_size()
        scale = ui_scale((width, height))
        draw_text(surface, "How to play", (width // 2, int(36 * scale)), int(32 * scale), GOLD, centre=True)
        panel = pygame.Rect(int(width * 0.08), int(height * 0.14), int(width * 0.84), int(height * 0.52))
        draw_panel(surface, panel)
        text_rect = panel.inflate(-24, -24)
        draw_wrapped(surface, HOWTO, text_rect, int(18 * scale), PARCHMENT)
        for button in buttons:
            button.draw(surface, hover=button.hit(self.pointer.pos))

    def _draw_play(self, surface, buttons):
        width, height = surface.get_size()
        scale = ui_scale((width, height))
        portrait = is_portrait((width, height))
        draw_text(surface, self.rules["name"], (width // 2, int(22 * scale)), int(20 * scale), AMBER, centre=True)
        draw_text(surface, f"Round {self.round_index + 1} of 3", (int(16 * scale), int(18 * scale)),
                  int(16 * scale), MUTED)

        action_top = buttons[0].rect.top - int(28 * scale)
        if portrait:
            anvil_rect = pygame.Rect(int(width * 0.08), int(height * 0.12), int(width * 0.84), int(action_top - height * 0.16))
        else:
            anvil_rect = pygame.Rect(int(width * 0.06), int(height * 0.12), int(width * 0.88), int(action_top - height * 0.16))
        self._draw_smithy(surface, anvil_rect)

        if self.phase == "heat":
            self._draw_heat_bar(surface, anvil_rect)
            hint = "Hold Heat, or hold Space, to work the bellows"
        elif self.phase == "strike":
            self._draw_strike_bar(surface, anvil_rect)
            hint = f"Strike {self.strikes_done}/{self.rules['strikes']}  —  tap on the gold beat"
        else:
            self._draw_quench_bar(surface, anvil_rect)
            hint = "Tap Quench when the bar sits in the blue"
        draw_text(surface, hint, (width // 2, action_top + int(4 * scale)), int(16 * scale), PARCHMENT, centre=True)
        for button in buttons:
            button.draw(surface, hover=button.hit(self.pointer.pos) or (self.phase == "heat" and self.pointer.down))

    def _draw_smithy(self, surface, rect):
        pygame.draw.rect(surface, (48, 32, 24), rect, border_radius=12)
        pygame.draw.rect(surface, WOOD, rect, width=3, border_radius=12)
        # Floor boards.
        for i in range(6):
            y = rect.top + int(rect.height * (0.55 + i * 0.07))
            pygame.draw.line(surface, (40, 26, 18), (rect.left + 8, y), (rect.right - 8, y), 2)
        # Forge fire on the left.
        fire_x = rect.left + int(rect.width * 0.16)
        fire_y = rect.centery
        pygame.draw.rect(surface, (50, 40, 36), (fire_x - 36, fire_y - 10, 72, 50), border_radius=6)
        glow = 10 + int(8 * (0.5 + 0.5 * math.sin(ticks_ms() / 120.0)))
        pygame.draw.circle(surface, EMBER, (fire_x, fire_y + 8), glow)
        pygame.draw.circle(surface, AMBER, (fire_x, fire_y + 4), max(6, glow - 6))
        # Anvil.
        ax = rect.centerx
        ay = rect.centery + 20
        pygame.draw.polygon(surface, IRON, [
            (ax - 70, ay), (ax + 70, ay), (ax + 50, ay + 18), (ax - 50, ay + 18)
        ])
        pygame.draw.rect(surface, (80, 78, 74), (ax - 18, ay + 18, 36, 28))
        pygame.draw.rect(surface, (70, 68, 64), (ax - 40, ay + 44, 80, 12))
        # Blade, coloured by heat.
        heat = self.heat if self.phase == "heat" else (self.quench_temp if self.phase == "quench" else 0.7)
        colour = metal_colour(heat)
        blade = pygame.Rect(ax - 54, ay - 14, 108, 12)
        pygame.draw.rect(surface, colour, blade, border_radius=3)
        pygame.draw.polygon(surface, colour, [(ax + 54, ay - 14), (ax + 72, ay - 8), (ax + 54, ay - 2)])
        # Hammer.
        swing = 0.6 if self.hammer_swing > 0 else 0.0
        hx = ax + 30
        hy = ay - 70 + int(swing * 50)
        pygame.draw.line(surface, WOOD, (hx, hy + 36), (hx + 8, hy + 78), 6)
        pygame.draw.rect(surface, IRON, (hx - 16, hy, 40, 18), border_radius=3)
        if self.strike_flash > 0:
            pygame.draw.circle(surface, GOLD, (ax, ay - 8), 16)

    def _bar_rect(self, area):
        return pygame.Rect(area.left + 16, area.bottom - 36, area.width - 32, 18)

    def _draw_heat_bar(self, surface, area):
        bar = self._bar_rect(area)
        pygame.draw.rect(surface, BG_DEEP, bar, border_radius=6)
        low, high = self.rules["heat_band"]
        band = pygame.Rect(bar.left + int(bar.width * low), bar.top, int(bar.width * (high - low)), bar.height)
        pygame.draw.rect(surface, AMBER, band, border_radius=4)
        x = bar.left + int(bar.width * self.heat)
        pygame.draw.rect(surface, PARCHMENT, (x - 3, bar.top - 4, 6, bar.height + 8))
        held = min(1.0, self.in_band_time / self.rules["heat_needed"])
        draw_text(surface, f"Heat  {int(held * 100)}%", (bar.left, bar.top - 22), 16, PARCHMENT, shadow=False)

    def _draw_strike_bar(self, surface, area):
        bar = self._bar_rect(area)
        pygame.draw.rect(surface, BG_DEEP, bar, border_radius=6)
        window = self.rules["strike_window"]
        beat = pygame.Rect(
            bar.left + int(bar.width * (0.5 - window)),
            bar.top,
            int(bar.width * window * 2),
            bar.height,
        )
        pygame.draw.rect(surface, GOLD, beat, border_radius=4)
        x = bar.left + int(bar.width * self.strike_marker)
        pygame.draw.circle(surface, CRIMSON, (x, bar.centery), 10)

    def _draw_quench_bar(self, surface, area):
        bar = self._bar_rect(area)
        pygame.draw.rect(surface, BG_DEEP, bar, border_radius=6)
        low, high = self.rules["quench_band"]
        band = pygame.Rect(bar.left + int(bar.width * low), bar.top, int(bar.width * (high - low)), bar.height)
        pygame.draw.rect(surface, WATER, band, border_radius=4)
        x = bar.left + int(bar.width * self.quench_temp)
        pygame.draw.rect(surface, PARCHMENT, (x - 3, bar.top - 4, 6, bar.height + 8))
        draw_text(surface, "Cooling", (bar.left, bar.top - 22), 16, PARCHMENT, shadow=False)

    def _draw_round_result(self, surface, buttons):
        width, height = surface.get_size()
        scale = ui_scale((width, height))
        draw_text(surface, "Blade judged", (width // 2, int(height * 0.18)), int(32 * scale), GOLD, centre=True)
        draw_text(surface, self.round_quality, (width // 2, int(height * 0.30)), int(40 * scale), AMBER, centre=True)
        draw_text(surface, f"Score {self.round_score}", (width // 2, int(height * 0.40)), int(22 * scale), PARCHMENT, centre=True)
        strike_score = logic.score_strikes(self.strike_errors, self.rules["strike_window"])
        detail = f"Heat {self.heat_score}   Hammer {strike_score}   Quench {self.quench_score}"
        draw_text(surface, detail, (width // 2, int(height * 0.48)), int(16 * scale), MUTED, centre=True)
        for button in buttons:
            button.draw(surface, hover=button.hit(self.pointer.pos))

    def _draw_result(self, surface, buttons):
        width, height = surface.get_size()
        scale = ui_scale((width, height))
        quality, average = logic.overall_quality(self.round_scores)
        draw_text(surface, "The blade is finished", (width // 2, int(height * 0.16)), int(28 * scale), GOLD, centre=True)
        draw_text(surface, quality, (width // 2, int(height * 0.28)), int(42 * scale), AMBER, centre=True)
        draw_text(surface, f"Average score {average}", (width // 2, int(height * 0.38)), int(20 * scale), PARCHMENT, centre=True)
        rounds = "   ".join(f"R{i + 1} {score}" for i, score in enumerate(self.round_scores))
        draw_text(surface, rounds, (width // 2, int(height * 0.46)), int(16 * scale), MUTED, centre=True)
        for button in buttons:
            button.draw(surface, hover=button.hit(self.pointer.pos))


async def run_forge(screen=None, embedded=False):
    """Async loop for The Forge. `embedded` returns to the launcher on Back."""
    own_window = screen is None
    if own_window:
        prepare_pygame()
        screen = open_window()
    game = ForgeGame()
    clock = FrameClock()
    running = True
    while running:
        dt = clock.tick(60)
        size = screen.get_size()
        game.pointer.begin_frame()
        drain_browser_touches(game.pointer, size)
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
                if embedded:
                    pygame.event.post(event)
            elif event.type == pygame.VIDEORESIZE and own_window:
                screen = pygame.display.set_mode(event.size, pygame.RESIZABLE)
            else:
                handle_pointer_event(game.pointer, event, size)
                result = game.handle_event(event, size)
                if result == "back":
                    if embedded:
                        return "back"
                    running = False
        if game.pointer.released:
            game.heating = False
        game.update(dt)
        game.draw(screen)
        pygame.display.flip()
        await asyncio.sleep(0)
    if own_window:
        pygame.quit()
    return "quit"


def run():
    asyncio.run(run_forge())
