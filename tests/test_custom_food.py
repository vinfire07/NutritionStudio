"""One-off foods use explicit nutrition and never create a food definition."""
from copy import deepcopy
import datetime
import unittest
from unittest.mock import patch

import openpyxl
from PIL import Image

from nutrition_studio.domain.custom_food import custom_food_record, validate_custom_food
from nutrition_studio.domain.state import (MealRowState, validate_meal_input, distribute_meal_entry,
                                          consolidate_meal_entry, food_in_other_meals)
from nutrition_studio.storage.sqlite import migrate_workbook, read_database, editor_table, save_editor_records
from nutrition_studio.storage.excel_exchange import export_excel
from nutrition_studio.storage.workbook import read_workbook, decode_log_rows
from nutrition_studio.exports.report import render_html_report
from nutrition_studio.exports.screenshot import save_screenshot_jpg
import tests.test_nutrition_app as support


VALUES = dict(cals=212.345678, pro=5.125, carbs=28.75, fat=6.5, fib=0)


class CustomFoodStateTests(unittest.TestCase):
    def test_custom_entry_requires_explicit_valid_nutrition_without_relaxing_database_entries(self):
        record = custom_food_record('Cafe drink', '250', 'ml', VALUES)
        self.assertEqual(validate_meal_input('Cafe drink', '250', {}, snapshot=record['snapshot']), '')
        self.assertEqual(validate_meal_input('Cafe drink', '250', {}), 'Select a saved food.')
        self.assertEqual(record['snapshot']['cals'], VALUES['cals'])
        self.assertNotEqual(record['snapshot']['entry_id'],
                            custom_food_record('Cafe drink', '250', 'ml', VALUES)['snapshot']['entry_id'])
        for field, bad_values in [('amount', ('0', '-1', 'NaN', 'inf', '')),
                                  ('cals', ('-1', 'NaN', 'inf', '', None)),
                                  ('pro', ('-1', 'NaN', 'inf', '', None))]:
            for value in bad_values:
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    custom_food_record('Cafe drink', value if field == 'amount' else '250', 'ml',
                                       {**VALUES, **({field: value} if field != 'amount' else {})})
        for name, unit in (('', 'g'), ('--', 'g'), ('Food', 'cups')):
            with self.subTest(name=name, unit=unit), self.assertRaises(ValueError):
                custom_food_record(name, '250', unit, VALUES)
        zero = custom_food_record('Zero drink', '1', 'ml', dict.fromkeys(VALUES, 0))
        validate_custom_food('Zero drink', '1', zero['snapshot'])

    def test_custom_snapshot_never_falls_back_to_same_named_database_food(self):
        record = custom_food_record('Food', '250', 'ml', VALUES)
        row = MealRowState('Food', '250', snapshot=deepcopy(record['snapshot']), committed=True)
        database = {'Food': dict(base_amount=100, unit='g', **dict.fromkeys(VALUES, 999))}
        row.preview(database)
        self.assertEqual(row.nutrients, VALUES)
        self.assertEqual(row.record(database), record)
        row.begin_edit(row.record(database))
        row.set_draft('Food', '500')
        row.preview(database)
        self.assertTrue(all(value is None for value in row.nutrients.values()))
        self.assertEqual(row.record(database), record)
        self.assertTrue(row.cancel())
        row.preview(database)
        self.assertEqual(row.record(database), record)

    def test_independent_custom_entries_and_database_foods_do_not_consolidate_by_name(self):
        first = custom_food_record('Food', '8', 'g', VALUES)
        second = custom_food_record('Food', '100', 'g', VALUES)
        ordinary = dict(food='Food', amount='10', snapshot=dict(unit='g', **VALUES))
        meals = dict(Breakfast=[first], Lunch=[second, ordinary], Dinner=[])
        self.assertFalse(food_in_other_meals(meals, 'Breakfast', 'Food', first['snapshot']))
        split = distribute_meal_entry(meals, 'Breakfast', 0)
        self.assertTrue(food_in_other_meals(split, 'Breakfast', 'Food', first['snapshot']))
        combined = consolidate_meal_entry(split, 'Dinner', 0)
        self.assertEqual(combined['Lunch'], meals['Lunch'])
        merged = combined['Dinner'][0]
        self.assertEqual(merged['amount'], '8')
        self.assertEqual(merged['snapshot']['entry_id'], first['snapshot']['entry_id'])
        for key, expected in VALUES.items():
            self.assertAlmostEqual(merged['snapshot'][key], expected)


class CustomFoodAppTests(unittest.TestCase):
    def setUp(self):
        self.case = support.NutritionRegressionTests()
        self.addCleanup(self.case.doCleanups)
        self.case.setUp()
        self.path = self.case.workbook_path.with_suffix('.sqlite')
        migrate_workbook(self.case.workbook_path, self.path)
        self.case.start_patch('nutrition_studio.app.DATABASE_PATH', self.path)
        self.app = self.case.app
        self.assertTrue(self.app.load_database())
        self.case.prepare_report()
        self.context = (self.app.date_var.get(), self.app.prof_name.get())

    def add_entry(self, meal='Lunch', name='Cafe drink', amount='250', unit='ml'):
        record = custom_food_record(name, amount, unit, VALUES)
        row = self.app.row_data[meal][-1]
        self.assertTrue(self.app._commit_custom_food(meal, row, record, self.context))
        return row, record

    def test_save_reload_copy_and_excel_migration_keep_manual_macros_without_food_definition(self):
        before = read_database(self.path)
        row, record = self.add_entry()
        self.assertEqual(self.app._macro_total('cals'), 100 + VALUES['cals'])
        loaded = read_database(self.path)
        self.assertEqual(loaded.foods, before.foods)
        self.assertEqual(loaded.journal.logs[self.context]['Lunch'], [record])
        self.assertTrue(self.app.load_database())
        row = self.app.row_data['Lunch'][0]
        self.assertEqual(self.app._meal_log_from_row(row), record)
        tomorrow = (datetime.date.today() + datetime.timedelta(days=1)).strftime('%d%b%Y')
        self.assertTrue(self.app.duplicate_logs_to(tomorrow, 'Example'))
        copied = read_database(self.path).journal.logs[(tomorrow, 'Example')]['Lunch'][0]
        self.assertEqual(copied, record)
        exported = self.path.with_name('one_off_export.xlsx')
        export_excel(self.path, exported)
        data = read_workbook(exported)
        decoded = decode_log_rows(data.log_rows, data.foods)
        snapshot = decoded.logs[self.context]['Lunch'][0]['snapshot']
        self.assertEqual(snapshot['entry_type'], 'custom')
        self.assertEqual(snapshot['entry_id'], record['snapshot']['entry_id'])
        for key in VALUES:
            self.assertEqual(float(snapshot[key]), VALUES[key])
        migrated = self.path.with_name('one_off_reimport.sqlite')
        migrate_workbook(exported, migrated)
        self.assertEqual(read_database(migrated).journal.logs, decoded.logs)
        self.assertNotIn('Cafe drink', data.foods)

    def test_custom_entry_edits_failures_retries_and_database_renames_are_independent(self):
        row, record = self.add_entry(name='Example food')
        count = len(self.app.row_data['Lunch'])
        changed = custom_food_record('Example food', '300', 'ml', {**VALUES, 'cals': 300.5},
                                     entry_id=record['snapshot']['entry_id'])
        with patch.object(self.app, 'save_temp_data_silent', return_value=False):
            self.assertFalse(self.app._commit_custom_food('Lunch', row, changed, self.context))
        self.assertEqual(len(self.app.row_data['Lunch']), count)
        self.assertTrue(self.app._commit_custom_food('Lunch', row, changed, self.context))
        self.assertEqual(len(self.app.row_data['Lunch']), count)
        definitions = editor_table(self.path, 'FoodItems')[1:]
        definitions[0][0] = 'Renamed database food'
        save_editor_records(self.path, 'FoodItems', definitions, {'Example food': 'Renamed database food'},
                            read_database(self.path).revision)
        loaded = read_database(self.path)
        self.assertEqual(loaded.journal.logs[self.context]['Lunch'][0], changed)
        self.assertEqual(loaded.journal.logs[self.context]['Breakfast'][0]['food'], 'Renamed database food')

    def test_distribution_reordering_and_reports_use_entered_amounts_and_nutrition(self):
        row, record = self.add_entry()
        self.assertTrue(self.app.transfer_food_row('Lunch', row))
        self.assertTrue(self.app._reorder_meal_row('Breakfast', 1, 0))
        self.assertEqual(self.app.row_data['Breakfast'][0]['food'].get(), 'Cafe drink')
        self.assertTrue(self.app.transfer_food_row('Breakfast', self.app.row_data['Breakfast'][0]))
        self.assertAlmostEqual(self.app._macro_total('cals'), 100 + VALUES['cals'])
        report = render_html_report(self.app._html_report_data())
        self.assertIn('Cafe drink', report)
        self.assertIn('250ml', report.replace(' ', ''))
        data = self.app._jpg_screenshot_data()
        self.assertIn({'food': 'Cafe drink', 'amount': '250ml'}, data['meals']['Breakfast'])
        snapshot = self.path.with_name('one_off.jpg')
        save_screenshot_jpg(data, snapshot)
        with Image.open(snapshot) as image:
            self.assertEqual(image.width, 1440)
        self.assertNotIn('Cafe drink', read_database(self.path).foods)

    def test_locked_changed_or_busy_context_cannot_apply_a_manual_entry(self):
        row = self.app.row_data['Lunch'][-1]
        record = custom_food_record('Food', '100', 'g', VALUES)
        before = self.path.read_bytes()
        with self.assertRaises(ValueError):
            self.app._commit_custom_food('Lunch', row, record, ('different', 'Example'))
        with patch.object(self.app, '_operation_busy', return_value=True), self.assertRaises(ValueError):
            self.app._commit_custom_food('Lunch', row, record, self.context)
        self.assertEqual(self.path.read_bytes(), before)
        yesterday = (datetime.date.today() - datetime.timedelta(days=1)).strftime('%d%b%Y')
        self.app.switch_context(yesterday, 'Example')
        before = self.path.read_bytes()
        old_context = (yesterday, 'Example')
        old_row = self.app.row_data['Lunch'][-1]
        with self.assertRaises(ValueError):
            self.app._commit_custom_food('Lunch', old_row, record, old_context)
        self.assertEqual(self.path.read_bytes(), before)
        self.app._backdated_edit_context = old_context
        self.assertTrue(self.app._commit_custom_food('Lunch', old_row, record, old_context))

    def test_excel_reimport_rename_preserves_manual_name_identity_and_custom_cells(self):
        _, record = self.add_entry(name='Example food')
        exported = self.path.with_name('with_manual.xlsx')
        export_excel(self.path, exported)
        book = openpyxl.load_workbook(exported)
        sheet = book['Logs']
        type_column = next(cell.column for cell in sheet[1] if cell.value == 'Log Entry Type')
        custom_row = next(row for row in range(2, sheet.max_row + 1)
                          if sheet.cell(row, type_column).value == 'custom')
        sheet['Z1'] = 'Extra note'
        sheet.cell(custom_row, 26, 'Retain this note')
        book.save(exported)
        book.close()
        database = self.path.with_name('reimported_with_manual.sqlite')
        migrate_workbook(exported, database)
        definitions = editor_table(database, 'FoodItems')[1:]
        definitions[0][0] = 'Renamed preset'
        save_editor_records(database, 'FoodItems', definitions, {'Example food': 'Renamed preset'},
                            read_database(database).revision)
        output = self.path.with_name('reexported_manual.xlsx')
        export_excel(database, output)
        book = openpyxl.load_workbook(output)
        try:
            sheet = book['Logs']
            custom_row = next(row for row in range(2, sheet.max_row + 1)
                              if sheet.cell(row, type_column).value == 'custom')
            self.assertEqual(sheet.cell(custom_row, 4).value, 'Example food')
            self.assertEqual(sheet.cell(custom_row, 26).value, 'Retain this note')
        finally:
            book.close()
        workbook = read_workbook(output)
        decoded = decode_log_rows(workbook.log_rows, workbook.foods)
        snapshot = decoded.logs[self.context]['Lunch'][0]['snapshot']
        self.assertEqual(snapshot['entry_id'], record['snapshot']['entry_id'])

    def test_incomplete_manual_snapshot_in_excel_is_rejected_instead_of_using_database_food(self):
        self.add_entry(name='Example food')
        exported = self.path.with_name('incomplete_manual.xlsx')
        export_excel(self.path, exported)
        book = openpyxl.load_workbook(exported)
        sheet = book['Logs']
        columns = {cell.value: cell.column for cell in sheet[1]}
        custom_row = next(row for row in range(2, sheet.max_row + 1)
                          if sheet.cell(row, columns['Log Entry Type']).value == 'custom')
        sheet.cell(custom_row, columns['Log Protein']).value = None
        book.save(exported)
        book.close()
        data = read_workbook(exported)
        with self.assertRaisesRegex(ValueError, 'Protein'):
            decode_log_rows(data.log_rows, data.foods)


if __name__ == '__main__':
    unittest.main()
