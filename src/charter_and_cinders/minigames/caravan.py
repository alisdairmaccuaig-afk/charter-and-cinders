"""Caravan Run: steer a trade wagon, dodge trouble, collect crates."""

from __future__ import annotations

import asyncio

import pygame

from charter_and_cinders.minigames.caravan_logic import (
    KIND_BANDIT,
    KIND_CRATE,
    KIND_POTHOLE,
    KIND_WOLF,
    CaravanGame,
    wagon_box,
)
from charter_and_cinders.minigames.common import (
    AMBER,
    BG,
    CRIMSON,
    CRIMSON_DARK,
    GOLD,
    GRASS,
    PARCHMENT,
    PARCHMENT_DIM,
    ROAD,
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
    open_window,
    play_named_sfx,
    prepare_pygame,
    stack_buttons,
    ui_scale,
)

HOWTO = (
    "Steer the wagon with A and D, the arrow keys, or the Left and Right "
    "buttons. Drag on the road to pull the wagon toward your finger. Dodge "
    "bandits, potholes and wolves. Collect goods crates for extra coin. "
    "The road grows faster. Three bumps and the run is over."
)


class CaravanScreen:
    def __init__(self):
        self.screen_name = "title"
        self.pointer = Pointer()
        self.game = CaravanGame()
        self.keys = {"left": False, "right": False}

    def start_run(self):
        self.game = CaravanGame()
        self.screen_name = "play"
        play_named_sfx("click")

    def handle_event(self, event, size):
        if event.type == pygame.KEYDOWN:
            if event.key in (pygame.K_ESCAPE, pygame.K_BACKSPACE):
                if self.screen_name == "title":
                    return "back"
                self.screen_name = "title"
                return None
            if event.key in (pygame.K_LEFT, pygame.K_a):
                self.keys["left"] = True
            if event.key in (pygame.K_RIGHT, pygame.K_d):
                self.keys["right"] = True
            if event.key in (pygame.K_RETURN, pygame.K_SPACE):
                if self.screen_name in ("title", "howto"):
                    self.start_run()
                elif self.screen_name == "result":
                    self.start_run()
        if event.type == pygame.KEYUP:
            if event.key in (pygame.K_LEFT, pygame.K_a):
                self.keys["left"] = False
            if event.key in (pygame.K_RIGHT, pygame.K_d):
                self.keys["right"] = False
        if self.pointer.consume_press():
            return self._click(size)
        return None

    def _click(self, size):
        for button in self._buttons(size):
            if button.hit(self.pointer.pos):
                play_named_sfx("click")
                if button.label in ("Play", "Play again", "Start"):
                    self.start_run()
                elif button.label == "How to play":
                    self.screen_name = "howto"
                elif button.label == "Back":
                    if self.screen_name == "title":
                        return "back"
                    self.screen_name = "title"
                return None
        return None

    def update(self, dt, size):
        if self.screen_name != "play":
            return
        road = self._road_rect(size)
        direction = 0
        if self.keys["left"]:
            direction -= 1
        if self.keys["right"]:
            direction += 1
        buttons = self._buttons(size)
        for button in buttons:
            if button.label == "Left" and button.hit(self.pointer.pos) and self.pointer.down:
                direction -= 1
            if button.label == "Right" and button.hit(self.pointer.pos) and self.pointer.down:
                direction += 1
        if direction:
            self.game.steer(direction, dt)
        elif self.pointer.down and road.collidepoint(self.pointer.pos):
            target = (self.pointer.pos[0] - road.left) / max(1, road.width)
            self.game.steer_towards(target, dt)
        before_lives = self.game.lives
        before_crates = self.game.crates
        self.game.update(dt)
        if self.game.crates > before_crates:
            play_named_sfx("click")
        if self.game.lives < before_lives:
            play_named_sfx("click")
        if not self.game.alive:
            self.screen_name = "result"

    def _road_rect(self, size):
        width, height = size
        scale = ui_scale(size)
        portrait = is_portrait(size)
        top = int(48 * scale)
        bottom_pad = int((120 if portrait else 92) * scale)
        if portrait:
            return pygame.Rect(int(width * 0.08), top, int(width * 0.84), height - top - bottom_pad)
        side = int(width * 0.16)
        return pygame.Rect(side, top, width - side * 2, height - top - bottom_pad)

    def _buttons(self, size):
        width, height = size
        scale = ui_scale(size)
        if self.screen_name == "title":
            return stack_buttons(size, ["Play", "How to play", "Back"])
        if self.screen_name == "howto":
            return stack_buttons(size, ["Start", "Back"], top_ratio=0.72)
        if self.screen_name == "result":
            return stack_buttons(size, ["Play again", "Back"], top_ratio=0.68)
        btn_h = max(56, int(64 * scale))
        btn_w = max(110, int(width * 0.28))
        y = height - btn_h - int(12 * scale)
        left = Button(pygame.Rect(int(12 * scale), y, btn_w, btn_h), "Left", fill=WOOD)
        right = Button(pygame.Rect(width - btn_w - int(12 * scale), y, btn_w, btn_h), "Right", fill=WOOD)
        return [left, right]

    def draw(self, surface):
        size = surface.get_size()
        buttons = self._buttons(size)
        if self.screen_name == "title":
            draw_title_card(surface, "CARAVAN RUN", "A road arcade for traders", buttons, self.pointer)
            return
        surface.fill(BG)
        if self.screen_name == "howto":
            width, height = size
            scale = ui_scale(size)
            draw_text(surface, "How to play", (width // 2, int(36 * scale)), int(32 * scale), GOLD, centre=True)
            panel = pygame.Rect(int(width * 0.08), int(height * 0.14), int(width * 0.84), int(height * 0.52))
            draw_panel(surface, panel)
            draw_wrapped(surface, HOWTO, panel.inflate(-24, -24), int(18 * scale), PARCHMENT)
            for button in buttons:
                button.draw(surface, hover=button.hit(self.pointer.pos))
            return
        if self.screen_name == "result":
            width, height = size
            scale = ui_scale(size)
            draw_text(surface, "The caravan stops", (width // 2, int(height * 0.16)), int(28 * scale), GOLD, centre=True)
            draw_text(surface, f"{self.game.coins} coins", (width // 2, int(height * 0.30)), int(40 * scale), AMBER, centre=True)
            detail = f"Crates {self.game.crates}    Time {int(self.game.elapsed)}s"
            draw_text(surface, detail, (width // 2, int(height * 0.40)), int(18 * scale), PARCHMENT, centre=True)
            for button in buttons:
                button.draw(surface, hover=button.hit(self.pointer.pos))
            return
        self._draw_play(surface, buttons)

    def _draw_play(self, surface, buttons):
        size = surface.get_size()
        width, height = size
        scale = ui_scale(size)
        road = self._road_rect(size)
        # Grass verges.
        surface.fill(GRASS)
        pygame.draw.rect(surface, ROAD, road)
        pygame.draw.rect(surface, PARCHMENT_DIM, road, width=3)
        # Lane dashes that scroll with time.
        dash_shift = int((self.game.elapsed * 180) % 40)
        for lane in (1, 2):
            x = road.left + int(road.width * lane / 3)
            y = road.top - 40 + dash_shift
            while y < road.bottom:
                pygame.draw.rect(surface, PARCHMENT_DIM, (x - 2, y, 4, 18))
                y += 40

        def to_screen(box):
            x, y, w, h = box
            return pygame.Rect(
                road.left + int(x * road.width),
                road.top + int(y * road.height),
                max(8, int(w * road.width)),
                max(8, int(h * road.height)),
            )

        # Keep road traffic inside the road so it cannot cover the buttons.
        previous_clip = surface.get_clip()
        surface.set_clip(road)
        for actor in self.game.actors:
            rect = to_screen(actor.box())
            self._draw_actor(surface, actor.kind, rect)

        wagon = to_screen(wagon_box(self.game.wagon_x))
        flash = self.game.invulnerable > 0 and int(self.game.elapsed * 12) % 2 == 0
        self._draw_wagon(surface, wagon, flash)
        surface.set_clip(previous_clip)

        draw_text(surface, f"Coins {self.game.coins}", (int(12 * scale), int(10 * scale)), int(20 * scale), GOLD)
        lives = f"Lives {self.game.lives}"
        lives_w = int(18 * scale) * len(lives) // 2 + int(24 * scale)
        draw_text(surface, lives, (width - lives_w, int(10 * scale)), int(20 * scale), PARCHMENT)

        for button in buttons:
            button.draw(surface, hover=button.hit(self.pointer.pos) and self.pointer.down)

    def _draw_wagon(self, surface, rect, flash):
        colour = PARCHMENT if flash else WOOD
        pygame.draw.rect(surface, colour, rect, border_radius=6)
        pygame.draw.rect(surface, AMBER, rect, width=2, border_radius=6)
        pygame.draw.circle(surface, BG, (rect.left + 8, rect.bottom - 4), 6)
        pygame.draw.circle(surface, BG, (rect.right - 8, rect.bottom - 4), 6)
        pygame.draw.rect(surface, CRIMSON_DARK, (rect.left + 10, rect.top + 6, rect.width - 20, 10))

    def _draw_actor(self, surface, kind, rect):
        if kind == KIND_CRATE:
            pygame.draw.rect(surface, PARCHMENT, rect, border_radius=4)
            pygame.draw.rect(surface, WOOD, rect, width=2, border_radius=4)
            pygame.draw.line(surface, WOOD, rect.topleft, rect.bottomright, 2)
        elif kind == KIND_POTHOLE:
            pygame.draw.ellipse(surface, (28, 20, 14), rect)
            pygame.draw.ellipse(surface, (70, 52, 34), rect, width=2)
            inner = rect.inflate(-rect.width // 3, -rect.height // 3)
            pygame.draw.ellipse(surface, (16, 12, 10), inner)
        elif kind == KIND_BANDIT:
            pygame.draw.rect(surface, CRIMSON, rect, border_radius=6)
            pygame.draw.circle(surface, PARCHMENT, (rect.centerx, rect.top + 8), 6)
            pygame.draw.rect(surface, CRIMSON_DARK, (rect.left + 4, rect.centery, rect.width - 8, 6))
        elif kind == KIND_WOLF:
            body = rect.inflate(-4, -rect.height // 4)
            pygame.draw.ellipse(surface, (118, 112, 104), body)
            head = pygame.Rect(rect.centerx - 8, rect.top, 18, 14)
            pygame.draw.ellipse(surface, (130, 124, 114), head)
            pygame.draw.polygon(surface, (90, 84, 76), [
                (head.left + 2, head.top + 6),
                (head.left + 5, head.top - 6),
                (head.left + 9, head.top + 6),
            ])
            pygame.draw.polygon(surface, (90, 84, 76), [
                (head.right - 9, head.top + 6),
                (head.right - 5, head.top - 6),
                (head.right - 2, head.top + 6),
            ])
            pygame.draw.circle(surface, BG, (head.centerx - 3, head.centery), 2)
            pygame.draw.circle(surface, BG, (head.centerx + 3, head.centery), 2)


async def run_caravan(screen=None, embedded=False):
    own_window = screen is None
    if own_window:
        prepare_pygame()
        screen = open_window()
    game = CaravanScreen()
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
        game.update(dt, size)
        game.draw(screen)
        pygame.display.flip()
        await asyncio.sleep(0)
    if own_window:
        pygame.quit()
    return "quit"


def run():
    asyncio.run(run_caravan())
