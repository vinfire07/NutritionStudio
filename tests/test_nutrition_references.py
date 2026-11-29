"""Guideline boundaries and consistent range/target interpretation."""
from copy import deepcopy
import unittest

from nutrition_studio.domain.calculations import (
    compute_adult_nutrition_targets, macro_reference_status, macro_energy_range,
    calculation_breakdown_sections,
)
from nutrition_studio.exports.report import render_html_report
from nutrition_studio.exports.screenshot import screenshot_layout
from tests.test_nutrition_report import ReportFixture


PROFILE = dict(weight_lbs=147.2, height_cm=157, age=33, gender="Male",
               activity="Moderate Exercise (3-5 days/week)", body_fat_percent=21.7)


class NutritionReferenceTests(unittest.TestCase):
    def target(self, **changes):
        return compute_adult_nutrition_targets(**(PROFILE | dict(goal="Lose Weight") | changes))

    def status(self, result, key, grams, percent=0):
        return macro_reference_status(key, percent, grams,
            cals_lower=result['calorie_lower'], cals_upper=result['calorie_upper'],
            fat_lower_limit=result['fat_lower'], fat_upper_limit=result['fat_upper'])

    def test_example_uses_deficit_target_for_both_ranges(self):
        result = self.target()
        self.assertAlmostEqual(result['macros']['cals'], 1975.26, places=2)
        self.assertAlmostEqual(result['carb_lower'], 222.22, places=2)
        self.assertAlmostEqual(result['carb_upper'], 321.0, places=1)
        self.assertAlmostEqual(result['fat_lower'], 43.89, places=2)
        self.assertAlmostEqual(result['fat_upper'], 76.82, places=2)
        self.assertEqual(result['macros']['fib'], 38)
        # Existing protein, fat allocation and residual carb calculations retained.
        macros = result['macros']
        self.assertAlmostEqual(macros['pro'], 120.18, places=2)
        self.assertAlmostEqual(macros['fat'], 65.84, places=2)
        self.assertAlmostEqual(macros['carbs'], 225.49, places=2)
        self.assertAlmostEqual(macros['pro'] * 4 + macros['carbs'] * 4 + macros['fat'] * 9,
                               macros['cals'])

    def test_range_endpoints_are_inclusive_and_ignore_progress_percent(self):
        result = self.target()
        for key, prefix in (('carbs', 'carb'), ('fat', 'fat')):
            lower, upper = result[prefix + '_lower'], result[prefix + '_upper']
            for grams in (lower, (lower + upper) / 2, upper):
                with self.subTest(key=key, grams=grams):
                    self.assertEqual(self.status(result, key, grams, percent=1),
                                     '✅ Within Reference Range')
            self.assertIn('Below', self.status(result, key, lower - 0.000001, percent=120))
            self.assertIn('Above', self.status(result, key, upper + 0.000001, percent=80))
        # >110% carb target can be within the guideline band.
        self.assertEqual(self.status(result, 'carbs', result['macros']['carbs'] * 1.2, 120),
                         '✅ Within Reference Range')
        self.assertEqual(self.status(result, 'fat', 43.9, 67), '✅ Within Reference Range')

    def test_fiber_age_sex_boundaries_and_no_upper_status(self):
        for age, male, female in ((18, 38, 26), (19, 38, 25), (50.99, 38, 25),
                                 (51, 30, 21), (120, 30, 21)):
            for gender, expected in (('Male', male), ('Female', female)):
                with self.subTest(age=age, gender=gender):
                    result = self.target(age=age, gender=gender)
                    self.assertEqual(result['macros']['fib'], expected)
                    self.assertIn('Below', self.status(result, 'fib', expected - .01, 99.9))
                    self.assertEqual(self.status(result, 'fib', expected, 100), '✅ Reference Met')
                    self.assertEqual(self.status(result, 'fib', expected * 2, 200), '✅ Reference Met')

    def test_goal_changes_range_but_not_fiber_and_unlogged_does_not_change_targets(self):
        previous = 0
        for goal in ('Lose Weight', 'Maintain Weight', 'Gain Weight'):
            result = self.target(goal=goal)
            self.assertGreater(result['carb_lower'], previous)
            previous = result['carb_lower']
            self.assertEqual(result['macros']['fib'], 38)
            self.assertEqual(self.target(goal=goal, adjustment_kcal=1000), result)
            for key in ('carbs', 'fat'):
                factor, divisor = ((.45, 4) if key == 'carbs' else (.20, 9))
                self.assertAlmostEqual(macro_energy_range(key, result['macros']['cals'])[0],
                                       result['macros']['cals'] * factor / divisor)

    def test_breakdown_explains_basis_and_fiber_ai(self):
        sections = dict(calculation_breakdown_sections(**PROFILE, goal='Lose Weight',
                                                       logged_kcal=1543, unlogged_kcal=100))
        self.assertIn('45-65% of goal-adjusted calories', sections['7. Carbohydrate reference'])
        self.assertIn('not BMR', sections['7. Carbohydrate reference'])
        self.assertIn('adequate intake = 38.0', sections['8. Fiber reference'])
        self.assertNotIn('(TDEE / 1,000)', sections['8. Fiber reference'])


class ReferenceExportTests(ReportFixture, unittest.TestCase):
    def test_html_status_notes_and_range_match_and_snapshot_shows_targets_separately(self):
        app = self.case.app
        result = compute_adult_nutrition_targets(**PROFILE, goal='Lose Weight')
        app.prof_age.set('33')
        app.prof_gender.set('Male')
        app.prof_weight.set('147.2')
        app.prof_height.set('157')
        app.prof_bf.set('21.7')
        app.prof_goal.set('Lose Weight')
        app.target_macros = result['macros']
        app.base_tdee = result['tdee']
        app.cals_lower, app.cals_upper = result['calorie_lower'], result['calorie_upper']
        app.fat_lower_limit, app.fat_upper_limit = result['fat_lower'], result['fat_upper']
        app._logged_totals.update(carbs=result['macros']['carbs'] * 1.2, fat=43.9, fib=38)
        data = app._html_report_data()
        before = deepcopy(data)
        html = render_html_report(data)
        self.assertIn('222.2–321.0', html)
        self.assertIn('43.9–76.8', html)
        self.assertIn('Carbohydrates are <em>Within Reference Range</em>', html)
        self.assertIn('120%', html)
        self.assertIn('adequate intake = 38.0', html)
        self.assertNotIn('general energy-based reference', html)
        self.assertEqual(data, before)
        snapshot = app._jpg_screenshot_data()
        self.assertEqual(snapshot['references'][-1][2], '38.0')
        self.assertEqual(snapshot['references'][2][3], '120%')
        self.assertNotIn('reference_ranges', snapshot)
        for width in (720, 1440):
            size, operations = screenshot_layout(snapshot, width)
            labels = [operation[2] for operation in operations if operation[0] == 'text']
            self.assertNotIn('Carbs range (g)', labels)
            self.assertNotIn('Fat range (g)', labels)
            self.assertFalse(any('Ranges use goal-adjusted calories' in label for label in labels))
            self.assertIn('% Target', labels)
            self.assertEqual(labels[-2:], ['Generated by Nutrition Studio App', snapshot['credit']])
            for kind, (x, y, *rest), value, font, _ in operations:
                if kind == 'text':
                    self.assertGreaterEqual(x, 0)
                    self.assertLessEqual(x + font.getlength(value), width)
                    self.assertLess(y + font.size, size[1])


if __name__ == '__main__':
    unittest.main()
