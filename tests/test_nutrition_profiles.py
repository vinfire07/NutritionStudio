"""Birthday calculations and profile editor validation without real user data."""
import datetime
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from nutrition_studio.domain.profiles import age_on_date, normalize_birthday, profile_age
from nutrition_studio.storage.workbook import parse_profile_rows, PROFILE_FIELDS
from nutrition_studio.ui.database import DatabaseEditorWindow


class BirthdayTests(unittest.TestCase):
    def test_age_changes_on_birthday_and_handles_year_end(self):
        self.assertEqual(age_on_date("1990-10-13", datetime.date(2026, 10, 12)), "35")
        self.assertEqual(age_on_date("1990-10-13", datetime.date(2026, 10, 13)), "36")
        self.assertEqual(age_on_date("1990-10-13", datetime.date(2026, 10, 14)), "36")
        self.assertEqual(age_on_date("1990-12-31", datetime.date(2026, 12, 30)), "35")
        self.assertEqual(age_on_date("1990-12-31", datetime.date(2026, 12, 31)), "36")

    def test_leap_day_birthdays_advance_on_march_first_in_other_years(self):
        self.assertEqual(age_on_date("2000-02-29", datetime.date(2024, 2, 29)), "24")
        self.assertEqual(age_on_date("2000-02-29", datetime.date(2025, 2, 28)), "24")
        self.assertEqual(age_on_date("2000-02-29", datetime.date(2025, 3, 1)), "25")

    def test_validation_and_excel_date_cells(self):
        today = datetime.date(2026, 10, 12)
        self.assertEqual(normalize_birthday(datetime.datetime(1990, 1, 2), today), "1990-01-02")
        for birthday in ("2026-10-13", "1990-02-30", "01/02/1990", "", "20261012"):
            with self.subTest(birthday=birthday), self.assertRaises(ValueError):
                normalize_birthday(birthday, today)

    def test_newborn_and_date_before_birth_do_not_invent_an_age(self):
        self.assertEqual(age_on_date("2026-10-12", datetime.date(2026, 10, 12)), "0")
        self.assertEqual(age_on_date("2026-10-12", datetime.date(2026, 10, 11)), "")
        self.assertEqual(profile_age({"age": "33"}, datetime.date(2030, 1, 1)), "33")

    def test_workbook_birthday_aliases_override_stale_preset_age(self):
        for alias in ("Birthday", "Birth date", "Birthdate", "Date of Birth", "DOB"):
            data = [[field[1] for field in PROFILE_FIELDS] + [alias],
                    ["Example", "Male", 99, 175, 150, "Sedentary (office job)", "Maintain Weight", None, 0,
                     datetime.datetime(1990, 1, 2)]]
            parsed = parse_profile_rows(data)["Example"]
            self.assertEqual(parsed["birthday"], "1990-01-02")
            self.assertEqual(parsed["age"], profile_age({"birthday": "1990-01-02"}))


class Value:
    def __init__(self, value): self.value = value
    def get(self): return self.value
    def set(self, value): self.value = value


class ProfileEditorValidationTests(unittest.TestCase):
    def test_optional_target_body_fat_validation_retains_entered_precision(self):
        editor = self.editor()
        title = 'Target Body Fat (%)'
        editor.headers.insert(-1, title)
        editor.entries[title] = Value('13.125')
        self.assertEqual(DatabaseEditorWindow.validate_and_format_record(editor)[editor.headers.index(title)], '13.125')
        for value in ('0', '-1', '100', 'nan', 'inf'):
            editor.entries[title].set(value)
            self.assertIsNone(DatabaseEditorWindow.validate_and_format_record(editor))
            self.assertEqual(editor.warn.call_args.args[0], title)
        editor.entries[title].set('')
        self.assertIsNotNone(DatabaseEditorWindow.validate_and_format_record(editor))

    def editor(self, birthday="1990-01-02", legacy=False):
        headers = [field[0] for field in PROFILE_FIELDS] + ["Birth date"]
        values = ["Example", "Male", "99", "175", "150", "Sedentary (office job)",
                  "Maintain Weight", "", "0", birthday]
        return SimpleNamespace(sheet_name="Profiles", headers=headers,
                               entries={name: Value(value) for name, value in zip(headers, values)},
                               _selected_record=values.copy() if legacy else None,
                               warn=Mock(return_value=None))

    def test_validation_derives_age_instead_of_accepting_manual_age(self):
        editor = self.editor()
        values = DatabaseEditorWindow.validate_and_format_record(editor)
        self.assertEqual(values[2], profile_age({"birthday": "1990-01-02"}))
        self.assertEqual(values[-1], "1990-01-02")

    def test_existing_legacy_profile_can_save_without_guessing_a_birthday(self):
        editor = self.editor(birthday="", legacy=True)
        self.assertEqual(DatabaseEditorWindow.validate_and_format_record(editor)[2], "99")

    def test_new_or_registered_profile_cannot_omit_birthday(self):
        for legacy in (False, True):
            editor = self.editor(legacy=legacy)
            editor.entries["Birth date"].set("")
            self.assertIsNone(DatabaseEditorWindow.validate_and_format_record(editor))
            self.assertEqual(editor.warn.call_args.args[0], "Birth date")
