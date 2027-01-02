"""Load the slice tunables and the Story Writer's text.

slice.json holds every number the slice uses. slice_story.json holds
names, traits, obituaries, death causes and fallback deeds.
"""

from charter_and_cinders.settlements import load_json

_SLICE = None
_STORY = None


def slice_config():
    """Return the slice tunables, loading them once."""
    global _SLICE
    if _SLICE is None:
        _SLICE = load_json("slice.json")
    return _SLICE


def slice_story():
    """Return names, traits, obituaries and other story text."""
    global _STORY
    if _STORY is None:
        _STORY = load_json("slice_story.json")
    return _STORY


def trait_by_name(name):
    """Story entry for one trait, or None."""
    for trait in slice_story()["traits"]:
        if trait["name"] == name:
            return trait
    return None


def trait_rules(name):
    """Numeric effects for one trait, from slice.json."""
    return slice_config()["traits"].get(name, {})
