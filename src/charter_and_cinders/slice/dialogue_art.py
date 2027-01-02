"""Load dialogue backdrops and portraits, with a safe fallback.

The mapping is a simple table so a later painting can replace a file
without changing the scene code. Missing art never crashes the game.
"""

from pathlib import Path

from PIL import Image, ImageDraw

from charter_and_cinders.web_assets import find_asset

# Art director mapping: each NPC has one backdrop. Spouse uses the cottage
# both for courtship and after marriage.
BACKDROP_FOR_NPC = {
    "reeve": "town_square",
    "tavern_keeper": "tavern",
    "smith": "forge",
    "spouse": "cottage_interior",
    "guild_agent": "guildhall",
    "druid": "grove",
}

PORTRAIT_FOR_NPC = {
    "reeve": "reeve",
    "tavern_keeper": "tavern_keeper",
    "smith": "smith",
    "guild_agent": "guild_agent",
    "druid": "druid",
}

# Dark interiors still need a readable portrait and text box.
DARK_BACKDROPS = ("forge", "guildhall", "throne_room")

BACKDROP_SIZE = (1920, 1080)
PORTRAIT_SIZE = (880, 900)
DARK_PLATE = (20, 18, 16, 255)

_CACHE = {}


def backdrop_key(npc, kind=None):
    """Backdrop name for this speaker. Marriage uses the cottage."""
    if kind == "marriage":
        return "cottage_interior"
    return BACKDROP_FOR_NPC.get(npc, "town_square")


def portrait_key(npc, spouse_gender="female"):
    """Portrait file stem for this speaker."""
    if npc == "spouse":
        return "spouse_m" if spouse_gender == "male" else "spouse_f"
    return PORTRAIT_FOR_NPC.get(npc)


def find_dialogue_asset(kind, name):
    """Find assets/images/dialogue/<kind>/<name> with a png or jpg suffix."""
    for suffix in (".jpg", ".jpeg", ".png", ".webp"):
        found = find_asset(("assets", "images", "dialogue", kind, name + suffix))
        if found is not None:
            return found
    return None


def load_backdrop(npc, kind=None):
    """Painted backdrop, or a solid dark plate if the file is missing."""
    key = backdrop_key(npc, kind)
    cache_key = ("backdrop", key)
    if cache_key in _CACHE:
        return _CACHE[cache_key], key
    path = find_dialogue_asset("backdrops", key)
    image = _open_image(path, BACKDROP_SIZE, mode="RGB")
    if image is None:
        image = Image.new("RGB", BACKDROP_SIZE, (18, 16, 14))
    elif image.size != BACKDROP_SIZE:
        image = image.resize(BACKDROP_SIZE, Image.Resampling.LANCZOS)
    _remember(cache_key, image, limit=2)
    return image, key


def load_portrait(npc, spouse_gender="female"):
    """Transparent close-up, or a silhouette if the file is missing."""
    key = portrait_key(npc, spouse_gender)
    cache_key = ("portrait", key)
    if cache_key in _CACHE:
        return _CACHE[cache_key]
    path = find_dialogue_asset("portraits", key) if key else None
    image = _open_image(path, PORTRAIT_SIZE, mode="RGBA")
    if image is None:
        image = silhouette_portrait()
    elif image.size != PORTRAIT_SIZE:
        image = image.resize(PORTRAIT_SIZE, Image.Resampling.LANCZOS)
    _remember(cache_key, image, limit=3)
    return image


def silhouette_portrait():
    """A simple bust so a missing portrait never leaves a blank crash."""
    image = Image.new("RGBA", PORTRAIT_SIZE, (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.ellipse((250, 70, 630, 470), fill=(48, 42, 38, 230))
    draw.polygon(
        [(180, 900), (220, 520), (440, 470), (660, 520), (700, 900)],
        fill=(40, 36, 32, 230),
    )
    return image


def clear_art_cache():
    """Drop cached pictures, used by tests that hide an asset."""
    _CACHE.clear()


def _open_image(path, size, mode):
    if path is None:
        return None
    try:
        image = Image.open(path)
        image = image.convert(mode)
        return image
    except (OSError, ValueError):
        return None


def _remember(key, image, limit):
    _CACHE[key] = image
    # Keep the cache small: one backdrop and a couple of portraits.
    if len(_CACHE) > 8:
        oldest = next(iter(_CACHE))
        if oldest != key:
            _CACHE.pop(oldest, None)


def asset_root():
    """Repository assets folder, or None when running from a frozen build."""
    here = Path(__file__).resolve()
    root = here.parents[3] / "assets" / "images" / "dialogue"
    if root.is_dir():
        return root
    return None
