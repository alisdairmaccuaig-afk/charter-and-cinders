"""Settlement labels, tooltips, overlays and the pinned side panel.

This module only formats and draws. It does not change the simulation.
The viewer keeps the selection, paging and overlay state, then asks
these helpers to turn that state into text and console drawing.
"""

from charter_and_cinders.population import (
    PROFESSION_BY_ID,
    RACE_BY_ID,
    SOCIAL_CLASSES,
    make_character,
)
from charter_and_cinders.settlements import BUILDINGS, TIER_BY_ID, TIER_IDS
from charter_and_cinders.world import TERRAIN_TYPES

# Layout of the 96 x 54 window. Coordinates are zero-based.
WINDOW_COLUMNS = 96
WINDOW_ROWS = 54
MAP_LEFT = 0
MAP_TOP = 1
MAP_WIDTH = 58
MAP_HEIGHT = 46
DIVIDER_X = 58
PANEL_LEFT = 60
PANEL_WIDTH = 36
LOG_TOP = 48
LOG_ROWS = 5
FOOTER_ROW = 53

# The world view fits the whole map into the top of the viewport.
WORLD_VIEW_WIDTH = 58
WORLD_VIEW_HEIGHT = 36

TOOLTIP_WIDTH = 38
TOOLTIP_HEIGHT = 7
HOVER_DELAY_MS = 300
GROUPS_PER_PAGE = 6

SORT_MODES = ("size", "subrace", "profession", "social_class")
SORT_LABELS = {
    "size": "Size",
    "subrace": "Subrace",
    "profession": "Profession",
    "social_class": "Class",
}
OVERLAYS = ("terrain", "food", "population")
OVERLAY_LABELS = {
    "terrain": "Terrain",
    "food": "Food",
    "population": "Population",
}

# Colours used by the settlement UI. Terrain colours stay in terrain.json.
PANEL_BG = (12, 12, 18)
STATUS_BG = (18, 18, 28)
HEADING = (255, 214, 120)
TEXT = (220, 220, 220)
MUTED = (170, 170, 180)
DIVIDER = (70, 70, 88)
LABEL_BG = (20, 18, 16)
SELECTED_BG = (78, 52, 18)
TOOLTIP_BG = (10, 10, 16)
TOOLTIP_FG = (235, 235, 235)
SURPLUS_FG = (140, 204, 245)   # #8CCCF5
SHORTAGE_FG = (255, 165, 105)  # #FFA569
WARNING = (255, 180, 120)
TAB_ACTIVE = (255, 255, 255)
TAB_IDLE = (150, 150, 165)


def clip(text, width):
    """Cut text to `width` characters, ending with … if it was too long."""
    text = "" if text is None else str(text)
    if width <= 0:
        return ""
    if len(text) <= width:
        return text
    if width == 1:
        return "…"
    return text[: width - 1] + "…"


def round_count(value):
    """Round a population or food amount for display only."""
    return int(round(value))


def format_count(value):
    """Thousands separators, for example 9,828."""
    return f"{round_count(value):,}"


def compact_count(value, width):
    """Full count if it fits, otherwise a short k/M form."""
    full = format_count(value)
    if len(full) <= width:
        return full
    n = round_count(value)
    sign = "-" if n < 0 else ""
    n = abs(n)
    if n >= 1_000_000:
        short = f"{sign}{n / 1_000_000:.1f}M"
    elif n >= 1_000:
        short = f"{sign}{n / 1_000:.1f}k"
    else:
        short = f"{sign}{n}"
    return clip(short, width)


def population_overlay_count(value):
    """Count for the Population overlay: 168 or 9.8k."""
    n = round_count(value)
    if n < 1000:
        return str(n)
    return f"{n / 1000:.1f}k"


def food_mark(balance):
    """+, - or = so food is not shown by colour alone."""
    if balance > 0:
        return "+"
    if balance < 0:
        return "-"
    return "="


def food_flow_line(settlement):
    """Produced and eaten food, plus trade when the settlement bought or sold any.

    After the population rebalance, food_balance also counts imported and
    exported food, so the panel has to show those amounts as well.
    """
    produced = format_count(settlement.food_produced)
    eaten = format_count(settlement.food_eaten)
    imported = round_count(getattr(settlement, "food_imported", 0.0))
    exported = round_count(getattr(settlement, "food_exported", 0.0))
    if imported or exported:
        return clip(
            f"P {compact_count(settlement.food_produced, 6)}"
            f" In {compact_count(imported, 5)}"
            f" Out {compact_count(exported, 5)}"
            f" Eat {compact_count(settlement.food_eaten, 6)}",
            PANEL_WIDTH,
        )
    return f"Produced: {produced} | Eaten: {eaten}"


def food_balance_line(balance):
    """Panel line such as '! Shortage: -9,616 food / month'."""
    amount = format_count(abs(balance))
    signed = f"{round_count(balance):+,}" if round_count(balance) != 0 else "0"
    if balance > 0:
        return f"+ Food surplus: {amount} / month", SURPLUS_FG
    if balance < 0:
        return f"! Shortage: {signed} food / month", SHORTAGE_FG
    return "= Balanced: 0 food / month", TEXT


def profession_name(profession_id):
    """Display name for a profession id, or the id if it is unknown."""
    info = PROFESSION_BY_ID.get(profession_id)
    return info["name"] if info else str(profession_id).replace("_", " ").title()


def race_name(race_id):
    info = RACE_BY_ID.get(race_id)
    return info["name"] if info else str(race_id).title()


def building_names(settlement):
    """Building display names, or 'None' when the settlement has none."""
    names = []
    for building_id in settlement.buildings:
        info = BUILDINGS.get(building_id)
        names.append(info["name"] if info else building_id.capitalize())
    return ", ".join(names) if names else "None"


def group_key(group):
    """Stable identity for a group across monthly ticks."""
    return (group.race, group.subrace, group.profession, group.social_class)


def sort_groups(groups, mode="size"):
    """Return groups in the chosen order, with a stable tie-breaker."""
    if mode == "subrace":
        return sorted(groups, key=lambda g: (g.subrace, -g.size, g.profession, g.social_class))
    if mode == "profession":
        return sorted(
            groups,
            key=lambda g: (profession_name(g.profession), -g.size, g.subrace, g.social_class),
        )
    if mode == "social_class":
        order = {name: i for i, name in enumerate(SOCIAL_CLASSES)}
        return sorted(
            groups,
            key=lambda g: (order.get(g.social_class, 99), -g.size, g.subrace, g.profession),
        )
    # Default: largest groups first.
    return sorted(groups, key=lambda g: (-g.size, g.subrace, g.profession, g.social_class))


def page_count(group_count, per_page=GROUPS_PER_PAGE):
    """How many pages are needed. Empty lists still have one page."""
    if group_count <= 0:
        return 1
    return (group_count + per_page - 1) // per_page


def clamp_page(page, group_count, per_page=GROUPS_PER_PAGE):
    last = page_count(group_count, per_page) - 1
    return max(0, min(int(page), last))


def page_for_index(index, per_page=GROUPS_PER_PAGE):
    return max(0, int(index) // per_page)


def restore_group_index(groups, previous_key, previous_index):
    """Keep the same group after a tick, or the nearest remaining one."""
    if not groups:
        return 0
    if previous_key is not None:
        for i, group in enumerate(groups):
            if group_key(group) == previous_key:
                return i
    return max(0, min(int(previous_index), len(groups) - 1))


def class_shares(settlement):
    """Percentage of people in each social class. Zero population gives zeros."""
    totals = {name: 0.0 for name in SOCIAL_CLASSES}
    for group in settlement.groups:
        if group.social_class in totals:
            totals[group.social_class] += group.size
    total = settlement.population
    if total <= 0:
        return {name: 0 for name in SOCIAL_CLASSES}
    return {name: int(round(100.0 * totals[name] / total)) for name in SOCIAL_CLASSES}


def tooltip_lines(settlement):
    """Short hover text for a settlement. Full names are kept here."""
    tier = TIER_BY_ID[settlement.tier]
    food_line, _colour = food_balance_line(settlement.food_balance)
    # The tooltip uses the same surplus/shortage wording as the panel.
    return [
        f"{tier['symbol']} {settlement.name} - {settlement.tier_name}",
        f"Population: {format_count(settlement.population)}",
        food_line,
        f"Happiness: {settlement.happiness:.0f}/100",
        "Click or Space: select",
    ]


def overlay_label(settlement, overlay, show_name=True):
    """Map label for the current overlay. The tier glyph is drawn separately."""
    name = settlement.name if show_name else ""
    if overlay == "food":
        # The mark sits straight after the glyph: ∙+ Whiterwick
        mark = food_mark(settlement.food_balance)
        return f"{mark} {name}".rstrip() if name else mark
    if overlay == "population":
        count = population_overlay_count(settlement.population)
        return f" {name} {count}" if name else f" {count}"
    return f" {name}" if name else ""


def overlay_label_colour(settlement, overlay):
    if overlay == "food":
        if settlement.food_balance > 0:
            return SURPLUS_FG
        if settlement.food_balance < 0:
            return SHORTAGE_FG
    return TEXT


def next_overlay(current):
    index = OVERLAYS.index(current) if current in OVERLAYS else 0
    return OVERLAYS[(index + 1) % len(OVERLAYS)]


def next_sort(current):
    index = SORT_MODES.index(current) if current in SORT_MODES else 0
    return SORT_MODES[(index + 1) % len(SORT_MODES)]


def wrap_text(text, width):
    """Wrap at spaces so log lines are not cut in the middle of a word."""
    words = str(text).split()
    if not words:
        return [""]
    lines = []
    current = words[0]
    for word in words[1:]:
        if len(current) + 1 + len(word) <= width:
            current += " " + word
        else:
            lines.append(clip(current, width))
            current = word
    lines.append(clip(current, width))
    return lines


def print_clipped(console, x, y, text, width, fg=TEXT, bg=None):
    """Print one panel row, never wider than `width`."""
    if bg is None:
        console.print(x, y, clip(text, width), fg=fg)
    else:
        console.print(x, y, clip(text, width), fg=fg, bg=bg)


def draw_hline(console, x, y, width, char="─", fg=DIVIDER, bg=PANEL_BG):
    console.print(x, y, char * width, fg=fg, bg=bg)


def settlement_by_id(settlements, settlement_id):
    if settlement_id is None:
        return None
    for settlement in settlements:
        if settlement.id == settlement_id:
            return settlement
    return None


def region_settlements(settlements, region_x, region_y):
    """Settlements in one region, ordered by name then id."""
    found = [
        s for s in settlements
        if region_x * 10 <= s.x < region_x * 10 + 10
        and region_y * 10 <= s.y < region_y * 10 + 10
    ]
    return sorted(found, key=lambda s: (s.name, s.id))


def settlement_region_pos(settlement):
    """Centre of the settlement's 10 x 10 block in region tiles."""
    return (settlement.x % 10) * 10 + 5, (settlement.y % 10) * 10 + 5


def draw_status_bar(console, viewer):
    """Row 0: zoom breadcrumb, place, overlay and date."""
    console.draw_rect(0, 0, WINDOW_COLUMNS, 1, ord(" "), bg=STATUS_BG)
    zoom = viewer.zoom
    parts = []
    for key, name in (("local", "1 Local"), ("region", "2 Region"), ("world", "3 World")):
        label = name.upper() if zoom == key else name
        if zoom == key:
            label = f"[{label}]"
        parts.append(label)
    left = " ".join(parts)
    if zoom == "world":
        place = f"Tile {viewer.wx}, {viewer.wy}"
    elif zoom == "region" and viewer.region is not None:
        place = f"Region {viewer.region.region_x}, {viewer.region.region_y}"
    else:
        place = f"Tile {viewer.rx}, {viewer.ry}"
    overlay = OVERLAY_LABELS.get(viewer.overlay, "Terrain")
    right = f"Overlay: {overlay} | {viewer.sim.date_text}"
    console.print(1, 0, clip(left + " | " + place, 62), fg=TEXT, bg=STATUS_BG)
    console.print(WINDOW_COLUMNS - len(right) - 1, 0, right, fg=HEADING, bg=STATUS_BG)


def draw_frame_chrome(console):
    """Divider, log/legend split and the reserved bottom rows."""
    console.draw_rect(DIVIDER_X, 0, 1, LOG_TOP, ord("│"), fg=DIVIDER, bg=PANEL_BG)
    console.draw_rect(DIVIDER_X + 1, 0, WINDOW_COLUMNS - DIVIDER_X - 1, LOG_TOP, ord(" "), bg=PANEL_BG)
    console.draw_rect(0, 47, WINDOW_COLUMNS, 1, ord("─"), fg=DIVIDER, bg=PANEL_BG)
    console.ch[47, DIVIDER_X] = ord("┴")
    console.draw_rect(0, LOG_TOP, WINDOW_COLUMNS, LOG_ROWS, ord(" "), bg=PANEL_BG)
    console.draw_rect(DIVIDER_X, LOG_TOP, 1, LOG_ROWS, ord("│"), fg=DIVIDER, bg=PANEL_BG)
    console.draw_rect(0, FOOTER_ROW, WINDOW_COLUMNS, 1, ord(" "), bg=STATUS_BG)


def draw_message_log(console, viewer):
    """Rows 48-52, left of the divider."""
    console.print(1, LOG_TOP, "MESSAGE LOG  [L]", fg=HEADING, bg=PANEL_BG)
    width = DIVIDER_X - 2
    wrapped = []
    for entry in viewer.log:
        wrapped.extend(wrap_text(entry, width))
    shown = wrapped[-(LOG_ROWS - 1):]
    for i, line in enumerate(shown):
        colour = WARNING if line.startswith("!") else TEXT
        console.print(1, LOG_TOP + 1 + i, clip(line, width), fg=colour, bg=PANEL_BG)


def compact_legend_lines(overlay):
    """Short legend for the bottom-right area, changing with the overlay."""
    hamlet = TIER_BY_ID["hamlet"]
    village = TIER_BY_ID["village"]
    town = TIER_BY_ID["town"]
    city = TIER_BY_ID["city"]
    capital = TIER_BY_ID["capital"]
    lines = [
        f"LEGEND: {OVERLAY_LABELS.get(overlay, 'Terrain').upper()}  [F2]",
        f"{hamlet['symbol']} Hamlet   {village['symbol']} Village   {town['symbol']} Town",
        f"{city['symbol']} City     {capital['symbol']} Capital",
        "> Selected settlement",
        "V Next overlay   F2 Full legend",
    ]
    if overlay == "food":
        lines[3] = "+ Surplus  - Shortage  = Balanced"
    elif overlay == "population":
        lines[3] = "Counts under 1,000, else 9.8k"
    return lines


def draw_compact_legend(console, viewer):
    left = PANEL_LEFT
    for i, line in enumerate(compact_legend_lines(viewer.overlay)[:LOG_ROWS]):
        colour = HEADING if i == 0 else TEXT
        console.print(left, LOG_TOP + i, clip(line, PANEL_WIDTH), fg=colour, bg=PANEL_BG)


def full_legend_entries():
    """Every terrain, river, settlement tier, cursor and selection marker."""
    entries = []
    for terrain in TERRAIN_TYPES:
        name = terrain["name"]
        if not terrain["passable"]:
            name = f"{name} (Blocked)"
        entries.append((terrain["symbol"], name, tuple(terrain["colour"])))
    entries.append(("~", "River", (90, 170, 255)))
    for tier_id in TIER_IDS:
        tier = TIER_BY_ID[tier_id]
        entries.append((tier["symbol"], tier["name"], tuple(tier["colour"])))
    entries.append(("X", "Cursor", (255, 60, 60)))
    entries.append((">", "Selected settlement", HEADING))
    return entries


def draw_full_legend(console, viewer):
    """F2 legend, drawn over the map. Names are kept in full."""
    entries = full_legend_entries()
    width = 56
    height = 28
    left = MAP_LEFT + 1
    top = MAP_TOP + 2
    console.draw_frame(left, top, width, height, fg=HEADING, bg=TOOLTIP_BG)
    console.print(left + 2, top, " FULL LEGEND  [F2] ", fg=HEADING, bg=TOOLTIP_BG)
    col_width = 26
    for i, (symbol, name, colour) in enumerate(entries):
        col = 0 if i < 13 else 1
        row = i if i < 13 else i - 13
        x = left + 2 + col * col_width
        y = top + 2 + row
        console.print(x, y, symbol, fg=colour, bg=TOOLTIP_BG)
        # Two columns of 26 leave 23 characters for the name. Long blocked
        # names wrap onto the next row of that column when needed.
        label = name
        if len(label) > col_width - 3:
            label = name.replace(" (Blocked)", "")
            console.print(x + 2, y, clip(label, col_width - 3), fg=TEXT, bg=TOOLTIP_BG)
        else:
            console.print(x + 2, y, label, fg=TEXT, bg=TOOLTIP_BG)
    console.print(left + 2, top + height - 2, "F2 or Esc closes this legend.", fg=MUTED, bg=TOOLTIP_BG)


def draw_help(console):
    lines = [
        "HELP  [F1]",
        "",
        "Arrows/WASD     move the cursor",
        "Shift+move      jump about 10 cells",
        "Enter or Z      zoom in",
        "X or Esc        zoom out",
        "1 / 2 / 3       local / region / world",
        "Space or click  select a settlement",
        "[ and ]         previous / next place",
        "N               show or hide names",
        "V               next overlay",
        "P               play a life",
        "O               Settlement / Tile tab",
        "Tab             map or panel focus",
        "G               change group sorting",
        "PgUp / PgDn     group pages",
        "T / Shift+T     one month / one year",
        "K               tiles or text map",
        "F2              full legend",
        "F3              minigames",
        "F11             fullscreen",
        "M               mute or unmute sound",
        "R               new world (asks first)",
        "Q               quit (asks first)",
        "Esc             close panels or zoom out",
        "",
        "Life: arrows move, G gather, bump fight",
        "Enter village, F flee, H family, Esc back",
        "",
        "F1 or Esc closes this help.",
    ]
    width = 50
    height = len(lines) + 2
    left = MAP_LEFT + 6
    top = MAP_TOP + 3
    console.draw_frame(left, top, width, height, fg=HEADING, bg=TOOLTIP_BG)
    for i, line in enumerate(lines):
        colour = HEADING if i == 0 else TEXT
        console.print(left + 2, top + 1 + i, clip(line, width - 4), fg=colour, bg=TOOLTIP_BG)


def draw_confirm(console, title, body):
    width = 44
    height = 7
    left = MAP_LEFT + 7
    top = MAP_TOP + 16
    console.draw_frame(left, top, width, height, fg=HEADING, bg=TOOLTIP_BG)
    console.print(left + 2, top + 1, clip(title, width - 4), fg=HEADING, bg=TOOLTIP_BG)
    console.print(left + 2, top + 3, clip(body, width - 4), fg=TEXT, bg=TOOLTIP_BG)
    console.print(left + 2, top + 5, "Enter: yes     Esc: cancel", fg=MUTED, bg=TOOLTIP_BG)


def tooltip_origin(pointer_x, pointer_y, width, height):
    """Place the tooltip two cells right and one below, then keep it on the map."""
    x = pointer_x + 2
    y = pointer_y + 1
    if x + width > MAP_LEFT + MAP_WIDTH:
        x = pointer_x - width
    if y + height > MAP_TOP + MAP_HEIGHT:
        y = pointer_y - height
    x = max(MAP_LEFT, min(x, MAP_LEFT + MAP_WIDTH - width))
    y = max(MAP_TOP, min(y, MAP_TOP + MAP_HEIGHT - height))
    return x, y


def draw_tooltip(console, settlement, pointer_x, pointer_y):
    lines = tooltip_lines(settlement)
    width = min(TOOLTIP_WIDTH, MAP_WIDTH)
    height = min(TOOLTIP_HEIGHT, MAP_HEIGHT)
    left, top = tooltip_origin(pointer_x, pointer_y, width, height)
    console.draw_frame(left, top, width, height, fg=HEADING, bg=TOOLTIP_BG)
    for i, line in enumerate(lines[: height - 2]):
        colour = TOOLTIP_FG
        if line.startswith("!"):
            colour = SHORTAGE_FG
        elif line.startswith("+"):
            colour = SURPLUS_FG
        console.print(left + 1, top + 1 + i, clip(line, width - 2), fg=colour, bg=TOOLTIP_BG)
    return left, top, width, height


def _group_row_texts(group, selected, width):
    """Two panel rows for one population group."""
    marker = ">" if selected else " "
    size_text = compact_count(group.size, 7)
    title = f"{marker} {group.subrace} - {profession_name(group.profession)}"
    room = width - len(size_text) - 1
    first = f"{clip(title, room):<{room}} {size_text}"
    klass = group.social_class.capitalize()
    second = f"  {klass:<9} Happy {group.happiness:.0f}  Health {group.health:.0f}"
    return clip(first, width), clip(second, width)


def draw_settlement_panel(console, viewer, settlement):
    """Pinned settlement details in columns 60-95, rows 1-46."""
    left = PANEL_LEFT
    width = PANEL_WIDTH
    bg = PANEL_BG

    tab = viewer.panel_tab
    settle_tab = "[Settlement]" if tab == "settlement" else " Settlement "
    tile_tab = "[Tile]" if tab == "tile" else " Tile "
    console.print(left, 1, settle_tab, fg=TAB_ACTIVE if tab == "settlement" else TAB_IDLE, bg=bg)
    console.print(left + 14, 1, tile_tab, fg=TAB_ACTIVE if tab == "tile" else TAB_IDLE, bg=bg)

    if tab == "tile" or settlement is None:
        _draw_tile_tab(console, viewer, settlement)
        return

    tier = TIER_BY_ID[settlement.tier]
    continent = viewer.world.continents[settlement.continent]["name"]
    console.print(left, 2, tier["symbol"], fg=tuple(tier["colour"]), bg=tuple(tier.get("background", LABEL_BG)))
    print_clipped(console, left + 2, 2, settlement.name, width - 2, fg=(255, 255, 255), bg=bg)
    print_clipped(console, left, 3, f"{settlement.tier_name} in {continent}", width, fg=HEADING, bg=bg)
    print_clipped(console, left, 4, f"Population: {format_count(settlement.population)}", width, fg=TEXT, bg=bg)
    print_clipped(console, left, 5, f"Buildings: {building_names(settlement)}", width, fg=TEXT, bg=bg)
    print_clipped(console, left, 6, food_flow_line(settlement), width, fg=TEXT, bg=bg)
    food_line, food_colour = food_balance_line(settlement.food_balance)
    print_clipped(console, left, 7, food_line, width, fg=food_colour, bg=bg)
    print_clipped(console, left, 8, f"Happiness: {settlement.happiness:.0f}/100", width, fg=TEXT, bg=bg)
    draw_hline(console, left, 9, width)

    groups = viewer.visible_groups(settlement)
    print_clipped(console, left, 10, f"POPULATION GROUPS ({len(groups)})", width, fg=HEADING, bg=bg)
    sort_label = SORT_LABELS.get(viewer.group_sort, "Size")
    print_clipped(console, left, 11, f"G Sort: {sort_label}       Tab Focus panel", width, fg=MUTED, bg=bg)

    page = clamp_page(viewer.group_page, len(groups))
    start = page * GROUPS_PER_PAGE
    shown = groups[start:start + GROUPS_PER_PAGE]
    row = 12
    for i, group in enumerate(shown):
        selected = (start + i) == viewer.group_index
        first, second = _group_row_texts(group, selected, width)
        colour = HEADING if selected else TEXT
        print_clipped(console, left, row, first, width, fg=colour, bg=bg)
        print_clipped(console, left, row + 1, second, width, fg=MUTED, bg=bg)
        row += 2
    # Keep the pager on row 24 even when a page has fewer than six groups.
    if groups:
        first_n = start + 1
        last_n = start + len(shown)
        pager = f"Groups {first_n}-{last_n} of {len(groups)}    PgUp/PgDn"
    else:
        pager = "No population groups"
    print_clipped(console, left, 24, pager, width, fg=MUTED, bg=bg)
    draw_hline(console, left, 25, width)

    highlighted = groups[viewer.group_index] if groups else None
    print_clipped(console, left, 26, "SELECTED GROUP", width, fg=HEADING, bg=bg)
    if highlighted is None:
        print_clipped(console, left, 27, "None", width, fg=MUTED, bg=bg)
    else:
        race = race_name(highlighted.race)
        print_clipped(console, left, 27, f"{highlighted.subrace} ({race})", width, fg=TEXT, bg=bg)
        print_clipped(
            console, left, 28,
            f"{profession_name(highlighted.profession)} - {highlighted.social_class.capitalize()}",
            width, fg=TEXT, bg=bg,
        )
        share = 0
        if settlement.population > 0:
            share = int(round(100.0 * highlighted.size / settlement.population))
        print_clipped(
            console, left, 29,
            f"People: {format_count(highlighted.size)} ({share}%)",
            width, fg=TEXT, bg=bg,
        )
        print_clipped(
            console, left, 30,
            f"Wealth: {highlighted.wealth:.0f}   Happiness: {highlighted.happiness:.0f}",
            width, fg=TEXT, bg=bg,
        )
        print_clipped(
            console, left, 31,
            f"Health: {highlighted.health:.0f}   Faith: {highlighted.faith}",
            width, fg=TEXT, bg=bg,
        )
    draw_hline(console, left, 32, width)

    print_clipped(console, left, 33, "SAMPLE RESIDENT", width, fg=HEADING, bg=bg)
    if highlighted is not None:
        person = make_character(highlighted, viewer.world.seed, settlement.id, settlement.name)
        print_clipped(console, left, 34, f"{person.name}, {person.age}, {person.subrace}", width, fg=TEXT, bg=bg)
        print_clipped(
            console, left, 35,
            f"{person.profession}, {person.social_class}",
            width, fg=TEXT, bg=bg,
        )
        print_clipped(console, left, 36, ", ".join(person.traits), width, fg=MUTED, bg=bg)
    draw_hline(console, left, 37, width)

    shares = class_shares(settlement)
    print_clipped(console, left, 38, "SOCIAL CLASSES", width, fg=HEADING, bg=bg)
    print_clipped(
        console, left, 39,
        f"Slave {shares['slave']}%       Peasant {shares['peasant']}%",
        width, fg=TEXT, bg=bg,
    )
    print_clipped(
        console, left, 40,
        f"Burgher {shares['burgher']}%     Noble {shares['noble']}%",
        width, fg=TEXT, bg=bg,
    )
    draw_hline(console, left, 41, width)
    _draw_cursor_footer(console, viewer)


def _draw_tile_tab(console, viewer, settlement):
    left = PANEL_LEFT
    width = PANEL_WIDTH
    bg = PANEL_BG
    info = viewer.current_tile_info()
    print_clipped(console, left, 2, "TILE", width, fg=HEADING, bg=bg)
    print_clipped(console, left, 3, f"Tile: {info['x']}, {info['y']}", width, fg=TEXT, bg=bg)
    print_clipped(console, left, 4, f"Terrain: {info['terrain']}", width, fg=TEXT, bg=bg)
    river = "yes" if info.get("river") else "no"
    print_clipped(console, left, 5, f"River: {river}", width, fg=TEXT, bg=bg)
    if info.get("continent"):
        print_clipped(console, left, 6, f"Continent: {info['continent']}", width, fg=TEXT, bg=bg)
        kind = info.get("kind") or ""
        print_clipped(console, left, 7, f"Type: {kind}", width, fg=TEXT, bg=bg)
    else:
        print_clipped(console, left, 6, "Continent: none (open sea)", width, fg=MUTED, bg=bg)
    passable = "yes" if info.get("passable") else "no (Blocked)"
    print_clipped(console, left, 8, f"Passable: {passable}", width, fg=TEXT, bg=bg)
    if info.get("passable"):
        print_clipped(console, left, 9, f"Move cost: {info['movement_cost']}", width, fg=TEXT, bg=bg)
    if settlement is None:
        print_clipped(console, left, 11, "Select a settlement or press [ or ]", width, fg=HEADING, bg=bg)
    else:
        print_clipped(console, left, 11, f"Pinned: {settlement.name}", width, fg=HEADING, bg=bg)
        print_clipped(console, left, 12, "P returns to the Settlement tab", width, fg=MUTED, bg=bg)

    if viewer.zoom == "world":
        _draw_world_summary(console, viewer, start_row=14)
    _draw_cursor_footer(console, viewer)


def _draw_world_summary(console, viewer, start_row):
    left = PANEL_LEFT
    width = PANEL_WIDTH
    bg = PANEL_BG
    counts = {tier_id: 0 for tier_id in TIER_IDS}
    for settlement in viewer.sim.settlements:
        counts[settlement.tier] = counts.get(settlement.tier, 0) + 1
    row = start_row
    print_clipped(console, left, row, "SETTLEMENTS", width, fg=HEADING, bg=bg)
    row += 1
    print_clipped(console, left, row, f"Total: {len(viewer.sim.settlements)}", width, fg=TEXT, bg=bg)
    row += 1
    for tier_id in TIER_IDS:
        tier = TIER_BY_ID[tier_id]
        console.print(left, row, tier["symbol"], fg=tuple(tier["colour"]), bg=bg)
        print_clipped(console, left + 2, row, f"{tier['name']:<10} {counts[tier_id]:>4}", width - 2, fg=TEXT, bg=bg)
        row += 1
    row += 1
    print_clipped(console, left, row, "CONTINENTS", width, fg=HEADING, bg=bg)
    row += 1
    for continent in viewer.world.continents:
        kind = continent["kind"]
        print_clipped(console, left, row, f"{continent['name']:<16} {kind}", width, fg=TEXT, bg=bg)
        row += 1
        if row >= 41:
            break
    print_clipped(console, left, 40, f"Seed: {viewer.world.seed}", width, fg=MUTED, bg=bg)


def _draw_cursor_footer(console, viewer):
    left = PANEL_LEFT
    width = PANEL_WIDTH
    bg = PANEL_BG
    info = viewer.current_tile_info()
    if viewer.zoom == "region":
        coords = f"{viewer.rx}, {viewer.ry}"
    elif viewer.zoom == "world":
        coords = f"{viewer.wx}, {viewer.wy}"
    else:
        coords = f"{viewer.rx}, {viewer.ry}"
    print_clipped(console, left, 42, f"Cursor: {info['terrain']}, {coords}", width, fg=TEXT, bg=bg)
    if info.get("passable"):
        move = f"Passable | Move cost {info['movement_cost']}"
    else:
        move = "Blocked"
    print_clipped(console, left, 43, move, width, fg=MUTED, bg=bg)
    print_clipped(console, left, 44, "[ / ] Previous / next settlement", width, fg=MUTED, bg=bg)
    print_clipped(console, left, 45, "Z Zoom in to cursor", width, fg=MUTED, bg=bg)
    print_clipped(console, left, 46, "J Fast travel (later)", width, fg=MUTED, bg=bg)


def draw_footer(console, viewer):
    if viewer.zoom == "local":
        hints = "WASD Move  X Region  V Overlay  F1 Help  F3 Games  M Mute  Esc Back"
    else:
        hints = "WASD Move  Z/X Zoom  P Play a life  F1 Help  F3 Games  M Mute  Esc Back"
    console.print(1, FOOTER_ROW, clip(hints, WINDOW_COLUMNS - 2), fg=TEXT, bg=STATUS_BG)


def draw_side_panel(console, viewer):
    settlement = settlement_by_id(viewer.sim.settlements, viewer.selected_settlement_id)
    draw_settlement_panel(console, viewer, settlement)
