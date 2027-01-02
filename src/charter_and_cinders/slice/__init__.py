"""First playable slice: one life, one local map, death and an heir.

Game rules live in this package and do not import tcod, so tests and a
later web build can run them without a window.
"""

from charter_and_cinders.slice.game import SliceGame, new_game

__all__ = ["SliceGame", "new_game"]
