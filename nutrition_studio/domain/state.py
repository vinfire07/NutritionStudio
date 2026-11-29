"""Journal records, edit snapshots, context, and save state without Tk."""
from copy import deepcopy
from dataclasses import dataclass, field
import datetime
import math
from decimal import Decimal, localcontext

from nutrition_studio.domain.calculations import MEALS, meal_nutrients, nonnegative_number
from nutrition_studio.domain.metrics import MACROS
from nutrition_studio.domain.custom_food import is_custom_food, validate_custom_food, meal_food_identity


def validate_meal_input(food, amount, food_db, loaded_identity=None, snapshot=None):
    """Return the established row feedback without displaying a dialog."""
    food, amount = food.strip(), amount.strip()
    if is_custom_food(snapshot):
        try:
            validate_custom_food(food, amount, snapshot)
        except ValueError as exc:
            return str(exc)
        return ""
    if food not in food_db and not (loaded_identity == (food, amount) and food and amount):
        return "Select a saved food."
    try:
        nonnegative_number(amount, "quantity", positive=True)
    except (ValueError, TypeError):
        return "Enter a quantity above zero."
    return ""


def distribute_meal_entry(meals, source_meal, index):
    """Replace one record with balanced portions without changing other records.

    Divide in whole units for integral amounts, or the smallest entered decimal
    unit otherwise. Breakfast and then Lunch receive remainder units first.
    Scale the committed nutrient snapshot, so distribution never substitutes
    newly edited database nutrition for the original food's logged values.
    """
    if source_meal not in MEALS or not 0 <= index < len(meals.get(source_meal, [])):
        raise ValueError("Select a saved food entry to distribute.")
    record = meals[source_meal][index]
    amount = str(record["amount"]).strip()
    nonnegative_number(amount, "amount", positive=True)
    total = Decimal(amount)
    with localcontext() as context:
        context.prec = max(28, len(total.as_tuple().digits) + abs(total.as_tuple().exponent) + 5)
        places = 0 if total == total.to_integral_value() else max(0, -total.as_tuple().exponent)
        units = int(total.scaleb(places))
        share, remainder = divmod(units, len(MEALS))
        amounts = [Decimal(share + (i < remainder)).scaleb(-places) for i in range(len(MEALS))]
        fractions = [float(portion / total) for portion in amounts]
    result = deepcopy(meals)
    result[source_meal].pop(index)
    snapshot = record.get("snapshot") or {}
    for meal, portion, fraction in zip(MEALS, amounts, fractions):
        if not portion:
            continue
        portion_text = format(portion, "f")
        new_record = deepcopy(record)
        new_record["amount"] = portion_text
        new_snapshot = deepcopy(snapshot)
        new_snapshot.update(food=record["food"], amount=portion_text, unit=snapshot.get("unit") or "g")
        for key in MACROS:
            value = snapshot.get(key, "")
            new_snapshot[key] = (nonnegative_number(value, key) * fraction
                                 if value not in (None, "", "--") else "")
        new_record["snapshot"] = new_snapshot
        if meal == source_meal:
            result[meal].insert(index, new_record)
        else:
            result.setdefault(meal, []).append(new_record)
    return result


def food_in_other_meals(meals, meal, food, snapshot=None):
    """Match saved food names exactly, rather than guessing similar foods."""
    name = str(food).strip()
    identity = meal_food_identity(name, snapshot)
    return bool(name) and any(meal_food_identity(record.get("food", ""), record.get("snapshot")) == identity
                             for other in MEALS if other != meal
                             for record in meals.get(other, []))


def consolidate_meal_entry(meals, target_meal, index):
    """Merge the day's matching food into the clicked row's meal and position."""
    if target_meal not in MEALS or not 0 <= index < len(meals.get(target_meal, [])):
        raise ValueError("Select a saved food entry to consolidate.")
    selected = meals[target_meal][index]
    name = str(selected["food"]).strip()
    identity = meal_food_identity(name, selected.get("snapshot"))
    matching = [record for meal in MEALS for record in meals.get(meal, [])
                if meal_food_identity(record.get("food", ""), record.get("snapshot")) == identity]
    units = {(record.get("snapshot") or {}).get("unit") or "g" for record in matching}
    if len({str(unit).strip().casefold() for unit in units}) != 1:
        raise ValueError("Matching entries use different units (for example, g and ml). Keep them separate or correct their units before consolidating.")
    amounts = []
    for record in matching:
        nonnegative_number(record["amount"], "amount", positive=True)
        amounts.append(Decimal(str(record["amount"]).strip()))
    with localcontext() as context:
        smallest_exponent = min(0, *(amount.as_tuple().exponent for amount in amounts))
        integer_digits = max(len(amount.as_tuple().digits) + amount.as_tuple().exponent for amount in amounts)
        context.prec = max(28, integer_digits - smallest_exponent + len(str(len(amounts))) + 2)
        amount_text = format(sum(amounts), "f")
    nonnegative_number(amount_text, "combined amount", positive=True)
    merged = deepcopy(selected)
    merged["amount"] = amount_text
    snapshot = deepcopy(selected.get("snapshot") or {})
    snapshot.update(food=selected["food"], amount=amount_text, unit=snapshot.get("unit") or "g")
    for key in MACROS:
        values = [(record.get("snapshot") or {}).get(key, "") for record in matching]
        known = [nonnegative_number(value, key) for value in values if value not in (None, "", "--")]
        if known and len(known) != len(values):
            raise ValueError("Some matching entries have unavailable nutrition values. Correct those entries before consolidating so their recorded nutrition is not lost.")
        snapshot[key] = nonnegative_number(math.fsum(known), key) if known else ""
    merged["snapshot"] = snapshot
    result = deepcopy(meals)
    for meal in MEALS:
        result[meal] = [record for record in result.get(meal, [])
                        if meal_food_identity(record.get("food", ""), record.get("snapshot")) != identity]
    position = sum(meal_food_identity(record.get("food", ""), record.get("snapshot")) != identity
                   for record in meals[target_meal][:index])
    result[target_meal].insert(position, merged)
    return result


@dataclass
class MealRowState:
    food: str = ""
    amount: str = ""
    snapshot: dict | None = None
    nutrients: dict = field(default_factory=lambda: {key: None for key in MACROS})
    loaded_identity: tuple | None = None
    committed: bool = False
    edit_before: dict | None = None

    def set_draft(self, food, amount):
        self.food, self.amount = food, amount

    def preview(self, food_db):
        food, amount = self.food.strip(), self.amount.strip()
        custom = is_custom_food(self.snapshot)
        if not (self.snapshot and str(self.snapshot.get("food", "")).strip() == food
                and str(self.snapshot.get("amount", "")).strip() == amount) and not custom:
            self.snapshot = None
        try:
            if custom:
                validate_custom_food(food, amount, self.snapshot)
            self.nutrients, unit = meal_nutrients(food, amount, food_db, self.snapshot)
            return f"{amount}{unit}"
        except (KeyError, ValueError, TypeError, OverflowError):
            self.nutrients = {key: None for key in MACROS}
            return amount

    def record(self, food_db, fallback_nutrients=None):
        # Saving another field during editing must retain the committed record.
        if self.edit_before:
            return deepcopy(self.edit_before["record"])
        food, amount = self.food.strip(), self.amount.strip()
        unit = (self.snapshot or {}).get("unit") or food_db.get(food, {}).get("unit", "g")
        snapshot = {"food": food, "amount": amount, "unit": unit}
        if is_custom_food(self.snapshot):
            snapshot.update(entry_type="custom", entry_id=self.snapshot["entry_id"])
        for key in MACROS:
            raw = self.nutrients.get(key, (fallback_nutrients or {}).get(key, ""))
            snapshot[key] = raw if raw not in (None, "", "--") else ""
        return {"food": food, "amount": amount, "snapshot": snapshot}

    def begin_edit(self, record):
        if self.edit_before is None:
            self.edit_before = {"food": self.food, "amount": self.amount,
                "snapshot": deepcopy(self.snapshot), "loaded_identity": self.loaded_identity,
                "record": deepcopy(record)}

    def commit(self):
        self.committed = True
        self.edit_before = None

    def cancel(self):
        before = self.edit_before
        self.food = before["food"] if before else ""
        self.amount = before["amount"] if before else ""
        self.snapshot = deepcopy(before["snapshot"]) if before else None
        self.loaded_identity = before.get("loaded_identity") if before else None
        self.edit_before = None
        return before is not None

    @property
    def pending_input(self):
        # Explicit row edits keep their original record until Save or Cancel.
        return not self.edit_before and not self.committed and bool(self.food or self.amount)


@dataclass
class JournalState:
    foods: dict = field(default_factory=dict)
    presets: dict = field(default_factory=dict)
    logs: dict = field(default_factory=dict)
    profiles: dict = field(default_factory=dict)
    rows: dict = field(default_factory=lambda: {meal: [] for meal in MEALS})
    last_date: str | None = None
    last_profile: str | None = None
    unlocked_context: tuple | None = None
    load_failed: bool = False
    unsaved: bool = False
    save_error: bool = False
    workbook_revision: str | None = None
    pending_profiles: dict = field(default_factory=dict)
    last_saved_signature: str | None = None
    weight_recorded: bool = False
    weight_edited: bool = False
    totals: dict = field(default_factory=lambda: {key: 0.0 for key in MACROS})
    meal_totals: dict = field(default_factory=lambda: {
        meal: {key: 0.0 for key in MACROS} for meal in MEALS})

    def has_pending_inputs(self):
        return any(row.pending_input for rows in self.rows.values() for row in rows)

    def capture_day(self, date, profile, values, *, today=None):
        """Capture committed records, validating drafts before any ledger change."""
        for rows in self.rows.values():
            for row in rows:
                food, amount = row.food.strip(), row.amount.strip()
                if is_custom_food(row.snapshot):
                    validate_custom_food(food, amount, row.snapshot)
                if food and amount and row.loaded_identity != (food, amount):
                    try:
                        meal_nutrients(food, amount, self.foods, row.snapshot)
                    except (KeyError, ValueError, TypeError, OverflowError) as exc:
                        raise ValueError(f"Invalid journal entry for {food!r}: select a saved food and enter a positive quantity") from exc
        if self.weight_edited:
            self.weight_recorded = bool(values["weight"].strip())
            self.weight_edited = False
        self.logs[(date, profile)] = {
            meal: [record for row in rows for record in [row.record(self.foods)]
                   if record["food"] not in ("", "--") and record["amount"]]
            for meal, rows in self.rows.items()}
        saved = dict(values)
        if saved["bodyfat"].strip() in ("0", "0.0"):
            saved["bodyfat"] = ""
        else:
            saved["bodyfat"] = saved["bodyfat"].strip()
        saved["weight_recorded"] = self.weight_recorded
        self.profiles[(date, profile)] = saved
        today = today or datetime.date.today()
        if date == today.strftime("%d%b%Y") and profile in self.presets:
            updated = {key: value for key, value in saved.items() if key != "weight_recorded"}
            updated = {**self.presets[profile], **updated}
            if self.presets[profile] != updated:
                self.presets[profile] = updated
                self.pending_profiles[profile] = updated

    def set_save_status(self, unsaved, *, error=False):
        self.unsaved = unsaved or self.has_pending_inputs()
        self.save_error = error


def _state_property(name):
    return property(lambda owner: getattr(owner.journal_state, name),
                    lambda owner, value: setattr(owner.journal_state, name, value))


class JournalStateOwner:
    """Compatibility attributes delegate to plain state, including test doubles."""
    @property
    def journal_state(self):
        state = self.__dict__.get("_journal_state")
        if state is None:
            self._journal_state = state = JournalState()
        return state

    food_db = _state_property("foods")
    profiles_db = _state_property("presets")
    all_temp_logs = _state_property("logs")
    daily_profiles = _state_property("profiles")
    last_date = _state_property("last_date")
    last_profile = _state_property("last_profile")
    _backdated_edit_context = _state_property("unlocked_context")
    _database_load_failed = _state_property("load_failed")
    _has_unsaved_changes = _state_property("unsaved")
    _save_error = _state_property("save_error")
    _workbook_revision = _state_property("workbook_revision")
    _pending_profile_updates = _state_property("pending_profiles")
    _last_saved_state = _state_property("last_saved_signature")
    _current_weight_recorded = _state_property("weight_recorded")
    _weight_edited = _state_property("weight_edited")
    _logged_totals = _state_property("totals")
    _meal_totals = _state_property("meal_totals")
