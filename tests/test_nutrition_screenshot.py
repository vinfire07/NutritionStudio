"""Daily cooking totals and their placement in the phone snapshot."""
from copy import deepcopy
from decimal import localcontext
from pathlib import Path
import tempfile
import unittest

from PIL import Image

from nutrition_studio.exports.screenshot import daily_food_totals, screenshot_layout, save_screenshot_jpg


class DailyFoodTotalsTests(unittest.TestCase):
    def test_combines_all_meals_and_duplicate_rows_in_alphabetical_order(self):
        meals = {
            "Breakfast": [{"food": "Rice", "amount": "200g"},
                          {"food": "apple", "amount": "50g"}],
            "Lunch": [{"food": "Rice", "amount": "200g"},
                      {"food": "Beans", "amount": "80g"},
                      {"food": "apple", "amount": "25g"}],
            "Dinner": [{"food": "Rice", "amount": "150g"},
                       {"food": "Rice", "amount": "50g"}],
        }
        before = deepcopy(meals)
        self.assertEqual(daily_food_totals(meals), [
            {"food": "apple", "amount": "75g"},
            {"food": "Beans", "amount": "80g"},
            {"food": "Rice", "amount": "600g"},
        ])
        self.assertEqual(meals, before)

    def test_keeps_weight_and_volume_separate_and_normalizes_unit_case(self):
        meals = {"Breakfast": [{"food": "Milk", "amount": "100ml"}],
                 "Lunch": [{"food": "Milk", "amount": "50ML"}],
                 "Dinner": [{"food": "Milk", "amount": "25g"}]}
        self.assertEqual(daily_food_totals(meals), [
            {"food": "Milk", "amount": "25g"},
            {"food": "Milk", "amount": "150ml"},
        ])

    def test_decimal_sums_remain_exact_under_a_low_precision_context(self):
        meals = {"Breakfast": [{"food": "Oil", "amount": "0.1ml"}],
                 "Lunch": [{"food": "Oil", "amount": "0.2ml"}],
                 "Dinner": [{"food": "Oil", "amount": "1e-10ml"}]}
        with localcontext() as context:
            context.prec = 2
            self.assertEqual(daily_food_totals(meals), [
                {"food": "Oil", "amount": "0.3000000001ml"}])

    def test_empty_day_has_no_food_totals(self):
        self.assertEqual(daily_food_totals({"Breakfast": [], "Lunch": [], "Dinner": []}), [])


class SnapshotFoodTotalsLayoutTests(unittest.TestCase):
    def data(self):
        return {"date": "12 Oct 2026", "client": "Example", "profile": [],
                "meals": {"Breakfast": [{"food": "Rice", "amount": "200g"}],
                          "Lunch": [{"food": "Rice", "amount": "200g"}],
                          "Dinner": [{"food": "Rice", "amount": "200g"}]},
                "energy": [], "references": [], "credit": "Developed by Enteng Veluz"}

    def test_totals_follow_dinner_before_references_and_render_to_jpg(self):
        data = self.data()
        before = deepcopy(data)
        with tempfile.TemporaryDirectory() as directory:
            for width in (720, 1440):
                with self.subTest(width=width):
                    dimensions, operations = screenshot_layout(data, width=width)
                    labels = [operation[2] for operation in operations if operation[0] == "text"]
                    dinner = labels.index("03 DINNER")
                    totals = labels.index("DAILY FOOD TOTALS — ALL MEALS")
                    references = labels.index("NUTRITION REFERENCES")
                    self.assertLess(dinner, totals)
                    self.assertLess(totals, references)
                    self.assertEqual(labels[totals:references],
                                     ["DAILY FOOD TOTALS — ALL MEALS", "Food Item", "Total Amount", "Rice", "600g"])
                    self.assertEqual(labels.count("200g"), 3)
                    self.assertEqual([label for label in labels if label[:2] in ('01', '02', '03')],
                                     ['01 BREAKFAST', '02 LUNCH', '03 DINNER'])
                    self.assertFalse(any(op[0] == 'rectangle' for op in operations))
                    text_operations = [op for op in operations if op[0] == 'text']
                    summary_text = text_operations[totals:references]
                    top = summary_text[0][1][1]
                    self.assertEqual([op[2] for op in summary_text], labels[totals:references])
                    total_amount = next(op for op in summary_text if op[2] == '600g')
                    self.assertIn('bold', total_amount[3].getname()[1].lower())
                    divider = next(op for op in operations if op[0] == 'rule' and op[2])
                    dinner_text = next(op for op in operations if op[0] == 'text' and op[2] == '03 DINNER')
                    self.assertLess(dinner_text[1][1], divider[1][1])
                    self.assertLess(divider[1][1], top)
                    self.assertEqual(divider[4], dinner_text[4])
                    for kind, (x, y, *rest), value, font, color in operations:
                        if kind == "text":
                            self.assertGreaterEqual(x, 0)
                            self.assertLessEqual(x + font.getlength(value), width)
                            self.assertLess(y + font.size, dimensions[1])
                    path = Path(directory) / f"snapshot_{width}.jpg"
                    save_screenshot_jpg(data, path, width=width)
                    with Image.open(path) as image:
                        self.assertEqual(image.format, "JPEG")
                        self.assertEqual(image.size, dimensions)
                        image.load()
                        # Check the decoded JPG, not only its drawing commands.
                        background = image.getpixel((width // 2, top - round(12 * width / 1440)))
                        self.assertTrue(all(channel >= 250 for channel in background))
        self.assertEqual(data, before)

    def test_empty_day_still_shows_an_explicit_totals_section(self):
        data = self.data()
        data["meals"] = {meal: [] for meal in data["meals"]}
        labels = [op[2] for op in screenshot_layout(data)[1] if op[0] == "text"]
        start, end = labels.index("DAILY FOOD TOTALS — ALL MEALS"), labels.index("NUTRITION REFERENCES")
        self.assertEqual(labels[start:end],
                         ["DAILY FOOD TOTALS — ALL MEALS", "Food Item", "Total Amount", "No foods logged"])
