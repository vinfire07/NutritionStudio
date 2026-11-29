"""Native Tk layout checks. Run with NUTRITION_GUI_TESTS=1 in a graphical session."""
import datetime
import os
import shutil
import tempfile
import time
import threading
import unittest
import traceback
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import openpyxl

import nutrition_studio.app as nutrition


class LayoutPolicyTests(unittest.TestCase):
    def test_form_columns_wrap_and_never_disappear(self):
        self.assertEqual(nutrition.responsive_columns(940, 260, 3), 3)
        self.assertEqual(nutrition.responsive_columns(700, 260, 3), 2)
        self.assertEqual(nutrition.responsive_columns(200, 260, 3), 1)
        self.assertEqual(nutrition.responsive_columns(900, 260 * 1.3, 3), 2)

    def test_popup_moves_above_field_at_bottom_of_display(self):
        self.assertEqual(nutrition.popup_geometry(100, 800, 25, 320, 150, 1440, 900), "320x150+100+650")
        self.assertEqual(nutrition.popup_geometry(1400, 100, 25, 320, 150, 1440, 900), "320x150+1120+125")

    def test_restored_windows_and_dialogs_fit_small_displays(self):
        self.assertEqual(nutrition.dialog_size(1500, 700, 1024, 768), "964x678")
        self.assertEqual(nutrition.restored_window_size("1440x900", 800, 600), "750x535")

    def test_context_states_distinguish_history_planning_and_unlocks(self):
        today = datetime.date(2026, 10, 10)
        self.assertEqual(nutrition.journal_mode("10Oct2026", "Example", None, today)[0], "Today")
        self.assertEqual(nutrition.journal_mode("11Oct2026", "Example", None, today)[0], "Future planning")
        self.assertEqual(nutrition.journal_mode("09Oct2026", "Example", None, today)[0], "Historical — locked")
        self.assertEqual(nutrition.journal_mode("09Oct2026", "Example", ("09Oct2026", "Example"), today)[0], "Historical — editing")


@unittest.skipUnless(os.environ.get("NUTRITION_GUI_TESTS") == "1", "Requires an explicitly enabled graphical session")
class NativeLayoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.directory = Path(cls.temp.name)
        workbook = openpyxl.Workbook()
        sheet = workbook.active
        sheet.title = "Profiles"
        sheet.append([field[1] for field in nutrition.DatabaseEditorWindow.PROFILE_FIELDS])
        sheet.append(["UI Test", "Male", 30, 175, 150, "Moderate Exercise (3-5 days/week)", "Maintain Weight", None, 0])
        foods = workbook.create_sheet("FoodItems")
        foods.append([field[0] for field in nutrition.DatabaseEditorWindow.FOOD_FIELDS])
        foods.append(["Test food", "100g", 120, 10, 15, 2, 1, "", ""])
        logs = workbook.create_sheet("Logs")
        logs.append(nutrition.LOG_HEADERS)
        today = datetime.date.today().strftime("%d%b%Y")
        logs.append(["META", today, "UI Test", "1000x700"])
        logs.append([today, "UI Test", "Breakfast", "Test food", "100", "", "", "", "", "", "", "g", 120, 10, 15, 2, 1])
        cls.path = cls.directory / "nutrition_app.xlsx"
        workbook.save(cls.path)
        workbook.close()
        cls._fixture_bytes = cls.path.read_bytes()
        primary_path = cls.path
        if getattr(cls, "SQLITE_BACKEND", False):
            from nutrition_studio.storage.sqlite import migrate_workbook
            cls.sqlite_path = cls.directory / "nutrition_app.sqlite"
            migrate_workbook(cls.path, cls.sqlite_path)
            cls._sqlite_fixture_bytes = cls.sqlite_path.read_bytes()
            primary_path = cls.sqlite_path
        cls.patches = [patch("nutrition_studio.app.WORKBOOK_PATH", cls.path),
                       patch("nutrition_studio.app.DATABASE_PATH", primary_path),
                       patch("nutrition_studio.app.user_ui_settings_path", return_value=cls.directory / "ui_settings.json"),
                       patch("nutrition_studio.app.messagebox.showerror", Mock()),
                       patch("nutrition_studio.app.messagebox.showwarning", Mock()),
                       patch("nutrition_studio.app.messagebox.askyesno", return_value=True),
                       patch("nutrition_studio.app.webbrowser.open", Mock())]
        for item in cls.patches:
            item.start()
        try:
            cls.app = nutrition.NutritionTrackerApp()
            cls.callback_errors = []
            cls.app.report_callback_exception = lambda kind, value, trace: cls.callback_errors.append(
                "".join(traceback.format_exception(kind, value, trace)))
            cls.app.update()
            cls.wait_for_operations()
        except Exception:
            for item in reversed(cls.patches): item.stop()
            cls.temp.cleanup()
            raise

    @classmethod
    def tearDownClass(cls):
        cls.app.destroy()
        for item in reversed(cls.patches): item.stop()
        cls.temp.cleanup()

    def test_main_age_and_gender_are_labels_and_profile_table_sizes_follow_values(self):
        if not self.app._profile_expanded:
            self.app.toggle_profile_details()
        self.app.update()
        self.assertIsInstance(self.app.age_label, nutrition.ttk.Label)
        self.assertIsInstance(self.app.gender_label, nutrition.ttk.Label)
        self.assertNotIn(self.app.age_label, [widget for widget, state in self.app.profile_input_widgets])
        self.assertNotIn(self.app.gender_label, [widget for widget, state in self.app.profile_input_widgets])
        editor = nutrition.DatabaseEditorWindow(self.app, "Profiles", self.path)
        try:
            editor.geometry("1450x800")
            editor.update()
            self.assertIn("Birth date", editor.entries)
            self.assertIsInstance(editor._form_errors["Age"][0], nutrition.ttk.Label)
            for col in editor.headers:
                self.assertEqual(str(editor.tree.heading(col, "anchor")), "w")
            self.assertGreater(editor.tree.column("Name", "width"), editor.tree.column("Gender", "width"))
            self.assertGreater(editor.tree.column("Activity Level", "width"), editor.tree.column("Age", "width"))
            width = sum(editor.tree.column(col, "width") for col in editor.headers)
            self.assertGreaterEqual(width, editor.tree.winfo_width() - 10)
            item = editor.tree.get_children()[0]
            editor.tree.selection_set(item)
            editor.on_select(None)
            editor.entries["Birth date"].set("1990-01-02")
            self.assertEqual(editor.entries["Age"].get(), str(datetime.date.today().year - 1990))
        finally:
            editor.destroy()

    def test_reference_ranges_and_target_percentages_remain_readable(self):
        self.app._is_loading = True
        try:
            for field, value in dict(age='33', gender='Male', weight='147.2', height='157',
                                     bf='21.7', goal='Lose Weight',
                                     activity='Moderate Exercise (3-5 days/week)').items():
                getattr(self.app, 'prof_' + field).set(value)
        finally:
            self.app._is_loading = False
        self.app.calculate_nutrition()
        self.app._logged_totals.update(carbs=270.6, fat=43.9, fib=38)
        self.app.update_progress_display()
        self.app.update()
        self.assertEqual(self.app._reference_details['carbs'].cget('text'), '222.2–321.0 g range')
        self.assertEqual(self.app._reference_details['fat'].cget('text'), '43.9–76.8 g range')
        self.assertEqual(self.app.disp_target['fib'].get(), '38.0')
        self.assertEqual(self.app.disp_pct['carbs'].get(), '120%')
        self.assertEqual(self.app.disp_pct['fat'].get(), '67%')
        self.assertEqual(self.app.disp_status['fat'].get(), '✅ Within Reference Range')
        self.assertEqual(self.app.disp_status['carbs'].get(), '✅ Within Reference Range')
        for dark in (False, True):
            if self.app._dark_mode != dark:
                self.app.toggle_appearance()
            for geometry in ('940x600', '1440x900'):
                for zoom in (80, 100, 130):
                    self.check_layout(geometry, zoom)
                    for key, label in self.app._reference_details.items():
                        self.assertTrue(label.winfo_ismapped())
                        card = self.app._reference_cards[key][0]
                        self.assertLessEqual(label.winfo_width(), card.winfo_width())
                        self.assertLessEqual(label.winfo_reqwidth(), card.winfo_width())
        self.assertFalse(self.callback_errors)

    def test_body_fat_goal_is_read_only_live_and_wraps_with_profile(self):
        self.app.prof_goal.set('Lose Weight')
        self.app.prof_bf.set('21.6')
        self.app.prof_target_bf.set('13')
        if not self.app._profile_expanded:
            self.app.toggle_profile_details()
        self.app.update()
        self.assertIsNotNone(self.app._body_fat_goal_estimate().date)
        first = self.app._body_fat_goal_values['date'].get()
        self.app.prof_target_bf.set('12')
        self.app.update()
        self.assertNotEqual(self.app._body_fat_goal_values['date'].get(), first)
        target_control = self.app._profile_error_fields['Target Body Fat (%)'][0]
        self.assertIn(target_control, [widget for widget, state in self.app.profile_input_widgets])
        for _container, fields, _max in [self.app._profile_grid_groups['body_fat_goal']]:
            for field in fields:
                self.assertTrue(all(not isinstance(child, nutrition.ttk.Entry) for child in field.winfo_children()))
        for geometry in ('1440x900', '940x600'):
            for zoom in (80, 100, 130):
                self.check_layout(geometry, zoom)
                for group in ('nutrition', 'body_fat_goal'):
                    container, fields, _ = self.app._profile_grid_groups[group]
                    for field in fields:
                        self.assertLessEqual(field.winfo_rootx() + field.winfo_width(),
                                             self.app.winfo_rootx() + self.app.winfo_width())
        self.app.prof_target_bf.set('0')
        self.assertFalse(self.app._validate_profile_inputs())
        self.app.prof_target_bf.set('')
        self.app.update()
        self.assertFalse(self.app._body_fat_goal_panels[0].winfo_manager())
        self.assertFalse(self.callback_errors)

    def test_birth_date_calendar_navigation_confirmation_and_cancel(self):
        editor = nutrition.DatabaseEditorWindow(self.app, "Profiles", self.path)
        try:
            item = editor.tree.get_children()[0]
            editor.tree.selection_set(item)
            editor.on_select(None)
            old_age = editor.entries["Age"].get()
            editor.birth_date_button.invoke()
            editor.update()
            picker = editor._birth_date_picker
            self.assertEqual(editor.entries["Birth date"].get(), "")
            self.assertIsNone(picker.calendar.selection_get())
            self.assertEqual(str(picker.use_button.cget("state")), "disabled")
            self.assertEqual(picker.calendar.cget("maxdate"), datetime.date.today())
            picker.year.set("1990")
            picker.month.set("October")
            picker.browse()
            self.assertEqual(picker.calendar.get_displayed_month(), (10, 1990))
            picker.calendar.selection_set(datetime.date(1990, 10, 13))
            picker.update_selection()
            # Leaving the year control must not discard a chosen day.
            picker.browse()
            self.assertEqual(picker.calendar.selection_get(), datetime.date(1990, 10, 13))
            self.assertEqual(editor.entries["Birth date"].get(), "")
            self.assertEqual(editor.entries["Age"].get(), old_age)
            picker.use_button.invoke()
            editor.update()
            self.assertFalse(picker.winfo_exists())
            self.assertEqual(editor.grab_current(), editor)
            self.assertEqual(editor.entries["Birth date"].get(), "1990-10-13")
            from nutrition_studio.domain.profiles import profile_age
            self.assertEqual(editor.entries["Age"].get(), profile_age({"birthday": "1990-10-13"}))
            editor.birth_date_button.invoke()
            editor.update()
            picker = editor._birth_date_picker
            self.assertEqual(picker.calendar.selection_get(), datetime.date(1990, 10, 13))
            picker.month_control.focus_force()
            picker.month_control.event_generate("<Return>")
            editor.update()
            self.assertTrue(picker.winfo_exists())
            self.assertEqual(editor.entries["Birth date"].get(), "1990-10-13")
            picker.calendar.selection_set(datetime.date(1980, 1, 2))
            picker.destroy()
            editor.update()
            self.assertEqual(editor.entries["Birth date"].get(), "1990-10-13")
            self.assertEqual(editor.grab_current(), editor)
        finally:
            editor.destroy()

    def setUp(self):
        self.callback_errors.clear()
        self.app.set_ui_zoom(100, save=False)
        if self.app._dark_mode:
            self.app.toggle_appearance()
        if self.app._profile_expanded:
            self.app.toggle_profile_details()
        # Each test starts from the same temporary workbook and journal context.
        self.path.write_bytes(self._fixture_bytes)
        self.app._is_loading = True
        self.app.date_var.set(datetime.date.today().strftime("%d%b%Y"))
        self.app.prof_name.set("UI Test")
        self.app._backdated_edit_context = None
        try:
            self.assertTrue(self.app.load_database())
        finally:
            self.app._is_loading = False
        self.app.geometry("1440x900")
        self.app.update()

    def tearDown(self):
        self.wait_for_operations()
        self.assertFalse(self.callback_errors, self.callback_errors[:2])

    def test_overnight_focus_and_today_refresh_locks_without_rebuilding_rows(self):
        app = self.app
        today = datetime.date.today()
        clock = SimpleNamespace(datetime=datetime.datetime, timedelta=datetime.timedelta,
                                date=Mock(today=Mock(return_value=today)))
        saved = app.row_data['Breakfast'][0]
        saved['_on_edit']()
        saved['amount'].set('175')
        pending = app.row_data['Lunch'][-1]
        pending['food'].set('Test food')
        pending['amount'].set('85')
        app.prof_weight.set('151.5')
        path = getattr(self, 'sqlite_path', self.path)
        before = path.read_bytes()
        with patch.object(nutrition, 'datetime', clock):
            clock.date.today.return_value = today + datetime.timedelta(days=1)
            app.event_generate('<FocusIn>')
            app.update()
            self.assertEqual(app._context_state_text.get(), 'Historical — locked')
            self.assertTrue(all(str(widget.cget('state')) == 'disabled' for widget, _ in app.profile_input_widgets))
            self.assertTrue(saved['_controller'].amount_entry.instate(['disabled']))
            self.assertEqual(pending['_controller'].amount_entry.winfo_manager(), 'grid')
            empty = app.row_data['Dinner'][-1]
            self.assertEqual(app.meal_containers['Dinner'].grid_rowconfigure(empty['_grid_row'])['minsize'], 0)
            saved['_controller'].handle_add()
            self.assertEqual(saved['amount'].get(), '175')
            self.assertIsNotNone(saved['_edit_before'])
            app.btn_edit_logs.invoke()
            self.assertEqual(app._context_state_text.get(), 'Historical — editing')
            self.assertFalse(saved['_controller'].amount_entry.instate(['disabled']))
            self.assertTrue(saved['_action_buttons']['drag'].instate(['disabled']))
            self.assertEqual(app.row_data['Dinner'][-1]['_controller'].amount_entry.winfo_manager(), 'grid')
            clock.date.today.return_value = today
            app._refresh_date_state()
            self.assertEqual(app._context_state_text.get(), 'Today')
            self.assertTrue(all(str(widget.cget('state')) == 'normal' for widget, _ in app.profile_input_widgets))
            # Same selected day used to return early and leave stale locks.
            for widget, _ in app.profile_input_widgets:
                widget.configure(state='disabled')
            app.go_to_today()
            self.assertTrue(all(str(widget.cget('state')) == 'normal' for widget, _ in app.profile_input_widgets))
        self.assertIs(app.row_data['Breakfast'][0], saved)
        self.assertEqual(saved['amount'].get(), '175')
        self.assertEqual(pending['amount'].get(), '85')
        self.assertEqual(app.prof_weight.get(), '151.5')
        self.assertEqual(path.read_bytes(), before)

    @classmethod
    def wait_for_operations(cls):
        deadline = time.monotonic() + 5
        while cls.app._operations.busy and time.monotonic() < deadline:
            cls.app.update()
            time.sleep(.005)
        if cls.app._operations.busy:
            raise AssertionError("Background operation did not finish")
        cls.app.update()

    def wait_for_database_search(self, editor):
        deadline = time.monotonic() + 2
        while getattr(editor, "_search_refresh_job", None) is not None and time.monotonic() < deadline:
            self.app.update()
            time.sleep(.005)
        self.assertIsNone(editor._search_refresh_job)
        self.app.update()

    def test_layout_at_small_and_large_sizes_all_zoom_levels(self):
        for dark in (False, True):
            if self.app._dark_mode != dark:
                self.app.toggle_appearance()
            for geometry in ("940x600", "1440x900"):
                for zoom in nutrition.UI_ZOOM_LEVELS:
                    with self.subTest(dark=dark, geometry=geometry, zoom=zoom):
                        self.check_layout(geometry, zoom)

    def check_layout(self, geometry, zoom):
        self.app.geometry(geometry)
        self.app.set_ui_zoom(zoom, save=False)
        self.app.update()
        sizes = {name: getattr(self.app, name).winfo_height() for name in
                 ("dashboard", "nutrition_section", "context_toolbar", "footer", "journal_pane")}
        self.assertGreaterEqual(self.app.main_frame.canvas.winfo_height(), 70, sizes)
        for widget in (self.app.profile_cb, self.app.context_date, self.app.save_status_label,
                       self.app.html_report_button, self.app.jpg_screenshot_button):
            self.assertTrue(widget.winfo_ismapped())
            right = widget.winfo_rootx() + widget.winfo_width()
            self.assertLessEqual(right, self.app.winfo_rootx() + self.app.winfo_width())
        for child in self.app.reference_grid.winfo_children():
            self.assertLessEqual(child.winfo_x() + child.winfo_width(), self.app.reference_grid.winfo_width() + 2)

    def main_layout_snapshot(self):
        panels = (self.app, self.app.dashboard, self.app.context_toolbar,
                  self.app.nutrition_section, self.app.footer, self.app.main_frame.canvas)
        return {"panels": [(widget.winfo_width(), widget.winfo_height()) for widget in panels],
                "tables": {meal: (container.winfo_reqwidth(), container.winfo_reqheight(),
                                   [container.grid_bbox(column, 0) for column in range(8)])
                           for meal, container in self.app.meal_containers.items()},
                "fonts": {name: str(nutrition.tb.Style().lookup(name, "font")) for name in
                          ("Nutrition.Section.TLabelframe.Label", "Nutrition.Metric.TLabelframe.Label",
                           "Nutrition.Compact.TButton")}}

    def test_database_open_keeps_main_layout(self):
        for dark in (False, True):
            if self.app._dark_mode != dark:
                self.app.toggle_appearance()
            for zoom in (80, 100, 130):
                self.app.set_ui_zoom(zoom, save=False)
                self.app.update()
                before = self.main_layout_snapshot()
                self.app.open_maintain_menu()
                self.app.update()
                menu = next(widget for widget in self.app.winfo_children()
                            if isinstance(widget, nutrition.tk.Toplevel))
                try:
                    self.assertEqual(before, self.main_layout_snapshot(), (dark, zoom, "menu"))
                    food_button = next(widget for widget in self.descendants(menu)
                                       if isinstance(widget, nutrition.ttk.Button) and widget.cget("text") == "Food Items")
                    food_button.invoke()
                    self.app.update()
                    self.assertEqual(before, self.main_layout_snapshot(), (dark, zoom, "Food Items"))
                finally:
                    for popup in self.app.winfo_children():
                        if isinstance(popup, nutrition.DatabaseEditorWindow): popup.wb.close()
                        if isinstance(popup, nutrition.tk.Toplevel): popup.destroy()

    def test_header_and_toolbar_buttons_have_matching_heights(self):
        self.app.go_to_today()
        for dark in (False, True):
            if self.app._dark_mode != dark:
                self.app.toggle_appearance()
            for zoom in nutrition.UI_ZOOM_LEVELS:
                with self.subTest(dark=dark, zoom=zoom):
                    self.app.set_ui_zoom(zoom, save=False)
                    self.app.update()
                    expected = self.app.profile_toggle.winfo_height()
                    buttons = [widget for widget in self.descendants(self.app.dashboard)
                               if isinstance(widget, nutrition.ttk.Button)]
                    self.assertGreaterEqual(len(buttons), 12)
                    for button in buttons:
                        self.assertEqual(button.winfo_height(), expected,
                                         (button.cget("text"), button.cget("style")))
                    arrows = list(self.app._date_navigation_buttons.values())
                    self.assertEqual(arrows[0].winfo_width(), arrows[1].winfo_width())

    def test_edit_button_stays_in_place_across_date_states(self):
        path = self.directory / "context_layout_test.xlsx"
        shutil.copyfile(self.path, path)
        try:
            with patch("nutrition_studio.app.WORKBOOK_PATH", path), \
                 patch("nutrition_studio.app.DATABASE_PATH", path), \
                 patch("nutrition_studio.app.messagebox.askyesno", return_value=True):
                self.assertTrue(self.app.load_database())
                for geometry in ("940x600", "1440x900"):
                    for zoom in (80, 100, 130):
                        with self.subTest(geometry=geometry, zoom=zoom):
                            self.app.geometry(geometry)
                            self.app.set_ui_zoom(zoom, save=False)
                            self.app.go_to_today()
                            self.app.update()
                            position = (self.app.btn_edit_logs.winfo_rootx(), self.app.btn_edit_logs.winfo_rooty())

                            def check_state(text, disabled):
                                self.app.update()
                                button = self.app.btn_edit_logs
                                self.assertEqual(self.app._context_state_text.get(), text)
                                self.assertEqual(button.instate(["disabled"]), disabled)
                                self.assertEqual(button.winfo_height(), self.app.profile_toggle.winfo_height())
                                self.assertTrue(button.winfo_ismapped())
                                self.assertEqual((button.winfo_rootx(), button.winfo_rooty()), position)
                                self.assertLessEqual(self.app.profile_toggle.winfo_rootx() + self.app.profile_toggle.winfo_width(),
                                                     button.winfo_rootx())
                                self.assertLessEqual(button.winfo_rootx() + button.winfo_width(),
                                                     self.app.context_state_label.winfo_rootx())

                            check_state("Today", True)
                            self.app.shift_log_date(1)
                            check_state("Future planning", True)
                            self.app.shift_log_date(-2)
                            check_state("Historical — locked", False)
                            self.app.btn_edit_logs.invoke()
                            check_state("Historical — editing", True)
                            self.app.shift_log_date(1)
                            check_state("Today", True)
        finally:
            self.app.load_database()
            self.app.update()

    def test_meal_edit_keeps_table_layout(self):
        for dark in (False, True):
            if self.app._dark_mode != dark:
                self.app.toggle_appearance()
            for geometry in ("940x600", "1440x900"):
                for zoom in (80, 100, 130):
                    with self.subTest(dark=dark, geometry=geometry, zoom=zoom):
                        self.app.geometry(geometry)
                        self.app.set_ui_zoom(zoom, save=False)
                        self.app.update()
                        before = self.main_layout_snapshot()
                        row = self.app.row_data["Breakfast"][0]
                        try:
                            row["_on_edit"]()
                            self.app.update()
                            self.assertEqual(before, self.main_layout_snapshot(), "editing")
                            row["_on_add"](persist=False)
                            self.app.update()
                            self.assertEqual(before, self.main_layout_snapshot(), "saved")
                            row["_on_edit"]()
                            self.app.update()
                            row["_on_cancel"]()
                            self.app.update()
                            self.assertEqual(before, self.main_layout_snapshot(), "cancelled")
                        finally:
                            if row.get("_edit_before") is not None:
                                row["_on_cancel"]()
                                self.app.update()
                        self.assertEqual(before, self.main_layout_snapshot(), "cancelled")

    def test_deleted_meal_rows_leave_no_gaps_and_saved_logs_match(self):
        path = self.directory / "deletion_layout_test.xlsx"
        shutil.copyfile(self.path, path)
        with patch("nutrition_studio.app.WORKBOOK_PATH", path), patch("nutrition_studio.app.DATABASE_PATH", path):
            self.app.load_database()
            for dark in (False, True):
                if self.app._dark_mode != dark:
                    self.app.toggle_appearance()
                for zoom in (80, 130):
                    with self.subTest(dark=dark, zoom=zoom):
                        self.app.set_ui_zoom(zoom, save=False)
                        self.app._is_loading = True
                        try:
                            self.app.clear_ui_logs_only()
                            for quantity in ("100", "200", "300", "400"):
                                self.app.add_populated_row("Breakfast", "Test food", quantity)
                        finally:
                            self.app._is_loading = False
                        self.app.update_all_totals()
                        self.app.update()
                        container = self.app.meal_containers["Breakfast"]
                        # Delete the middle, first, then last saved entry.
                        for index in (1, 0, -2):
                            removed = self.app.row_data["Breakfast"][index]
                            grid_row = removed["_grid_row"]
                            height_before = container.winfo_reqheight()
                            row_height = container.grid_bbox(0, grid_row)[3]
                            removed["_action_buttons"]["delete"].invoke()
                            self.app.update()
                            self.assertNotIn(removed, self.app.row_data["Breakfast"])
                            self.assertEqual(int(container.grid_rowconfigure(grid_row)["minsize"]), 0)
                            self.assertEqual(container.grid_bbox(0, grid_row)[3], 0)
                            self.assertEqual(container.winfo_reqheight(), height_before - row_height)
                            rows = self.app.row_data["Breakfast"]
                            self.assertEqual(sum(not row["food"].get() for row in rows), 1)
                            for earlier, later in zip(rows, rows[1:]):
                                first = container.grid_bbox(0, earlier["_grid_row"])
                                second = container.grid_bbox(0, later["_grid_row"])
                                self.assertEqual(first[1] + first[3], second[1])
                            self.assertAlmostEqual(self.app._macro_total("cals"),
                                                   sum(row["_nutrients"]["cals"] or 0 for row in rows))
                            saved = openpyxl.load_workbook(path)
                            try:
                                quantities = [str(row[4]).lstrip("'") for row in saved["Logs"].iter_rows(values_only=True)
                                              if str(row[0]).lstrip("'") == self.app.date_var.get()
                                              and str(row[1]).lstrip("'") == "UI Test"
                                              and str(row[2]).lstrip("'") == "Breakfast"]
                                self.assertEqual(quantities, [row["amount"].get() for row in rows[:-1]])
                            finally:
                                saved.close()
                        self.app.load_database()
                        self.app.update()
                        self.assertEqual([row["amount"].get() for row in self.app.row_data["Breakfast"]], ["300", ""])

    def test_profile_details_expand_to_fit_every_field_without_internal_scrolling(self):
        before = self.app.main_frame.canvas.winfo_height()
        self.app.toggle_profile_details()
        self.app.update()
        self.assertEqual(before, self.app.main_frame.canvas.winfo_height())
        for geometry in ("940x600", "1440x900"):
            for zoom in nutrition.UI_ZOOM_LEVELS:
                with self.subTest(geometry=geometry, zoom=zoom):
                    self.app.geometry(geometry)
                    self.app.set_ui_zoom(zoom, save=False)
                    self.app.update()
                    panel = self.app.profile_section
                    self.assertTrue(panel.pack_propagate())
                    for widget in self.descendants(panel):
                        self.assertNotIsInstance(widget, (nutrition.tk.Canvas, nutrition.ttk.Scrollbar))
                    for control, _message, _label in self.app._profile_error_fields.values():
                        self.assertTrue(control.winfo_ismapped())
                        self.assertGreaterEqual(control.winfo_rooty(), panel.winfo_rooty())
                        self.assertLessEqual(control.winfo_rooty() + control.winfo_height(),
                                             panel.winfo_rooty() + panel.winfo_height())
        self.app.toggle_profile_details()
        self.app.update()
        self.assertFalse(self.app.profile_section.winfo_ismapped())

    @staticmethod
    def descendants(parent):
        for widget in parent.winfo_children():
            yield widget
            yield from NativeLayoutTests.descendants(widget)

    def assert_developer_credit_visible(self, window):
        labels = [widget for widget in self.descendants(window)
                  if isinstance(widget, nutrition.ttk.Label)
                  and widget.cget("text") == nutrition.DEVELOPER_CREDIT]
        self.assertEqual(len(labels), 1)
        label = labels[0]
        self.assertTrue(label.winfo_ismapped())
        self.assertGreaterEqual(label.winfo_rootx(), window.winfo_rootx())
        self.assertLessEqual(label.winfo_rootx() + label.winfo_width(), window.winfo_rootx() + window.winfo_width())
        self.assertLessEqual(label.winfo_rooty() + label.winfo_height(), window.winfo_rooty() + window.winfo_height())

    def assert_no_developer_credit(self, window):
        self.assertFalse(any(isinstance(widget, nutrition.ttk.Label)
                             and widget.cget("text") == nutrition.DEVELOPER_CREDIT
                             for widget in self.descendants(window)))

    def test_footer_totals_are_compact_right_aligned_and_credit_remains_visible(self):
        for geometry in ("940x600", "1440x900"):
            for zoom in (80, 100, 130):
                for failed in (False, True):
                    with self.subTest(geometry=geometry, zoom=zoom, failed=failed):
                        self.app.geometry(geometry)
                        self.app.set_ui_zoom(zoom, save=False)
                        self.app._set_save_status(failed, error=failed)
                        self.app.update()
                        self.assert_developer_credit_visible(self.app.footer)
                        totals = self.app._footer_totals
                        parent = totals.master
                        self.assertEqual(totals.winfo_x() + totals.winfo_width(), parent.winfo_width())
                        self.assertLessEqual(totals.winfo_width(), parent.winfo_width())
                        groups = self.app._footer_total_groups
                        for left, right in zip(groups, groups[1:]):
                            if left.winfo_y() == right.winfo_y():
                                self.assertLessEqual(right.winfo_x() - left.winfo_x() - left.winfo_width(),
                                                     round(nutrition.UI_SPACE_SM * zoom / 100) + 2)
                        actions = self.app._footer_actions
                        self.assertLessEqual(actions.winfo_width(), self.app._footer_bar.winfo_width())
                        self.assertTrue(self.app.save_status_label.winfo_ismapped())
                        self.assertEqual(bool(self.app.reload_button.winfo_ismapped()), failed)
                        self.assertEqual(self.app.html_report_button.master, self.app.jpg_screenshot_button.master)
                        self.assertEqual(self.app.html_report_button.winfo_rooty(), self.app.jpg_screenshot_button.winfo_rooty())
                        self.assertLessEqual(self.app.html_report_button.winfo_rootx() + self.app.html_report_button.winfo_width(),
                                             self.app.jpg_screenshot_button.winfo_rootx())
                        self.assertTrue(self.app.jpg_screenshot_button.winfo_ismapped())
                        for button in (self.app.html_report_button, self.app.jpg_screenshot_button):
                            self.assertTrue(button.winfo_ismapped())
                            self.assertLessEqual(button.winfo_rootx() + button.winfo_width(),
                                                 self.app.winfo_rootx() + self.app.winfo_width())
        self.app._set_save_status(False)

    def test_jpg_screenshot_button_exports_selected_log_to_an_image(self):
        from PIL import Image
        self.assertEqual(self.app.jpg_screenshot_button.cget("text"), "Generate JPG Snapshot")
        with patch("nutrition_studio.app.client_snapshot_directory", return_value=self.directory):
            self.app.jpg_screenshot_button.invoke()
            self.wait_for_operations()
        path = next(self.directory.glob("*_Snapshot.jpg"))
        with Image.open(path) as image:
            self.assertEqual(image.width, 1440)
            self.assertEqual(image.format, "JPEG")
            image.load()

    def test_database_forms_and_search_in_both_themes(self):
        for dark in (False, True):
            if self.app._dark_mode != dark:
                self.app.toggle_appearance()
            for name in ("Profiles", "FoodItems"):
                for zoom in (80, 100, 130):
                    self.app.set_ui_zoom(zoom, save=False)
                    editor = nutrition.DatabaseEditorWindow(self.app, name, self.path)
                    try:
                        editor.update()
                        self.assert_developer_credit_visible(editor)
                        self.assertLessEqual(editor.winfo_width(), self.app.winfo_screenwidth())
                        for geometry in ("940x600", "1250x720"):
                            editor.geometry(geometry)
                            editor.update()
                            self.assertEqual([button.cget("text") for button in editor.action_buttons],
                                             ["Clear Form", "Add New Record", "Update Selected", "Delete Selected",
                                              "Save to Database & Close"])
                            self.assertEqual(len({button.winfo_rooty() for button in editor.action_buttons}), 1)
                            self.assertEqual(len({button.winfo_height() for button in editor.action_buttons}), 1)
                            for button in editor.action_buttons:
                                self.assertTrue(button.winfo_ismapped())
                                self.assertGreaterEqual(button.winfo_rootx(), editor.winfo_rootx())
                                self.assertLessEqual(button.winfo_rootx() + button.winfo_width(),
                                                     editor.winfo_rootx() + editor.winfo_width())
                            for left, right in zip(editor.action_buttons, editor.action_buttons[1:]):
                                self.assertEqual(right.winfo_rootx() - left.winfo_rootx() - left.winfo_width(),
                                                 2 * round(nutrition.UI_SPACE_XS * zoom / 100))
                            self.assertTrue(editor.form_panel.pack_propagate())
                            self.assertGreaterEqual(editor.tree.winfo_height(), 50,
                                (name, dark, zoom, geometry, editor.form_panel.winfo_height(),
                                 [(field.winfo_width(), field.winfo_height()) for field in editor._form_fields]))
                            for widget in self.descendants(editor.form_panel):
                                self.assertNotIsInstance(widget, (nutrition.tk.Canvas, nutrition.ttk.Scrollbar))
                            for control, _message, _label in editor._form_errors.values():
                                self.assertTrue(control.winfo_ismapped())
                                self.assertGreaterEqual(control.winfo_rooty(), editor.form_panel.winfo_rooty())
                                self.assertLessEqual(control.winfo_rooty() + control.winfo_height(),
                                                     editor.form_panel.winfo_rooty() + editor.form_panel.winfo_height())
                                self.assertLessEqual(control.winfo_rootx() + control.winfo_width(),
                                                     editor.form_panel.winfo_rootx() + editor.form_panel.winfo_width())
                            controls = {label: details[0] for label, details in editor._form_errors.items()}
                            if name == "FoodItems":
                                self.assertEqual(len({field.winfo_y() for field in editor._form_fields}), 1)
                                self.assertGreater(controls["Food Item"].winfo_width(), controls["Protein"].winfo_width())
                                self.assertIsInstance(controls["Has Default"], nutrition.ttk.Checkbutton)
                                self.assertIsInstance(controls["Hidden"], nutrition.ttk.Checkbutton)
                                self.assertLess(controls["Has Default"].winfo_width(), controls["Protein"].winfo_width())
                                self.assertLess(controls["Hidden"].winfo_width(), controls["Protein"].winfo_width())
                            else:
                                self.assertGreater(controls["Name"].winfo_width(), 2 * controls["Age"].winfo_width())
                                self.assertGreater(controls["Activity Level"].winfo_width(), controls["Goal"].winfo_width())
                        invalid_field = "Quantity" if name == "FoodItems" else "Weight (lbs)"
                        editor.warn(invalid_field, "a positive number")
                        editor.update()
                        error = editor._form_errors[invalid_field][2]
                        self.assertTrue(error.winfo_ismapped())
                        self.assertLessEqual(error.winfo_rooty() + error.winfo_height(),
                                             editor.form_panel.winfo_rooty() + editor.form_panel.winfo_height())
                        editor.clear_form()
                        editor.search_var.set("no such record")
                        self.wait_for_database_search(editor)
                        self.assertEqual(len(editor.tree.get_children()), 0)
                        editor.search_var.set("")
                        editor.update()
                        self.assertEqual(len(editor.tree.get_children()), 1)
                    finally:
                        editor.wb.close()
                        editor.destroy()

    def test_table_scrolling_and_row_actions_at_large_zoom(self):
        self.app.geometry("940x600")
        self.app.set_ui_zoom(130, save=False)
        self.app.update()
        table = self.app.meal_table_frames["Breakfast"]
        self.assertTrue(table.scrollbar.winfo_ismapped())
        row = self.app.row_data["Breakfast"][0]
        self.assertFalse(row["_action_buttons"]["save"].winfo_ismapped())
        row["_on_edit"]()
        self.app.update()
        self.assertEqual(row["_action_buttons"]["save"].cget("text"), "Save")
        self.assertTrue(row["_action_buttons"]["cancel"].winfo_manager())
        row["amount"].set("200")
        row["_on_cancel"]()
        self.assertEqual(row["amount"].get(), "100")

    def test_amount_enter_commits_without_add_button_and_saved_rows_keep_save(self):
        self.app.jump_to_meal("Lunch")
        row = self.app.row_data["Lunch"][-1]
        self.assertNotIn("add", row["_action_buttons"])
        self.assertTrue(row["_entry_hint"].winfo_ismapped())
        self.assertFalse(any(button.winfo_ismapped() for button in row["_action_buttons"].values()))
        row["food"].set("Test food")
        row["amount"].set("0")
        amount = row["_widgets"][1]
        amount.focus_force()
        self.app.update()
        amount.event_generate("<Return>")
        self.app.update()
        self.assertFalse(row["_committed"])
        self.assertTrue(row["error"].get())
        row["amount"].set("75")
        amount.event_generate("<Return>")
        self.app.update()
        self.assertTrue(row["_committed"])
        self.assertEqual(len(self.app.row_data["Lunch"]), 2)
        self.assertFalse(row["_entry_hint"].winfo_ismapped())
        row["_on_edit"]()
        self.app.update()
        self.assertTrue(row["_action_buttons"]["save"].winfo_ismapped())
        row["amount"].set("100")
        row["_action_buttons"]["save"].invoke()
        self.app.update()
        self.assertIsNone(row["_edit_before"])
        workbook = openpyxl.load_workbook(self.path, data_only=True)
        try:
            record = next(values for values in workbook["Logs"].iter_rows(values_only=True)
                          if len(values) > 4 and values[2] == "Lunch")
            self.assertEqual(float(str(record[4]).lstrip("'")), 100)
        finally:
            workbook.close()

    def test_filtering_keeps_unfinished_database_edit(self):
        editor = nutrition.DatabaseEditorWindow(self.app, "FoodItems", self.path)
        try:
            editor.update()
            editor.tree.selection_set(editor.tree.get_children()[0])
            editor.update()
            editor.entries["Calories"].set("240")
            editor.search_var.set("no matching record")
            self.wait_for_database_search(editor)
            self.assertEqual(len(editor.tree.get_children()), 0)
            self.assertEqual(editor.entries["Calories"].get(), "240")
            editor.save_and_close()
            self.app.update()
            self.assertEqual(self.app.food_db["Test food"]["cals"], 240)
            self.assertEqual(self.app._macro_total("cals"), 120)
        finally:
            editor.wb.close()
            if editor.winfo_exists(): editor.destroy()

    def test_database_search_debounces_and_reuses_selected_rows(self):
        editor = nutrition.DatabaseEditorWindow(self.app, "FoodItems", self.path)
        try:
            editor.all_records = [[name, "100g", str(cals), str(pro), "10", "1", "1", "", ""]
                                  for name, cals, pro in (("Alpha", 100, 10), ("Beta", 200, 20),
                                                        ("Gamma", 300, 0), ("Delta", 400, 40))]
            editor.refresh_tree()
            self.app.update()
            selected = next(item for item in editor.tree.get_children()
                            if editor.tree.item(item, "values")[0] == "Beta")
            editor.tree.selection_set(selected)
            self.app.update()
            editor.entries["Calories"].set("999")
            with patch.object(editor, "refresh_tree", wraps=editor.refresh_tree) as refresh:
                for query in ("b", "be", "bet"):
                    editor.search_var.set(query)
                refresh.assert_not_called()
                self.wait_for_database_search(editor)
                refresh.assert_called_once()
            self.assertEqual(editor.tree.get_children(), (selected,))
            self.assertEqual(editor.entries["Calories"].get(), "999")
            editor.search_var.set("")
            self.assertIsNone(editor._search_refresh_job)
            self.app.update()
            self.assertEqual(editor.tree.selection(), (selected,))
            self.assertEqual(editor.entries["Calories"].get(), "999")

            def names():
                return [editor.tree.item(item, "values")[0] for item in editor.tree.get_children()]

            editor.radio_var.set("Deficit")
            editor.sort_data("Calories")
            self.assertEqual(names(), ["Alpha", "Beta", "Gamma", "Delta"])
            editor.radio_var.set("Surplus")
            self.assertEqual(names(), ["Delta", "Gamma", "Beta", "Alpha"])
            editor.sort_data("Protein")
            self.assertEqual(names(), ["Alpha", "Beta", "Delta"])
            editor.search_var.set("pending search")
            self.assertIsNotNone(editor._search_refresh_job)
            editor.destroy()
            self.assertIsNone(editor._search_refresh_job)
        finally:
            editor.wb.close()
            if editor.winfo_exists(): editor.destroy()

    def test_food_checkboxes_load_clear_and_save_y_or_blank_in_excel(self):
        path = self.directory / "food_checkbox_test.xlsx"
        shutil.copyfile(self.path, path)
        workbook = openpyxl.load_workbook(path)
        workbook["FoodItems"].cell(2, 8).value = "y"
        workbook["FoodItems"].cell(2, 9).value = None
        workbook.save(path)
        workbook.close()
        # Each combination is saved and reopened to check the complete round trip.
        for default, hidden in ((False, True), (True, True), (True, False), (False, False)):
            with self.subTest(default=default, hidden=hidden):
                editor = nutrition.DatabaseEditorWindow(self.app, "FoodItems", path)
                try:
                    editor.update()
                    item = editor.tree.get_children()[0]
                    editor.tree.selection_set(item)
                    editor.on_select(None)
                    editor.update()
                    for label, wanted in (("Has Default", default), ("Hidden", hidden)):
                        checkbox = editor._form_errors[label][0]
                        self.assertEqual(checkbox.instate(["selected"]), editor.entries[label].get() == "Y")
                        if checkbox.instate(["selected"]) != wanted:
                            checkbox.invoke()
                        self.assertEqual(editor.entries[label].get(), "Y" if wanted else "")
                    editor.save_and_close()
                    self.assertFalse(editor.winfo_exists())
                    saved = openpyxl.load_workbook(path)
                    try:
                        self.assertEqual(saved["FoodItems"].cell(2, 8).value, "Y" if default else None)
                        self.assertEqual(saved["FoodItems"].cell(2, 9).value, "Y" if hidden else None)
                    finally:
                        saved.close()
                finally:
                    editor.wb.close()
                    if editor.winfo_exists(): editor.destroy()
        editor = nutrition.DatabaseEditorWindow(self.app, "FoodItems", path)
        try:
            editor.update()
            for label in ("Has Default", "Hidden"):
                checkbox = editor._form_errors[label][0]
                checkbox.invoke()
                self.assertTrue(checkbox.instate(["selected"]))
            editor.clear_form()
            for label in ("Has Default", "Hidden"):
                self.assertEqual(editor.entries[label].get(), "")
                self.assertFalse(editor._form_errors[label][0].instate(["selected"]))
            values = {"Food Item": "Checkbox new food", "Quantity": "100g", "Calories": "100",
                      "Protein": "5", "Carbs": "10", "Fat": "3", "Fiber": "2"}
            for label, value in values.items(): editor.entries[label].set(value)
            editor._form_errors["Has Default"][0].invoke()
            editor.save_and_close()
            saved = openpyxl.load_workbook(path)
            try:
                row = next(row for row in saved["FoodItems"].iter_rows(values_only=True)
                           if row[0] == "Checkbox new food")
                self.assertEqual(row[7:9], ("Y", None))
            finally:
                saved.close()
        finally:
            editor.wb.close()
            if editor.winfo_exists(): editor.destroy()

    def test_guide_and_calculation_windows_use_current_zoom(self):
        self.app.set_ui_zoom(130, save=False)
        self.app.open_user_guide()
        self.app.update()
        popup = self.app._user_guide_popup
        self.assertTrue(popup.winfo_ismapped())
        self.assert_developer_credit_visible(popup)
        popup.destroy()
        self.app.open_calculation_breakdown()
        self.app.update()
        popups = [widget for widget in self.app.winfo_children() if isinstance(widget, nutrition.tk.Toplevel)]
        self.assertTrue(popups)
        for widget in popups:
            self.assert_developer_credit_visible(widget)
            widget.destroy()
        for dark in (False, True):
            if self.app._dark_mode != dark:
                self.app.toggle_appearance()
            for zoom in (80, 100, 130):
                self.app.set_ui_zoom(zoom, save=False)
                for blocked in (False, True):
                    with self.subTest(dark=dark, zoom=zoom, blocked=blocked):
                        with patch.object(self.app, "save_temp_data_silent", return_value=not blocked):
                            self.app.open_maintain_menu()
                        self.app.update()
                        popup = next(widget for widget in self.app.winfo_children()
                                     if isinstance(widget, nutrition.tk.Toplevel))
                        try:
                            self.assert_no_developer_credit(popup)
                            buttons = [widget for widget in self.descendants(popup)
                                       if isinstance(widget, nutrition.ttk.Button)]
                            self.assertEqual([button.cget("text") for button in buttons],
                                             ["Profiles", "Food Items", "Reload Database"])
                            gap = round(nutrition.UI_SPACE_SM * zoom / 100)
                            for previous, following in zip(buttons, buttons[1:]):
                                self.assertEqual(following.winfo_rooty() - previous.winfo_rooty()
                                                 - previous.winfo_height(), gap)
                                self.assertEqual(previous.winfo_width(), following.winfo_width())
                                self.assertEqual(previous.winfo_rootx(), following.winfo_rootx())
                            for button in buttons[:2]:
                                self.assertEqual(str(button.cget("state")), "disabled" if blocked else "normal")
                            self.assertEqual(str(buttons[-1].cget("state")), "normal")
                            bottom_margin = popup.winfo_rooty() + popup.winfo_height() - (
                                buttons[-1].winfo_rooty() + buttons[-1].winfo_height())
                            self.assertEqual(bottom_margin, round(nutrition.UI_SPACE_LG * zoom / 100))
                            self.assertLess(popup.winfo_height(), round(250 * zoom / 100))
                        finally:
                            popup.destroy()

    @unittest.skipUnless(nutrition.HAS_TKCALENDAR, "Calendar dependency is optional")
    def test_calendar_opens_in_both_themes_with_readable_font(self):
        for dark in (False, True):
            if self.app._dark_mode != dark:
                self.app.toggle_appearance()
            for action in (self.app.context_date.winfo_children()[-1].invoke,
                           lambda: self.app.log_actions_menu.invoke("Duplicate Logs…"),
                           lambda: self.app.log_actions_menu.invoke("Switch Logs…")):
                action()
                self.app.update()
                popup = next(widget for widget in self.app.winfo_children()
                             if isinstance(widget, nutrition.tk.Toplevel))
                calendar = next(widget for widget in popup.winfo_children() if isinstance(widget, nutrition.Calendar))
                self.assertIn(nutrition.UI_FONT, str(calendar.cget("font")))
                self.assertEqual(calendar.cget("normalbackground"), nutrition.tb.Style().colors.inputbg)
                if popup.title() == "Select Date":
                    self.assert_no_developer_credit(popup)
                else:
                    self.assert_developer_credit_visible(popup)
                popup.destroy()

    def test_invalid_profile_input_clears_stale_references(self):
        self.app.prof_weight.set("0")
        self.assertFalse(self.app.update_profile())
        self.assertEqual(self.app.target_macros["cals"], 0)
        self.assertEqual(self.app.nut_bmr.get(), "--")
        self.app.generate_report()
        self.app.update()
        self.assertTrue(self.app._profile_expanded)
        self.app.load_database()
        self.assertEqual(self.app._profile_error_fields["Weight (lbs)"][1].get(), "")

    def test_focused_entry_scrolls_into_view_in_long_meals(self):
        self.app._is_loading = True
        for _ in range(25): self.app.add_populated_row("Breakfast", "Test food", "100")
        self.app._is_loading = False
        self.app.update_all_totals()
        self.app.update()
        entry = self.app.row_data["Breakfast"][-1]["_widgets"][0]
        self.app._ensure_journal_visible(entry, "Breakfast")
        self.app.update()
        canvas = self.app.main_frame.canvas
        self.assertGreaterEqual(entry.winfo_rooty(), canvas.winfo_rooty())
        self.assertLessEqual(entry.winfo_rooty() + entry.winfo_height(), canvas.winfo_rooty() + canvas.winfo_height())

    def test_background_reload_keeps_event_loop_live_and_blocks_keyboard_edits(self):
        gate = threading.Event()
        self.addCleanup(gate.set)
        load = nutrition.load_workbook_state
        def delayed_load(path):
            gate.wait(3)
            return load(path)
        row = self.app.row_data["Breakfast"][0]
        with patch("nutrition_studio.app.load_workbook_state", delayed_load):
            self.assertTrue(self.app.reload_database())
            self.assertTrue(self.app._operations.busy)
            self.assertEqual(self.app.profile_cb.cget("state"), "disabled")
            self.assertEqual(str(self.app.html_report_button.cget("state")), "disabled")
            heartbeat = Mock()
            self.app.after(0, heartbeat)
            self.app.update()
            heartbeat.assert_called_once()
            self.assertEqual(row["_controller"].handle_edit(), "break")
            self.assertFalse(self.app.distribute_food_row("Breakfast", row))
            self.assertFalse(self.app.transfer_food_row("Breakfast", row))
            row["_controller"].amount_entry.event_generate("<Return>")
            self.assertFalse(row.state.edit_before)
            self.assertEqual(len(self.app.row_data["Breakfast"]), 2)
            self.assertFalse(self.app.reload_database())
            gate.set()
            self.wait_for_operations()
        self.assertEqual(self.app.profile_cb.cget("state"), "normal")
        self.assertEqual(self.app._macro_total("cals"), 120)

    def test_background_load_failure_retains_journal_and_can_reload_again(self):
        before = self.app.all_temp_logs
        with patch("nutrition_studio.app.load_workbook_state", side_effect=OSError("unavailable")):
            self.assertTrue(self.app.reload_database())
            self.wait_for_operations()
        self.assertIs(self.app.all_temp_logs, before)
        self.assertTrue(self.app._database_load_failed)
        self.assertFalse(self.app.save_temp_data_silent())
        self.assertEqual(self.app.profile_cb.cget("state"), "normal")
        self.assertTrue(self.app.reload_database())
        self.wait_for_operations()
        self.assertFalse(self.app._database_load_failed)

    def test_background_html_button_captures_values_and_publishes_real_report(self):
        gate = threading.Event()
        self.addCleanup(gate.set)
        save = nutrition.save_html_report
        data_seen = []
        def delayed_export(data, path, stamp):
            gate.wait(3)
            data_seen.append(data)
            return save(data, path, stamp)
        with patch("nutrition_studio.app.client_report_directory", return_value=self.directory), \
             patch("nutrition_studio.app.save_html_report", delayed_export):
            self.app.html_report_button.invoke()
            self.assertTrue(self.app._operations.busy)
            self.assertEqual(str(self.app.jpg_screenshot_button.cget("state")), "disabled")
            self.assertEqual(str(self.app.guide_button.cget("state")), "normal")
            gate.set()
            self.wait_for_operations()
        path = next(self.directory.glob("*_Report.html"))
        self.assertIn("UI Test", path.read_text())
        self.assertEqual(data_seen[0].client_name, "UI Test")
        self.assertEqual(data_seen[0].logged_totals["cals"], 120)
        nutrition.webbrowser.open.assert_called_with(path.resolve().as_uri())

    def test_close_during_export_waits_and_failed_workbook_save_keeps_window_open(self):
        gate = threading.Event()
        self.addCleanup(gate.set)
        save = nutrition.save_html_report
        def delayed_export(data, path, stamp):
            gate.wait(3)
            return save(data, path, stamp)
        nutrition.webbrowser.open.reset_mock()
        with patch("nutrition_studio.app.client_report_directory", return_value=self.directory), \
             patch("nutrition_studio.app.save_html_report", delayed_export), \
             patch.object(self.app, "save_temp_data_silent", return_value=False) as workbook_save:
            self.app.html_report_button.invoke()
            self.app.on_closing()
            self.assertTrue(self.app._operations.closing)
            workbook_save.assert_not_called()
            gate.set()
            self.wait_for_operations()
            workbook_save.assert_called_once_with(show_error=True)
        self.assertTrue(self.app.winfo_exists())
        self.assertFalse(self.app._operations.closing)
        nutrition.webbrowser.open.assert_not_called()

    def test_background_snapshot_failure_restores_historical_locks(self):
        yesterday = (datetime.date.today() - datetime.timedelta(days=1)).strftime("%d%b%Y")
        self.app.switch_context(yesterday, "UI Test")
        age = self.app._profile_error_fields["Height (cm)"][0]
        self.assertEqual(str(age.cget("state")), "disabled")
        with patch("nutrition_studio.app.save_jpg_snapshot", side_effect=OSError("disk unavailable")):
            self.app.jpg_screenshot_button.invoke()
            self.wait_for_operations()
        self.assertEqual(str(age.cget("state")), "disabled")
        self.assertEqual(str(self.app.html_report_button.cget("state")), "normal")
        self.assertEqual(self.app.profile_cb.cget("state"), "normal")

    def test_distribution_button_splits_rows_without_gaps_and_keeps_totals(self):
        for dark, zoom, source, amount, portions in (
                (False, 80, "Breakfast", "600", ["200", "200", "200"]),
                (True, 100, "Lunch", "8", ["3", "3", "2"]),
                (True, 130, "Dinner", "8.50", ["2.84", "2.83", "2.83"])):
            with self.subTest(dark=dark, zoom=zoom, source=source):
                if self.app._dark_mode != dark:
                    self.app.toggle_appearance()
                self.app.set_ui_zoom(zoom, save=False)
                self.app._is_loading = True
                self.app.clear_ui_logs_only()
                self.app.add_populated_row(source, "Test food", amount)
                self.app._is_loading = False
                self.app.update_all_totals()
                self.app.update()
                totals = dict(self.app._logged_totals)
                button = self.app.row_data[source][0]["_action_buttons"]["distribute"]
                self.assertTrue(button.winfo_ismapped())
                self.assertTrue(button.cget("image"))
                button.invoke()
                self.app.update()
                for meal, expected in zip(nutrition.MEALS, portions):
                    rows = self.app.row_data[meal]
                    self.assertEqual([row["amount"].get() for row in rows], [expected, ""])
                    container = self.app.meal_containers[meal]
                    earlier = container.grid_bbox(0, rows[0]["_grid_row"])
                    later = container.grid_bbox(0, rows[1]["_grid_row"])
                    self.assertEqual(earlier[1] + earlier[3], later[1])
                    actions = rows[0]["_button_frame"]
                    for action in ("edit", "distribute", "delete", "drag"):
                        control = rows[0]["_action_buttons"][action]
                        self.assertTrue(control.winfo_ismapped())
                        self.assertLessEqual(control.winfo_x() + control.winfo_width(), actions.winfo_width())
                for key in nutrition.MACROS:
                    self.assertAlmostEqual(self.app._logged_totals[key], totals[key])
                self.assertTrue(self.app.load_database())
                self.app.update()
                for meal, expected in zip(nutrition.MEALS, portions):
                    self.assertEqual(self.app.row_data[meal][0]["amount"].get(), expected)

    def test_distribution_hidden_during_edit_and_disabled_for_locked_history(self):
        row = self.app.row_data["Breakfast"][0]
        button = row["_action_buttons"]["distribute"]
        row["_on_edit"]()
        self.app.update()
        self.assertEqual(button.winfo_manager(), "")
        self.assertFalse(self.app.distribute_food_row("Breakfast", row))
        row["_on_cancel"]()
        self.app.update()
        self.assertTrue(button.winfo_ismapped())
        yesterday = (datetime.date.today() - datetime.timedelta(days=1)).strftime("%d%b%Y")
        self.app.all_temp_logs[(yesterday, "UI Test")] = {
            meal: [self.app._meal_log_from_row(row) for row in rows[:-1]]
            for meal, rows in self.app.row_data.items()}
        self.app.switch_context(yesterday, "UI Test")
        self.app.update()
        button = self.app.row_data["Breakfast"][0]["_action_buttons"]["distribute"]
        self.assertEqual(str(button.cget("state")), "disabled")
        button.invoke()
        self.assertEqual(self.app.row_data["Breakfast"][0]["amount"].get(), "100")

    def test_transfer_button_consolidates_to_each_meal_and_preserves_theme_zoom_and_layout(self):
        for target, dark, zoom in (("Breakfast", False, 80), ("Lunch", True, 100), ("Dinner", True, 130)):
            with self.subTest(target=target, dark=dark, zoom=zoom):
                if self.app._dark_mode != dark:
                    self.app.toggle_appearance()
                self.app.set_ui_zoom(zoom, save=False)
                self.app._is_loading = True
                self.app.clear_ui_logs_only()
                for meal, amount in zip(nutrition.MEALS, ("100", "200", "300")):
                    self.app.add_populated_row(meal, "Test food", amount)
                self.app._is_loading = False
                self.app.update_all_totals()
                self.app.update()
                totals = dict(self.app._logged_totals)
                row = self.app.row_data[target][0]
                button = row["_action_buttons"]["distribute"]
                self.assertEqual(row["_transfer_action"], "consolidate")
                self.assertIn("Consolidate here", row["_controller"].transfer_action_label())
                self.assertIn(target, row["_controller"].transfer_action_label())
                self.assertIn(str(self.app._meal_action_icon("consolidate")), str(button.cget("image")))
                self.app.toggle_appearance()
                self.app.update()
                self.assertIn(str(self.app._meal_action_icon("consolidate")), str(button.cget("image")))
                button.invoke()
                self.app.update()
                for meal in nutrition.MEALS:
                    expected = ["600", ""] if meal == target else [""]
                    self.assertEqual([row["amount"].get() for row in self.app.row_data[meal]], expected)
                consolidated = self.app.row_data[target][0]
                self.assertEqual(consolidated["_transfer_action"], "distribute")
                self.assertIn("Distribute evenly", consolidated["_controller"].transfer_action_label())
                container = self.app.meal_containers[target]
                first = container.grid_bbox(0, consolidated["_grid_row"])
                last = container.grid_bbox(0, self.app.row_data[target][-1]["_grid_row"])
                self.assertEqual(first[1] + first[3], last[1])
                for key in nutrition.MACROS:
                    self.assertAlmostEqual(self.app._logged_totals[key], totals[key])
                self.assertTrue(self.app.load_database())
                self.app.update()
                self.assertEqual(self.app.row_data[target][0]["amount"].get(), "600")
                self.app.row_data[target][0]["_action_buttons"]["distribute"].invoke()
                self.app.update()
                for meal in nutrition.MEALS:
                    self.assertEqual(self.app.row_data[meal][0]["amount"].get(), "200")
                    self.assertEqual(self.app.row_data[meal][0]["_transfer_action"], "consolidate")

    def test_transfer_icon_reverts_when_matching_entry_is_deleted_and_history_stays_locked(self):
        self.app.add_populated_row("Lunch", "Test food", "200")
        self.app.update()
        breakfast = self.app.row_data["Breakfast"][0]
        lunch = self.app.row_data["Lunch"][0]
        self.assertEqual(breakfast["_transfer_action"], "consolidate")
        lunch["_action_buttons"]["delete"].invoke()
        self.app.update()
        self.assertEqual(breakfast["_transfer_action"], "distribute")
        yesterday = (datetime.date.today() - datetime.timedelta(days=1)).strftime("%d%b%Y")
        self.app.all_temp_logs[(yesterday, "UI Test")] = {
            meal: [self.app._meal_log_from_row(row) for row in rows[:-1]]
            for meal, rows in self.app.row_data.items()}
        self.app.switch_context(yesterday, "UI Test")
        self.app.update()
        source = self.app.row_data["Breakfast"][0]
        self.assertEqual(str(source["_action_buttons"]["distribute"].cget("state")), "disabled")
        self.assertFalse(self.app.transfer_food_row("Breakfast", source))

    def test_profile_keyboard_focus_remains_visible_at_large_zoom(self):
        self.app.geometry("940x600")
        self.app.set_ui_zoom(130, save=False)
        self.app.update()
        self.app.toggle_profile_details()
        self.app.update()
        control = self.app._profile_error_fields["Est. Unlogged Calories (kcal)"][0]
        self.app._ensure_profile_visible(control)
        self.app.update()
        canvas = self.app.main_frame.canvas
        self.assertGreaterEqual(control.winfo_rooty(), canvas.winfo_rooty())
        self.assertLessEqual(control.winfo_rooty() + control.winfo_height(), canvas.winfo_rooty() + canvas.winfo_height())

    def test_one_off_food_dialog_saves_edits_and_cancels_without_creating_a_definition(self):
        app = self.app
        foods = dict(app.food_db)
        before = (getattr(self, 'sqlite_path', self.path)).read_bytes()
        app._custom_food_buttons['Lunch'].invoke()
        app.update()
        popup = app._custom_food_dialog
        self.assertEqual(popup.grab_current(), popup)
        for key, value in dict(name='Cafe drink', amount='250', unit='ml', cals='212.345678',
                               pro='5.125', carbs='28.75', fat='6.5', fib='0').items():
            popup.values[key].set(value)
        popup.values['fat'].set('NaN')
        self.assertFalse(popup.confirm())
        self.assertTrue(popup.error.get())
        self.assertEqual(len(app.row_data['Lunch']), 1)
        self.assertEqual((getattr(self, 'sqlite_path', self.path)).read_bytes(), before)
        popup.values['fat'].set('6.5')
        self.assertEqual(popup._confirm_event(None), 'break')
        self.assertFalse(popup.winfo_exists())
        app.update()
        self.assertEqual(app.food_db, foods)
        row = app.row_data['Lunch'][0]
        self.assertEqual(row['amount_disp'].get(), '250ml')
        self.assertAlmostEqual(row['_nutrients']['cals'], 212.345678)
        self.assertAlmostEqual(app._macro_total('cals'), 120 + 212.345678)
        original = app._meal_log_from_row(row)
        row['_action_buttons']['edit'].invoke()
        popup = app._custom_food_dialog
        self.assertEqual(popup.values['cals'].get(), '212.345678')
        popup.values['amount'].set('300')
        popup.destroy()
        self.assertEqual(app._meal_log_from_row(row), original)
        row['_action_buttons']['edit'].invoke()
        popup = app._custom_food_dialog
        popup.values['amount'].set('300')
        popup.values['cals'].set('300.5')
        with patch.object(app, 'save_temp_data_silent', return_value=False):
            self.assertFalse(popup.confirm())
        self.assertTrue(popup.winfo_exists())
        self.assertEqual(len(app.row_data['Lunch']), 2)
        self.assertTrue(popup.confirm())
        self.assertEqual(len(app.row_data['Lunch']), 2)
        self.assertTrue(app.load_database())
        self.assertEqual(app.row_data['Lunch'][0]['amount_disp'].get(), '300ml')
        self.assertAlmostEqual(app.row_data['Lunch'][0]['_nutrients']['cals'], 300.5)
        self.assertEqual(app.food_db, foods)

    def test_one_off_dialog_fits_zoom_and_preserves_drafts_and_historical_locks(self):
        app = self.app
        app.geometry('940x600')
        row = app.row_data['Dinner'][-1]
        row['food'].set('Unfinished food')
        row['amount'].set('75')
        for dark in (False, True):
            if app._dark_mode != dark:
                app.toggle_appearance()
            for zoom in (80, 100, 130):
                with self.subTest(dark=dark, zoom=zoom):
                    app.set_ui_zoom(zoom, save=False)
                    popup = app.open_custom_food('Dinner')
                    app.update()
                    self.assertEqual(popup.values['name'].get(), 'Unfinished food')
                    self.assertEqual(popup.values['amount'].get(), '75')
                    unit = popup.values['unit'].get()
                    popup.controls['unit'].event_generate('<MouseWheel>', delta=-120)
                    self.assertEqual(popup.values['unit'].get(), unit)
                    for control in [*popup.controls.values(), popup.save_button]:
                        self.assertTrue(control.winfo_ismapped())
                        self.assertGreaterEqual(control.winfo_rootx(), popup.winfo_rootx())
                        self.assertLessEqual(control.winfo_rootx() + control.winfo_width(),
                                             popup.winfo_rootx() + popup.winfo_width())
                        self.assertLessEqual(control.winfo_rooty() + control.winfo_height(),
                                             popup.winfo_rooty() + popup.winfo_height())
                    popup.destroy()
                    self.assertEqual(row['food'].get(), 'Unfinished food')
                    self.assertEqual(row['amount'].get(), '75')
        row['food'].set('')
        row['amount'].set('')
        app.shift_log_date(-1)
        self.assertTrue(all(button.instate(['disabled']) for button in app._custom_food_buttons.values()))
        self.assertFalse(app.open_custom_food('Dinner'))
        app.btn_edit_logs.invoke()
        self.assertTrue(all(not button.instate(['disabled']) for button in app._custom_food_buttons.values()))
        popup = app.open_custom_food('Dinner')
        popup.destroy()

    def test_one_off_dialog_rechecks_midnight_lock_before_saving(self):
        app = self.app
        popup = app.open_custom_food('Dinner')
        popup.values['amount'].set('100')
        popup.values['cals'].set('100')
        tomorrow = datetime.date.today() + datetime.timedelta(days=1)
        clock = SimpleNamespace(datetime=datetime.datetime,
                                date=SimpleNamespace(today=lambda: tomorrow))
        before = (getattr(self, 'sqlite_path', self.path)).read_bytes()
        with patch.object(nutrition, 'datetime', clock):
            app._refresh_date_state()
            self.assertFalse(popup.confirm())
            self.assertIn('locked', popup.error.get())
        self.assertEqual((getattr(self, 'sqlite_path', self.path)).read_bytes(), before)
        self.assertEqual(len(app.row_data['Dinner']), 1)
        popup.destroy()
        app._refresh_date_state(force=True)


@unittest.skipUnless(os.environ.get("NUTRITION_GUI_TESTS") == "1", "Requires an explicitly enabled graphical session")
class NativeSQLiteTests(unittest.TestCase):
    SQLITE_BACKEND = True
    wait_for_operations = classmethod(NativeLayoutTests.wait_for_operations.__func__)
    test_overnight_focus_and_today_refresh_locks_without_rebuilding_rows = (
        NativeLayoutTests.test_overnight_focus_and_today_refresh_locks_without_rebuilding_rows)
    test_one_off_food_dialog_saves_edits_and_cancels_without_creating_a_definition = (
        NativeLayoutTests.test_one_off_food_dialog_saves_edits_and_cancels_without_creating_a_definition)
    test_one_off_dialog_fits_zoom_and_preserves_drafts_and_historical_locks = (
        NativeLayoutTests.test_one_off_dialog_fits_zoom_and_preserves_drafts_and_historical_locks)
    test_one_off_dialog_rechecks_midnight_lock_before_saving = (
        NativeLayoutTests.test_one_off_dialog_rechecks_midnight_lock_before_saving)

    @classmethod
    def setUpClass(cls):
        NativeLayoutTests.setUpClass.__func__(cls)

    @classmethod
    def tearDownClass(cls):
        NativeLayoutTests.tearDownClass.__func__(cls)

    def setUp(self):
        self.sqlite_path.write_bytes(self._sqlite_fixture_bytes)
        NativeLayoutTests.setUp(self)

    def tearDown(self):
        NativeLayoutTests.tearDown(self)
        self.assertEqual(self.path.read_bytes(), self._fixture_bytes)

    def test_sqlite_editor_saves_food_flags_and_renames_history(self):
        self.app.open_table_editor("FoodItems")
        self.app.update()
        editor = next(iter(self.app._database_editors))
        try:
            item = editor.tree.get_children()[0]
            editor.tree.selection_set(item)
            editor.on_select(None)
            editor.entries["Food Item"].set("Renamed food")
            editor.entries["Has Default"].set("Y")
            editor.save_and_close()
            self.app.update()
            self.assertFalse(editor.winfo_exists())
            self.assertTrue(self.app.food_db["Renamed food"]["has_default"])
            self.assertEqual(self.app.row_data["Breakfast"][0]["food"].get(), "Renamed food")
            self.assertEqual(self.app._macro_total("cals"), 120)
        finally:
            if editor.winfo_exists(): editor.destroy()

    def test_sqlite_journal_enter_transfer_reload_and_profile_editor(self):
        blank = self.app.row_data["Lunch"][-1]
        blank["food"].set("Test food"); blank["amount"].set("200")
        blank["_on_add"]()
        self.app.row_data["Breakfast"][0]["_action_buttons"]["distribute"].invoke()
        self.app.update()
        self.assertEqual(self.app.row_data["Breakfast"][0]["amount"].get(), "300")
        self.app.reload_database(); self.wait_for_operations()
        self.assertEqual(self.app.row_data["Breakfast"][0]["amount"].get(), "300")
        self.app.open_table_editor("Profiles"); self.app.update()
        editor = next(editor for editor in self.app._database_editors if editor.winfo_exists())
        try:
            item = editor.tree.get_children()[0]; editor.tree.selection_set(item); editor.on_select(None)
            editor.birth_date_button.invoke()
            editor.update()
            picker = editor._birth_date_picker
            picker.calendar.selection_set(datetime.date(1990, 1, 2))
            picker.update_selection()
            picker.use_button.invoke()
            editor.entries["Gender"].set("Female")
            editor.entries["Name"].set("Renamed client")
            editor.save_and_close(); self.app.update()
            self.assertEqual(self.app.prof_name.get(), "Renamed client")
            self.assertEqual(self.app.prof_age.get(), str(datetime.date.today().year - 1990))
            self.assertEqual(self.app.prof_gender.get(), "Female")
            from nutrition_studio.storage.sqlite import read_database
            self.assertEqual(read_database(self.sqlite_path).profiles["Renamed client"]["birthday"], "1990-01-02")
            self.assertEqual(self.app.row_data["Breakfast"][0]["amount"].get(), "300")
        finally:
            if editor.winfo_exists(): editor.destroy()

    def test_sqlite_menu_backup_and_excel_export(self):
        from nutrition_studio.storage.sqlite import read_database
        from nutrition_studio.storage.workbook import read_workbook
        for label, filename in (("Back Up Database", "backup.sqlite"), ("Export Excel Workbook", "export.xlsx")):
            self.app.open_maintain_menu(); self.app.update()
            menu = next(widget for widget in self.app.winfo_children() if isinstance(widget, nutrition.tk.Toplevel))
            buttons = [widget for widget in NativeLayoutTests.descendants(menu) if isinstance(widget, nutrition.ttk.Button)]
            self.assertEqual([button.cget("text") for button in buttons],
                             ["Profiles", "Food Items", "Reload Database", "Export Excel Workbook", "Back Up Database"])
            target = self.directory / filename
            with patch("nutrition_studio.app.filedialog.asksaveasfilename", return_value=str(target)), \
                 patch("nutrition_studio.app.messagebox.showinfo", Mock()):
                next(button for button in buttons if button.cget("text") == label).invoke()
                self.wait_for_operations()
            self.assertTrue(target.exists())
            if target.suffix == ".sqlite":
                self.assertIn("UI Test", read_database(target).profiles)
            else:
                self.assertIn("UI Test", read_workbook(target).profiles)


if __name__ == "__main__":
    unittest.main()
