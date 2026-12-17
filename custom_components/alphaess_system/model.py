"""Units and aggregation, without HA or network side effects."""

import math

DOMAIN = "alphaess_system"
ROLES = ("master", "follower")
ENERGY = {
    "daily_solar": "epv",
    "daily_import": "eInput",
    "daily_export": "eOutput",
    "daily_charge": "eCharge",
    "daily_discharge": "eDischarge",
    "daily_grid_charge": "eGridCharge",
}


def numeric(value):
    """Never interpret missing, booleans or nonfinite values as measurements."""
    return value if type(value) in (int, float) and math.isfinite(value) else None


def complete_sum(values):
    return sum(values) if all(v is not None for v in values) else None


def aggregate(units, capacities, scope, today):
    caps = [numeric(capacities.get(role)) for role in ROLES]
    capacity = complete_sum(caps)
    if any(c is None or c <= 0 for c in caps):
        capacity = None
    result = {"capacity": capacity}
    for name, field in ENERGY.items():
        values = []
        for role in ROLES:
            unit = units.get(role, {})
            energy = unit.get("energy", {})
            day = energy.get("theDate") or unit.get("day")
            value = numeric(energy.get(field)) if day == today else None
            values.append(value if value is not None and value >= 0 else None)
        result[name] = complete_sum(values) if scope == "sum" else values[0]
    return result
