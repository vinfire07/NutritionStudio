"""SQLite production workflows; all files and migrations use temporary copies."""
from contextlib import closing
from copy import deepcopy
from pathlib import Path
import hashlib
import datetime
import sqlite3
import unittest
from unittest.mock import patch
import openpyxl

import nutrition_studio.app as app_module
from nutrition_studio.storage.sqlite import (migrate_workbook, read_database, save_database_data, database_revision,
    save_editor_records, editor_table, backup_database, ensure_database)
from nutrition_studio.storage.excel_exchange import export_excel
from nutrition_studio.storage.workbook import read_workbook, decode_log_rows
from nutrition_studio.domain.profiles import profile_age
import tests.test_nutrition_app as regression


class SQLiteTests(unittest.TestCase):
    def setUp(self):
        self.case = regression.NutritionRegressionTests("test_restore_keeps_historical_snapshot_with_real_tcl_traces")
        self.addCleanup(self.case.doCleanups)
        self.case.setUp()
        self.xlsx = self.case.workbook_path
        self.path = self.xlsx.with_suffix(".sqlite")
        self.source = self.xlsx.read_bytes()
        self.result = migrate_workbook(self.xlsx, self.path)

    def save(self, loaded, contexts=None):
        context = next(iter(loaded.journal.logs))
        return save_database_data(self.path, revision=loaded.revision, contexts=contexts or {context},
            logs=loaded.journal.logs, profiles=loaded.journal.profiles, profile_updates={},
            date=context[0], profile=context[1], geometry="1000x700", dark_mode=False)

    def use_app(self):
        self.case.start_patch("nutrition_studio.app.DATABASE_PATH", self.path)
        self.assertTrue(self.case.app.load_database())
        return self.case.app

    def test_birthday_survives_editor_journal_save_and_excel_exchange(self):
        rows = editor_table(self.path, "Profiles")[1:]
        rows[0][-1] = "1990-01-02"
        before = read_database(self.path)
        save_editor_records(self.path, "Profiles", rows, {}, before.revision)
        loaded = read_database(self.path)
        self.assertEqual(loaded.profiles["Example"]["birthday"], "1990-01-02")
        self.assertEqual(loaded.profiles["Example"]["age"], profile_age({"birthday": "1990-01-02"}))
        self.assertEqual(loaded.journal, before.journal)
        app = self.use_app()
        self.assertEqual(app.prof_age.get(), profile_age(loaded.profiles["Example"]))
        app.prof_weight.set("160")
        self.assertTrue(app.update_profile())
        self.assertEqual(read_database(self.path).profiles["Example"]["birthday"], "1990-01-02")
        exported = self.path.parent / "birthday_export.xlsx"
        export_excel(self.path, exported)
        self.assertEqual(read_workbook(exported).profiles["Example"]["birthday"], "1990-01-02")
        book = openpyxl.load_workbook(exported)
        try:
            headings = [cell.value for cell in book["Profiles"][1]]
            self.assertIn("Birth date", headings)
            self.assertNotIn("Birthday", headings)
        finally:
            book.close()
        self.assertEqual(self.xlsx.read_bytes(), self.source)

    def test_birthday_does_not_rewrite_historical_age_but_future_context_uses_its_date(self):
        rows = editor_table(self.path, "Profiles")[1:]
        rows[0][-1] = "1990-01-02"
        save_editor_records(self.path, "Profiles", rows, {}, database_revision(self.path))
        app = self.use_app()
        past = "01Jan2020"
        app.daily_profiles[(past, "Example")] = {**app.profiles_db["Example"], "age": "27"}
        app.switch_context(past, "Example")
        self.assertEqual(app.prof_age.get(), "27")
        future = datetime.date.today().replace(year=datetime.date.today().year + 2, month=1, day=2)
        app.switch_context(future.strftime("%d%b%Y"), "Example")
        self.assertEqual(app.prof_age.get(), str(future.year - 1990))

    def test_excel_date_cell_birthdays_migrate_without_altering_historical_snapshots(self):
        book = openpyxl.load_workbook(self.xlsx)
        sheet = book["Profiles"]
        sheet.cell(1, 10, "Birthday")
        sheet.cell(2, 10, datetime.datetime(1990, 1, 2))
        book.save(self.xlsx)
        book.close()
        destination = self.xlsx.with_name("birthdays.sqlite")
        migrate_workbook(self.xlsx, destination)
        source = read_workbook(self.xlsx)
        loaded = read_database(destination)
        self.assertEqual(loaded.profiles, source.profiles)
        self.assertEqual(loaded.journal, decode_log_rows(source.log_rows, source.foods))

    def test_migration_preserves_all_parsed_data_archive_and_original(self):
        loaded = read_database(self.path)
        source = read_workbook(self.xlsx)
        journal = decode_log_rows(source.log_rows, source.foods)
        self.assertEqual(loaded.foods, source.foods)
        self.assertEqual(loaded.profiles, source.profiles)
        self.assertEqual(loaded.journal, journal)
        with closing(sqlite3.connect(self.path)) as connection:
            digest, contents = connection.execute("SELECT sha256,contents FROM workbook_archive").fetchone()
            self.assertEqual(digest, hashlib.sha256(self.source).hexdigest())
            self.assertEqual(contents, self.source)
            self.assertEqual(connection.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        self.assertEqual(self.xlsx.read_bytes(), self.source)

    def test_existing_database_is_never_overwritten_or_reimported(self):
        original = self.path.read_bytes()
        with self.assertRaises(FileExistsError):
            migrate_workbook(self.xlsx, self.path)
        self.xlsx.write_bytes(b"Changed external workbook")
        ensure_database(self.path, self.xlsx)
        self.assertEqual(self.path.read_bytes(), original)

    def test_failed_migration_does_not_publish_partial_database(self):
        destination = self.path.with_name("failed.sqlite")
        with patch("nutrition_studio.storage.sqlite._write_day", side_effect=ValueError("bad data")):
            with self.assertRaises(ValueError):
                migrate_workbook(self.xlsx, destination)
        self.assertFalse(destination.exists())
        self.assertFalse(list(destination.parent.glob(".nutrition_migration_*")))
        self.assertEqual(self.xlsx.read_bytes(), self.source)

    def test_cannot_open_missing_corrupt_or_wrong_schema_database(self):
        missing = self.path.with_name("missing.sqlite")
        with self.assertRaises(sqlite3.OperationalError): read_database(missing)
        self.assertFalse(missing.exists())
        wrong = self.path.with_name("wrong.sqlite")
        with closing(sqlite3.connect(wrong)) as connection: connection.execute("CREATE TABLE other(value)")
        with self.assertRaises(ValueError): read_database(wrong)
        wrong.write_bytes(b"Not SQLite")
        with self.assertRaises(sqlite3.DatabaseError): read_database(wrong)

    def test_transaction_failure_rolls_back_and_stale_writes_are_rejected(self):
        loaded = read_database(self.path)
        key = next(iter(loaded.journal.logs))
        loaded.journal.logs[key]["Breakfast"][0]["amount"] = "200"
        before = self.path.read_bytes()
        with patch("nutrition_studio.storage.sqlite.commit_transaction", side_effect=OSError("commit failed")):
            with self.assertRaises(OSError): self.save(loaded)
        self.assertEqual(self.path.read_bytes(), before)
        self.save(loaded)
        with self.assertRaisesRegex(ValueError, "changed outside"): self.save(loaded)

    def test_external_sql_edit_is_detected_and_locked_database_fails_safely(self):
        loaded = read_database(self.path)
        with closing(sqlite3.connect(self.path)) as other:
            other.execute("UPDATE profiles SET payload=payload || ' ' WHERE name='Example'")
            other.commit()
        with self.assertRaisesRegex(ValueError, "changed outside"): self.save(loaded)
        loaded = read_database(self.path)
        with closing(sqlite3.connect(self.path)) as lock:
            lock.execute("BEGIN IMMEDIATE")
            with self.assertRaises(sqlite3.OperationalError): self.save(loaded)
            lock.rollback()

    def test_save_updates_only_selected_day_and_preserves_other_rowids(self):
        loaded = read_database(self.path)
        key = next(iter(loaded.journal.logs))
        other = ("01Jan2020", key[1])
        loaded.journal.logs[other] = deepcopy(loaded.journal.logs[key])
        self.save(loaded, {other})
        loaded = read_database(self.path)
        with closing(sqlite3.connect(self.path)) as connection:
            before = connection.execute("SELECT rowid,payload FROM meal_logs WHERE date='2020-01-01'").fetchall()
        loaded.journal.logs[key]["Breakfast"][0]["amount"] = "101"
        self.save(loaded, {key})
        with closing(sqlite3.connect(self.path)) as connection:
            self.assertEqual(connection.execute("SELECT rowid,payload FROM meal_logs WHERE date='2020-01-01'").fetchall(), before)

    def test_editor_food_flags_sort_inputs_and_renames_preserve_snapshots(self):
        table = editor_table(self.path, "FoodItems")
        table[1][0] = "Renamed food"
        table[1][-2:] = ["Y", "Y"]
        before = read_database(self.path)
        save_editor_records(self.path, "FoodItems", table[1:], {"Example food": "Renamed food"}, before.revision)
        loaded = read_database(self.path)
        self.assertTrue(loaded.foods["Renamed food"]["has_default"])
        self.assertTrue(loaded.foods["Renamed food"]["is_hidden"])
        row = next(iter(loaded.journal.logs.values()))["Breakfast"][0]
        self.assertEqual(row["food"], "Renamed food")
        self.assertEqual(row["snapshot"]["food"], "Renamed food")
        self.assertEqual(row["snapshot"]["cals"], "100")
        self.assertEqual(self.xlsx.read_bytes(), self.source)

    def test_editor_profile_rename_moves_history_and_retains_weight_marker(self):
        app = self.use_app()
        app.prof_weight.set("151")
        self.assertTrue(app.save_temp_data_silent())
        data = read_database(self.path)
        table = editor_table(self.path, "Profiles")
        table[1][0] = "Renamed client"
        save_editor_records(self.path, "Profiles", table[1:], {"Example": "Renamed client"}, data.revision)
        loaded = read_database(self.path)
        self.assertIn("Renamed client", loaded.profiles)
        self.assertTrue(all(client == "Renamed client" for _, client in loaded.journal.logs))
        self.assertTrue(next(iter(loaded.journal.profiles.values()))["weight_recorded"])

    def test_editor_duplicate_validation_and_save_failure_keep_database_intact(self):
        table = editor_table(self.path, "FoodItems")
        before = self.path.read_bytes()
        with self.assertRaises(ValueError):
            save_editor_records(self.path, "FoodItems", [table[1], table[1]], {}, database_revision(self.path))
        self.assertEqual(self.path.read_bytes(), before)
        with patch("nutrition_studio.storage.sqlite.commit_transaction", side_effect=OSError("failure")):
            with self.assertRaises(OSError):
                save_editor_records(self.path, "FoodItems", [], {}, database_revision(self.path))
        self.assertEqual(self.path.read_bytes(), before)

    def test_backup_restores_complete_data_and_archive(self):
        target = self.path.with_name("backup.sqlite")
        backup_database(self.path, target)
        backup = read_database(target)
        original = read_database(self.path)
        self.assertEqual(backup.foods, original.foods)
        self.assertEqual(backup.journal, original.journal)
        with self.assertRaises(ValueError): backup_database(self.path, self.path)

    def test_excel_export_round_trip_and_original_protection(self):
        target = self.path.with_name("export.xlsx")
        export_excel(self.path, target)
        exported = read_workbook(target)
        loaded = read_database(self.path)
        self.assertEqual(exported.foods, loaded.foods)
        self.assertEqual(exported.profiles, loaded.profiles)
        self.assertEqual(decode_log_rows(exported.log_rows, exported.foods).logs, loaded.journal.logs)
        with self.assertRaises(ValueError): export_excel(self.path, self.xlsx)
        self.assertEqual(self.xlsx.read_bytes(), self.source)

    def test_original_custom_sheets_formulas_and_columns_are_archived_and_exported(self):
        book = openpyxl.load_workbook(self.xlsx)
        book.create_sheet("Custom")["A1"] = "=1+2"
        book["FoodItems"]["J1"] = "Custom note"
        book["FoodItems"]["J2"] = "Keep me"
        book.save(self.xlsx); book.close()
        destination = self.path.with_name("custom.sqlite")
        migrate_workbook(self.xlsx, destination)
        output = self.path.with_name("custom_export.xlsx")
        export_excel(destination, output)
        book = openpyxl.load_workbook(output)
        try:
            self.assertEqual(book["Custom"]["A1"].value, "=1+2")
            self.assertEqual(book["FoodItems"]["J2"].value, "Keep me")
        finally: book.close()

    def test_excel_export_formats_all_recognized_food_ratios_as_padded_text(self):
        book = openpyxl.load_workbook(self.xlsx)
        sheet = book['FoodItems']
        for column, heading in enumerate(('KCAL per Quantity', 'KCAL per Protein',
                                           'KCAL per Carbs', 'KCAL per Fat', 'KCAL per Fiber'), start=10):
            sheet.cell(1, column, heading)
        sheet['J2'] = "'002.00"
        sheet['K2'] = "'010.00"
        sheet.append(['Wine example', '100ml', 81, 0, .8, 0, 0, '', '', .81, None, 101.25])
        sheet.append(['Zero calorie example', '100g', 0, 1, 1, 1, 1])
        sheet.append(['Large ratio example', '1g', 10000, 0, 0, 0, 0])
        book.save(self.xlsx)
        book.close()
        source = self.xlsx.read_bytes()
        database = self.path.with_name('ratio_format.sqlite')
        migrate_workbook(self.xlsx, database)
        before = database.read_bytes()
        output = self.path.with_name('ratio_format.xlsx')
        export_excel(database, output)
        book = openpyxl.load_workbook(output)
        try:
            sheet = book['FoodItems']
            self.assertEqual([sheet.cell(2, column).value for column in range(10, 15)],
                             ["'002.00", "'010.00", "'006.67", "'050.00", "'200.00"])
            self.assertEqual([sheet.cell(3, column).value for column in range(10, 15)],
                             ["'000.81", None, "'101.25", None, None])
            self.assertTrue(all(sheet.cell(4, column).value == "'000.00" for column in range(10, 15)))
            self.assertEqual(sheet['J5'].value, "'10000.00")
            for row in sheet.iter_rows(min_row=2, min_col=10, max_col=14):
                for cell in row:
                    if cell.value is not None:
                        self.assertEqual(cell.data_type, 's')
                        self.assertRegex(cell.value, r"^'\d{3,}\.\d{2}$")
        finally:
            book.close()
        self.assertEqual(read_workbook(output).foods, read_database(database).foods)
        self.assertEqual(database.read_bytes(), before)
        self.assertEqual(self.xlsx.read_bytes(), source)

    def test_excel_export_refreshes_new_and_edited_food_ratios_and_keeps_formulas(self):
        book = openpyxl.load_workbook(self.xlsx)
        sheet = book['FoodItems']
        # Include a title above the headers, a serving-header alias, and extras.
        sheet.insert_rows(1)
        sheet['A1'] = 'Food reference list'
        for column, heading in enumerate(('KCAL per Amount', 'KCAL per Protein',
                                           'KCAL per Carbs', 'KCAL per Fat', 'KCAL per Fibre', 'Custom note'), start=10):
            sheet.cell(2, column, heading)
        sheet['J3'] = "'002.00"
        sheet['K3'] = '=C3/D3'
        sheet['L3'] = "'006.67"
        sheet['O3'] = '=C3+1'
        sheet['J3'].font = openpyxl.styles.Font(bold=True)
        sheet['J3'].comment = openpyxl.comments.Comment('Original ratio note', 'Example')
        book.save(self.xlsx)
        book.close()
        source = self.xlsx.read_bytes()
        database = self.path.with_name('ratio_updates.sqlite')
        migrate_workbook(self.xlsx, database)
        renamed = ['Renamed food', '50g', 300, 20, 30, 4, 1, '', '']
        new = ['New food', '200ml', 100, 0, 10, 0, 0, '', '']
        save_editor_records(database, 'FoodItems', [new, renamed],
                            {'Example food': 'Renamed food'}, database_revision(database))
        before = database.read_bytes()
        output = self.path.with_name('ratio_updates.xlsx')
        export_excel(database, output)
        book = openpyxl.load_workbook(output)
        try:
            sheet = book['FoodItems']
            self.assertEqual(sheet['A1'].value, 'Food reference list')
            self.assertEqual(sheet['A3'].value, 'New food')
            self.assertEqual([sheet.cell(3, column).value for column in range(10, 15)],
                             ["'000.50", None, "'010.00", None, None])
            self.assertEqual(sheet['A4'].value, 'Renamed food')
            self.assertEqual(sheet['J4'].value, "'006.00")
            self.assertEqual(sheet['K4'].value, '=C4/D4')
            self.assertEqual(sheet['L4'].value, "'010.00")
            self.assertEqual(sheet['M4'].value, "'075.00")
            self.assertEqual(sheet['N4'].value, "'300.00")
            self.assertEqual(sheet['O4'].value, '=C4+1')
            self.assertTrue(sheet['J4'].font.bold)
            self.assertEqual(sheet['J4'].comment.text, 'Original ratio note')
        finally:
            book.close()
        self.assertEqual(read_workbook(output).foods, read_database(database).foods)
        self.assertEqual(database.read_bytes(), before)
        self.assertEqual(self.xlsx.read_bytes(), source)

    def test_app_save_does_not_require_or_modify_the_original_workbook(self):
        app = self.use_app()
        self.xlsx.rename(self.xlsx.with_name("original_archive.xlsx"))
        row = app.row_data["Breakfast"][0]
        row["_on_edit"](); row["amount"].set("200"); row["_on_add"]()
        self.assertTrue(app.load_database())
        self.assertEqual(app.row_data["Breakfast"][0]["amount"].get(), "200")
        self.assertFalse(self.xlsx.exists())

    def test_app_distribution_consolidation_copy_switch_clear_and_weights(self):
        app = self.use_app()
        app.prof_weight.set("151")
        self.assertTrue(app.transfer_food_row("Breakfast", app.row_data["Breakfast"][0]))
        self.assertEqual([app.row_data[meal][0]["amount"].get() for meal in app_module.MEALS], ["34", "33", "33"])
        self.assertTrue(app.transfer_food_row("Lunch", app.row_data["Lunch"][0]))
        self.assertEqual(app.row_data["Lunch"][0]["amount"].get(), "100")
        today = app.date_var.get()
        tomorrow = self.case.other_date()
        self.assertTrue(app.duplicate_logs_to(tomorrow, "Example"))
        self.assertFalse(app.daily_profiles[(tomorrow, "Example")]["weight_recorded"])
        self.assertTrue(app.switch_logs_with(today, "Example"))
        app.clear_data()
        self.assertTrue(app.load_database())
        loaded = read_database(self.path)
        self.assertFalse(any(loaded.journal.logs.get((today, "Example"), {}).values()))
        self.assertTrue(any(loaded.journal.logs[(tomorrow, "Example")].values()))

    def test_app_failed_save_retains_entries_and_reload_recovers(self):
        app = self.use_app()
        self.assertTrue(app.save_temp_data_silent())
        original = self.path.read_bytes()
        with patch("nutrition_studio.storage.sqlite.commit_transaction", side_effect=OSError("disk full")):
            self.assertFalse(app.transfer_food_row("Breakfast", app.row_data["Breakfast"][0]))
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(app.row_data["Breakfast"][0]["amount"].get(), "100")
        self.assertTrue(app.load_database())
        self.assertFalse(app._database_load_failed)

    def test_app_unchanged_save_does_not_write_again_and_rejects_external_updates(self):
        app = self.use_app()
        self.assertTrue(app.save_temp_data_silent())
        revision = database_revision(self.path)
        self.assertTrue(app.save_temp_data_silent())
        self.assertEqual(database_revision(self.path), revision)
        table = editor_table(self.path, "FoodItems")
        save_editor_records(self.path, "FoodItems", table[1:], {}, revision)
        self.assertFalse(app.save_temp_data_silent())


if __name__ == "__main__":
    unittest.main()
