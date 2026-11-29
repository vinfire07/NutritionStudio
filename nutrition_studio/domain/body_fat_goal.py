"""Optional, static body-fat goal planning, independent of UI and persistence."""
from dataclasses import dataclass
import datetime
import math

from nutrition_studio.domain.calculations import LBS_TO_KG_RATIO

ASSUMPTIONS = ("Rough estimate: assumes lean mass is preserved and the planned daily deficit "
               "stays constant. Uses 3,500 kcal/lb; actual progress can differ.")


def optional_target_body_fat(value):
    """Accept blank or a finite percentage; retain the entered precision."""
    text = str(value if value is not None else "").strip().lstrip("'")
    if text and (not math.isfinite(float(text)) or not 0 < float(text) < 100):
        raise ValueError("Enter Target Body Fat above 0 and below 100, or leave it blank.")
    return text


@dataclass(frozen=True)
class BodyFatGoalEstimate:
    status: str
    message: str = ""
    current: float | None = None
    target: float | None = None
    lean_lbs: float | None = None
    target_lbs: float | None = None
    loss_lbs: float | None = None
    calorie_equivalent: float | None = None
    deficit: float | None = None
    days: int | None = None
    date: datetime.date | None = None


def estimate_body_fat_goal(*, weight_lbs, body_fat_percent, target_body_fat,
                          planned_deficit=None, start_date=None):
    if not str(target_body_fat if target_body_fat is not None else "").strip():
        return BodyFatGoalEstimate("not_set")
    try:
        target = float(optional_target_body_fat(target_body_fat))
        current = float(body_fat_percent)
        weight = float(weight_lbs)
        if not math.isfinite(current) or not 0 < current < 100 or not math.isfinite(weight) or weight <= 0:
            raise ValueError("invalid current measurements")
    except (ValueError, TypeError, OverflowError):
        return BodyFatGoalEstimate("unavailable", "Estimate unavailable: enter valid weight and current/target body fat.")
    lean = weight * (1 - current / 100)
    goal_weight = lean / (1 - target / 100)
    if not math.isfinite(goal_weight):
        return BodyFatGoalEstimate("unavailable", "Estimate unavailable: review the target percentage.")
    loss = max(0.0, weight - goal_weight)
    values = dict(current=current, target=target, lean_lbs=lean, target_lbs=goal_weight,
                  loss_lbs=loss, calorie_equivalent=loss * 3500)
    if current <= target:
        return BodyFatGoalEstimate("reached", "Target reached", **values)
    try:
        deficit = float(planned_deficit)
        if not math.isfinite(deficit) or deficit <= 0:
            raise ValueError("no planned deficit")
    except (ValueError, TypeError, OverflowError):
        return BodyFatGoalEstimate("unavailable", "Estimate unavailable: a positive planned calorie deficit is needed.", **values)
    try:
        date = (start_date.date() if isinstance(start_date, datetime.datetime) else start_date)
        if isinstance(date, str):
            date = datetime.datetime.strptime(date, "%d%b%Y").date()
        if not isinstance(date, datetime.date):
            raise ValueError("no selected date")
        days = math.ceil(loss * 3500 / deficit)
        goal_date = date + datetime.timedelta(days=days)
    except (ValueError, TypeError, OverflowError):
        return BodyFatGoalEstimate("unavailable", "Estimate unavailable: the timeline exceeds the supported date range.",
                                   deficit=deficit, **values)
    return BodyFatGoalEstimate("estimated", deficit=deficit, days=days, date=goal_date, **values)


def body_fat_goal_labels(result):
    """Share display precision and units across the application and exports."""
    return {
        "weight": (f"{result.target_lbs:.1f} lbs ({result.target_lbs / LBS_TO_KG_RATIO:.1f} kg)"
                   if result.target_lbs is not None else "--"),
        "loss": f"{result.loss_lbs:.1f} lbs" if result.loss_lbs is not None else "--",
        "days": f"~{result.days} days" if result.days is not None else "--",
        "date": (result.date.strftime("%d %b %Y") if result.date else
                 "Target reached" if result.status == "reached" else
                 "Estimate unavailable" if result.status == "unavailable" else "--"),
    }


def body_fat_goal_breakdown(result):
    if result.status == "not_set":
        return []
    detail = result.message
    if result.lean_lbs is not None:
        detail = (f"Lean mass = weight x (1 - current body fat / 100) = {result.lean_lbs:.3f} lbs.\n"
                  f"Target weight = lean mass / (1 - {result.target:g}/100) = {result.target_lbs:.3f} lbs.\n"
                  f"Estimated fat loss needed = {result.loss_lbs:.3f} lbs.\n"
                  f"Rough calorie equivalent = fat loss x 3,500 = {result.calorie_equivalent:,.0f} kcal.\n")
        if result.days is not None:
            detail += (f"Planned deficit = TDEE - calorie target = {result.deficit:,.1f} kcal/day.\n"
                       f"Days = round up(calorie equivalent / planned deficit) = {result.days}.\n"
                       f"Selected log date + {result.days} days = {result.date:%d %b %Y}.\n")
        else:
            detail += result.message + "\n"
    return [("10. Body Fat Goal Estimate", detail + "\n" + ASSUMPTIONS)]
