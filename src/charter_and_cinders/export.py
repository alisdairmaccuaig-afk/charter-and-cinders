"""Save pictures of the world and a region as PNG files (no window needed).

Used by:  python main.py --export --seed 42
"""

import os

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from charter_and_cinders.region import generate_region, region_grid_size
from charter_and_cinders.world import TERRAIN_INDEX, TERRAIN_TYPES

RIVER_COLOUR = (58, 134, 214)
SHALLOW_COLOUR = (52, 104, 168)
BACKGROUND = (24, 28, 38)
TEXT = (235, 235, 230)
MUTED = (170, 175, 185)

FONT_PATHS = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
]
BOLD_PATHS = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
]


def load_font(size, bold=False):
    """Find a font on this computer, or fall back to Pillow's default."""
    for path in (BOLD_PATHS if bold else FONT_PATHS):
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def colour_grid(terrain, river, ocean_near_land=None):
    """Turn terrain numbers into an RGB image array."""
    colours = np.array([t["colour"] for t in TERRAIN_TYPES], dtype=np.uint8)
    img = colours[terrain].copy()
    if ocean_near_land is not None:
        img[ocean_near_land] = SHALLOW_COLOUR
    img[river] = RIVER_COLOUR
    return img


def _ocean_near_land(terrain, reach=2):
    from charter_and_cinders.world import dilate
    ocean = terrain == TERRAIN_INDEX["ocean"]
    near = ~ocean
    for _ in range(reach):
        near = dilate(near)
    return ocean & near


def _draw_legend(draw, x, y, world, title_font, font, small_font):
    """Draw the terrain key and the continent list. Returns the y position at the end."""
    draw.text((x, y), "Terrain", font=title_font, fill=TEXT)
    y += 34
    for t in TERRAIN_TYPES:
        draw.rectangle((x, y, x + 26, y + 18), fill=tuple(t["colour"]), outline=(0, 0, 0))
        label = t["name"]
        if not t["passable"] and t["id"] != "ocean":
            label += " (impassable)"
        draw.text((x + 36, y - 1), label, font=font, fill=TEXT)
        y += 25
    draw.rectangle((x, y, x + 26, y + 18), fill=RIVER_COLOUR, outline=(0, 0, 0))
    draw.text((x + 36, y - 1), "River", font=font, fill=TEXT)
    y += 40

    draw.text((x, y), "Continents", font=title_font, fill=TEXT)
    y += 34
    for c in world.continents:
        kind = "Developed" if c["kind"] == "developed" else "Tribal"
        colour = (255, 214, 120) if c["kind"] == "developed" else (190, 220, 255)
        draw.text((x, y), f"{c['id'] + 1}. {c['name']}", font=font, fill=colour)
        draw.text((x + 170, y), kind, font=font, fill=colour)
        y += 25
    y += 10
    draw.text((x, y), "Gold labels = developed", font=small_font, fill=MUTED)
    y += 20
    draw.text((x, y), "Blue labels = tribal", font=small_font, fill=MUTED)
    return y + 20


def _label_continents(draw, world, scale, offset, font):
    """Write each continent's name near its middle."""
    for c in world.continents:
        ys, xs = np.nonzero(world.continent == c["id"])
        if len(xs) == 0:
            continue
        # Use the median so the label sits inside the landmass.
        cx = offset[0] + (np.median(xs) + 0.5) * scale
        cy = offset[1] + (np.median(ys) + 0.5) * scale
        text = f"{c['name']}"
        box = draw.textbbox((0, 0), text, font=font)
        tw, th = box[2] - box[0], box[3] - box[1]
        x = cx - tw / 2
        y = cy - th / 2
        developed = c["kind"] == "developed"
        fill = (255, 226, 140) if developed else (225, 240, 255)
        # Dark outline so the name can be read on any terrain.
        for dx in (-2, -1, 0, 1, 2):
            for dy in (-2, -1, 0, 1, 2):
                if dx or dy:
                    draw.text((x + dx, y + dy), text, font=font, fill=(20, 20, 25))
        draw.text((x, y), text, font=font, fill=fill)


def render_world_image(world, scale=3):
    """A picture of the whole world map with a legend."""
    grid = colour_grid(world.terrain, world.river, _ocean_near_land(world.terrain))
    map_img = Image.fromarray(grid).resize((world.width * scale, world.height * scale), Image.NEAREST)

    margin = 20
    header = 70
    legend_w = 330
    width = margin * 3 + map_img.width + legend_w
    height = header + map_img.height + margin
    canvas = Image.new("RGB", (width, height), BACKGROUND)
    canvas.paste(map_img, (margin, header))
    draw = ImageDraw.Draw(canvas)

    title_font = load_font(30, bold=True)
    head_font = load_font(22, bold=True)
    font = load_font(17)
    small = load_font(14)
    label_font = load_font(20, bold=True)

    draw.text((margin, 16), "Charter & Cinders - World Map", font=title_font, fill=TEXT)
    draw.text((margin + 560, 28), f"Seed {world.seed}   |   {world.width} x {world.height} tiles   |   7 continents",
              font=font, fill=MUTED)
    draw.rectangle((margin - 2, header - 2, margin + map_img.width + 1, header + map_img.height + 1),
                   outline=(90, 95, 110), width=2)
    _label_continents(draw, world, scale, (margin, header), label_font)
    _draw_legend(draw, margin * 2 + map_img.width, header, world, head_font, font, small)
    return canvas


def pick_sample_region(world):
    """Choose a region on land that has lots of different terrain (and a river if possible)."""
    columns, rows = region_grid_size(world)
    best = None
    for ry in range(rows):
        for rx in range(columns):
            region = generate_region(world, rx, ry)
            land = region.terrain != TERRAIN_INDEX["ocean"]
            land_fraction = land.mean()
            if not (0.5 <= land_fraction <= 0.95):
                continue
            ids, counts = np.unique(region.terrain[land], return_counts=True)
            variety = int((counts >= 60).sum())
            score = variety * 10 + (3 if region.river.any() else 0) + (2 if (region.terrain == TERRAIN_INDEX["farmland"]).any() else 0)
            if best is None or score > best[0]:
                best = (score, rx, ry)
    if best is None:
        return columns // 2, rows // 2
    return best[1], best[2]


def render_region_image(world, region, scale=7):
    """A picture of one 100 x 100 region, with the matching world-map area beside it."""
    grid = colour_grid(region.terrain, region.river, _ocean_near_land(region.terrain, reach=1))
    h, w = region.terrain.shape
    map_img = Image.fromarray(grid).resize((w * scale, h * scale), Image.NEAREST)

    # The same area on the world map, enlarged, for comparison.
    x0 = region.region_x * 10
    y0 = region.region_y * 10
    world_crop = colour_grid(world.terrain[y0:y0 + 10, x0:x0 + 10], world.river[y0:y0 + 10, x0:x0 + 10])
    inset_scale = 20
    inset = Image.fromarray(world_crop).resize((world_crop.shape[1] * inset_scale, world_crop.shape[0] * inset_scale), Image.NEAREST)

    margin = 20
    header = 70
    side_w = 330
    width = margin * 3 + map_img.width + side_w
    height = header + max(map_img.height, inset.height + 420) + margin
    canvas = Image.new("RGB", (width, height), BACKGROUND)
    canvas.paste(map_img, (margin, header))
    draw = ImageDraw.Draw(canvas)

    title_font = load_font(30, bold=True)
    head_font = load_font(22, bold=True)
    font = load_font(17)

    draw.text((margin, 16), "Charter & Cinders - Region View", font=title_font, fill=TEXT)
    draw.text((margin + 560, 28),
              f"Seed {world.seed}   |   Region ({region.region_x}, {region.region_y})   |   {w} x {h} region tiles",
              font=font, fill=MUTED)
    draw.rectangle((margin - 2, header - 2, margin + map_img.width + 1, header + map_img.height + 1),
                   outline=(90, 95, 110), width=2)

    sx = margin * 2 + map_img.width
    draw.text((sx, header), "Same area on the world map", font=font, fill=TEXT)
    canvas.paste(inset, (sx, header + 28))
    draw.rectangle((sx - 1, header + 27, sx + inset.width, header + 28 + inset.height), outline=(90, 95, 110))

    # Legend: only the terrains that appear in this region.
    y = header + 28 + inset.height + 24
    draw.text((sx, y), "Terrain in this region", font=head_font, fill=TEXT)
    y += 34
    present = list(np.unique(region.terrain))
    for i in present:
        t = TERRAIN_TYPES[i]
        draw.rectangle((sx, y, sx + 26, y + 18), fill=tuple(t["colour"]), outline=(0, 0, 0))
        draw.text((sx + 36, y - 1), t["name"], font=font, fill=TEXT)
        y += 25
    if region.river.any():
        draw.rectangle((sx, y, sx + 26, y + 18), fill=RIVER_COLOUR, outline=(0, 0, 0))
        draw.text((sx + 36, y - 1), "River", font=font, fill=TEXT)
        y += 25
    y += 16
    names = sorted({world.continents[c]["name"] + (" (developed)" if world.continents[c]["kind"] == "developed" else " (tribal)")
                    for c in np.unique(region.continent[region.continent >= 0])})
    for name in names:
        draw.text((sx, y), name, font=font, fill=(255, 226, 140) if "developed" in name else (225, 240, 255))
        y += 24
    return canvas


def export_images(world, folder="output-images", region_xy=None):
    """Save world_<seed>.png and region_<seed>_<rx>_<ry>.png. Returns their paths."""
    os.makedirs(folder, exist_ok=True)
    world_path = os.path.join(folder, f"world_{world.seed}.png")
    render_world_image(world).save(world_path)

    if region_xy is None:
        region_xy = pick_sample_region(world)
    region = generate_region(world, *region_xy)
    region_path = os.path.join(folder, f"region_{world.seed}_{region.region_x}_{region.region_y}.png")
    render_region_image(world, region).save(region_path)
    return world_path, region_path


# ---------------------------------------------------------------------------
# Step 2: settlements
# ---------------------------------------------------------------------------

def _settlement_marker(draw, cx, cy, tier, radius):
    """Draw one settlement on a PNG map, using its tier's colour."""
    colour = tuple(tier["colour"])
    box = (cx - radius, cy - radius, cx + radius, cy + radius)
    if tier["id"] == "capital":
        draw.ellipse(box, fill=colour, outline=tuple(tier.get("background", (0, 0, 0))), width=2)
    elif tier["id"] == "city":
        draw.ellipse(box, fill=colour, outline=(40, 30, 10))
    elif tier["id"] == "town":
        draw.rectangle(box, fill=colour, outline=(30, 30, 30))
    elif tier["id"] == "village":
        draw.ellipse(box, fill=colour, outline=(30, 30, 30))
    else:
        draw.ellipse(box, fill=colour)


def _draw_tier_legend(draw, x, y, settlements, head_font, font):
    from charter_and_cinders.settlements import TIERS
    draw.text((x, y), "Settlements", font=head_font, fill=TEXT)
    y += 34
    for tier in TIERS:
        _settlement_marker(draw, x + 13, y + 9, tier, 8 if tier["id"] in ("city", "capital") else 6)
        count = sum(1 for s in settlements if s.tier == tier["id"])
        draw.text((x + 36, y - 1), f"{tier['name']} ({count})", font=font, fill=TEXT)
        y += 25
    return y + 10


def render_world_settlements_image(sim, scale=3):
    """The world map with every settlement drawn on it, plus a legend of tiers."""
    from charter_and_cinders.settlements import TIER_BY_ID
    world = sim.world
    canvas = render_world_image(world, scale)
    # Make room under the map for the settlement legend.
    taller = Image.new("RGB", (canvas.width, canvas.height + 150), BACKGROUND)
    taller.paste(canvas, (0, 0))
    canvas = taller
    draw = ImageDraw.Draw(canvas)
    margin, header = 20, 70
    # Retitle.
    draw.rectangle((margin, 10, margin + 540, 60), fill=BACKGROUND)
    draw.text((margin, 16), "Charter & Cinders - Settlements", font=load_font(30, bold=True), fill=TEXT)

    order = {"hamlet": 0, "village": 1, "town": 2, "city": 3, "capital": 4}
    radius = {"hamlet": 2, "village": 3, "town": 4, "city": 5, "capital": 7}
    for s in sorted(sim.settlements, key=lambda s: order[s.tier]):
        cx = margin + (s.x + 0.5) * scale
        cy = header + (s.y + 0.5) * scale
        _settlement_marker(draw, cx, cy, TIER_BY_ID[s.tier], radius[s.tier])

    # Add the tier legend under the continent list.
    legend_x = margin * 2 + world.width * scale
    y = header
    # Find the bottom of the existing legend by measuring: terrain list + continents.
    from charter_and_cinders.world import TERRAIN_TYPES
    y += 34 + 25 * (len(TERRAIN_TYPES) + 1) + 40 + 34 + 25 * len(world.continents) + 10 + 40
    _draw_tier_legend(draw, legend_x, y, sim.settlements, load_font(22, bold=True), load_font(17))
    return canvas


def render_region_settlements_image(sim, region, scale=7):
    """A region picture with its settlements drawn and named."""
    from charter_and_cinders.settlements import TIER_BY_ID
    world = sim.world
    canvas = render_region_image(world, region, scale)
    # Make room under the picture for the settlement legend.
    taller = Image.new("RGB", (canvas.width, canvas.height + 190), BACKGROUND)
    taller.paste(canvas, (0, 0))
    canvas = taller
    draw = ImageDraw.Draw(canvas)
    margin, header = 20, 70
    font = load_font(15, bold=True)
    x0 = region.region_x * 10
    y0 = region.region_y * 10
    here = []
    for s in sim.settlements:
        if x0 <= s.x < x0 + 10 and y0 <= s.y < y0 + 10:
            here.append(s)
            rx = (s.x - x0) * 10 + 5
            ry = (s.y - y0) * 10 + 5
            cx = margin + (rx + 0.5) * scale
            cy = header + (ry + 0.5) * scale
            tier = TIER_BY_ID[s.tier]
            radius = {"hamlet": 5, "village": 7, "town": 9, "city": 11, "capital": 13}[s.tier]
            _settlement_marker(draw, cx, cy, tier, radius)
            label = f"{s.name} ({s.tier_name})"
            tx, ty = cx + radius + 4, cy - 9
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    draw.text((tx + dx, ty + dy), label, font=font, fill=(15, 15, 20))
            draw.text((tx, ty), label, font=font, fill=(255, 255, 255))

    # Tier legend in the side area, below the region legend.
    sx = margin * 2 + region.terrain.shape[1] * scale
    _draw_tier_legend(draw, sx, canvas.height - 190, here, load_font(22, bold=True), load_font(17))
    return canvas


def pick_town_region(sim):
    """Find a region that contains a town or city (prefer a capital or city)."""
    best = None
    rank = {"capital": 3, "city": 2, "town": 1}
    for s in sim.settlements:
        if s.tier in rank:
            score = (rank[s.tier], s.population)
            if best is None or score > best[0]:
                best = (score, s)
    if best is None:
        return pick_sample_region(sim.world)
    s = best[1]
    return s.x // 10, s.y // 10


def settlement_summary(sim):
    """A text summary of settlements and population."""
    from charter_and_cinders.population import RACE_BY_ID
    from charter_and_cinders.settlements import TIER_IDS
    from charter_and_cinders.simulation import (
        biggest_settlements,
        population_by_race,
        tier_counts,
    )
    lines = []
    lines.append(f"Charter & Cinders - settlements, seed {sim.seed}, {sim.date_text}")
    lines.append(f"Settlements: {len(sim.settlements)}   Total population: {int(round(sum(s.population for s in sim.settlements))):,}")
    lines.append("")
    header = f"{'Continent':<16} {'Type':<10} " + " ".join(f"{t[:7]:>7}" for t in TIER_IDS) + f" {'Total':>6} {'People':>9}"
    lines.append(header)
    counts = tier_counts(sim)
    for c in sim.world.continents:
        row = counts[c["id"]]
        people = sum(s.population for s in sim.settlements if s.continent == c["id"])
        lines.append(f"{c['name']:<16} {c['kind']:<10} " + " ".join(f"{row[t]:>7}" for t in TIER_IDS)
                     + f" {sum(row.values()):>6} {int(round(people)):>9,}")
    lines.append("")
    lines.append("Population by race:")
    for race, size in sorted(population_by_race(sim).items(), key=lambda kv: -kv[1]):
        lines.append(f"  {RACE_BY_ID[race]['name']:<10} {int(round(size)):>9,}")
    lines.append("")
    lines.append("Biggest settlements:")
    for s in biggest_settlements(sim, 8):
        c = sim.world.continents[s.continent]
        lines.append(f"  {s.name:<18} {s.tier_name:<8} {c['name']:<14} {int(round(s.population)):>7,}")
    return "\n".join(lines)


def export_settlements(sim, folder="output-images", region_xy=None):
    """Save world_settlements_<seed>.png, a region picture with settlements, and a text summary."""
    from charter_and_cinders.region import generate_region
    os.makedirs(folder, exist_ok=True)
    seed = sim.seed
    world_path = os.path.join(folder, f"world_settlements_{seed}.png")
    render_world_settlements_image(sim).save(world_path)

    if region_xy is None:
        region_xy = pick_town_region(sim)
    region = generate_region(sim.world, *region_xy)
    region_path = os.path.join(folder, f"region_settlements_{seed}_{region.region_x}_{region.region_y}.png")
    render_region_settlements_image(sim, region).save(region_path)

    text_path = os.path.join(folder, f"settlements_{seed}.txt")
    with open(text_path, "w", encoding="utf-8") as f:
        f.write(settlement_summary(sim) + "\n")
    return world_path, region_path, text_path
