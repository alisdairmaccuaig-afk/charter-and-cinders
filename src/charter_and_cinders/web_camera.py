"""Camera and touch maths for the browser map.

These helpers do not import pygame, so they can be tested without a window.
The browser viewer uses them to pan, zoom, and turn a tap into a map tile.
"""

# A fingertip is about 44-48 CSS pixels. Settlement badges and buttons use this.
MIN_TOUCH_CSS_PX = 48

# How far a finger may move before a tap becomes a drag, in CSS pixels.
TAP_SLOP_CSS_PX = 12


def clamp(value, low, high):
    """Keep a number between low and high."""
    return max(low, min(high, value))


def css_to_framebuffer(css_px, framebuffer_size, css_size):
    """Convert a CSS pixel length into the pygame framebuffer.

    On a phone the canvas is often stretched, so 48 CSS pixels may be more
    or fewer than 48 pixels on the pygame surface.
    """
    if css_size <= 0:
        return float(css_px)
    return float(css_px) * float(framebuffer_size) / float(css_size)


def touch_target_px(framebuffer_size, css_size, minimum_css=MIN_TOUCH_CSS_PX):
    """Smallest on-screen size, in framebuffer pixels, for a fingertip."""
    return max(float(minimum_css), css_to_framebuffer(minimum_css, framebuffer_size, css_size))


def map_pixel_size(map_width, map_height, tile_size):
    """Width and height of the whole map in pixels."""
    return map_width * tile_size, map_height * tile_size


def clamp_camera(cam_x, cam_y, view_w, view_h, map_w, map_h, tile_size):
    """Keep the camera over the map. If the map is smaller than the view, centre it."""
    pixel_w, pixel_h = map_pixel_size(map_w, map_h, tile_size)
    if pixel_w <= view_w:
        cam_x = (pixel_w - view_w) / 2.0
    else:
        cam_x = clamp(cam_x, 0, pixel_w - view_w)
    if pixel_h <= view_h:
        cam_y = (pixel_h - view_h) / 2.0
    else:
        cam_y = clamp(cam_y, 0, pixel_h - view_h)
    return cam_x, cam_y


def pan_camera(cam_x, cam_y, drag_dx, drag_dy, view_w, view_h, map_w, map_h, tile_size):
    """Move the camera when a finger or mouse drags.

    Dragging right pulls the map right, so the camera moves left.
    """
    return clamp_camera(
        cam_x - drag_dx,
        cam_y - drag_dy,
        view_w,
        view_h,
        map_w,
        map_h,
        tile_size,
    )


def fit_tile_size(view_w, view_h, map_w, map_h, minimum=1.0, maximum=32.0):
    """Tile size that fits the whole map inside the view."""
    if map_w <= 0 or map_h <= 0:
        return minimum
    fitted = min(view_w / map_w, view_h / map_h)
    return clamp(fitted, minimum, maximum)


def zoom_at(cam_x, cam_y, tile_size, new_tile_size, anchor_x, anchor_y,
            view_w, view_h, map_w, map_h, minimum=1.0, maximum=32.0):
    """Zoom while keeping the map point under the anchor in the same place.

    `anchor_x` and `anchor_y` are pixels inside the map view, for example the
    midpoint of a pinch or the mouse position.
    """
    new_tile_size = clamp(new_tile_size, minimum, maximum)
    if tile_size <= 0:
        tile_size = minimum
    # Map pixel under the anchor before the zoom.
    map_px = cam_x + anchor_x
    map_py = cam_y + anchor_y
    scale = new_tile_size / tile_size
    new_cam_x = map_px * scale - anchor_x
    new_cam_y = map_py * scale - anchor_y
    new_cam_x, new_cam_y = clamp_camera(
        new_cam_x, new_cam_y, view_w, view_h, map_w, map_h, new_tile_size
    )
    return new_cam_x, new_cam_y, new_tile_size


def pinch_distance(x1, y1, x2, y2):
    """Distance between two fingers."""
    dx = x2 - x1
    dy = y2 - y1
    return (dx * dx + dy * dy) ** 0.5


def pinch_tile_size(tile_size, old_distance, new_distance, minimum=1.0, maximum=32.0):
    """New tile size from a pinch. Fingers moving apart zooms in."""
    if old_distance <= 1:
        return clamp(tile_size, minimum, maximum)
    return clamp(tile_size * (new_distance / old_distance), minimum, maximum)


def screen_to_tile(screen_x, screen_y, cam_x, cam_y, tile_size, map_w, map_h):
    """Turn a point in the map view into a tile, or None if it is off the map."""
    if tile_size <= 0:
        return None
    tile_x = int((cam_x + screen_x) // tile_size)
    tile_y = int((cam_y + screen_y) // tile_size)
    if 0 <= tile_x < map_w and 0 <= tile_y < map_h:
        return tile_x, tile_y
    return None


def tile_centre(tile_x, tile_y, cam_x, cam_y, tile_size):
    """Screen position of the middle of a tile."""
    return (
        (tile_x + 0.5) * tile_size - cam_x,
        (tile_y + 0.5) * tile_size - cam_y,
    )


def settlement_badge_radius(tile_size, touch_px):
    """Drawn radius of a settlement badge.

    The mark stays about 32-40 px across so it looks tappable. The tap area
    stays at least a fingertip, even when badges sit close together.
    """
    diameter = 36.0
    if tile_size >= 14:
        diameter = min(40.0, max(32.0, tile_size * 1.1))
    else:
        diameter = 32.0 if touch_px < 56 else 36.0
    return diameter / 2.0


def settlement_hit_radius(tile_size, touch_px):
    """Tap radius around a settlement. Always at least a fingertip."""
    return max(settlement_badge_radius(tile_size, touch_px), touch_px / 2.0)


def cluster_badges(points, radius, keep_alone=None):
    """Group badges whose drawn circles overlap.

    `points` is a list of (key, x, y). `keep_alone` is left out of every
    cluster so the selected settlement stays drawn on its own.
    Each result is {"keys": [...], "x": centre x, "y": centre y}.
    """
    radius = float(radius)
    gap = radius * 2.0
    items = [point for point in points if point[0] != keep_alone]
    parent = list(range(len(items)))

    def find(index):
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            dx = items[i][1] - items[j][1]
            dy = items[i][2] - items[j][2]
            if (dx * dx + dy * dy) ** 0.5 < gap:
                parent[find(j)] = find(i)

    groups = {}
    for index, item in enumerate(items):
        groups.setdefault(find(index), []).append(item)

    clusters = []
    for members in groups.values():
        clusters.append({
            "keys": [member[0] for member in members],
            "x": sum(member[1] for member in members) / len(members),
            "y": sum(member[2] for member in members) / len(members),
        })
    if keep_alone is not None:
        for key, x, y in points:
            if key == keep_alone:
                clusters.append({"keys": [key], "x": x, "y": y})
                break
    return clusters


def panel_scroll_by(offset, finger_delta, content_height, view_height):
    """Move the panel with the finger and stop at both ends.

    `finger_delta` is how far the finger moved up, in pixels. The panel
    moves by that same distance.
    """
    limit = max(0.0, float(content_height) - float(view_height))
    moved = float(offset) + float(finger_delta)
    return max(0.0, min(limit, moved))


def nearest_settlement(settlements, screen_x, screen_y, positions, cam_x, cam_y,
                       tile_size, hit_radius):
    """Return the settlement whose badge is closest to a tap, if it is near enough.

    `positions` maps a settlement to its map tile (x, y). On the region view
    that tile is the middle of the settlement's 10 x 10 block.
    """
    best = None
    best_dist = hit_radius
    for settlement in settlements:
        tile = positions.get(settlement.id)
        if tile is None:
            continue
        cx, cy = tile_centre(tile[0], tile[1], cam_x, cam_y, tile_size)
        dist = ((screen_x - cx) ** 2 + (screen_y - cy) ** 2) ** 0.5
        # Prefer the nearest badge centre when hit areas overlap.
        if dist <= hit_radius and (best is None or dist < best_dist):
            best = settlement
            best_dist = dist
    return best


def is_tap(start_x, start_y, end_x, end_y, slop_px):
    """True if the finger barely moved, so the gesture is a tap rather than a drag."""
    dx = end_x - start_x
    dy = end_y - start_y
    return (dx * dx + dy * dy) ** 0.5 <= slop_px
