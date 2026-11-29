"""Contracts for GUI-independent modules and captured export data."""
import datetime
import subprocess
import sys
import unittest
from copy import deepcopy
from pathlib import Path

import nutrition_studio.exports.report
import nutrition_studio.settings
import nutrition_studio.storage.workbook
from tests.test_nutrition_report import ReportFixture


class ModuleBoundaryTests(unittest.TestCase):
    def test_data_modules_import_without_tk_or_main_app_from_another_directory(self):
        root = Path(__file__).resolve().parents[1]
        script = r'''
import importlib.abc
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
class RejectUI(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in {'tkinter', 'ttkbootstrap', 'tkcalendar', 'nutrition_app'} or fullname == 'nutrition_studio.app' or fullname.startswith('nutrition_studio.ui'):
            raise AssertionError('Data module attempted to import UI: ' + fullname)
sys.meta_path.insert(0, RejectUI())
import nutrition_studio.domain.calculations
import nutrition_studio.domain.body_fat_goal
import nutrition_studio.domain.metrics
import nutrition_studio.domain.state
import nutrition_studio.domain.custom_food
import nutrition_studio.domain.profiles
import nutrition_studio.settings
import nutrition_studio.storage.workbook
import nutrition_studio.exports.report
import nutrition_studio.exports.screenshot
import nutrition_studio.tasks
import nutrition_studio.diagnostics
import nutrition_studio.storage.sqlite
import nutrition_studio.storage.repository
import nutrition_studio.storage.excel_exchange
import nutrition_studio.guide
assert nutrition_studio.settings.APP_DIR == Path(sys.argv[1])
assert nutrition_studio.settings.WORKBOOK_PATH == Path(sys.argv[1]) / 'archives' / 'nutrition_app.xlsx'
assert nutrition_studio.settings.DATABASE_PATH == Path(sys.argv[1]) / 'data' / 'nutrition_app.sqlite'
assert nutrition_studio.settings.client_report_directory('Example') == Path(sys.argv[1]) / 'exports' / 'Example_Reports'
assert nutrition_studio.settings.client_snapshot_directory('Example') == Path(sys.argv[1]) / 'exports' / 'Example_Snapshots'
'''
        result = subprocess.run([sys.executable, '-B', '-c', script, str(root)],
            cwd=root.parent, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)


class ModuleDataTests(ReportFixture, unittest.TestCase):
    def test_report_preserves_literal_template_tokens_in_user_text(self):
        data = self.case.app._html_report_data()
        data.client_name = 'Client {{TOTAL_CALS}}'
        data.meals['Breakfast'][0]['food'] = 'Food {{CALS_TARGET}} & sauce'
        rendered = nutrition_studio.exports.report.render_html_report(data)
        self.assertIn('Client {{TOTAL_CALS}}', rendered)
        self.assertIn('Food {{CALS_TARGET}} &amp; sauce', rendered)

    def test_report_capture_is_independent_of_later_ui_edits_and_rendering_is_pure(self):
        app = self.case.app
        data = app._html_report_data()
        original = deepcopy(data)
        timestamp = datetime.datetime(2026, 10, 10, 12, 0)
        rendered = nutrition_studio.exports.report.render_html_report(data, generated_at=timestamp)
        app.prof_name.set('Changed after capture')
        app.prof_weight.set('200')
        app.row_data['Breakfast'][0]['food'].set('Changed food')
        app.target_macros['pro'] = 999
        app.daily_profiles.clear()
        self.assertEqual(nutrition_studio.exports.report.render_html_report(data, generated_at=timestamp), rendered)
        self.assertEqual(data, original)
        self.assertNotIn('Changed after capture', rendered)
        self.assertIn('10 Oct 2026, 12:00 PM', rendered)

    def test_storage_read_and_decode_do_not_require_app_state_or_modify_workbook(self):
        path = self.case.workbook_path
        before = path.read_bytes()
        loaded = nutrition_studio.storage.workbook.read_workbook(path)
        saved = deepcopy(loaded)
        journal = nutrition_studio.storage.workbook.decode_log_rows(loaded.log_rows, loaded.foods)
        self.assertEqual(loaded, saved)
        self.assertEqual(path.read_bytes(), before)
        self.assertIn('Example food', loaded.foods)
        self.assertIn('Example', loaded.profiles)
        self.assertTrue(journal.logs)
        records = nutrition_studio.storage.workbook.serialize_log_records(journal.logs, journal.profiles)
        self.assertTrue(any(str(row[2]).lstrip("'") == 'Breakfast' for row in records))


if __name__ == '__main__':
    unittest.main()
