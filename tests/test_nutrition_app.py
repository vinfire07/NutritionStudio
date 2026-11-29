"""Regression tests use real Tcl variables and temporary XLSX files, without a GUI."""
import datetime
import tempfile
import tkinter as tk
import unittest
from copy import deepcopy
from pathlib import Path
from types import MethodType, SimpleNamespace
from unittest.mock import Mock, patch

import openpyxl
from openpyxl.comments import Comment
from openpyxl.styles import Font

import nutrition_studio.app as nutrition


class Widget:
    """Small widget double; application callbacks and Tcl traces remain real."""
    def __init__(self, master=None, **options):
        self.options = options
        self.children = []
        self.manager = ""
        self.bindings = {}
        self.items = []
        self.selection = ()
        self.exists = True
        self.row_config = {}
        if isinstance(master, Widget):
            master.children.append(self)

    def configure(self, **options): self.options.update(options)
    config = configure
    def bind(self, event, callback, **_): self.bindings[event] = callback
    def grid(self, **_): self.manager = "grid"
    def grid_remove(self): self.manager = ""
    def grid_rowconfigure(self, row, **options):
        config = self.row_config.setdefault(row, {"minsize": 0})
        config.update(options)
        return config
    def pack(self, **_): self.manager = "pack"
    def pack_forget(self): self.manager = ""
    def focus_set(self): pass
    def icursor(self, *_): pass
    def winfo_exists(self): return self.exists
    def winfo_manager(self): return self.manager
    def winfo_children(self): return self.children
    def winfo_width(self): return 200
    def winfo_reqwidth(self): return 200
    def winfo_reqheight(self): return 25
    def winfo_height(self): return 25
    def winfo_rootx(self): return 0
    def winfo_rooty(self): return 0
    def destroy(self): self.exists = False
    def update_idletasks(self): pass
    def wm_overrideredirect(self, *_): pass
    def attributes(self, *_): pass
    def geometry(self, *_): pass
    def insert(self, _, value): self.items.append(value)
    def delete(self, *_): self.items = []; self.selection = ()
    def selection_set(self, index): self.selection = (index,)
    def selection_clear(self, *_): self.selection = ()
    def curselection(self): return self.selection
    def size(self): return len(self.items)
    def see(self, *_): pass
    def get(self, index=None):
        if index is not None:
            return self.items[index[0] if isinstance(index, tuple) else index]
        return self.options["textvariable"].get()


class HeadlessApp(nutrition.JournalStateOwner):
    def __init__(self, interpreter, variable_factory):
        self.interpreter = interpreter
        self.jobs = {}
        self.next_job = 0
        self.title_text = ""
        self.food_db = {}
        self.profiles_db = {}
        self.all_temp_logs = {}
        self.daily_profiles = {}
        self._database_load_failed = False
        self._has_unsaved_changes = False
        self._workbook_revision = None
        self._pending_profile_updates = {}
        self._last_saved_state = None
        self._is_loading = False
        self._ui_preferences_restored = True
        self._current_weight_recorded = False
        self._weight_edited = False
        self._backdated_edit_context = None
        self._meal_drag = None
        self._autocomplete_search_job = None
        self.autocomplete_win = self.autocomplete_lb = None
        self._dark_mode = False
        self._zoom_percent = 100
        self._logged_totals = {key: 0.0 for key in nutrition.MACROS}
        self._meal_totals = {meal: dict(self._logged_totals) for meal in nutrition.MEALS}
        self.date_var = variable_factory(value=datetime.date.today().strftime("%d%b%Y"))
        self.prof_name = variable_factory(value="Example")
        for field in ("gender", "age", "height", "weight", "activity", "goal", "adjustment", "unlogged", "bf", "target_bf"):
            setattr(self, "prof_" + field, variable_factory())
        self.prof_weight.trace_add("write", self._on_weight_changed)
        self.subtotals = {meal: {key: variable_factory(value="0.0") for key in nutrition.MACROS}
                          for meal in nutrition.MEALS}
        self.grand_totals = {key: variable_factory(value="0.0") for key in nutrition.MACROS}
        self.row_data = {meal: [] for meal in nutrition.MEALS}
        self.row_counters = {meal: 1 for meal in nutrition.MEALS}
        self.meal_containers = {meal: Widget() for meal in nutrition.MEALS}
        self.vcmd_float = None
        self.calculate_nutrition = Mock()
        self.update_progress_display = Mock()

    def _meal_action_icon(self, action): return action
    def _cancel_meal_drag(self): pass
    def _get_ui_window_size(self): return "1000x700"
    def geometry(self, *_): return "1000x700"
    def title(self, title): self.title_text = title
    def focus_set(self): pass
    def focus_get(self): return None
    def after(self, delay, callback):
        self.next_job += 1
        key = str(self.next_job)
        self.jobs[key] = callback
        return key
    def after_cancel(self, key): self.jobs.pop(key, None)
    def after_idle(self, callback): return "layout-idle"
    def winfo_screenwidth(self): return 1440
    def winfo_screenheight(self): return 900


# Exercise production methods, including real nested Add/autocomplete callbacks.
for name, member in nutrition.NutritionTrackerApp.__dict__.items():
    if name != "__init__" and name not in HeadlessApp.__dict__ and (callable(member) or isinstance(member, staticmethod)):
        setattr(HeadlessApp, name, member)


class NutritionRegressionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.workbook_path = Path(self.temp.name) / "nutrition_app.xlsx"
        self.interpreter = tk.Tcl()
        original_variable = tk.StringVar
        self.variable = lambda *args, **kwargs: original_variable(master=self.interpreter, **kwargs)
        self.start_patch("nutrition_studio.app.WORKBOOK_PATH", self.workbook_path)
        # Explicitly exercise the retained XLSX compatibility adapter here.
        # SQLite production workflows have their own migration/transaction tests.
        self.start_patch("nutrition_studio.app.DATABASE_PATH", self.workbook_path)
        self.start_patch("nutrition_studio.app.tk.StringVar", self.variable)
        for name in ("Entry", "Label", "Frame", "Button"):
            self.start_patch("nutrition_studio.app.ttk." + name, Widget)
        self.start_patch("nutrition_studio.app.tb.Toplevel", Widget)
        self.start_patch("nutrition_studio.app.tk.Listbox", Widget)
        self.start_patch("nutrition_studio.app.tb.Style", Mock(return_value=Mock(colors=Mock(
            inputbg="#FFFFFF", inputfg="#263545", selectbg="#21678E", selectfg="#FFFFFF"))))
        self.start_patch("nutrition_studio.app.HoverHelp", Mock())
        self.start_patch("nutrition_studio.ui.meal_row.HoverHelp", Mock())
        self.errors = self.start_patch("nutrition_studio.app.messagebox.showerror", Mock())
        self.warnings = self.start_patch("nutrition_studio.app.messagebox.showwarning", Mock())
        self.infos = self.start_patch("nutrition_studio.app.messagebox.showinfo", Mock())
        self.start_patch("nutrition_studio.app.messagebox.askokcancel", Mock(return_value=True))
        self.start_patch("nutrition_studio.app.webbrowser.open", Mock())
        self.start_patch("nutrition_studio.app.LOGGER", Mock())
        self.write_fixture()
        self.app = HeadlessApp(self.interpreter, self.variable)
        self.assertTrue(self.app.load_database())

    def start_patch(self, name, value):
        patcher = patch(name, value)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def write_fixture(self, invalid_food=None):
        workbook = openpyxl.Workbook()
        profiles = workbook.active
        profiles.title = "Profiles"
        profiles.append([field[1] for field in nutrition.DatabaseEditorWindow.PROFILE_FIELDS])
        profiles.append(["Example", "Male", 30, 175, 150,
                         "Moderate Exercise (3-5 days/week)", "Maintain Weight", None, 0])
        foods = workbook.create_sheet("FoodItems")
        foods.append([field[0] for field in nutrition.DatabaseEditorWindow.FOOD_FIELDS])
        foods.append(["Example food", "100g", invalid_food if invalid_food is not None else 200,
                      20, 30, 4, 1, "", ""])
        logs = workbook.create_sheet("Logs")
        logs.append(nutrition.LOG_HEADERS)
        today = datetime.date.today().strftime("%d%b%Y")
        logs.append(["META", today, "Example", "1000x700"])
        logs.append([today, "Example", "Breakfast", "Example food", "100", "", "", "", "", "", "",
                     "g", "100", "10", "15", "2", "0.5"])
        workbook.save(self.workbook_path)
        workbook.close()

    def read_workbook(self):
        workbook = openpyxl.load_workbook(self.workbook_path)
        self.addCleanup(workbook.close)
        return workbook

    def other_date(self):
        return (datetime.date.today() + datetime.timedelta(days=1)).strftime("%d%b%Y")

    def test_restore_keeps_historical_snapshot_with_real_tcl_traces(self):
        row = self.app.row_data["Breakfast"][0]
        self.assertEqual(row["cals"].get(), "100.0")
        self.assertEqual(row["_nutrients"]["cals"], 100)
        self.assertIsNotNone(row["_snapshot"])
        self.assertEqual(self.app._macro_total("cals"), 100)
        row["amount"].set("200")
        self.assertIsNone(row["_snapshot"])
        self.assertEqual(self.app._macro_total("cals"), 400)

    def test_loading_recalculates_totals_once(self):
        self.app.update_progress_display.reset_mock()
        self.assertTrue(self.app.load_database())
        self.app.update_progress_display.assert_called_once()

    def test_editing_one_meal_keeps_other_meals_and_full_precision_totals(self):
        self.app._is_loading = True
        self.app.add_populated_row("Lunch", "Example food", "150.125")
        self.app.add_populated_row("Dinner", "Example food", "50.375")
        self.app._is_loading = False
        self.app.update_all_totals()
        other_meals = {meal: deepcopy(self.app._meal_totals[meal]) for meal in ("Lunch", "Dinner")}
        row = self.app.row_data["Breakfast"][0]
        row["_on_edit"]()
        row["amount"].set("200.625")
        row["_on_add"](persist=False)
        optimized = deepcopy(self.app._logged_totals)
        for meal, expected in other_meals.items():
            self.assertEqual(self.app._meal_totals[meal], expected)
        self.app.update_all_totals()
        self.assertEqual(self.app._logged_totals, optimized)
        self.assertTrue(self.app.save_temp_data_silent())
        self.assertTrue(self.app.load_database())
        self.assertEqual(self.app._logged_totals, optimized)

    def test_autocomplete_keeps_match_order_hidden_flags_and_reload_updates(self):
        self.app.food_db = {f"Demo FOOD {i}": {"is_hidden": i < 10} for i in range(60)}
        self.assertEqual(self.app._food_matches("food"), [f"Demo FOOD {i}" for i in range(10, 40)])
        self.app.food_db["Demo FOOD 10"]["is_hidden"] = True
        self.assertEqual(self.app._food_matches("food")[0], "Demo FOOD 11")
        self.app.food_db = {"Straße food": {"is_hidden": False}}
        self.assertEqual(self.app._food_matches("strasse"), ["Straße food"])
        self.assertEqual(self.app._food_matches("missing"), [])
        self.assertTrue(self.app.load_database())
        self.assertEqual(self.app._food_matches("example"), ["Example food"])

    def test_old_and_new_amount_headers_preserve_logs_when_saved(self):
        for header in ("Qty/Age", "Amount/Age"):
            with self.subTest(header=header):
                self.write_fixture()
                workbook = self.read_workbook()
                sheet = workbook["Logs"]
                sheet["E1"] = header
                sheet["E1"].font = Font(bold=True)
                sheet["E1"].comment = Comment("Shared food amount and age column", "tester")
                sheet["U1"] = "Custom note"
                sheet["U3"] = "Keep this meal note"
                sheet.append([self.other_date(), "Example", "PROFILE_SNAP", "Male", "35",
                              "175", "150", "Moderate Exercise (3-5 days/week)", "Maintain Weight"])
                workbook.save(self.workbook_path)

                self.assertTrue(self.app.load_database())
                row = self.app.row_data["Breakfast"][0]
                self.assertEqual(row["amount"].get(), "100")
                self.assertEqual(row["_snapshot"]["amount"], "100")
                self.assertEqual(row["_nutrients"]["cals"], 100)
                self.assertEqual(self.app.daily_profiles[(self.other_date(), "Example")]["age"], "35")
                self.assertTrue(self.app.save_temp_data_silent())

                saved = self.read_workbook()["Logs"]
                self.assertEqual(saved["E1"].value, "Amount/Age")
                self.assertEqual(saved.max_column, len(nutrition.LOG_HEADERS) + 1)
                self.assertTrue(saved["E1"].font.bold)
                self.assertEqual(saved["E1"].comment.text, "Shared food amount and age column")
                meal = next(record for record in saved.iter_rows() if record[2].value == "Breakfast")
                self.assertEqual(str(meal[4].value).lstrip("'"), "100")
                self.assertEqual(float(str(meal[12].value).lstrip("'")), 100)
                self.assertEqual(meal[20].value, "Keep this meal note")
                self.assertTrue(self.app.load_database())
                self.assertEqual(self.app.row_data["Breakfast"][0]["amount"].get(), "100")

    def test_food_amount_and_legacy_headers_load_from_the_named_column(self):
        for header in ("Amount", "Qty", "Serving Qty"):
            with self.subTest(header=header):
                data = [["Food Item", "Unused", "Calories", header, "Protein", "Carbs", "Fat", "Fiber"],
                        ["Named amount food", "ignored", 120, "50ml", 10, 15, 2, 1]]
                self.app._populate_food_db(data)
                nutrients, unit = nutrition.meal_nutrients("Named amount food", "25", self.app.food_db)
                self.assertEqual(unit, "ml")
                self.assertEqual(nutrients["cals"], 60)
                editor = SimpleNamespace(data=data, FOOD_FIELDS=nutrition.DatabaseEditorWindow.FOOD_FIELDS,
                    FOOD_SORT_FIELDS=nutrition.DatabaseEditorWindow.FOOD_SORT_FIELDS,
                    _profile_header_key=nutrition.DatabaseEditorWindow._profile_header_key)
                nutrition.DatabaseEditorWindow._initialize_food_data(editor)
                self.assertEqual(editor.rows[0][1], "50ml")

    def test_missing_legacy_food_survives_load_and_save(self):
        workbook = self.read_workbook()
        workbook["Logs"]["D3"] = "Removed food"
        for column in range(12, 18): workbook["Logs"].cell(3, column).value = None
        workbook.save(self.workbook_path)
        self.assertTrue(self.app.load_database())
        self.assertTrue(self.app.save_temp_data_silent())
        self.assertIn("Removed food", [str(row[3]).lstrip("'") for row in self.read_workbook()["Logs"].iter_rows(values_only=True)])

    def test_fractional_nutrients_are_summed_before_rounding(self):
        self.app.clear_ui_logs_only()
        self.app.food_db["Example food"]["cals"] = 124
        self.app._is_loading = True
        for _ in range(10): self.app.add_populated_row("Breakfast", "Example food", "1")
        self.app._is_loading = False
        self.app.update_all_totals()
        self.assertAlmostEqual(self.app._macro_total("cals"), 12.4)
        snapshot = self.app._meal_log_from_row(self.app.row_data["Breakfast"][0])["snapshot"]
        self.assertAlmostEqual(snapshot["cals"], 1.24)

    def test_failed_load_preserves_previous_state_and_blocks_save(self):
        old_foods, old_logs = self.app.food_db, self.app.all_temp_logs
        before = deepcopy(old_logs)
        self.write_fixture(invalid_food="invalid")
        original_bytes = self.workbook_path.read_bytes()
        self.assertFalse(self.app.load_database())
        self.assertIs(self.app.food_db, old_foods)
        self.assertEqual(self.app.all_temp_logs, before)
        self.assertFalse(self.app.save_temp_data_silent())
        self.assertEqual(self.workbook_path.read_bytes(), original_bytes)
        self.assertTrue(self.app._database_load_failed)

    def test_successful_reload_recovers_after_failure(self):
        self.write_fixture(invalid_food="invalid")
        self.assertFalse(self.app.load_database())
        self.write_fixture()
        self.assertTrue(self.app.load_database())
        self.assertTrue(self.app.save_temp_data_silent())

    def test_bad_snapshot_prevents_load(self):
        workbook = self.read_workbook()
        workbook["Logs"]["M3"] = "nan"
        workbook.save(self.workbook_path)
        self.assertFalse(self.app.load_database())
        self.assertTrue(self.app._database_load_failed)

    def test_log_writer_preserves_unknown_rows_custom_cells_and_sheet_settings(self):
        workbook = self.read_workbook()
        sheet = workbook["Logs"]
        sheet.freeze_panes = "E2"
        sheet.auto_filter.ref = "A1:U4"
        sheet["U1"] = "My note"
        sheet["U3"] = "keep with food"
        sheet["U3"].comment = Comment("original comment", "tester")
        sheet["U3"].font = Font(bold=True)
        sheet["U3"].hyperlink = "https://example.com"
        sheet["A4"] = "CUSTOM"
        sheet["U4"] = "unrecognized row"
        self.app._capture_daily_state(self.app.date_var.get(), "Example")
        self.app._write_logs_sheet(workbook, self.app.date_var.get(), "Example")
        self.assertEqual(sheet.freeze_panes, "E2")
        self.assertEqual(sheet.auto_filter.ref, "A1:U4")
        self.assertEqual(sheet["U1"].value, "My note")
        self.assertEqual(sheet["U4"].value, "unrecognized row")
        meal_row = next(row for row in sheet.iter_rows() if row[2].value == "Breakfast")
        note = sheet.cell(meal_row[0].row, 21)
        self.assertEqual(note.value, "keep with food")
        self.assertEqual(note.comment.text, "original comment")
        self.assertTrue(note.font.bold)
        self.assertEqual(note.hyperlink.target, "https://example.com")

    def test_custom_formula_moves_with_record(self):
        workbook = self.read_workbook()
        workbook["Logs"]["U1"] = "Custom formula"
        workbook["Logs"]["U3"] = "=M3*2"
        self.app._capture_daily_state(self.app.date_var.get(), "Example")
        self.app._write_logs_sheet(workbook, self.app.date_var.get(), "Example")
        row_number = next(row[0].row for row in workbook["Logs"].iter_rows() if row[2].value == "Breakfast")
        self.assertEqual(workbook["Logs"].cell(row_number, 21).value, f"=M{row_number}*2")

    def test_multiple_edited_rows_keep_their_custom_cells(self):
        workbook = self.read_workbook()
        sheet = workbook["Logs"]
        sheet["U1"] = "Custom note"
        sheet["U3"] = "First food note"
        second = [cell.value for cell in sheet[3]]
        second[4] = "200"
        second[20] = "Second food note"
        sheet.append(second)
        workbook.save(self.workbook_path)
        self.assertTrue(self.app.load_database())
        for row, amount in zip(self.app.row_data["Breakfast"][:-1], ("150", "250")):
            row["_on_edit"]()
            row["amount"].set(amount)
            row["_on_add"](persist=False)
        self.assertTrue(self.app.save_temp_data_silent())
        meals = [row for row in self.read_workbook()["Logs"].iter_rows(values_only=True)
                 if row[2] == "Breakfast"]
        self.assertEqual([(str(row[4]).lstrip("'"), row[20]) for row in meals],
                         [("150", "First food note"), ("250", "Second food note")])

    def test_editing_food_and_quantity_preserves_custom_note(self):
        workbook = self.read_workbook()
        sheet = workbook["Logs"]
        sheet["U1"] = "Custom note"
        sheet["U3"] = "retain through an edit"
        self.app.food_db["Other food"] = deepcopy(self.app.food_db["Example food"])
        row = self.app.row_data["Breakfast"][0]
        row["food"].set("Other food")
        row["amount"].set("50")
        self.app._capture_daily_state(self.app.date_var.get(), "Example")
        self.app._write_logs_sheet(workbook, self.app.date_var.get(), "Example")
        edited = next(row for row in sheet.iter_rows() if row[2].value == "Breakfast")
        self.assertEqual(sheet.cell(edited[0].row, 21).value, "retain through an edit")

    def test_profile_edit_uses_one_save_and_repeated_commit_uses_none(self):
        self.app.prof_weight.set("155")
        real_save = nutrition.atomic_save_workbook
        with patch("nutrition_studio.storage.workbook.atomic_save_workbook", wraps=real_save) as save:
            self.app.update_profile()
            self.assertEqual(save.call_count, 1)
            self.app.update_profile()
            self.assertEqual(save.call_count, 1)
        self.assertEqual(self.read_workbook()["Profiles"]["E2"].value, 155)
        self.assertTrue(self.app.daily_profiles[(self.app.date_var.get(), "Example")]["weight_recorded"])

    def test_browsing_and_saving_does_not_record_weight(self):
        self.assertTrue(self.app.save_temp_data_silent())
        self.assertFalse(self.app.daily_profiles[(self.app.date_var.get(), "Example")]["weight_recorded"])
        self.assertTrue(self.app.switch_context(self.other_date(), "Example"))
        self.assertNotIn((self.other_date(), "Example"), self.app.daily_profiles)

    def test_reload_after_profile_rename_never_reintroduces_old_name(self):
        self.assertTrue(self.app.save_temp_data_silent())
        workbook = self.read_workbook()
        workbook["Profiles"]["A2"] = "Renamed"
        for row in workbook["Logs"].iter_rows(min_row=2):
            column = 3 if str(row[0].value).lstrip("'") == "META" else 2
            cell = workbook["Logs"].cell(row[0].row, column)
            if cell.value == "Example": cell.value = "Renamed"
        workbook.save(self.workbook_path)
        self.app.prof_name.set("Renamed")
        self.assertTrue(self.app.load_database())
        self.assertTrue(self.app.save_temp_data_silent())
        self.assertTrue(all(profile == "Renamed" for _, profile in self.app.all_temp_logs))
        self.assertTrue(all(profile == "Renamed" for _, profile in self.app.daily_profiles))

    def test_database_editor_rename_save_reloads_active_context(self):
        self.assertTrue(self.app.save_temp_data_silent())
        workbook = self.read_workbook()
        editor = SimpleNamespace(parent=self.app, sheet_name="Profiles", wb=workbook,
            ws=workbook["Profiles"], xlsx_path=self.workbook_path,
            _workbook_revision=nutrition.workbook_revision(self.workbook_path),
            renames={"Example": "Renamed"}, destroy=Mock(),
            PROFILE_FIELDS=nutrition.DatabaseEditorWindow.PROFILE_FIELDS,
            _profile_header_key=nutrition.DatabaseEditorWindow._profile_header_key,
            _profile_cell_matches=nutrition.DatabaseEditorWindow._profile_cell_matches)
        editor.data = list(editor.ws.iter_rows(values_only=True))
        nutrition.DatabaseEditorWindow._initialize_profile_data(editor)
        editor.all_records = deepcopy(editor.rows)
        editor.all_records[0][0] = "Renamed"
        editor.entries = {header: self.variable() for header in editor.headers}
        for name in ("unused_excel_columns", "_profile_sheet_rows"):
            setattr(editor, name, MethodType(getattr(nutrition.DatabaseEditorWindow, name), editor))
        nutrition.DatabaseEditorWindow.save_and_close(editor)
        editor.destroy.assert_called_once()
        self.assertEqual(self.app.prof_name.get(), "Renamed")
        self.assertTrue(all(profile == "Renamed" for _, profile in self.app.all_temp_logs))
        self.assertEqual(self.app._macro_total("cals"), 100)

    def test_reload_confirmation_can_preserve_unsaved_changes(self):
        self.app._has_unsaved_changes = True
        self.app.row_data["Breakfast"][0]["amount"].set("200")
        with patch("nutrition_studio.app.messagebox.askyesno", return_value=False):
            self.assertFalse(self.app.reload_database())
        self.assertEqual(self.app.row_data["Breakfast"][0]["amount"].get(), "200")
        with patch("nutrition_studio.app.messagebox.askyesno", return_value=True):
            self.assertTrue(self.app.reload_database())
        self.assertEqual(self.app.row_data["Breakfast"][0]["amount"].get(), "100")
        self.assertFalse(self.app._has_unsaved_changes)

    def test_historical_lock_and_unlock_are_preserved(self):
        past = (datetime.date.today() - datetime.timedelta(days=1)).strftime("%d%b%Y")
        source = self.app.all_temp_logs[(self.app.date_var.get(), "Example")]
        self.app.all_temp_logs[(past, "Example")] = deepcopy(source)
        self.assertTrue(self.app.switch_context(past, "Example"))
        row = self.app.row_data["Breakfast"][0]
        self.assertEqual(row["_action_buttons"]["edit"].options["state"], "disabled")
        self.app._backdated_edit_context = (past, "Example")
        self.assertTrue(self.app.switch_context(past, "Example"))
        row = self.app.row_data["Breakfast"][0]
        self.assertEqual(row["_action_buttons"]["edit"].options["state"], "normal")
        self.assertTrue(self.app.switch_context(self.other_date(), "Example"))
        self.assertIsNone(self.app._backdated_edit_context)

    def test_weight_measurement_marker_survives_round_trip(self):
        self.app.prof_weight.set("155")
        self.app.update_profile()
        self.assertTrue(self.app.load_database())
        self.assertTrue(self.app._current_weight_recorded)
        self.assertFalse(self.app._weight_edited)
        self.prepare_report()
        with patch("nutrition_studio.app.client_report_directory", return_value=Path(self.temp.name)):
            self.app.generate_report()
        html = next(Path(self.temp.name).glob("*_Report.html")).read_text()
        self.assertIn("1 recent / 0 prior", html)

    def test_save_failure_blocks_context_change_and_keeps_edits(self):
        self.app.row_data["Breakfast"][0]["amount"].set("200")
        old_date = self.app.date_var.get()
        self.app.date_var.set(self.other_date())
        with patch("nutrition_studio.storage.workbook.atomic_save_workbook", side_effect=OSError("locked")):
            self.assertFalse(self.app.switch_context(self.other_date(), "Example"))
        self.assertEqual(self.app.date_var.get(), old_date)
        self.assertEqual(self.app.row_data["Breakfast"][0]["amount"].get(), "200")
        self.assertIn("Unsaved changes", self.app.title_text)
        self.errors.assert_called()

    def test_external_workbook_edit_is_not_overwritten(self):
        workbook = self.read_workbook()
        workbook["FoodItems"]["C2"] = 250
        workbook.save(self.workbook_path)
        external_bytes = self.workbook_path.read_bytes()
        self.assertFalse(self.app.save_temp_data_silent())
        self.assertEqual(self.workbook_path.read_bytes(), external_bytes)

    def test_atomic_save_detects_change_during_serialization(self):
        revision = nutrition.workbook_revision(self.workbook_path)
        workbook = self.read_workbook()
        external = self.workbook_path.read_bytes() + b"changed"
        original_save = workbook.save
        def concurrent_save(path):
            original_save(path)
            self.workbook_path.write_bytes(external)
        with patch.object(workbook, "save", side_effect=concurrent_save):
            with self.assertRaises(ValueError):
                nutrition.atomic_save_workbook(workbook, self.workbook_path, revision)
        self.assertEqual(self.workbook_path.read_bytes(), external)
        self.assertEqual(list(self.workbook_path.parent.glob(".nutrition_app_*")), [])

    def test_duplicate_preserves_snapshot_without_creating_measurement(self):
        self.app.prof_weight.set("151")
        self.app.update_profile()
        source = (self.app.date_var.get(), "Example")
        target = (self.other_date(), "Example")
        self.assertTrue(self.app.duplicate_logs_to(target[0], "Example"))
        original = self.app.all_temp_logs[source]["Breakfast"][0]["snapshot"]
        duplicate = self.app.all_temp_logs[target]["Breakfast"][0]["snapshot"]
        self.assertEqual(original, duplicate)
        self.assertIsNot(original, duplicate)
        self.assertFalse(self.app.daily_profiles[target]["weight_recorded"])
        self.assertEqual(self.app._macro_total("cals"), 100)

    def test_switch_preserves_both_snapshots_and_weight_dates(self):
        source = (self.app.date_var.get(), "Example")
        target = (self.other_date(), "Example")
        self.app.all_temp_logs[target] = {"Lunch": [{"food": "Example food", "amount": "50",
            "snapshot": {"food": "Example food", "amount": "50", "unit": "g", "cals": "70"}}]}
        self.app.daily_profiles[target] = {"weight": "160", "weight_recorded": True}
        self.assertTrue(self.app.switch_logs_with(target[0], "Example"))
        self.assertEqual(self.app.all_temp_logs[source]["Lunch"][0]["snapshot"]["cals"], "70")
        self.assertEqual(self.app.all_temp_logs[target]["Breakfast"][0]["snapshot"]["cals"], 100)
        self.assertEqual(self.app.daily_profiles[target]["weight"], "160")

    def test_failed_duplicate_rolls_back_and_does_not_navigate(self):
        self.assertTrue(self.app.save_temp_data_silent())
        old_date = self.app.date_var.get()
        old_logs = deepcopy(self.app.all_temp_logs)
        with patch("nutrition_studio.storage.workbook.atomic_save_workbook", side_effect=OSError("locked")):
            self.assertFalse(self.app.duplicate_logs_to(self.other_date(), "Example"))
        self.assertEqual(self.app.date_var.get(), old_date)
        self.assertEqual(self.app.all_temp_logs, old_logs)

    def test_failed_clear_retains_rows_and_does_not_announce_success(self):
        self.assertTrue(self.app.save_temp_data_silent())
        with patch("nutrition_studio.storage.workbook.atomic_save_workbook", side_effect=OSError("locked")):
            self.app.clear_data()
        self.assertEqual(self.app.row_data["Breakfast"][0]["food"].get(), "Example food")
        self.infos.assert_not_called()

    def test_clear_only_removes_selected_day(self):
        target = (self.other_date(), "Example")
        self.app.all_temp_logs[target] = deepcopy(self.app.all_temp_logs[(self.app.date_var.get(), "Example")])
        self.app.clear_data()
        self.assertIn(target, self.app.all_temp_logs)
        self.assertEqual(len(self.app.row_data["Breakfast"]), 1)
        self.assertEqual(self.app._macro_total("cals"), 0)
        self.infos.assert_called_once()

    def test_delete_saved_row_updates_totals_and_persists_remaining_entries(self):
        self.app.add_populated_row("Breakfast", "Example food", "200")
        self.app.add_populated_row("Breakfast", "Example food", "300")
        removed = self.app.row_data["Breakfast"][1]
        container = self.app.meal_containers["Breakfast"]
        container.grid_rowconfigure(removed["_grid_row"], minsize=50)
        self.app.delete_food_row(removed["_widgets"], "Breakfast", removed)
        self.assertEqual(container.grid_rowconfigure(removed["_grid_row"])["minsize"], 0)
        self.assertEqual([row["amount"].get() for row in self.app.row_data["Breakfast"]], ["100", "300", ""])
        self.assertEqual(self.app._macro_total("cals"), 700)
        self.assertTrue(self.app.load_database())
        self.assertEqual([row["amount"].get() for row in self.app.row_data["Breakfast"]], ["100", "300", ""])
        self.assertEqual(self.app._macro_total("cals"), 700)

    def test_distribution_button_splits_total_and_persists_all_three_meals(self):
        row = self.app.row_data["Breakfast"][0]
        row["amount"].set("600")
        row["_on_add"](persist=False)
        totals = dict(self.app._logged_totals)
        row["_action_buttons"]["distribute"].options["command"]()
        for meal in nutrition.MEALS:
            self.assertEqual([row["amount"].get() for row in self.app.row_data[meal]], ["200", ""])
        self.assertEqual(self.app._logged_totals, totals)
        self.assertTrue(self.app.load_database())
        for meal in nutrition.MEALS:
            self.assertEqual([row["amount"].get() for row in self.app.row_data[meal]], ["200", ""])
        self.assertEqual(self.app._logged_totals, totals)
        self.prepare_report()
        report = self.app._html_report_data()
        snapshot = self.app._jpg_screenshot_data()
        for meal in nutrition.MEALS:
            self.assertEqual(report.meals[meal][0]["amount"], "200")
            self.assertEqual(snapshot["meals"][meal], [{"food": "Example food", "amount": "200g"}])

    def test_distribution_from_dinner_keeps_existing_logs_and_historical_nutrients(self):
        self.app._is_loading = True
        self.app.add_populated_row("Dinner", "Removed food", "8", snapshot={
            "food": "Removed food", "amount": "8", "unit": "ml",
            "cals": 123.456789, "pro": 9.876543, "carbs": 3.3, "fat": 0, "fib": ""})
        self.app._is_loading = False
        self.app.update_all_totals()
        original = dict(self.app._logged_totals)
        source = self.app.row_data["Dinner"][0]
        self.assertTrue(self.app.distribute_food_row("Dinner", source))
        self.assertEqual([row["amount"].get() for row in self.app.row_data["Breakfast"]], ["100", "3", ""])
        self.assertEqual([row["amount"].get() for row in self.app.row_data["Lunch"]], ["3", ""])
        self.assertEqual([row["amount"].get() for row in self.app.row_data["Dinner"]], ["2", ""])
        self.assertTrue(self.app.load_database())
        for key in nutrition.MACROS:
            self.assertAlmostEqual(self.app._logged_totals[key], original[key])
        for meal in nutrition.MEALS:
            portion = self.app.row_data[meal][-2]
            self.assertEqual(portion["_snapshot"]["unit"], "ml")
            self.assertIsNone(portion["_nutrients"]["fib"])

    def test_transfer_button_consolidates_then_redistributes_and_round_trips(self):
        self.app.add_populated_row("Lunch", "Example food", "200")
        self.app.add_populated_row("Dinner", "Example food", "300")
        totals = dict(self.app._logged_totals)
        profiles = deepcopy(self.app.daily_profiles)
        for meal in nutrition.MEALS:
            self.assertEqual(self.app.row_data[meal][0]["_transfer_action"], "consolidate")
        source = self.app.row_data["Lunch"][0]
        source["_action_buttons"]["distribute"].options["command"]()
        self.assertEqual([row["amount"].get() for row in self.app.row_data["Lunch"]], ["600", ""])
        self.assertEqual(len(self.app.row_data["Breakfast"]), 1)
        self.assertEqual(len(self.app.row_data["Dinner"]), 1)
        consolidated = self.app.row_data["Lunch"][0]
        self.assertEqual(consolidated["_transfer_action"], "distribute")
        for key in nutrition.MACROS:
            self.assertAlmostEqual(self.app._logged_totals[key], totals[key])
        self.assertEqual(self.app.daily_profiles, profiles)
        self.assertTrue(self.app.load_database())
        self.assertEqual(self.app.row_data["Lunch"][0]["amount"].get(), "600")
        self.app.row_data["Lunch"][0]["_action_buttons"]["distribute"].options["command"]()
        for meal in nutrition.MEALS:
            self.assertEqual(self.app.row_data[meal][0]["amount"].get(), "200")
            self.assertEqual(self.app.row_data[meal][0]["_transfer_action"], "consolidate")
        for key in nutrition.MACROS:
            self.assertAlmostEqual(self.app._logged_totals[key], totals[key])

    def test_transfer_consolidation_failure_leaves_all_original_entries_intact(self):
        self.app.add_populated_row("Lunch", "Example food", "200")
        before = self.workbook_path.read_bytes()
        logs = deepcopy(self.app.all_temp_logs)
        source = self.app.row_data["Breakfast"][0]
        with patch("nutrition_studio.storage.workbook.atomic_save_workbook", side_effect=PermissionError("locked")):
            self.assertFalse(self.app.transfer_food_row("Breakfast", source))
        self.assertEqual(self.app.all_temp_logs, logs)
        self.assertEqual(self.workbook_path.read_bytes(), before)
        self.assertIs(self.app.row_data["Breakfast"][0], source)
        self.assertEqual(self.app.row_data["Lunch"][0]["amount"].get(), "200")

    def test_transfer_mode_updates_after_deleting_or_editing_matching_food(self):
        original = self.app.row_data["Breakfast"][0]
        self.app.add_populated_row("Lunch", "Example food", "200")
        self.assertEqual(original["_transfer_action"], "consolidate")
        other = self.app.row_data["Lunch"][0]
        other["_on_edit"]()
        other["food"].set("Different food")
        self.assertEqual(original["_transfer_action"], "consolidate")
        other["_on_cancel"]()
        self.assertEqual(original["_transfer_action"], "consolidate")
        self.app.delete_food_row(other["_widgets"], "Lunch", other)
        self.assertEqual(original["_transfer_action"], "distribute")

    def test_transfer_refuses_mixed_units_and_keeps_other_dates_and_measurements(self):
        self.app.add_populated_row("Lunch", "Example food", "200", snapshot={
            "food": "Example food", "amount": "200", "unit": "ml",
            **{key: 10 for key in nutrition.MACROS}})
        before = self.workbook_path.read_bytes()
        source = self.app.row_data["Breakfast"][0]
        self.assertFalse(self.app.transfer_food_row("Breakfast", source))
        self.assertEqual(self.workbook_path.read_bytes(), before)
        self.warnings.assert_called_with("Cannot Consolidate", unittest.mock.ANY)
        other_date = self.other_date()
        self.app.all_temp_logs[(other_date, "Example")] = deepcopy(self.app.all_temp_logs[(self.app.date_var.get(), "Example")])
        self.app.prof_weight.set("151")
        other = self.app.row_data["Lunch"][0]
        other["_on_edit"]()
        other["amount"].set("201")
        other["_on_add"]()
        preserved = deepcopy(self.app.all_temp_logs[(other_date, "Example")])
        self.assertTrue(self.app.save_temp_data_silent())
        measurements = deepcopy(self.app.daily_profiles)
        self.assertTrue(self.app.transfer_food_row("Breakfast", source))
        self.assertEqual(self.app.all_temp_logs[(other_date, "Example")], preserved)
        self.assertEqual(self.app.daily_profiles, measurements)

    def test_transfer_is_blocked_for_locked_history_and_invalid_pending_rows(self):
        self.app.add_populated_row("Lunch", "Example food", "200")
        pending = self.app.row_data["Dinner"][-1]
        pending["food"].set("Unknown")
        source = self.app.row_data["Breakfast"][0]
        before = self.workbook_path.read_bytes()
        self.assertFalse(self.app.transfer_food_row("Breakfast", source))
        self.assertEqual(self.workbook_path.read_bytes(), before)
        pending["_on_cancel"]()
        yesterday = (datetime.date.today() - datetime.timedelta(days=1)).strftime("%d%b%Y")
        self.app.all_temp_logs[(yesterday, "Example")] = deepcopy(self.app.all_temp_logs[(self.app.date_var.get(), "Example")])
        self.app.switch_context(yesterday, "Example")
        source = self.app.row_data["Breakfast"][0]
        self.assertFalse(self.app.transfer_food_row("Breakfast", source))
        self.app._backdated_edit_context = (yesterday, "Example")
        self.assertTrue(self.app.transfer_food_row("Breakfast", source))
        self.assertEqual(self.app.row_data["Breakfast"][0]["amount"].get(), "300")
        self.assertEqual(self.app._backdated_edit_context, (yesterday, "Example"))

    def test_distribution_failure_retains_original_entry_and_workbook(self):
        self.assertTrue(self.app.save_temp_data_silent())
        row = self.app.row_data["Breakfast"][0]
        logs = deepcopy(self.app.all_temp_logs)
        original = self.workbook_path.read_bytes()
        with patch("nutrition_studio.storage.workbook.atomic_save_workbook", side_effect=PermissionError("locked")):
            self.assertFalse(self.app.distribute_food_row("Breakfast", row))
        self.assertIs(self.app.row_data["Breakfast"][0], row)
        self.assertEqual(self.app.all_temp_logs, logs)
        self.assertEqual(self.workbook_path.read_bytes(), original)
        self.assertTrue(self.app._save_error)
        self.errors.assert_called_once()

    def test_distribution_refuses_external_workbook_changes(self):
        row = self.app.row_data["Breakfast"][0]
        book = openpyxl.load_workbook(self.workbook_path)
        book["FoodItems"]["A2"] = "Externally renamed"
        book.save(self.workbook_path)
        book.close()
        before = self.workbook_path.read_bytes()
        self.assertFalse(self.app.distribute_food_row("Breakfast", row))
        self.assertEqual(self.workbook_path.read_bytes(), before)
        self.assertIs(self.app.row_data["Breakfast"][0], row)

    def test_distribution_keeps_other_dates_profiles_and_weight_measurements(self):
        date = self.app.date_var.get()
        self.app.all_temp_logs[(self.other_date(), "Example")] = {"Breakfast": [{
            "food": "Example food", "amount": "42", "snapshot": {"unit": "g", "cals": 80}}]}
        self.app.all_temp_logs[(date, "Other")] = {"Dinner": [{"food": "Other food", "amount": "40"}]}
        others = {key: deepcopy(self.app.all_temp_logs[key]) for key in self.app.all_temp_logs
                  if key != (date, "Example")}
        self.app.prof_weight.set("151")
        self.assertTrue(self.app.save_temp_data_silent())
        measurements = deepcopy(self.app.daily_profiles)
        self.assertTrue(self.app.distribute_food_row("Breakfast", self.app.row_data["Breakfast"][0]))
        for key, records in others.items():
            self.assertEqual(self.app.all_temp_logs[key], records)
        self.assertEqual(self.app.daily_profiles, measurements)
        self.assertTrue(self.app.daily_profiles[(date, "Example")]["weight_recorded"])

    def test_distribution_of_one_unit_moves_dinner_food_to_breakfast_without_zero_rows(self):
        self.app._is_loading = True
        self.app.clear_ui_logs_only()
        self.app.add_populated_row("Dinner", "Example food", "1")
        self.app._is_loading = False
        self.app.update_all_totals()
        self.assertTrue(self.app.distribute_food_row("Dinner", self.app.row_data["Dinner"][0]))
        self.assertEqual([row["amount"].get() for row in self.app.row_data["Breakfast"]], ["1", ""])
        self.assertEqual(len(self.app.row_data["Lunch"]), 1)
        self.assertEqual(len(self.app.row_data["Dinner"]), 1)

    def test_distribution_rejects_locked_history_edits_and_invalid_pending_entries(self):
        source = self.app.row_data["Breakfast"][0]
        source["_on_edit"]()
        self.assertFalse(self.app.distribute_food_row("Breakfast", source))
        source["_on_cancel"]()
        pending = self.app.row_data["Lunch"][-1]
        pending["food"].set("Not saved")
        before = self.workbook_path.read_bytes()
        self.assertFalse(self.app.distribute_food_row("Breakfast", source))
        self.assertEqual(self.workbook_path.read_bytes(), before)
        pending["_on_cancel"]()
        yesterday = (datetime.date.today() - datetime.timedelta(days=1)).strftime("%d%b%Y")
        self.app.all_temp_logs[(yesterday, "Example")] = deepcopy(self.app.all_temp_logs[(self.app.date_var.get(), "Example")])
        self.app.switch_context(yesterday, "Example")
        source = self.app.row_data["Breakfast"][0]
        self.assertFalse(self.app.distribute_food_row("Breakfast", source))
        self.app._backdated_edit_context = (yesterday, "Example")
        self.assertTrue(self.app.distribute_food_row("Breakfast", source))
        self.assertEqual(self.app._backdated_edit_context, (yesterday, "Example"))
        self.assertEqual([self.app.row_data[meal][0]["amount"].get() for meal in nutrition.MEALS], ["34", "33", "33"])

    def test_clearing_journal_releases_all_old_row_heights(self):
        self.app.add_populated_row("Breakfast", "Example food", "200")
        for meal, rows in self.app.row_data.items():
            for row in rows:
                self.app.meal_containers[meal].grid_rowconfigure(row["_grid_row"], minsize=50)
        self.app.clear_ui_logs_only()
        for meal, container in self.app.meal_containers.items():
            self.assertTrue(all(config["minsize"] == 0 for config in container.row_config.values()))
            self.assertEqual(len(self.app.row_data[meal]), 1)
            self.assertEqual(self.app.row_data[meal][0]["food"].get(), "")

    def test_unknown_food_and_zero_quantity_cannot_be_added_or_saved(self):
        row = self.app.row_data["Lunch"][-1]
        row["food"].set("Unknown food")
        row["amount"].set("10")
        row["_on_add"]()
        self.assertEqual(len(self.app.row_data["Lunch"]), 1)
        self.assertFalse(self.app.save_temp_data_silent())
        row["food"].set("Example food")
        row["amount"].set("0")
        row["_on_add"]()
        self.assertEqual(len(self.app.row_data["Lunch"]), 1)

    def test_editor_rejects_invalid_food_values(self):
        headers = [field[0] for field in nutrition.DatabaseEditorWindow.FOOD_FIELDS]
        values = ["Example", "100g", "100", "10", "10", "1", "1", "", ""]
        for column, value in [(1, "0g"), (3, "-5"), (3, "nan"), (3, "inf")]:
            with self.subTest(value=value):
                current = values.copy(); current[column] = value
                editor = Mock(headers=headers, sheet_name="FoodItems", _form_errors={},
                              entries={header: self.variable(value=v) for header, v in zip(headers, current)})
                editor.warn.return_value = None
                self.assertIsNone(nutrition.DatabaseEditorWindow.validate_and_format_record(editor))

    def test_editor_numeric_display_preserves_sign_and_scientific_value(self):
        method = nutrition.DatabaseEditorWindow.format_val_for_display
        self.assertEqual(float(method(None, "-5", "Protein")), -5)
        self.assertEqual(float(method(None, "1e3", "Protein")), 1000)
        self.assertEqual(float(method(None, "1.2345", "Protein")), 1.2345)

    def prepare_report(self):
        result = nutrition.compute_adult_nutrition_targets(weight_lbs=150, height_cm=175, age=30,
            gender="Male", activity="Moderate Exercise (3-5 days/week)", goal="Maintain Weight")
        self.app.target_macros = result["macros"]
        self.app.base_tdee = result["tdee"]
        self.app.cals_lower, self.app.cals_upper = result["calorie_lower"], result["calorie_upper"]
        self.app.fat_lower_limit, self.app.fat_upper_limit = result["fat_lower"], result["fat_upper"]
        self.app.nut_bmr = self.variable(value=result["bmr"])

    def test_report_handles_backslashes_and_html_in_food_names(self):
        self.prepare_report()
        row = self.app.row_data["Breakfast"][0]
        name = r"Example\g <food>"
        row["_suspend_calc"] = True
        row["food"].set(name)
        row["_suspend_calc"] = False
        with patch("nutrition_studio.app.client_report_directory", return_value=Path(self.temp.name)):
            self.app.generate_report()
        files = list(Path(self.temp.name).glob("*_Report.html"))
        self.assertEqual(len(files), 1)
        html = files[0].read_text()
        self.assertIn(r"Example\g &lt;food&gt;", html)
        self.assertIn(f'<span class="footer-developer">{nutrition.DEVELOPER_CREDIT}</span>', html)
        self.assertNotIn("{{", html)
        self.errors.assert_not_called()

    def test_generated_report_includes_developer_credit_in_both_themes(self):
        self.prepare_report()
        for dark in (False, True):
            with self.subTest(dark=dark):
                self.app._dark_mode = dark
                with patch("nutrition_studio.app.client_report_directory", return_value=Path(self.temp.name)):
                    self.app.generate_report()
                html = next(Path(self.temp.name).glob("*_Report.html")).read_text()
                self.assertIn(f'<span class="footer-developer">{nutrition.DEVELOPER_CREDIT}</span>', html)
                theme = "theme-dark" if dark else "theme-light"
                self.assertIn(f'<html lang="en" class="{theme}">', html)
                self.assertEqual(html.count('<th scope="col">Food Item</th><th scope="col">Amount</th>'), 3)
                self.assertNotIn("{{", html)

    def test_report_excludes_unmarked_weights(self):
        self.prepare_report()
        self.app.daily_profiles[(self.app.date_var.get(), "Example")] = {"weight": "150"}
        with patch("nutrition_studio.app.client_report_directory", return_value=Path(self.temp.name)):
            self.app.generate_report()
        html = next(Path(self.temp.name).glob("*_Report.html")).read_text()
        self.assertIn("0 recent / 0 prior", html)

    def test_exports_use_separate_client_folders_and_preserve_previous_exports(self):
        self.prepare_report()
        export_root = Path(self.temp.name)
        previous_folder = export_root / "Example_Nutrition"
        previous_folder.mkdir()
        previous_report = previous_folder / "old_Report.html"
        previous_report.write_text("Previous export", encoding="utf-8")
        compact_date = datetime.datetime.strptime(self.app.date_var.get(), "%d%b%Y").strftime("%Y%m%d")
        expected_report = export_root / "Example_Reports" / f"Example_{compact_date}_Report.html"
        expected_snapshot = export_root / "Example_Snapshots" / f"Example_{compact_date}_Snapshot.jpg"
        browser = nutrition.webbrowser.open
        browser.reset_mock()

        with patch("nutrition_studio.settings.EXPORT_DIR", export_root):
            self.app.generate_report()
            snapshot = self.app.generate_jpg_screenshot()

        self.assertTrue(expected_report.is_file())
        self.assertEqual(snapshot, expected_snapshot)
        self.assertTrue(expected_snapshot.is_file())
        self.assertEqual(list(expected_report.parent.iterdir()), [expected_report])
        self.assertEqual(list(expected_snapshot.parent.iterdir()), [expected_snapshot])
        self.assertEqual(previous_report.read_text(encoding="utf-8"), "Previous export")
        self.assertEqual(list(previous_folder.iterdir()), [previous_report])
        self.assertEqual(browser.call_count, 2)
        browser.assert_any_call(expected_report.resolve().as_uri())
        browser.assert_any_call(expected_snapshot.resolve().as_uri())
        self.errors.assert_not_called()

    def test_jpg_screenshot_exports_selected_client_and_date(self):
        from PIL import Image
        self.app.prof_unlogged.set("25")
        with patch("nutrition_studio.app.client_snapshot_directory", return_value=Path(self.temp.name)):
            path = self.app.generate_jpg_screenshot()
        self.assertEqual(path.name, f"Example_{datetime.date.today():%Y%m%d}_Snapshot.jpg")
        with Image.open(path) as image:
            self.assertEqual(image.format, "JPEG")
            self.assertEqual(image.mode, "RGB")
            self.assertEqual(image.width, 1440)
            image.load()
        data = self.app._jpg_screenshot_data()
        self.assertEqual(data["client"], "Example")
        self.assertEqual(data["meals"]["Breakfast"], [{"food": "Example food", "amount": "100g"}])
        self.assertEqual(data["meals"]["Lunch"], [])
        self.assertEqual(data["references"][0][1], "125")
        self.assertEqual(data["references"][1][1], "10.0")
        self.assertIn(("Est. unlogged", "25 kcal"), data["energy"])
        self.assertEqual(data["credit"], nutrition.DEVELOPER_CREDIT)
        self.errors.assert_not_called()

    def test_snapshot_food_totals_use_the_selected_days_captured_rows(self):
        from nutrition_studio.exports.screenshot import daily_food_totals, screenshot_layout
        self.app._is_loading = True
        self.app.add_populated_row("Lunch", "Example food", "150")
        self.app.add_populated_row("Dinner", "Example food", "200")
        self.app._is_loading = False
        self.app.update_all_totals()
        data = self.app._jpg_screenshot_data()
        self.assertEqual(daily_food_totals(data["meals"]),
                         [{"food": "Example food", "amount": "450g"}])
        labels = [op[2] for op in screenshot_layout(data)[1] if op[0] == "text"]
        self.assertIn("450g", labels[labels.index("DAILY FOOD TOTALS — ALL MEALS"):])
        self.assertEqual(self.app.row_data["Lunch"][0]["amount"].get(), "150")
        self.assertEqual(self.app.row_data["Dinner"][0]["amount"].get(), "200")

    def test_snapshot_profile_shows_converted_weight_and_bmi_category(self):
        from nutrition_studio.exports.screenshot import screenshot_layout
        self.app.prof_weight.set("148.8")
        self.app.prof_height.set("157")
        data = self.app._jpg_screenshot_data()
        weight_line = "Height: 157 cm  |  Weight: 148.8 lbs (67.5 kg)"
        bmi_line = "BMI: 27.4 (Overweight)"
        self.assertIn(weight_line, data["profile"])
        self.assertIn(bmi_line, data["profile"])
        labels = [operation[2] for operation in screenshot_layout(data)[1] if operation[0] == "text"]
        self.assertIn(" ".join(weight_line.split()), labels)
        self.assertIn(bmi_line, labels)
        self.assertEqual(self.app.prof_weight.get(), "148.8")

    def test_snapshot_calorie_balance_below_goal_uses_intake_and_tdee(self):
        from nutrition_studio.exports.screenshot import screenshot_layout
        self.app.prof_goal.set("Lose Weight")
        self.app.prof_unlogged.set("100")
        reference = nutrition.compute_adult_nutrition_targets(
            weight_lbs=self.app.prof_weight.get(), height_cm=self.app.prof_height.get(),
            age=self.app.prof_age.get(), gender=self.app.prof_gender.get(),
            activity=self.app.prof_activity.get(), goal=self.app.prof_goal.get())
        for difference, expected in ((-396, "Deficit (-396 kcal)"),
                                     (0, "Near maintenance (+0 kcal)"),
                                     (250, "Surplus (+250 kcal)")):
            with self.subTest(difference=difference):
                self.app._logged_totals["cals"] = reference["tdee"] + difference - 100
                data = self.app._jpg_screenshot_data()
                goal = "Goal: Lose Weight"
                line = f"Calorie balance (est.): {expected}"
                self.assertEqual(data["profile"][data["profile"].index(goal) + 1], line)
                for width in (720, 1440):
                    dimensions, operations = screenshot_layout(data, width=width)
                    labels = [operation[2] for operation in operations if operation[0] == "text"]
                    self.assertEqual(labels[labels.index(goal) + 1], line)
                    for kind, (x, y, *rest), value, font, _color in operations:
                        if kind == "text":
                            self.assertGreaterEqual(x, 0)
                            self.assertLessEqual(x + font.getlength(value), width)
                            self.assertLess(y + font.size, dimensions[1])

    def test_calorie_balance_description_uses_unrounded_boundaries(self):
        for value, expected in ((-50.1, "Deficit (-50 kcal)"),
                                (-50, "Near maintenance (-50 kcal)"),
                                (-0.4, "Near maintenance (+0 kcal)"),
                                (50, "Near maintenance (+50 kcal)"),
                                (50.1, "Surplus (+50 kcal)")):
            with self.subTest(value=value):
                self.assertEqual(nutrition.calorie_balance_description(value), expected)
        for invalid in (float('nan'), float('inf'), float('-inf')):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValueError):
                    nutrition.calorie_balance_description(invalid)

    def test_snapshot_bmi_category_uses_unrounded_values_at_category_boundaries(self):
        self.app.prof_height.set("200")
        for bmi, category in ((18.49, "Underweight"), (18.5, "Normal"), (24.96, "Normal"),
                              (25, "Overweight"), (29.96, "Overweight"), (30, "Obese")):
            with self.subTest(bmi=bmi):
                self.app.prof_weight.set(str(bmi * 4 * nutrition.LBS_TO_KG_RATIO))
                data = self.app._jpg_screenshot_data()
                self.assertIn(f"BMI: {bmi:.1f} ({category})", data["profile"])

    def test_jpg_screenshot_finishes_valid_edits_and_uses_snapshot_units(self):
        row = self.app.row_data["Breakfast"][0]
        row["_on_edit"]()
        row["amount"].set("200")
        with patch("nutrition_studio.app.client_snapshot_directory", return_value=Path(self.temp.name)):
            path = self.app.generate_jpg_screenshot()
        self.assertTrue(path.exists())
        self.assertIsNone(row["_edit_before"])
        self.assertEqual(self.app._jpg_screenshot_data()["meals"]["Breakfast"][0]["amount"], "200g")
        row["_snapshot"] = {"unit": "ml"}
        self.assertEqual(self.app._jpg_screenshot_data()["meals"]["Breakfast"][0]["amount"], "200ml")

    def test_snapshot_percentages_use_full_precision_references_and_estimated_energy(self):
        reference = nutrition.compute_adult_nutrition_targets(weight_lbs=150, height_cm=175, age=30,
            gender="Male", activity="Moderate Exercise (3-5 days/week)", goal="Maintain Weight")
        targets = reference["macros"]
        self.app.prof_unlogged.set("100")
        self.app._logged_totals = {"cals": targets["cals"] * 0.9 - 100,
                                   "pro": targets["pro"] * 1.07, "carbs": 0,
                                   "fat": targets["fat"] * 0.72, "fib": targets["fib"] * 1.22}
        data = self.app._jpg_screenshot_data()
        self.assertEqual([row[3] for row in data["references"]], ["90%", "107%", "0%", "72%", "122%"])
        self.assertEqual(data["references"][0][2],
                         f"{reference['calorie_lower']:,.0f}-{reference['calorie_upper']:,.0f}")

    def test_jpg_screenshot_uses_selected_historical_date_and_legacy_food_units(self):
        date = self.other_date()
        self.app.switch_context(date, "Example")
        self.app._is_loading = True
        self.app.add_populated_row("Lunch", "Legacy drink", "250", snapshot={
            "food": "Legacy drink", "amount": "250", "unit": "ml", "cals": 60,
            "pro": 0, "carbs": 15, "fat": 0, "fib": 0})
        self.app._is_loading = False
        self.app.update_all_totals()
        with patch("nutrition_studio.app.client_snapshot_directory", return_value=Path(self.temp.name)):
            path = self.app.generate_jpg_screenshot()
        compact_date = datetime.datetime.strptime(date, "%d%b%Y").strftime("%Y%m%d")
        self.assertEqual(path.name, f"Example_{compact_date}_Snapshot.jpg")
        self.assertEqual(self.app._jpg_screenshot_data()["meals"]["Lunch"], [{"food": "Legacy drink", "amount": "250ml"}])

    def test_jpg_screenshot_rejects_invalid_profile_or_pending_row(self):
        self.app.prof_age.set("17")
        with patch("nutrition_studio.app.client_snapshot_directory", return_value=Path(self.temp.name)):
            self.assertIsNone(self.app.generate_jpg_screenshot())
        self.assertFalse(list(Path(self.temp.name).glob("*.jpg")))
        self.app.prof_age.set("30")
        row = self.app.row_data["Breakfast"][0]
        row["_on_edit"]()
        row["amount"].set("0")
        self.assertIsNone(self.app.generate_jpg_screenshot())
        self.assertIsNotNone(row["_edit_before"])
        self.assertFalse(list(Path(self.temp.name).glob("*.jpg")))

    def test_jpg_screenshot_save_failure_is_reported_without_opening_browser(self):
        browser = nutrition.webbrowser.open
        browser.reset_mock()
        with patch("nutrition_studio.app.client_snapshot_directory", return_value=Path(self.temp.name)), \
             patch("nutrition_studio.exports.screenshot.save_screenshot_jpg", side_effect=OSError("Permission denied")):
            self.assertIsNone(self.app.generate_jpg_screenshot())
        self.errors.assert_called_once()
        browser.assert_not_called()

    def test_snapshot_has_white_space_above_and_below_content(self):
        from PIL import Image
        from nutrition_studio.exports.screenshot import save_screenshot_jpg
        data = self.app._jpg_screenshot_data()
        for width in (720, 1440):
            with self.subTest(width=width):
                path = Path(self.temp.name) / f"padded_snapshot_{width}.jpg"
                save_screenshot_jpg(data, path, width=width)
                with Image.open(path) as image:
                    self.assertEqual(image.width, width)
                    padding = round(240 * width / 1440)
                    for band in ((0, 0, width, padding),
                                 (0, image.height - padding, width, image.height)):
                        with image.crop(band) as white_space:
                            # Allow tiny JPEG compression variations in the white bands.
                            self.assertTrue(all(low >= 250 for low, _high in white_space.getextrema()))
                    with image.crop((0, padding, width, image.height - padding)) as content:
                        self.assertTrue(any(low < 200 for low, _high in content.getextrema()))

    def test_screenshot_wraps_long_names_without_clipping_and_preserves_existing_export_on_failure(self):
        from PIL import Image
        from nutrition_studio.exports.screenshot import screenshot_layout, save_screenshot_jpg, screenshot_font
        data = self.app._jpg_screenshot_data()
        original_height = screenshot_layout(data)[0][1]
        data["client"] = "Very Long Client " * 25
        data["meals"]["Breakfast"] = [{"food": "LongFoodName" * 40 + " café 蔬菜", "amount": "12.5ml"}]
        dimensions, operations = screenshot_layout(data)
        labels = [operation[2] for operation in operations if operation[0] == "text"]
        self.assertIn("DAILY NUTRITION SNAPSHOT", labels)
        self.assertIn("% Target", labels)
        self.assertIn("Amount", labels)
        self.assertNotIn("Qty", labels)
        self.assertEqual(labels[-2:], ["Generated by Nutrition Studio App", nutrition.DEVELOPER_CREDIT])
        for row in data["references"]:
            self.assertIn(row[3], labels)
        font = screenshot_font(40)
        self.assertGreater(font.getlength("WWW"), font.getlength("iii"))
        self.assertGreater(dimensions[1], original_height)
        for kind, (x, y, *rest), value, font, _color in operations:
            if kind == "text":
                self.assertGreaterEqual(x, 0)
                self.assertLessEqual(x + font.getlength(value), 1440)
                self.assertLess(y + font.size, dimensions[1])
        path = Path(self.temp.name) / "screenshot.jpg"
        save_screenshot_jpg(data, path)
        previous = path.read_bytes()
        with patch("nutrition_studio.exports.screenshot.Image.Image.save", side_effect=OSError("disk full")):
            with self.assertRaises(OSError): save_screenshot_jpg(data, path)
        self.assertEqual(path.read_bytes(), previous)
        self.assertFalse(list(Path(self.temp.name).glob(".screenshot_*")))
        with Image.open(path) as image: self.assertEqual(image.size, dimensions)

    def test_autocomplete_debounces_and_reuses_popup(self):
        row = self.app.row_data["Lunch"][-1]
        entry = row["_widgets"][0]
        event = Mock(keysym="e")
        row["food"].set("Ex")
        entry.bindings["<KeyRelease>"](event)
        job = self.app._autocomplete_search_job
        row["food"].set("Exam")
        entry.bindings["<KeyRelease>"](event)
        self.assertNotIn(job, self.app.jobs)
        self.app.jobs.pop(self.app._autocomplete_search_job)()
        popup = self.app.autocomplete_win
        row["food"].set("Example")
        entry.bindings["<KeyRelease>"](event)
        self.app.jobs.pop(self.app._autocomplete_search_job)()
        self.assertIs(self.app.autocomplete_win, popup)
        self.assertEqual(self.app._autocomplete_matches, ["Example food"])
        self.assertIn("100g", self.app.autocomplete_lb.items[0])

    def test_adult_target_guard_and_energy_accounting_remain_unchanged(self):
        with self.assertRaises(ValueError):
            nutrition.compute_adult_nutrition_targets(weight_lbs=150, height_cm=175, age=17,
                gender="Male", activity="Moderate Exercise (3-5 days/week)", goal="Maintain Weight")
        self.assertEqual(nutrition.estimate_total_intake(100, 25), 125)

    def test_cancel_row_edit_restores_snapshot_and_saved_totals(self):
        row = self.app.row_data["Breakfast"][0]
        before = deepcopy(row["_snapshot"])
        row["_on_edit"]()
        row["amount"].set("200")
        self.assertEqual(self.app._macro_total("cals"), 400)
        self.app.prof_unlogged.set("25")
        self.app.update_profile()
        persisted = next(record for record in self.read_workbook()["Logs"].iter_rows(values_only=True)
                         if record[2] == "Breakfast")
        self.assertEqual(float(str(persisted[4]).lstrip("'")), 100)
        row["_on_cancel"]()
        self.assertEqual(row["amount"].get(), "100")
        self.assertEqual(row["_snapshot"], before)
        self.assertEqual(self.app._macro_total("cals"), 100)
        self.assertIsNone(row["_edit_before"])

    def test_save_row_edit_commits_current_nutrients(self):
        row = self.app.row_data["Breakfast"][0]
        row["_on_edit"]()
        row["amount"].set("200")
        row["_on_add"]()
        self.assertIsNone(row["_edit_before"])
        self.assertEqual(self.app.all_temp_logs[(self.app.date_var.get(), "Example")]["Breakfast"][0]["snapshot"]["cals"], 400)
        self.assertEqual(row["_action_buttons"]["save"].winfo_manager(), "")

    def test_amount_enter_adds_a_food_without_an_add_button(self):
        row = self.app.row_data["Lunch"][-1]
        self.assertNotIn("add", row["_action_buttons"])
        self.assertTrue(all(button.winfo_manager() == "" for button in row["_action_buttons"].values()))
        row["food"].set("Example food")
        row["amount"].set("75")
        self.assertEqual(row["_widgets"][1].bindings["<Return>"](Mock()), "break")
        self.assertTrue(row["_committed"])
        self.assertEqual(len(self.app.row_data["Lunch"]), 2)
        self.assertEqual(self.app.row_data["Lunch"][-1]["food"].get(), "")
        self.assertEqual(row["_entry_hint"].winfo_manager(), "")
        saved = self.app.all_temp_logs[(self.app.date_var.get(), "Example")]["Lunch"]
        self.assertEqual(saved[0]["amount"], "75")

    def test_invalid_row_uses_inline_feedback(self):
        row = self.app.row_data["Lunch"][-1]
        row["food"].set("Unknown")
        row["amount"].set("10")
        row["_on_add"]()
        self.assertEqual(row["error"].get(), "Select a saved food.")
        self.warnings.assert_not_called()
        row["food"].set("Example food")
        row["amount"].set("0")
        row["_on_add"]()
        self.assertEqual(row["error"].get(), "Enter a quantity above zero.")

    def test_tab_without_suggestion_moves_focus_normally(self):
        row = self.app.row_data["Lunch"][-1]
        callback = row["_widgets"][0].bindings["<Tab>"]
        self.assertIsNone(callback(Mock(keysym="Tab", state=0)))
        row["food"].set("Unmatched name")
        self.assertIsNone(callback(Mock(keysym="Tab", state=0)))
        self.assertIsNone(callback(Mock(keysym="Tab", state=1)))

    def test_escape_dismisses_pending_search_before_cancelling_edit(self):
        row = self.app.row_data["Breakfast"][0]
        row["_on_edit"]()
        row["amount"].set("200")
        entry = row["_widgets"][0]
        entry.bindings["<KeyRelease>"](Mock(keysym="e"))
        entry.bindings["<KeyPress>"](Mock(keysym="Escape"))
        self.assertIsNone(self.app._autocomplete_search_job)
        self.assertIsNotNone(row["_edit_before"])
        entry.bindings["<KeyPress>"](Mock(keysym="Escape"))
        self.assertIsNone(row["_edit_before"])
        self.assertEqual(row["amount"].get(), "100")

    def test_keyboard_move_preserves_order_snapshots_and_historical_lock(self):
        self.app.add_populated_row("Breakfast", "Example food", "50",
            {"food": "Example food", "amount": "50", "unit": "g", "cals": "70"})
        row = self.app.row_data["Breakfast"][0]
        row["_drag_handle"].bindings["<Down>"](Mock())
        self.assertEqual([r["amount"].get() for r in self.app.row_data["Breakfast"][:-1]], ["50", "100"])
        self.assertEqual(self.app._macro_total("cals"), 170)
        past = (datetime.date.today() - datetime.timedelta(days=1)).strftime("%d%b%Y")
        self.app.all_temp_logs[(past, "Example")] = deepcopy(self.app.all_temp_logs[(self.app.date_var.get(), "Example")])
        self.assertTrue(self.app.switch_context(past, "Example"))
        row = self.app.row_data["Breakfast"][0]
        self.app._move_meal_row("Breakfast", row, 1)
        self.assertEqual(self.app.row_data["Breakfast"][0]["amount"].get(), "50")

    def test_invalid_pending_edit_blocks_navigation_without_writing(self):
        row = self.app.row_data["Breakfast"][0]
        row["_on_edit"]()
        row["amount"].set("")
        old_date = self.app.date_var.get()
        before = self.workbook_path.read_bytes()
        self.assertFalse(self.app.switch_context(self.other_date(), "Example"))
        self.assertEqual(self.app.date_var.get(), old_date)
        self.assertEqual(self.workbook_path.read_bytes(), before)
        self.assertIsNotNone(row["_edit_before"])

    def test_navigation_finishes_valid_pending_edit(self):
        old_date = self.app.date_var.get()
        row = self.app.row_data["Breakfast"][0]
        row["_on_edit"]()
        row["amount"].set("200")
        self.assertTrue(self.app.switch_context(self.other_date(), "Example"))
        record = self.app.all_temp_logs[(old_date, "Example")]["Breakfast"][0]
        self.assertEqual(record["amount"], "200")
        self.assertEqual(record["snapshot"]["cals"], 400)

    def test_profile_validation_is_inline_and_keeps_unsaved_input(self):
        message = self.variable()
        self.app._profile_error_fields = {"Weight (lbs)": (Widget(), message, Widget())}
        self.app.prof_weight.set("0")
        self.app.calculate_nutrition.reset_mock()
        self.assertFalse(self.app.update_profile())
        self.assertEqual(message.get(), "Enter a number above zero.")
        self.assertEqual(self.app.prof_weight.get(), "0")
        self.app.calculate_nutrition.assert_not_called()
        self.warnings.assert_not_called()

    def test_save_status_shows_success_dirty_state_and_recovery(self):
        self.app._save_status_text = self.variable()
        self.app.save_status_label = Widget()
        self.app.reload_button = Widget()
        self.app.update_idletasks = Mock()
        self.assertTrue(self.app.save_temp_data_silent())
        self.assertEqual(self.app._save_status_text.get(), "Saved")
        self.app.row_data["Breakfast"][0]["amount"].set("200")
        self.assertEqual(self.app._save_status_text.get(), "Unsaved changes")
        with patch("nutrition_studio.storage.workbook.atomic_save_workbook", side_effect=OSError("locked")):
            self.assertFalse(self.app.save_temp_data_silent())
        self.assertIn("Save failed", self.app._save_status_text.get())
        self.assertEqual(self.app.reload_button.winfo_manager(), "pack")

    def test_filtering_does_not_turn_selected_update_into_duplicate_add(self):
        original = ["Example", "100g", "100", "10", "10", "1", "1", "", ""]
        changed = original.copy(); changed[2] = "120"
        editor = SimpleNamespace(all_records=[original.copy()], sheet_name="FoodItems", renames={},
                                 validate_and_format_record=lambda: changed,
                                 _normalized_row=nutrition.DatabaseEditorWindow._normalized_row)
        editor._has_duplicate_primary_key = MethodType(nutrition.DatabaseEditorWindow._has_duplicate_primary_key, editor)
        self.assertTrue(nutrition.DatabaseEditorWindow._commit_form_record(editor, selected_values=original))
        self.assertEqual(len(editor.all_records), 1)
        self.assertEqual(editor.all_records[0][2], "120")

    def test_supplied_workbook_round_trip_uses_only_a_temporary_copy(self):
        original_path = Path(__file__).resolve().parents[1] / "archives" / "nutrition_app.xlsx"
        original_bytes = original_path.read_bytes()
        self.workbook_path.write_bytes(original_bytes)
        self.assertTrue(self.app.load_database())
        before = deepcopy(self.app.all_temp_logs)
        self.assertTrue(self.app.save_temp_data_silent())
        self.assertTrue(self.app.load_database())
        for key, meals in before.items():
            for meal, records in meals.items():
                restored = self.app.all_temp_logs[key][meal]
                self.assertEqual([(r["food"], r["amount"]) for r in records],
                                 [(r["food"], r["amount"]) for r in restored])
                for old, new in zip(records, restored):
                    if old.get("snapshot"):
                        for macro in nutrition.MACROS:
                            self.assertEqual(float(old["snapshot"][macro]), float(new["snapshot"][macro]))
        self.assertEqual(original_path.read_bytes(), original_bytes)


if __name__ == "__main__":
    unittest.main()
