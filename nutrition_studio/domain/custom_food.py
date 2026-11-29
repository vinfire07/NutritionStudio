"""Validated one-off meal records, independent of food definitions and Tk."""
from uuid import uuid4

from nutrition_studio.domain.calculations import nonnegative_number
from nutrition_studio.domain.metrics import MACROS, NUTRIENT_BY_KEY


def is_custom_food(snapshot):
    return bool(snapshot and snapshot.get("entry_type") == "custom")


def custom_food_record(name, amount, unit, nutrients, *, entry_id=None):
    """Nutrition values are totals for the entered amount, not per 100 units."""
    name, amount, unit = str(name).strip(), str(amount).strip(), str(unit).strip()
    if not name or name == "--":
        raise ValueError("Enter a name for this food or drink.")
    try:
        nonnegative_number(amount, positive=True)
    except (ValueError, TypeError, OverflowError) as exc:
        raise ValueError("Enter an amount above zero.") from exc
    if unit not in ("g", "ml"):
        raise ValueError("Choose g or ml for the amount.")
    values = {}
    for key in MACROS:
        try:
            values[key] = nonnegative_number(nutrients.get(key), key)
        except (ValueError, TypeError, OverflowError) as exc:
            raise ValueError(f"{NUTRIENT_BY_KEY[key].label} must be a finite number of zero or more.") from exc
    snapshot = dict(food=name, amount=amount, unit=unit, entry_type="custom",
                    entry_id=entry_id or uuid4().hex, **values)
    return {"food": name, "amount": amount, "snapshot": snapshot}


def validate_custom_food(food, amount, snapshot):
    """Require explicit, complete manual nutrition; never fall back to a preset."""
    if (not is_custom_food(snapshot) or snapshot.get("food") != food
            or str(snapshot.get("amount")) != amount
            or not isinstance(snapshot.get("entry_id"), str) or not snapshot["entry_id"].strip()):
        raise ValueError("Edit the one-off food to set its amount and nutrition.")
    custom_food_record(food, amount, snapshot.get("unit"), snapshot,
                       entry_id=snapshot["entry_id"])


def meal_food_identity(food, snapshot=None):
    """Separate independent one-off entries, even when their names match."""
    if is_custom_food(snapshot):
        return (str(food).strip(), "custom", snapshot.get("entry_id"))
    return (str(food).strip(), "database", None)
