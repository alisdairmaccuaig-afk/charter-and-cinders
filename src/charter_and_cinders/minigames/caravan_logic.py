"""Rules for Caravan Run: movement, spawning, collisions and coins."""

import random

LANE_COUNT = 3
START_LIVES = 3
START_SPEED = 0.28
MAX_SPEED = 0.72
SPEED_GAIN = 0.012  # extra speed per second survived

KIND_BANDIT = "bandit"
KIND_POTHOLE = "pothole"
KIND_WOLF = "wolf"
KIND_CRATE = "crate"

# Hit boxes in road-space: x is 0-1 across the road, y is 0-1 down the view.
WAGON_W = 0.18
WAGON_H = 0.12

OBSTACLE_SIZE = {
    KIND_BANDIT: (0.16, 0.10),
    KIND_POTHOLE: (0.14, 0.08),
    KIND_WOLF: (0.15, 0.09),
    KIND_CRATE: (0.12, 0.09),
}

COIN_CRATE = 12
COIN_PER_SECOND = 2


def rects_overlap(a, b):
    """True when two (x, y, w, h) boxes overlap. Edges that only touch do not."""
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return ax < bx + bw and ax + aw > bx and ay < by + bh and ay + ah > by


def lane_centre(lane):
    """Centre x of a lane, 0-1 across the road."""
    lane = max(0, min(LANE_COUNT - 1, int(lane)))
    return (lane + 0.5) / LANE_COUNT


def wagon_box(wagon_x):
    """Hit box for the wagon. wagon_x is the centre, 0-1."""
    x = wagon_x - WAGON_W / 2.0
    y = 0.82
    return (x, y, WAGON_W, WAGON_H)


def speed_at(elapsed):
    """Road speed after `elapsed` seconds."""
    speed = START_SPEED + SPEED_GAIN * max(0.0, elapsed)
    if speed > MAX_SPEED:
        return MAX_SPEED
    return speed


def spawn_gap(elapsed):
    """Seconds between spawn waves. Shorter as the run goes on."""
    gap = 1.15 - elapsed * 0.012
    if gap < 0.48:
        return 0.48
    return gap


class Actor:
    """One thing on the road: a hazard or a crate of goods."""

    def __init__(self, kind, lane, y=-0.12):
        self.kind = kind
        self.lane = lane
        width, height = OBSTACLE_SIZE[kind]
        self.w = width
        self.h = height
        self.x = lane_centre(lane) - width / 2.0
        self.y = y
        self.taken = False

    def box(self):
        return (self.x, self.y, self.w, self.h)

    def centre_x(self):
        return self.x + self.w / 2.0


class CaravanGame:
    """A single caravan run. Call update() each frame."""

    def __init__(self, seed=None):
        self.rng = random.Random(seed)
        self.reset()

    def reset(self):
        self.wagon_x = 0.5
        self.elapsed = 0.0
        self.lives = START_LIVES
        self.coins = 0
        self.crates = 0
        self.actors = []
        self.spawn_timer = 0.6
        self.invulnerable = 0.0
        self.alive = True
        self.coin_fraction = 0.0
        self.last_hit = None

    def steer(self, direction, dt):
        """Move the wagon. direction is -1 (left), 0, or 1 (right)."""
        if not self.alive:
            return
        self.wagon_x += direction * 0.85 * dt
        half = WAGON_W / 2.0
        if self.wagon_x < half:
            self.wagon_x = half
        if self.wagon_x > 1.0 - half:
            self.wagon_x = 1.0 - half

    def steer_towards(self, target_x, dt):
        """Ease the wagon toward a tapped or dragged x position."""
        if target_x < self.wagon_x - 0.02:
            self.steer(-1, dt)
        elif target_x > self.wagon_x + 0.02:
            self.steer(1, dt)

    def _spawn_wave(self):
        """Place a hazard, and sometimes a crate in a free lane."""
        blocked = self.rng.randrange(LANE_COUNT)
        kinds = (KIND_BANDIT, KIND_POTHOLE, KIND_WOLF)
        kind = kinds[self.rng.randrange(len(kinds))]
        self.actors.append(Actor(kind, blocked))
        # Leave at least one lane open. A crate may sit in a remaining lane.
        free = [lane for lane in range(LANE_COUNT) if lane != blocked]
        if self.rng.random() < 0.55:
            crate_lane = free[self.rng.randrange(len(free))]
            self.actors.append(Actor(KIND_CRATE, crate_lane, y=-0.22))
        # Later in the run, a second hazard may appear in another lane.
        if self.elapsed > 18 and self.rng.random() < 0.35:
            extra = free[self.rng.randrange(len(free))]
            extra_kind = kinds[self.rng.randrange(len(kinds))]
            self.actors.append(Actor(extra_kind, extra, y=-0.18))

    def update(self, dt):
        if not self.alive:
            return
        dt = max(0.0, dt)
        self.elapsed += dt
        if self.invulnerable > 0:
            self.invulnerable = max(0.0, self.invulnerable - dt)

        speed = speed_at(self.elapsed)
        for actor in self.actors:
            actor.y += speed * dt

        self.spawn_timer -= dt
        if self.spawn_timer <= 0:
            self._spawn_wave()
            self.spawn_timer = spawn_gap(self.elapsed)

        wagon = wagon_box(self.wagon_x)
        kept = []
        for actor in self.actors:
            if actor.taken or actor.y > 1.15:
                continue
            if rects_overlap(wagon, actor.box()):
                if actor.kind == KIND_CRATE:
                    actor.taken = True
                    self.crates += 1
                    self.coins += COIN_CRATE
                    continue
                if self.invulnerable <= 0:
                    self.lives -= 1
                    self.invulnerable = 1.1
                    self.last_hit = actor.kind
                    actor.taken = True
                    if self.lives <= 0:
                        self.alive = False
                    continue
            kept.append(actor)
        self.actors = kept

        self.coin_fraction += COIN_PER_SECOND * dt
        gained = int(self.coin_fraction)
        if gained:
            self.coins += gained
            self.coin_fraction -= gained

    def snapshot(self):
        """A plain dict for tests and for the result screen."""
        return {
            "alive": self.alive,
            "lives": self.lives,
            "coins": self.coins,
            "crates": self.crates,
            "elapsed": self.elapsed,
            "wagon_x": self.wagon_x,
            "actors": len(self.actors),
        }
