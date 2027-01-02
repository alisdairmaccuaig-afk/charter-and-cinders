"""Save desktop and phone pictures of the dialogue scene.

Run from the repository root:
  python tools/render_dialogue_screenshots.py
"""

import os
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_RENDER_DRIVER", "software")

import pygame

from charter_and_cinders.slice.dialogue import DialogueController
from charter_and_cinders.slice.dialogue_ui import compose_dialogue_image
from charter_and_cinders.slice.dialogue_web import draw_phone_dialogue
from charter_and_cinders.slice.viewer import SliceViewer

OUT = Path(__file__).resolve().parent.parent / "docs" / "screenshots" / "dialogue"


def _ready_viewer():
    viewer = SliceViewer(seed=42)
    viewer.house_name = "Ashford"
    viewer.start_new()
    game = viewer.game
    game.player["name"] = "Aldric"
    game.player["x"] = game.local_map["home_x"]
    game.player["y"] = game.local_map["home_y"]
    game.screen = "settlement"
    viewer.screen = "settlement"
    game.settlement_visited = True
    return viewer


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    viewer = _ready_viewer()
    dialogue = DialogueController(viewer.game)
    dialogue.open_talk("reeve", first=True)
    image = compose_dialogue_image(dialogue.snapshot())
    path = OUT / "desktop_dialogue.png"
    image.save(path)
    print(f"Saved {path} ({image.size[0]} x {image.size[1]})")

    viewer.game.player["coin"] = 18
    viewer.game.player["reputation"] = 6
    viewer.game.court_candidates = [{
        "name": "Agnes",
        "gender": "female",
        "trait": "Strong",
        "age": 18,
    }]
    dialogue.open_marriage(0)
    confirm = compose_dialogue_image(dialogue.snapshot())
    path = OUT / "desktop_marriage.png"
    confirm.save(path)
    print(f"Saved {path} ({confirm.size[0]} x {confirm.size[1]})")

    pygame.init()
    pygame.font.init()
    phone = pygame.Surface((390, 844))
    dialogue.open_talk("reeve", first=True)
    draw_phone_dialogue(phone, dialogue.snapshot(), insets=(47, 0, 34, 0))
    path = OUT / "phone_dialogue.png"
    pygame.image.save(phone, str(path))
    print(f"Saved {path} (390 x 844)")

    dialogue.open_marriage(0)
    draw_phone_dialogue(phone, dialogue.snapshot(), insets=(47, 0, 34, 0))
    path = OUT / "phone_marriage.png"
    pygame.image.save(phone, str(path))
    print(f"Saved {path} (390 x 844)")
    pygame.quit()


if __name__ == "__main__":
    main()
