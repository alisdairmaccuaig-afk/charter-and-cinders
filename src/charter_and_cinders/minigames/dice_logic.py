"""Tavern Dice: a Farkle-lite push-your-luck game against the innkeeper."""

import random

TARGET_SCORE = 1000
DICE_COUNT = 5

# Flavour spoken by the innkeeper. Chosen from the game state, not at random
# from a huge list, so a beginner can follow the rules in the comments.
LINES = {
    "welcome": "Welcome to the Cinder Tankard. First to 1000 coin takes the pot.",
    "your_turn": "Your throw, traveller. Mind the ones — they smile, then bite.",
    "farkle": "Ha! The bones went cold. A farkle, and the turn is mine.",
    "bank": "Banked. Sensible. The hearth still burns for another round.",
    "hot": "All five scored! Hot dice — throw the lot again if you dare.",
    "inn_roll": "The innkeeper rattles the cup and spills the dice.",
    "inn_farkle": "The innkeeper scowls. Farkle. The cup comes back to you.",
    "inn_bank": "The innkeeper chalks the score and slides the dice across.",
    "win": "The room cheers. You drink free tonight.",
    "lose": "The innkeeper grins. The pot stays behind the bar.",
    "need_keep": "Keep at least one scoring die before you throw again.",
}


def count_faces(values):
    counts = [0, 0, 0, 0, 0, 0, 0]
    for value in values:
        counts[value] += 1
    return counts


def score_dice(values):
    """Score a handful of dice.

    Returns (points, used) where used[i] is True if die i helped the score.
    Rules, Farkle-lite:
      * each leftover 1 scores 100
      * each leftover 5 scores 50
      * three of a kind: 1000 for ones, otherwise face * 100
      * four of a kind doubles that, five of a kind triples it
    """
    values = list(values)
    used = [False] * len(values)
    counts = count_faces(values)
    points = 0

    for face in range(1, 7):
        n = counts[face]
        if n >= 3:
            base = 1000 if face == 1 else face * 100
            if n == 4:
                base *= 2
            elif n >= 5:
                base *= 3
            points += base
            marked = 0
            for i, value in enumerate(values):
                if value == face and marked < n:
                    used[i] = True
                    marked += 1

    for i, value in enumerate(values):
        if used[i]:
            continue
        if value == 1:
            points += 100
            used[i] = True
        elif value == 5:
            points += 50
            used[i] = True
    return points, used


def is_farkle(values):
    points, _used = score_dice(values)
    return points == 0


def scoring_indices(values):
    _points, used = score_dice(values)
    return [i for i, flag in enumerate(used) if flag]


def can_keep(values, chosen):
    """True when every chosen die is a scoring die and at least one is chosen."""
    if not chosen:
        return False
    allowed = set(scoring_indices(values))
    return all(index in allowed for index in chosen)


def score_kept(values, chosen):
    """Points for the kept dice only. Non-scoring keeps are worth nothing."""
    if not can_keep(values, chosen):
        return 0
    kept = [values[i] for i in chosen]
    points, used = score_dice(kept)
    if not all(used):
        return 0
    return points


def innkeeper_choice(turn_score, dice_left, inn_total, player_total, target=TARGET_SCORE):
    """Innkeeper AI: bank or throw again.

    The innkeeper banks when the turn is fat, when few dice remain, or when
    the banked points would win. It presses on when behind.
    """
    if inn_total + turn_score >= target:
        return "bank"
    if dice_left <= 0:
        return "roll"  # hot dice: all five scored, so the cup is full again
    threshold = 300
    if inn_total + 150 < player_total:
        threshold = 400
    if dice_left <= 2:
        threshold = min(threshold, 250)
    if turn_score >= threshold:
        return "bank"
    return "roll"


def innkeeper_keep(values):
    """The innkeeper keeps every scoring die from the current throw."""
    return scoring_indices(values)


class DiceGame:
    """A full match. The UI asks this object to roll, keep, bank and so on."""

    def __init__(self, seed=None, target=TARGET_SCORE):
        self.rng = random.Random(seed)
        self.target = target
        self.reset()

    def reset(self):
        self.player_total = 0
        self.inn_total = 0
        self.turn = "player"
        self.turn_score = 0
        self.dice = [1] * DICE_COUNT
        self.kept_mask = [False] * DICE_COUNT
        self.remaining = DICE_COUNT
        self.phase = "ready"  # ready, rolled, farkle, over
        self.winner = None
        self.flavour = LINES["welcome"]
        self.last_roll = []

    def _roll_values(self, count):
        return [self.rng.randint(1, 6) for _ in range(count)]

    def start_turn(self):
        self.turn_score = 0
        self.remaining = DICE_COUNT
        self.kept_mask = [False] * DICE_COUNT
        self.phase = "ready"
        if self.turn == "player":
            self.flavour = LINES["your_turn"]
        else:
            self.flavour = LINES["inn_roll"]

    def roll(self):
        """Throw the dice still in the cup. Player or innkeeper."""
        if self.phase == "over":
            return
        if self.phase == "rolled" and self.turn == "player":
            # Must keep scoring dice before throwing again.
            return
        values = self._roll_values(self.remaining)
        self.last_roll = list(values)
        # The table shows only the dice still in the cup.
        self.dice = values
        self.kept_mask = [False] * len(values)
        if is_farkle(values):
            self.turn_score = 0
            self.phase = "farkle"
            self.flavour = LINES["farkle"] if self.turn == "player" else LINES["inn_farkle"]
            return
        self.phase = "rolled"
        if self.turn == "inn":
            self._innkeeper_after_roll()

    def toggle_keep(self, index):
        if self.turn != "player" or self.phase != "rolled":
            return
        if index < 0 or index >= len(self.dice):
            return
        if index not in scoring_indices(self.dice) and not self.kept_mask[index]:
            return
        self.kept_mask[index] = not self.kept_mask[index]

    def chosen_indices(self):
        return [i for i, flag in enumerate(self.kept_mask) if flag]

    def confirm_keep_and_roll(self):
        """Player keeps the chosen dice, adds their score, and throws the rest."""
        if self.turn != "player" or self.phase != "rolled":
            return False
        chosen = self.chosen_indices()
        if not can_keep(self.dice, chosen):
            self.flavour = LINES["need_keep"]
            return False
        gained = score_kept(self.dice, chosen)
        self.turn_score += gained
        self.remaining = len(self.dice) - len(chosen)
        if self.remaining <= 0:
            self.remaining = DICE_COUNT
            self.flavour = LINES["hot"]
        self.phase = "ready"
        self.roll()
        return True

    def bank(self):
        """Player banks the turn score."""
        if self.turn != "player" or self.phase != "rolled":
            return False
        chosen = self.chosen_indices()
        if not can_keep(self.dice, chosen):
            # Banking still needs the scoring dice selected, so the score is clear.
            # If nothing is selected, keep every scoring die automatically.
            chosen = scoring_indices(self.dice)
            self.kept_mask = [i in chosen for i in range(len(self.dice))]
        gained = score_kept(self.dice, chosen)
        self.turn_score += gained
        self.player_total += self.turn_score
        self.flavour = LINES["bank"]
        self._check_winner()
        if self.phase != "over":
            self.turn = "inn"
            self.start_turn()
            self.roll()
        return True

    def _innkeeper_after_roll(self):
        """Resolve the innkeeper's throw with no extra UI steps."""
        safety = 0
        while self.turn == "inn" and self.phase == "rolled" and safety < 20:
            safety += 1
            keep = innkeeper_keep(self.dice)
            gained = score_kept(self.dice, keep)
            self.turn_score += gained
            dice_left = len(self.dice) - len(keep)
            if dice_left <= 0:
                dice_left = 0
            choice = innkeeper_choice(
                self.turn_score, dice_left, self.inn_total, self.player_total, self.target
            )
            if choice == "bank" or (dice_left == 0 and self.turn_score >= 250):
                self.inn_total += self.turn_score
                self.flavour = LINES["inn_bank"]
                self._check_winner()
                if self.phase != "over":
                    self.turn = "player"
                    self.start_turn()
                return
            self.remaining = DICE_COUNT if dice_left <= 0 else dice_left
            self.kept_mask = [False] * self.remaining
            values = self._roll_values(self.remaining)
            self.last_roll = list(values)
            self.dice = values
            if is_farkle(values):
                self.turn_score = 0
                self.phase = "farkle"
                self.flavour = LINES["inn_farkle"]
                return

    def continue_after_farkle(self):
        """Hand the cup over after a farkle."""
        if self.phase != "farkle":
            return
        if self.turn == "player":
            self.turn = "inn"
            self.start_turn()
            self.roll()
        else:
            self.turn = "player"
            self.start_turn()

    def _check_winner(self):
        if self.player_total >= self.target:
            self.winner = "player"
            self.phase = "over"
            self.flavour = LINES["win"]
        elif self.inn_total >= self.target:
            self.winner = "inn"
            self.phase = "over"
            self.flavour = LINES["lose"]

    def snapshot(self):
        return {
            "player_total": self.player_total,
            "inn_total": self.inn_total,
            "turn": self.turn,
            "turn_score": self.turn_score,
            "dice": list(self.dice),
            "phase": self.phase,
            "winner": self.winner,
            "flavour": self.flavour,
        }
