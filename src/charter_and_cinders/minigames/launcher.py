"""Menu that lists the three Charter & Cinders minigames."""

from __future__ import annotations

import asyncio

import pygame

from charter_and_cinders.minigames.caravan import run_caravan
from charter_and_cinders.minigames.common import (
    Pointer,
    draw_title_card,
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


async def run_launcher():
    """Show the menu until the player quits. Each game returns here on Back."""
    prepare_pygame()
    screen = open_window((960, 640))
    pointer = Pointer()
    clock = pygame.time.Clock()
    running = True
    while running:
        clock.tick(60)
        size = screen.get_size()
        labels = [name for name, _run in GAMES] + ["Quit"]
        buttons = stack_buttons(size, labels, top_ratio=0.42)
        pointer.begin_frame()
        choice = None
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.VIDEORESIZE:
                screen = pygame.display.set_mode(event.size, pygame.RESIZABLE)
            elif event.type == pygame.KEYDOWN:
                if event.key in (pygame.K_ESCAPE, pygame.K_q):
                    running = False
                elif event.key == pygame.K_1:
                    choice = 0
                elif event.key == pygame.K_2:
                    choice = 1
                elif event.key == pygame.K_3:
                    choice = 2
            else:
                pointer.handle(event, size)
                if pointer.consume_press():
                    for i, button in enumerate(buttons):
                        if button.hit(pointer.pos):
                            choice = i
                            play_named_sfx("click")
        if choice is not None:
            if choice >= len(GAMES):
                running = False
            else:
                _name, runner = GAMES[choice]
                result = await runner(screen=screen, embedded=True)
                if result == "quit":
                    running = False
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
        await asyncio.sleep(0)
    pygame.quit()


def run():
    """Desktop entry point. pygbag can await run_launcher() later."""
    asyncio.run(run_launcher())
