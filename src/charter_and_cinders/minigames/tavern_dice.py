"""Tavern Dice: push your luck against the innkeeper of the Cinder Tankard."""

from __future__ import annotations

import asyncio

import pygame

from charter_and_cinders.minigames.common import (
    AMBER,
    BG,
    CRIMSON,
    GOLD,
    INK,
    MUTED,
    PARCHMENT,
    WOOD,
    WOOD_DARK,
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
from charter_and_cinders.minigames.dice_logic import (
    TARGET_SCORE,
    DiceGame,
    scoring_indices,
)

HOWTO = (
    "You and the innkeeper throw five dice. Ones score 100, fives score 50, "
    "and three of a kind score well. If a throw has no scoring dice, it is a "
    "farkle and the turn is lost. After a scoring throw, tap dice to keep "
    "them, then Throw again or Bank. First to 1000 wins the pot."
)

PIP_LAYOUT = {
    1: ((0.5, 0.5),),
    2: ((0.3, 0.3), (0.7, 0.7)),
    3: ((0.3, 0.3), (0.5, 0.5), (0.7, 0.7)),
    4: ((0.3, 0.3), (0.7, 0.3), (0.3, 0.7), (0.7, 0.7)),
    5: ((0.3, 0.3), (0.7, 0.3), (0.5, 0.5), (0.3, 0.7), (0.7, 0.7)),
    6: ((0.3, 0.28), (0.7, 0.28), (0.3, 0.5), (0.7, 0.5), (0.3, 0.72), (0.7, 0.72)),
}


class TavernDiceScreen:
    def __init__(self):
        self.screen_name = "title"
        self.pointer = Pointer()
        self.game = DiceGame()
        self.die_rects = []

    def start_match(self):
        self.game = DiceGame()
        self.game.start_turn()
        self.screen_name = "play"
        play_named_sfx("click")

    def handle_event(self, event, size):
        if event.type == pygame.KEYDOWN:
            if event.key in (pygame.K_ESCAPE, pygame.K_BACKSPACE):
                if self.screen_name == "title":
                    return "back"
                self.screen_name = "title"
                return None
            if event.key in (pygame.K_RETURN, pygame.K_SPACE):
                if self.screen_name in ("title", "howto"):
                    self.start_match()
                elif self.screen_name == "result":
                    self.start_match()
                elif self.screen_name == "play":
                    self._primary_action()
            if event.key == pygame.K_b and self.screen_name == "play":
                self.game.bank()
                self._after_action()
            if event.key in (pygame.K_1, pygame.K_2, pygame.K_3, pygame.K_4, pygame.K_5):
                self.game.toggle_keep(event.key - pygame.K_1)
        if self.pointer.consume_press():
            return self._click(size)
        return None

    def _primary_action(self):
        if self.game.phase == "ready":
            self.game.roll()
        elif self.game.phase == "rolled":
            if not self.game.chosen_indices():
                # Keep every scoring die if the player just hits Throw.
                for index in scoring_indices(self.game.dice):
                    if not self.game.kept_mask[index]:
                        self.game.toggle_keep(index)
            self.game.confirm_keep_and_roll()
        elif self.game.phase == "farkle":
            self.game.continue_after_farkle()
        self._after_action()

    def _after_action(self):
        play_named_sfx("click")
        if self.game.phase == "over":
            self.screen_name = "result"

    def _click(self, size):
        for button in self._buttons(size):
            if button.hit(self.pointer.pos):
                play_named_sfx("click")
                if button.label in ("Play", "Play again", "Start"):
                    self.start_match()
                elif button.label == "How to play":
                    self.screen_name = "howto"
                elif button.label == "Back":
                    if self.screen_name == "title":
                        return "back"
                    self.screen_name = "title"
                elif button.label == "Throw":
                    self._primary_action()
                elif button.label == "Bank":
                    self.game.bank()
                    self._after_action()
                elif button.label == "Continue":
                    self.game.continue_after_farkle()
                    self._after_action()
                return None
        if self.screen_name == "play":
            for i, rect in enumerate(self.die_rects):
                if rect.collidepoint(self.pointer.pos):
                    self.game.toggle_keep(i)
                    play_named_sfx("click")
                    break
        return None

    def update(self, dt):
        return

    def _buttons(self, size):
        width, height = size
        scale = ui_scale(size)
        if self.screen_name == "title":
            return stack_buttons(size, ["Play", "How to play", "Back"])
        if self.screen_name == "howto":
            return stack_buttons(size, ["Start", "Back"], top_ratio=0.72)
        if self.screen_name == "result":
            return stack_buttons(size, ["Play again", "Back"], top_ratio=0.68)
        btn_h = max(52, int(58 * scale))
        gap = int(10 * scale)
        y = height - btn_h - int(12 * scale)
        if self.game.phase == "farkle":
            btn_w = min(int(width * 0.7), int(320 * scale))
            return [Button(pygame.Rect((width - btn_w) // 2, y, btn_w, btn_h), "Continue")]
        btn_w = min(int((width - gap * 3) / 2), int(220 * scale))
        throw = Button(pygame.Rect(int(width * 0.06), y, btn_w, btn_h), "Throw", fill=CRIMSON)
        bank = Button(pygame.Rect(width - btn_w - int(width * 0.06), y, btn_w, btn_h), "Bank", fill=WOOD)
        bank.enabled = self.game.phase == "rolled" and self.game.turn == "player"
        throw.enabled = self.game.turn == "player" and self.game.phase in ("ready", "rolled")
        return [throw, bank]

    def draw(self, surface):
        size = surface.get_size()
        buttons = self._buttons(size)
        if self.screen_name == "title":
            draw_title_card(
                surface, "TAVERN DICE", "Push your luck at the Cinder Tankard", buttons, self.pointer
            )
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
            title = "You win the pot" if self.game.winner == "player" else "The innkeeper wins"
            draw_text(surface, title, (width // 2, int(height * 0.16)), int(28 * scale), GOLD, centre=True)
            score = f"You {self.game.player_total}   Innkeeper {self.game.inn_total}"
            draw_text(surface, score, (width // 2, int(height * 0.30)), int(22 * scale), AMBER, centre=True)
            draw_text(surface, self.game.flavour, (width // 2, int(height * 0.40)), int(16 * scale), PARCHMENT, centre=True)
            for button in buttons:
                button.draw(surface, hover=button.hit(self.pointer.pos))
            return
        self._draw_play(surface, buttons)

    def _draw_play(self, surface, buttons):
        width, height = surface.get_size()
        scale = ui_scale((width, height))
        portrait = is_portrait((width, height))
        # Wooden table.
        pygame.draw.rect(surface, WOOD_DARK, (0, 0, width, height))
        table = pygame.Rect(int(width * 0.04), int(height * 0.08), int(width * 0.92), int(height * 0.72))
        pygame.draw.rect(surface, WOOD, table, border_radius=16)

        draw_text(surface, f"You  {self.game.player_total}", (int(width * 0.08), int(height * 0.10)),
                  int(20 * scale), PARCHMENT)
        inn = f"Innkeeper  {self.game.inn_total}"
        draw_text(surface, inn, (int(width * 0.08), int(height * 0.15)), int(20 * scale), AMBER)
        draw_text(surface, f"Turn {self.game.turn_score}   Target {TARGET_SCORE}",
                  (int(width * 0.08), int(height * 0.20)), int(16 * scale), MUTED)
        turn = "Your turn" if self.game.turn == "player" else "Innkeeper's turn"
        draw_text(surface, turn, (int(width * 0.08), int(height * 0.25)), int(18 * scale), GOLD)

        self._draw_innkeeper(surface, width, height, scale, portrait)

        flavour_rect = pygame.Rect(int(width * 0.08), int(height * (0.32 if portrait else 0.30)),
                                   int(width * 0.70), int(height * 0.12))
        draw_wrapped(surface, self.game.flavour, flavour_rect, int(16 * scale), PARCHMENT)

        self.die_rects = self._dice_layout(width, height, scale, portrait)
        scoring = set(scoring_indices(self.game.dice)) if self.game.phase == "rolled" else set()
        if self.game.phase in ("rolled", "farkle"):
            for i, rect in enumerate(self.die_rects):
                value = self.game.dice[i] if i < len(self.game.dice) else 1
                kept = i < len(self.game.kept_mask) and self.game.kept_mask[i]
                self._draw_die(surface, rect, value, kept, i in scoring)
        elif self.game.phase == "ready":
            draw_text(surface, "The cup is ready.", (width // 2, int(height * 0.52)),
                      int(20 * scale), PARCHMENT, centre=True)

        for button in buttons:
            button.draw(surface, hover=button.hit(self.pointer.pos))

    def _dice_layout(self, width, height, scale, portrait):
        count = max(1, len(self.game.dice) if self.game.phase != "ready" else 5)
        size = int(min(width, height) * (0.14 if portrait else 0.12))
        size = max(44, min(size, 78))
        gap = int(10 * scale)
        total = count * size + (count - 1) * gap
        if total > width * 0.92:
            size = int((width * 0.92 - (count - 1) * gap) / count)
            total = count * size + (count - 1) * gap
        left = (width - total) // 2
        top = int(height * (0.50 if portrait else 0.48))
        return [pygame.Rect(left + i * (size + gap), top, size, size) for i in range(count)]

    def _draw_die(self, surface, rect, value, kept, scoring):
        fill = AMBER if kept else PARCHMENT
        pygame.draw.rect(surface, fill, rect, border_radius=8)
        border = CRIMSON if kept else (GOLD if scoring else INK)
        pygame.draw.rect(surface, border, rect, width=4 if kept else 3, border_radius=8)
        if kept:
            draw_text(surface, "kept", (rect.centerx, rect.bottom + 4), 12, AMBER, centre=True, shadow=False)
        for px, py in PIP_LAYOUT.get(value, PIP_LAYOUT[1]):
            pygame.draw.circle(
                surface, INK,
                (rect.left + int(px * rect.width), rect.top + int(py * rect.height)),
                max(3, rect.width // 12),
            )

    def _draw_innkeeper(self, surface, width, height, scale, portrait):
        cx = int(width * (0.82 if not portrait else 0.80))
        cy = int(height * (0.16 if not portrait else 0.14))
        pygame.draw.circle(surface, (210, 170, 130), (cx, cy), int(28 * scale))
        pygame.draw.circle(surface, INK, (cx - 8, cy - 4), 3)
        pygame.draw.circle(surface, INK, (cx + 8, cy - 4), 3)
        pygame.draw.arc(surface, CRIMSON, (cx - 12, cy - 2, 24, 18), 3.4, 6.0, 2)
        pygame.draw.rect(surface, CRIMSON, (cx - 22, cy + 22, 44, 18), border_radius=6)


async def run_tavern_dice(screen=None, embedded=False):
    own_window = screen is None
    if own_window:
        prepare_pygame()
        screen = open_window()
    game = TavernDiceScreen()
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
        game.update(dt)
        game.draw(screen)
        pygame.display.flip()
        await asyncio.sleep(0)
    if own_window:
        pygame.quit()
    return "quit"


def run():
    asyncio.run(run_tavern_dice())
