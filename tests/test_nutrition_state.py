"""Plain journal state contracts, independent of Tk widgets and workbooks."""
import datetime
from copy import deepcopy
from decimal import Decimal, localcontext
import unittest

from nutrition_studio.domain.state import (JournalState, JournalStateOwner, MealRowState, validate_meal_input,
                             distribute_meal_entry, consolidate_meal_entry, food_in_other_meals)


FOODS = {"Food": {"base_amount": 100, "unit": "g", "cals": 200,
                  "pro": 10, "carbs": 20, "fat": 4, "fib": 2}}
PROFILE = {"gender": "Male", "age": "30", "height": "175", "weight": "150",
           "activity": "Moderate Exercise (3-5 days/week)", "goal": "Maintain Weight",
           "adjustment": "0", "unlogged": "0", "bodyfat": ""}


class JournalStateTests(unittest.TestCase):
    def test_consolidation_combines_all_matches_in_clicked_position_and_keeps_other_foods(self):
        def row(food, amount, energy):
            return {"food": food, "amount": amount, "snapshot": {"unit": "g", "cals": energy}}
        meals = {"Breakfast": [row("Food", "0.1", 1), row("Before", "10", 10),
                               row("Food", "0.2", 2), row("After", "20", 20)],
                 "Lunch": [row("Food", "0.3", 4), row("Other", "30", 30)],
                 "Dinner": [row("Food", "0.4", 8)]}
        original = deepcopy(meals)
        self.assertTrue(food_in_other_meals(meals, "Breakfast", "Food"))
        with localcontext() as context:
            context.prec = 2
            result = consolidate_meal_entry(meals, "Breakfast", 2)
        self.assertEqual([row["food"] for row in result["Breakfast"]], ["Before", "Food", "After"])
        self.assertEqual(result["Breakfast"][1]["amount"], "1.0")
        self.assertEqual(result["Breakfast"][1]["snapshot"]["cals"], 15)
        self.assertEqual([row["food"] for row in result["Lunch"]], ["Other"])
        self.assertEqual(result["Dinner"], [])
        self.assertFalse(food_in_other_meals(result, "Breakfast", "Food"))
        self.assertEqual(meals, original)

    def test_distribute_then_consolidate_to_any_meal_preserves_amount_and_snapshots(self):
        record = {"food": "Removed Food", "amount": "8", "snapshot": {
            "unit": "ml", "cals": 123.456789, "pro": 9.123456, "fat": 0, "carbs": "", "fib": ""}}
        split = distribute_meal_entry({"Breakfast": [record]}, "Breakfast", 0)
        for target in ("Breakfast", "Lunch", "Dinner"):
            with self.subTest(target=target):
                merged = consolidate_meal_entry(split, target, 0)
                self.assertEqual(merged[target][0]["amount"], "8")
                self.assertEqual(merged[target][0]["snapshot"]["unit"], "ml")
                for key in ("cals", "pro", "fat"):
                    self.assertAlmostEqual(merged[target][0]["snapshot"][key], record["snapshot"][key])
                self.assertEqual(merged[target][0]["snapshot"]["fib"], "")
                self.assertTrue(all(not merged[meal] for meal in merged if meal != target))

    def test_consolidation_refuses_different_units_and_mixed_unknown_nutrition_without_mutation(self):
        meals = {"Breakfast": [{"food": "Food", "amount": "100", "snapshot": {"unit": "g", "cals": 10}}],
                 "Lunch": [{"food": "Food", "amount": "200", "snapshot": {"unit": "ml", "cals": 20}}]}
        original = deepcopy(meals)
        with self.assertRaisesRegex(ValueError, "different units"):
            consolidate_meal_entry(meals, "Breakfast", 0)
        self.assertEqual(meals, original)
        meals["Lunch"][0]["snapshot"].update(unit="g", cals="")
        original = deepcopy(meals)
        with self.assertRaisesRegex(ValueError, "unavailable nutrition"):
            consolidate_meal_entry(meals, "Breakfast", 0)
        self.assertEqual(meals, original)

    def test_food_matching_is_exact_and_other_meal_only(self):
        meals = {"Breakfast": [{"food": "Food 1"}, {"food": "Food 1"}],
                 "Lunch": [{"food": "Food 10"}, {"food": "food 1"}]}
        self.assertFalse(food_in_other_meals(meals, "Breakfast", "Food 1"))
        meals["Lunch"].append({"food": " Food 1 "})
        self.assertTrue(food_in_other_meals(meals, "Breakfast", "Food 1"))

    def test_consolidation_rejects_invalid_selection_and_amounts(self):
        for meal, index in (("Breakfast", -1), ("Breakfast", 1), ("Snack", 0)):
            with self.subTest(meal=meal, index=index), self.assertRaises(ValueError):
                consolidate_meal_entry({"Breakfast": [{"food": "Food", "amount": "8"}]}, meal, index)
        for amount in ("0", "-1", "NaN", "inf", "bad"):
            with self.subTest(amount=amount), self.assertRaises(ValueError):
                consolidate_meal_entry({"Breakfast": [{"food": "Food", "amount": amount}]}, "Breakfast", 0)

    def test_distribution_amounts_remainders_and_decimal_precision(self):
        for total, expected in [("600", ["200", "200", "200"]), ("8", ["3", "3", "2"]),
                                ("8.0", ["3", "3", "2"]), ("8.5", ["2.9", "2.8", "2.8"]),
                                ("8.50", ["2.84", "2.83", "2.83"]),
                                ("0.008", ["0.003", "0.003", "0.002"]),
                                ("2", ["1", "1", None]), ("1", ["1", None, None])]:
            for source in ("Breakfast", "Lunch", "Dinner"):
                with self.subTest(total=total, source=source):
                    meals = {source: [{"food": "Food", "amount": total, "snapshot": {"unit": "ml", "cals": 1.23456789}}]}
                    result = distribute_meal_entry(meals, source, 0)
                    amounts = [result.get(meal, [{}])[0].get("amount") if result.get(meal) else None
                               for meal in ("Breakfast", "Lunch", "Dinner")]
                    self.assertEqual(amounts, expected)
                    self.assertEqual(sum(Decimal(value) for value in amounts if value), Decimal(total))
                    self.assertAlmostEqual(sum(row["snapshot"]["cals"] for rows in result.values() for row in rows), 1.23456789)
                    self.assertTrue(all(row["snapshot"]["unit"] == "ml" for rows in result.values() for row in rows))
                    self.assertEqual(meals[source][0]["amount"], total)

    def test_distribution_keeps_other_rows_and_source_position_and_unknown_nutrients(self):
        rows = [{"food": "Before", "amount": "10"},
                {"food": "Food", "amount": "8", "snapshot": {"unit": "g", "cals": "", "pro": 0, "note": "Keep"}},
                {"food": "After", "amount": "20"}]
        meals = {"Breakfast": rows, "Lunch": [{"food": "Food", "amount": "30"}], "Dinner": []}
        before = deepcopy(meals)
        result = distribute_meal_entry(meals, "Breakfast", 1)
        self.assertEqual([row["food"] for row in result["Breakfast"]], ["Before", "Food", "After"])
        self.assertEqual([row["amount"] for row in result["Lunch"]], ["30", "3"])
        self.assertEqual(result["Dinner"][0]["amount"], "2")
        for meal, index in (("Breakfast", 1), ("Lunch", 1), ("Dinner", 0)):
            snapshot = result[meal][index]["snapshot"]
            self.assertEqual(snapshot["cals"], "")
            self.assertEqual(snapshot["pro"], 0)
            self.assertEqual(snapshot["note"], "Keep")
        result["Breakfast"][0]["food"] = "Changed"
        self.assertEqual(meals, before)

    def test_distribution_rejects_invalid_amounts_and_row_selection(self):
        for amount in ("0", "-1", "NaN", "inf", "bad"):
            with self.subTest(amount=amount), self.assertRaises(ValueError):
                distribute_meal_entry({"Breakfast": [{"food": "Food", "amount": amount}]}, "Breakfast", 0)
        for meal, index in (("Breakfast", -1), ("Breakfast", 1), ("Snack", 0)):
            with self.subTest(meal=meal, index=index), self.assertRaises(ValueError):
                distribute_meal_entry({"Breakfast": [{"food": "Food", "amount": "8"}]}, meal, index)

    def test_distribution_preserves_nutrition_independently_of_decimal_context(self):
        meals = {"Breakfast": [{"food": "Food", "amount": "8", "snapshot": {"cals": 100}}]}
        with localcontext() as context:
            context.prec = 2
            result = distribute_meal_entry(meals, "Breakfast", 0)
            self.assertEqual(context.prec, 2)
        self.assertEqual([result[meal][0]["snapshot"]["cals"]
                          for meal in ("Breakfast", "Lunch", "Dinner")], [37.5, 37.5, 25])

    def test_edit_keeps_committed_record_until_save_and_cancel_restores_snapshot(self):
        row = MealRowState("Food", "100", snapshot={"food": "Food", "amount": "100",
            "unit": "g", "cals": 123.456}, loaded_identity=("Food", "100"), committed=True)
        row.preview(FOODS)
        original = row.record(FOODS)
        row.begin_edit(original)
        row.set_draft("Food", "200")
        row.preview(FOODS)
        self.assertEqual(row.nutrients["cals"], 400)
        self.assertEqual(row.record(FOODS), original)
        row.record(FOODS)["snapshot"]["cals"] = 999
        self.assertEqual(row.record(FOODS), original)
        self.assertTrue(row.cancel())
        row.preview(FOODS)
        self.assertEqual(row.record(FOODS), original)
        row.begin_edit(original)
        row.set_draft("Food", "200")
        row.preview(FOODS)
        row.commit()
        self.assertEqual(row.record(FOODS)["snapshot"]["cals"], 400)

    def test_invalid_capture_leaves_committed_ledger_intact(self):
        state = JournalState(foods=deepcopy(FOODS), logs={("old", "Client"): {"Breakfast": []}})
        state.rows["Breakfast"].append(MealRowState("Unknown", "100"))
        before = deepcopy(state.logs)
        with self.assertRaises(ValueError):
            state.capture_day("11Oct2026", "Client", PROFILE)
        self.assertEqual(state.logs, before)
        self.assertEqual(state.profiles, {})

    def test_pending_drafts_and_save_feedback_are_plain_state(self):
        state = JournalState()
        row = MealRowState()
        state.rows["Lunch"].append(row)
        self.assertFalse(state.has_pending_inputs())
        row.set_draft("Food", "")
        state.set_save_status(False)
        self.assertTrue(state.unsaved)
        row.set_draft("Food", "100")
        row.commit()
        state.set_save_status(False)
        self.assertFalse(state.unsaved)
        state.set_save_status(True, error=True)
        self.assertTrue(state.unsaved)
        self.assertTrue(state.save_error)

    def test_capture_preserves_weight_provenance_and_queues_today_profile_changes(self):
        state = JournalState(foods=deepcopy(FOODS), presets={"Client": dict(PROFILE)})
        row = MealRowState("Food", "100", committed=True)
        row.preview(FOODS)
        state.rows["Breakfast"].append(row)
        today = datetime.date(2026, 10, 11)
        state.capture_day("11Oct2026", "Client", PROFILE, today=today)
        self.assertFalse(state.profiles[("11Oct2026", "Client")]["weight_recorded"])
        state.weight_edited = True
        updated = dict(PROFILE, weight="151")
        state.capture_day("11Oct2026", "Client", updated, today=today)
        self.assertTrue(state.profiles[("11Oct2026", "Client")]["weight_recorded"])
        self.assertEqual(state.pending_profiles["Client"]["weight"], "151")
        self.assertNotIn("weight_recorded", state.pending_profiles["Client"])

    def test_compatibility_attributes_share_one_state_instance(self):
        owner = JournalStateOwner()
        owner.all_temp_logs = {("day", "Client"): {}}
        self.assertIs(owner.all_temp_logs, owner.journal_state.logs)
        owner._backdated_edit_context = ("day", "Client")
        self.assertEqual(owner.journal_state.unlocked_context, ("day", "Client"))
        self.assertEqual(validate_meal_input("Food", "0", FOODS), "Enter a quantity above zero.")
        self.assertEqual(validate_meal_input("Removed", "100", FOODS, ("Removed", "100")), "")


if __name__ == '__main__':
    unittest.main()
