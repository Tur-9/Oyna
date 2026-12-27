from .models import SPORT_POSITIONS, Level

# Everyone plays in Almaty, so location does not take part in the score.
WEIGHTS = {"availability": 35, "level": 30, "positions": 20, "sport": 15}


def overlap(need, have, weight, label):
    if not need:
        return 0, f"The team has no preferred {label}s."
    if not have:
        return 0, f"The player has not shared {label}s."
    matched = len(set(need) & set(have))
    label = label + "s" if len(need) != 1 else label
    return weight * matched // len(need), f"Matched {matched} of {len(need)} preferred {label}."


def compatibility(team, profile):
    if not profile.show_details:
        return dict.fromkeys(WEIGHTS, 0), dict.fromkeys(WEIGHTS, "The player keeps this preference private.")

    sports = list(profile.sports.all())
    same_sport = any(sport.pk == team.sport_id for sport in sports)
    level = 0
    if team.level and profile.level:
        distance = abs(Level.values.index(team.level) - Level.values.index(profile.level))
        level = WEIGHTS["level"] * (2 - distance) // 2
        level_reason = ("Same playing level.", "One playing level apart.", "Two playing levels apart.")[
            distance
        ]
    else:
        level_reason = "The team or player has not specified a playing level."

    availability, availability_reason = overlap(
        team.availability, profile.availability, WEIGHTS["availability"], "time window"
    )
    if team.sport.slug in SPORT_POSITIONS:
        positions, position_reason = overlap(
            team.positions, profile.positions, WEIGHTS["positions"], "position"
        )
    else:
        # Nothing to compare, so the sport does not cost a candidate these points.
        positions, position_reason = WEIGHTS["positions"], "This sport has no positions."
    points = {
        "availability": availability,
        "level": level,
        "positions": positions,
        "sport": WEIGHTS["sport"] if same_sport else 0,
    }
    reasons = {
        "availability": availability_reason,
        "level": level_reason,
        "positions": position_reason,
        "sport": "The team sport is among the player's preferences."
        if same_sport
        else (
            "The player prefers other sports." if sports else "The player has not shared preferred sports."
        ),
    }
    return points, reasons
