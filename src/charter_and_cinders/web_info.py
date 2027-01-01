"""Text for the browser info panel.

The panel shows the selected tile and, when one is nearby, the settlement:
name, tier, population and the largest population groups.
"""

from charter_and_cinders.population import RACE_BY_ID
from charter_and_cinders.region import region_of_world_tile, region_tile_info
from charter_and_cinders.settlements import TIER_BY_ID, settlement_at
from charter_and_cinders.world import WORLD_TILES_PER_REGION


def _food_line(settlement):
    """Food balance for the panel, including food traded with neighbours."""
    balance = settlement.food_balance
    word = "surplus" if balance >= 0 else "shortage"
    return f"Food: {balance:+,.0f} ({word})"


def _trade_line(settlement):
    """Imported and exported food, or None when this settlement traded nothing."""
    imported = float(getattr(settlement, "food_imported", 0.0) or 0.0)
    exported = float(getattr(settlement, "food_exported", 0.0) or 0.0)
    if not imported and not exported:
        return None
    return f"Trade: in {imported:,.0f}, out {exported:,.0f}"


def top_groups(settlement, count=None):
    """Races living in a settlement, largest first, as (name, population) pairs."""
    totals = {}
    for group in settlement.groups:
        name = RACE_BY_ID[group.race]["name"]
        totals[name] = totals.get(name, 0.0) + group.size
    ranked = sorted(totals.items(), key=lambda item: -item[1])
    if count is not None:
        ranked = ranked[:count]
    return [(name, int(round(size))) for name, size in ranked]


def world_settlement_tiles(settlements):
    """Map each settlement id to its world tile."""
    return {s.id: (s.x, s.y) for s in settlements}


def region_settlement_tiles(settlements, region):
    """Map each settlement in this region to the middle of its 10 x 10 block."""
    tiles = {}
    x0 = region.region_x * WORLD_TILES_PER_REGION
    y0 = region.region_y * WORLD_TILES_PER_REGION
    for settlement in settlements:
        if x0 <= settlement.x < x0 + WORLD_TILES_PER_REGION and y0 <= settlement.y < y0 + WORLD_TILES_PER_REGION:
            tiles[settlement.id] = (
                (settlement.x % WORLD_TILES_PER_REGION) * 10 + 5,
                (settlement.y % WORLD_TILES_PER_REGION) * 10 + 5,
            )
    return tiles


def settlement_for_world_tile(settlements, x, y, zoom, region=None, rx=0, ry=0):
    """Settlement on a world tile, or on the world tile under a region tile."""
    if zoom == "region" and region is not None:
        x = region.region_x * WORLD_TILES_PER_REGION + rx // 10
        y = region.region_y * WORLD_TILES_PER_REGION + ry // 10
    return settlement_at(settlements, x, y)


def wrap_text(text, max_width, measure):
    """Break a line so each piece fits in max_width.

    `measure` returns the drawn width of a string. A single long word stays
    on its own line rather than being cut in the middle.
    """
    text = "" if text is None else str(text)
    if not text:
        return [""]
    if measure(text) <= max_width:
        return [text]
    lines = []
    current = ""
    for word in text.split():
        trial = word if not current else current + " " + word
        if not current or measure(trial) <= max_width:
            current = trial
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines or [text]


def panel_lines(sim, zoom, tile_x, tile_y, region=None, settlement=None, groups_expanded=True):
    """Lines of text for the info panel.

    A selected settlement leads with its name, tier and population. Food and
    groups come next, and the tile notes sit below that.
    """
    world = sim.world
    if zoom == "region" and region is not None:
        info = region_tile_info(world, region, tile_x, tile_y)
        title = f"Region ({region.region_x}, {region.region_y})"
        world_x = region.region_x * WORLD_TILES_PER_REGION + tile_x // 10
        world_y = region.region_y * WORLD_TILES_PER_REGION + tile_y // 10
    else:
        info = world.tile_info(tile_x, tile_y)
        title = "World view"
        world_x, world_y = tile_x, tile_y

    if settlement is None:
        settlement = settlement_for_world_tile(
            sim.settlements, tile_x, tile_y, zoom, region, tile_x, tile_y
        )

    lines = []
    if settlement is not None:
        tier = TIER_BY_ID[settlement.tier]
        lines.extend([
            f"{tier['symbol']} {settlement.name}",
            f"{settlement.tier_name}",
            f"Population: {int(round(settlement.population)):,}",
            _food_line(settlement),
        ])
        trade = _trade_line(settlement)
        if trade:
            lines.append(trade)
        groups = top_groups(settlement)
        lines.append("Top groups:" if groups_expanded else f"Top groups: {len(groups)}")
        if groups_expanded:
            for name, size in groups:
                lines.append(f"  {name}: {size:,}")

    lines.extend([
        "Charter & Cinders",
        title,
        f"Seed: {world.seed}",
        f"Date: {sim.date_text}",
        f"Tile: {info['x']}, {info['y']}",
        f"Terrain: {info['terrain']}",
    ])
    if info.get("river"):
        lines.append("River runs through here")
    if info.get("continent"):
        lines.append(f"Continent: {info['continent']}")
        if info.get("kind"):
            kind = "Developed" if info["kind"] == "developed" else "Tribal"
            lines.append(f"Type: {kind}")
    else:
        lines.append("Continent: none (open sea)")

    if zoom == "world":
        region_x, region_y = region_of_world_tile(world_x, world_y)
        lines.append(f"Region here: ({region_x}, {region_y})")
    return lines
