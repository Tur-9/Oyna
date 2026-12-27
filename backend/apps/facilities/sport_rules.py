"""Which sports are played by teams and which have a match format. Forms read this from /sports/."""

TEAM_SPORTS = frozenset({
    "football", "futsal", "basketball", "volleyball", "beach-volleyball", "handball", "hockey", "floorball", "rugby",
})
# Formats such as 5x5 describe football, including its indoor form.
FORMAT_SPORTS = frozenset({"football", "futsal"})
