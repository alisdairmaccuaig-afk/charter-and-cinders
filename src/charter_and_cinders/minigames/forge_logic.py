"""Scoring rules for The Forge. No drawing lives here, so tests stay simple."""

QUALITY_CRUDE = "Crude"
QUALITY_FINE = "Fine"
QUALITY_MASTERWORK = "Masterwork"

# Three rounds, each a little harder than the last.
ROUND_RULES = (
    {
        "name": "Round 1 — Village smithy",
        "heat_band": (0.46, 0.62),
        "heat_needed": 2.4,
        "heat_limit": 8.0,
        "heat_rate": 0.38,
        "cool_rate": 0.16,
        "strikes": 4,
        "strike_speed": 0.85,
        "strike_window": 0.16,
        "quench_band": (0.34, 0.50),
        "quench_cool": 0.18,
    },
    {
        "name": "Round 2 — Town forge",
        "heat_band": (0.50, 0.62),
        "heat_needed": 2.8,
        "heat_limit": 7.5,
        "heat_rate": 0.44,
        "cool_rate": 0.20,
        "strikes": 5,
        "strike_speed": 1.05,
        "strike_window": 0.13,
        "quench_band": (0.36, 0.48),
        "quench_cool": 0.22,
    },
    {
        "name": "Round 3 — Capital armoury",
        "heat_band": (0.52, 0.62),
        "heat_needed": 3.2,
        "heat_limit": 7.0,
        "heat_rate": 0.50,
        "cool_rate": 0.24,
        "strikes": 6,
        "strike_speed": 1.28,
        "strike_window": 0.10,
        "quench_band": (0.38, 0.48),
        "quench_cool": 0.26,
    },
)


def round_rules(round_index):
    """Rules for round 0, 1 or 2."""
    if round_index < 0 or round_index >= len(ROUND_RULES):
        raise ValueError("round_index must be 0, 1 or 2")
    return ROUND_RULES[round_index]


def in_band(value, band):
    low, high = band
    return low <= value <= high


def score_heat(seconds_in_band, needed, overheated):
    """0-100 for holding the metal in the working colour."""
    if needed <= 0:
        return 0
    ratio = seconds_in_band / needed
    if ratio > 1:
        ratio = 1
    score = int(round(100 * ratio))
    if overheated:
        score = max(0, score - 35)
    return score


def score_strike(error, window):
    """0-100 for one hammer blow. `error` is how far from the beat, 0-1."""
    if window <= 0:
        return 0
    if error < 0:
        error = -error
    if error > window:
        return 0
    return int(round(100 * (1.0 - error / window)))


def score_strikes(errors, window):
    """Average hammer score. A missed blow counts as 0."""
    if not errors:
        return 0
    total = sum(score_strike(error, window) for error in errors)
    return int(round(total / len(errors)))


def score_quench(temperature, band):
    """0-100 for quenching inside the cooling band."""
    low, high = band
    if low <= temperature <= high:
        centre = (low + high) / 2.0
        half = max((high - low) / 2.0, 0.001)
        closeness = 1.0 - abs(temperature - centre) / half
        return int(round(70 + 30 * closeness))
    if temperature < low:
        gap = low - temperature
    else:
        gap = temperature - high
    return max(0, int(round(45 - gap * 180)))


def phase_average(heat_score, strike_score, quench_score):
    return int(round((heat_score + strike_score + quench_score) / 3.0))


def quality_from_score(score):
    """Turn a 0-100 score into Crude, Fine or Masterwork."""
    if score >= 80:
        return QUALITY_MASTERWORK
    if score >= 50:
        return QUALITY_FINE
    return QUALITY_CRUDE


def overall_quality(round_scores):
    """Quality of the finished blade from the three round scores."""
    if not round_scores:
        return QUALITY_CRUDE, 0
    average = int(round(sum(round_scores) / len(round_scores)))
    return quality_from_score(average), average


def heat_step(temperature, heating, dt, rules):
    """Move the metal temperature for one frame. Returns (temp, overheated)."""
    if heating:
        temperature += rules["heat_rate"] * dt
    else:
        temperature -= rules["cool_rate"] * dt
    overheated = temperature >= 1.0
    if temperature < 0.0:
        temperature = 0.0
    if temperature > 1.0:
        temperature = 1.0
    return temperature, overheated
