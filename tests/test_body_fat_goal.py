"""Body-fat goal math, optional profile persistence, and export integration."""
from copy import deepcopy
import datetime
from pathlib import Path
import unittest

from nutrition_studio.domain.body_fat_goal import estimate_body_fat_goal, optional_target_body_fat
from nutrition_studio.storage.sqlite import read_database, editor_table, save_editor_records, database_revision
from nutrition_studio.storage.excel_exchange import export_excel
from nutrition_studio.storage.workbook import read_workbook, decode_log_rows, parse_profile_rows, PROFILE_FIELDS
from nutrition_studio.exports.report import render_html_report
from nutrition_studio.exports.screenshot import screenshot_layout, save_screenshot_jpg
from tests import test_nutrition_sqlite as sqlite_support
from tests.test_nutrition_report import ReportFixture


class BodyFatGoalMathTests(unittest.TestCase):
    def estimate(self, **changes):
        values = dict(weight_lbs=147, body_fat_percent=21.6, target_body_fat=13,
                      planned_deficit=393, start_date=datetime.date(2026, 10, 17))
        return estimate_body_fat_goal(**(values | changes))

    def test_corrected_example_preserves_lean_mass_and_rounds_days_up(self):
        result = self.estimate()
        self.assertEqual(result.status, 'estimated')
        self.assertAlmostEqual(result.lean_lbs, 115.248)
        self.assertAlmostEqual(result.target_lbs, 132.468965517)
        self.assertAlmostEqual(result.loss_lbs, 14.531034483)
        self.assertAlmostEqual(result.calorie_equivalent, 50858.6206897)
        self.assertEqual(result.days, 130)
        self.assertEqual(result.date, datetime.date(2027, 2, 24))
        self.assertAlmostEqual(result.target_lbs * (1 - result.target / 100), result.lean_lbs)

    def test_optional_missing_invalid_reached_and_nonpositive_deficit(self):
        self.assertEqual(self.estimate(target_body_fat='').status, 'not_set')
        for field in ('weight_lbs', 'body_fat_percent', 'target_body_fat'):
            for value in ('invalid', 'nan', 'inf', 0, -1):
                with self.subTest(field=field, value=value):
                    self.assertEqual(self.estimate(**{field: value}).status, 'unavailable')
        for value in (100, 101):
            self.assertEqual(self.estimate(target_body_fat=value).status, 'unavailable')
        self.assertEqual(self.estimate(body_fat_percent='').status, 'unavailable')
        for value in (0, -393, None, 'nan'):
            result = self.estimate(planned_deficit=value)
            self.assertEqual(result.status, 'unavailable')
            self.assertIsNone(result.date)
            self.assertGreater(result.loss_lbs, 0)
        for value in (21.6, 25):
            result = self.estimate(target_body_fat=value, planned_deficit=0)
            self.assertEqual(result.status, 'reached')
            self.assertEqual(result.loss_lbs, 0)
            self.assertIsNone(result.date)

    def test_selected_date_overflow_and_precision(self):
        first = self.estimate(start_date='17Oct2026')
        second = self.estimate(start_date='18Oct2026')
        self.assertEqual(second.date - first.date, datetime.timedelta(days=1))
        for date in ('invalid', None, datetime.date.max):
            self.assertEqual(self.estimate(start_date=date).status, 'unavailable')
        self.assertEqual(self.estimate(planned_deficit=1e-300).status, 'unavailable')
        self.assertEqual(optional_target_body_fat('13.125'), '13.125')


class BodyFatGoalStorageTests(unittest.TestCase):
    setUp = sqlite_support.SQLiteTests.setUp
    use_app = sqlite_support.SQLiteTests.use_app

    def test_legacy_workbook_backend_saves_target_without_losing_other_fields(self):
        app = self.case.app
        app.prof_target_bf.set('13.125')
        self.assertTrue(app.update_profile())
        loaded = read_workbook(self.xlsx)
        self.assertEqual(loaded.profiles['Example']['target_bodyfat'], '13.125')
        day = (app.date_var.get(), 'Example')
        journal = decode_log_rows(loaded.log_rows, loaded.foods)
        self.assertEqual(journal.profiles[day]['target_bodyfat'], '13.125')
        self.assertTrue(app.load_database())
        self.assertEqual(app.prof_target_bf.get(), '13.125')

    def test_target_survives_day_save_reload_and_excel_round_trip_without_rewriting_history(self):
        app = self.use_app()
        before = deepcopy(app.daily_profiles)
        app.prof_target_bf.set('13.125')
        self.assertTrue(app.update_profile())
        day = (app.date_var.get(), app.prof_name.get())
        loaded = read_database(self.path)
        self.assertEqual(loaded.profiles['Example']['target_bodyfat'], '13.125')
        self.assertEqual(loaded.journal.profiles[day]['target_bodyfat'], '13.125')
        for key, values in before.items():
            if key != day:
                self.assertEqual(loaded.journal.profiles[key], values)
        self.assertTrue(app.load_database())
        self.assertEqual(app.prof_target_bf.get(), '13.125')
        exported = self.path.with_name('goal_export.xlsx')
        export_excel(self.path, exported)
        workbook = read_workbook(exported)
        self.assertEqual(workbook.profiles['Example']['target_bodyfat'], '13.125')
        self.assertEqual(decode_log_rows(workbook.log_rows, workbook.foods).profiles[day]['target_bodyfat'], '13.125')
        app.prof_target_bf.set('')
        self.assertTrue(app.update_profile())
        self.assertFalse(read_database(self.path).profiles['Example'].get('target_bodyfat'))
        self.assertEqual(self.xlsx.read_bytes(), self.source)

    def test_editor_target_and_clear_preserve_birth_date_and_day_snapshots(self):
        table = editor_table(self.path, 'Profiles')
        row = table[1]
        row[table[0].index('TargetBodyFat')] = '13'
        row[table[0].index('Birth date')] = '1990-01-02'
        history = read_database(self.path).journal
        save_editor_records(self.path, 'Profiles', table[1:], {}, database_revision(self.path))
        loaded = read_database(self.path)
        self.assertEqual(loaded.profiles['Example']['target_bodyfat'], '13')
        self.assertEqual(loaded.profiles['Example']['birthday'], '1990-01-02')
        self.assertEqual(loaded.journal, history)
        row[table[0].index('TargetBodyFat')] = ''
        save_editor_records(self.path, 'Profiles', table[1:], {}, loaded.revision)
        self.assertNotIn('target_bodyfat', read_database(self.path).profiles['Example'])

    def test_target_does_not_become_missing_current_body_fat_when_importing(self):
        headings = [field[1] for field in PROFILE_FIELDS] + ['Target Body Fat (%)']
        row = ['Example', 'Male', 33, 157, 147, 'Sedentary (office job)', 'Lose Weight', '', 0, 13]
        profile = parse_profile_rows([headings, row])['Example']
        self.assertEqual(profile['target_bodyfat'], '13')
        self.assertEqual(profile['bodyfat'], '')

    def test_historical_target_remains_frozen_and_blank_legacy_target_is_not_inherited(self):
        app = self.use_app()
        app.prof_target_bf.set('13')
        self.assertTrue(app.update_profile())
        old_date = '01Jan2020'
        app.daily_profiles[(old_date, 'Example')] = dict(app.profiles_db['Example'], target_bodyfat='18')
        self.assertTrue(app.switch_context(old_date, 'Example'))
        self.assertEqual(app.prof_target_bf.get(), '18')
        app.daily_profiles[(old_date, 'Example')].pop('target_bodyfat')
        self.assertTrue(app.switch_context(old_date, 'Example', capture_old=False))
        self.assertEqual(app.prof_target_bf.get(), '')


class BodyFatGoalExportTests(ReportFixture, unittest.TestCase):
    def configure(self):
        app = self.case.app
        app.prof_goal.set('Lose Weight')
        app.prof_bf.set('21.6')
        app.prof_target_bf.set('13')
        app.date_var.set('17Oct2026')
        from nutrition_studio.domain.calculations import compute_adult_nutrition_targets
        target = compute_adult_nutrition_targets(weight_lbs=app.prof_weight.get(), height_cm=app.prof_height.get(),
            age=app.prof_age.get(), gender=app.prof_gender.get(), activity=app.prof_activity.get(),
            goal='Lose Weight', body_fat_percent=21.6)
        app.target_macros = target['macros']
        app.base_tdee = target['tdee']
        app.cals_lower, app.cals_upper = target['calorie_lower'], target['calorie_upper']
        app.fat_lower_limit, app.fat_upper_limit = target['fat_lower'], target['fat_upper']
        return app

    def test_exports_match_ui_model_and_ignore_current_logged_intake(self):
        app = self.configure()
        before = deepcopy(app.target_macros)
        result = app._body_fat_goal_estimate()
        data = app._html_report_data()
        html = render_html_report(data)
        self.assertIn('Body Fat Goal Estimate', html)
        self.assertIn(result.date.strftime('%d %b %Y'), html)
        self.assertIn('10. Body Fat Goal Estimate', html)
        self.assertIn('Lean mass = weight', html)
        self.assertLess(html.index('class="body-fat-goal-panel"'), html.index('<section class="section" id="daily-overview"'))
        app._logged_totals['cals'] = app.base_tdee + 1000
        app.prof_unlogged.set('500')
        self.assertEqual(app._body_fat_goal_estimate(), result)
        self.assertEqual(app.target_macros, before)
        data = app._jpg_screenshot_data()
        self.assertFalse(any('Based on planned deficit' in line for line in data['profile']))
        self.assertTrue(any(result.date.strftime('%d %b %Y') in line for line in data['profile']))
        goal_index = next(i for i, text in enumerate(data['profile']) if text.startswith('Goal:'))
        self.assertTrue(data['profile'][goal_index + 1].startswith('Body fat goal:'))
        for width in (720, 1440):
            dimensions, operations = screenshot_layout(data, width)
            for kind, (x, y, *rest), text, font, _ in operations:
                if kind == 'text':
                    self.assertGreaterEqual(x, 0)
                    self.assertLessEqual(x + font.getlength(text), width)
                    self.assertLess(y + font.size, dimensions[1])
            save_screenshot_jpg(data, Path(self.case.temp.name) / f'body_goal_{width}.jpg', width)

    def test_optional_unavailable_and_reached_exports(self):
        app = self.configure()
        app.prof_target_bf.set('')
        self.assertNotIn('<aside class="body-fat-goal-panel"', render_html_report(app._html_report_data()))
        self.assertFalse(any(line.startswith('Body fat goal:') for line in app._jpg_screenshot_data()['profile']))
        app.prof_target_bf.set('13')
        app.prof_goal.set('Maintain Weight')
        app.target_macros['cals'] = app.base_tdee
        self.assertIn('Estimate unavailable', render_html_report(app._html_report_data()))
        self.assertTrue(any('Estimate unavailable' in line for line in app._jpg_screenshot_data()['profile']))
        app.prof_target_bf.set('25')
        self.assertIn('Target reached', render_html_report(app._html_report_data()))
        self.assertTrue(any('Target reached' in line for line in app._jpg_screenshot_data()['profile']))
