"""Menu that lists the three Charter & Cinders minigames."""

from __future__ import annotations

import asyncio
import os

import pygame

from charter_and_cinders.minigames.caravan import run_caravan
from charter_and_cinders.minigames.common import (
    FrameClock,
    Pointer,
    drain_browser_touches,
    draw_title_card,
    handle_pointer_event,
    open_window,
    play_named_sfx,
    prepare_pygame,
    stack_buttons,
)
from charter_and_cinders.minigames.forge import run_forge
from charter_and_cinders.minigames.tavern_dice import run_tavern_dice

GAMES = (
    ("The Forge", run_forge),
    ("Caravan Run", run_caravan),
    ("Tavern Dice", run_tavern_dice),
)


async def run_launcher(screen=None, embedded=False):
    """Show the menu until the player leaves. Each game returns here on Back.

    `embedded` keeps the current window and returns to the caller, which the
    desktop viewer and the browser title screen both need.
    """
    own_window = screen is None
    if own_window:
        prepare_pygame()
        screen = open_window((960, 640))
    pointer = Pointer()
    clock = FrameClock()
    running = True
    leave = "quit"
    smoke_frames = _smoke_frame_limit()
    frames = 0
    if smoke_frames is not None:
        _draw_smoke_frames(screen)
    while running:
        clock.tick(60)
        size = screen.get_size()
        leave_label = "Back" if embedded else "Quit"
        labels = [name for name, _run in GAMES] + [leave_label]
        buttons = stack_buttons(size, labels, top_ratio=0.42)
        pointer.begin_frame()
        drain_browser_touches(pointer, size)
        choice = None
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
                leave = "quit"
                if embedded:
                    pygame.event.post(event)
            elif event.type == pygame.VIDEORESIZE and own_window:
                screen = pygame.display.set_mode(event.size, pygame.RESIZABLE)
            elif event.type == pygame.KEYDOWN:
                if event.key in (pygame.K_ESCAPE, pygame.K_q):
                    running = False
                    leave = "back" if embedded else "quit"
                elif event.key == pygame.K_1:
                    choice = 0
                elif event.key == pygame.K_2:
                    choice = 1
                elif event.key == pygame.K_3:
                    choice = 2
            else:
                handle_pointer_event(pointer, event, size)
        if pointer.consume_press():
            for i, button in enumerate(buttons):
                if button.hit(pointer.pos):
                    choice = i
                    play_named_sfx("click")
        if choice is not None:
            if choice >= len(GAMES):
                running = False
                leave = "back" if embedded else "quit"
            else:
                _name, runner = GAMES[choice]
                result = await runner(screen=screen, embedded=True)
                if result == "quit":
                    running = False
                    leave = "quit"
                pointer = Pointer()
        if running:
            draw_title_card(
                screen,
                "MINIGAMES",
                "Three small games from the road and the forge",
                buttons,
                pointer,
            )
            pygame.display.flip()
            frames += 1
            if smoke_frames is not None and frames >= smoke_frames:
                running = False
                leave = "quit"
        await asyncio.sleep(0)
    if own_window:
        pygame.quit()
    return leave


def _smoke_frame_limit():
    """Optional frame cap for headless smoke tests. Unused in normal play."""
    raw = os.environ.get("CHARTER_SMOKE_FRAMES")
    if not raw:
        return None
    try:
        return max(1, int(raw))
    except ValueError:
        return 1


def _draw_smoke_frames(screen):
    """Draw one frame of each minigame so a frozen build can prove they load."""
    from charter_and_cinders.minigames.caravan import CaravanScreen
    from charter_and_cinders.minigames.forge import ForgeGame
    from charter_and_cinders.minigames.tavern_dice import TavernDiceScreen

    ForgeGame().draw(screen)
    CaravanScreen().draw(screen)
    TavernDiceScreen().draw(screen)
    pygame.display.flip()


def run():
    """Desktop entry point. pygbag can await run_launcher() later."""
    asyncio.run(run_launcher())
