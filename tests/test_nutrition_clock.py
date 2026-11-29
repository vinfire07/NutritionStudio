"""Overnight date transitions preserve drafts and use only temporary workbooks."""
from concurrent.futures import Future
from copy import deepcopy
import datetime
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import nutrition_studio.app as nutrition
from nutrition_studio.ui.operations import BackgroundOperations
import tests.test_nutrition_app as support


class JournalClockTests(unittest.TestCase):
    def setUp(self):
        case = support.NutritionRegressionTests()
        self.addCleanup(case.doCleanups)
        case.setUp()
        self.app = app = case.app
        self.day = datetime.date.today()
        # Patch only the app's clock, without changing datetime in storage/domain.
        clock = SimpleNamespace(datetime=datetime.datetime, timedelta=datetime.timedelta,
                                date=SimpleNamespace(today=lambda: self.day))
        clock_patch = patch.object(nutrition, 'datetime', clock)
        clock_patch.start()
        self.addCleanup(clock_patch.stop)
        app._context_state_text = case.variable()
        app._date_display = case.variable()
        app.context_state_label = support.Widget()
        app.btn_edit_logs = support.Widget()
        app.profile_input_widgets = [(support.Widget(), 'normal')]
        app._database_editors = [Mock()]
        app._refresh_date_state(force=True)
        app.save_temp_data_silent = Mock(return_value=True)

    def next_day(self):
        self.day += datetime.timedelta(days=1)

    def assert_profile_state(self, state):
        for widget, _ in self.app.profile_input_widgets:
            self.assertEqual(widget.options['state'], state)

    def test_selected_date_display_includes_weekday(self):
        self.app.date_var.set('29Nov2026')
        self.app._refresh_context_state(today=datetime.date(2026, 11, 27))
        self.assertEqual(self.app._date_display.get(), 'Sunday, 29 Nov 2026')

    def test_timer_unlocks_former_future_day_without_reloading_or_saving(self):
        app = self.app
        selected = (self.day + datetime.timedelta(days=1)).strftime('%d%b%Y')
        app.switch_context(selected, 'Example')
        app.save_temp_data_silent.reset_mock()
        self.assert_profile_state('disabled')
        row = app.row_data['Breakfast'][-1]
        row['food'].set('Example food')
        row['amount'].set('123.5')
        app.switch_context = Mock()
        before = deepcopy(app.all_temp_logs)
        self.next_day()
        app._check_profile_clock()
        self.assert_profile_state('normal')
        self.assertEqual(app._context_state_text.get(), 'Today')
        self.assertEqual(app.date_var.get(), selected)
        self.assertIs(app.row_data['Breakfast'][-1], row)
        self.assertEqual(row['amount'].get(), '123.5')
        self.assertEqual(app.all_temp_logs, before)
        app.switch_context.assert_not_called()
        app.save_temp_data_silent.assert_not_called()
        app._database_editors[0].refresh_profile_ages.assert_called_once()
        self.assertIn(app._profile_clock_job, app.jobs)

    def test_today_button_refreshes_same_date_even_if_clock_cache_is_current(self):
        app = self.app
        self.assert_profile_state('normal')
        # Reproduce stale controls on an already selected "today".
        for widget, _ in app.profile_input_widgets:
            widget.configure(state='disabled')
        row = app.row_data['Breakfast'][0]
        snapshot = deepcopy(row['_snapshot'])
        app.prof_weight.set('149.25')
        app.prof_target_bf.set('13')
        app.switch_context = Mock()
        app.go_to_today()
        self.assert_profile_state('normal')
        self.assertIs(app.row_data['Breakfast'][0], row)
        self.assertEqual(row['_snapshot'], snapshot)
        self.assertEqual(app.prof_weight.get(), '149.25')
        self.assertEqual(app.prof_target_bf.get(), '13')
        self.assertTrue(app._weight_edited)
        self.assertFalse(app._current_weight_recorded)
        app.switch_context.assert_not_called()
        app.save_temp_data_silent.assert_not_called()

    def test_focus_locks_yesterday_and_explicit_edit_preserves_overnight_drafts(self):
        app = self.app
        selected = app.date_var.get()
        saved = app.row_data['Breakfast'][0]
        saved['_on_edit']()
        edit_before = deepcopy(saved['_edit_before'])
        saved['amount'].set('175.5')
        draft = app.row_data['Lunch'][-1]
        draft['food'].set('Example food')
        draft['amount'].set('85')
        empty = app.row_data['Dinner'][-1]
        age, gender = app.prof_age.get(), app.prof_gender.get()
        app.prof_height.set('176.5')
        app._pending_profile_updates['Example'] = {'custom': 'pending'}
        self.next_day()
        app._on_date_focus()
        self.assert_profile_state('disabled')
        self.assertEqual(app._context_state_text.get(), 'Historical — locked')
        self.assertEqual(app.date_var.get(), selected)
        self.assertEqual((app.prof_age.get(), app.prof_gender.get()), (age, gender))
        self.assertEqual(app.prof_height.get(), '176.5')
        self.assertEqual(app._pending_profile_updates, {'Example': {'custom': 'pending'}})
        self.assertEqual(saved['_edit_before'], edit_before)
        for row in (saved, draft):
            self.assertEqual(row['_controller'].amount_entry.winfo_manager(), 'grid')
            self.assertEqual(row['_controller'].amount_entry.options['state'], 'disabled')
            self.assertTrue(all(button.options['state'] == 'disabled'
                                for button in row['_action_buttons'].values()))
            self.assertEqual(row['_on_add'](), 'break')
            self.assertEqual(row['_on_cancel'](), 'break')
            self.assertEqual(row['_controller'].handle_autocomplete_accept(
                SimpleNamespace(keysym='Return')), 'break')
        self.assertEqual(saved['_edit_before'], edit_before)
        self.assertEqual(saved['amount'].get(), '175.5')
        self.assertEqual(draft['amount'].get(), '85')
        self.assertTrue(all(not widget.winfo_manager() for widget in empty['_widgets']))
        app.switch_context = Mock()
        with patch.object(nutrition.messagebox, 'askyesno', return_value=True):
            app.enable_backdated_log_editing()
        self.assert_profile_state('disabled')
        self.assertEqual(app._context_state_text.get(), 'Historical — editing')
        self.assertIs(app.row_data['Breakfast'][0], saved)
        self.assertEqual(saved['amount'].get(), '175.5')
        self.assertEqual(saved['_edit_before'], edit_before)
        self.assertEqual(draft['amount'].get(), '85')
        self.assertEqual(saved['_action_buttons']['save'].options['state'], 'normal')
        self.assertEqual(saved['_action_buttons']['drag'].options['state'], 'disabled')
        self.assertEqual(empty['_controller'].amount_entry.winfo_manager(), 'grid')
        app.switch_context.assert_not_called()
        app.save_temp_data_silent.assert_not_called()

    def test_busy_timer_defers_day_change_and_focus_on_same_day_does_no_work(self):
        app = self.app
        app._operation_busy = Mock(return_value=True)
        old_day = app._profile_clock_date
        self.next_day()
        app._check_profile_clock()
        self.assertEqual(app._profile_clock_date, old_day)
        self.assert_profile_state('normal')
        app._operation_busy.return_value = False
        app._on_date_focus()
        self.assert_profile_state('disabled')
        self.assertEqual(app._profile_clock_date, self.day)
        app.context_state_label.configure = Mock()
        app._on_date_focus()
        app.context_state_label.configure.assert_not_called()
        app._database_editors[0].refresh_profile_ages.assert_called_once()

    def test_clock_moving_back_restores_hidden_input_rows_without_showing_saved_inputs(self):
        app = self.app
        self.next_day()
        app._refresh_date_state()
        empty = app.row_data['Dinner'][-1]
        self.assertFalse(empty['_controller'].amount_entry.winfo_manager())
        self.day -= datetime.timedelta(days=1)
        app._refresh_date_state()
        self.assert_profile_state('normal')
        self.assertEqual(empty['_controller'].amount_entry.winfo_manager(), 'grid')
        self.assertFalse(empty['_controller'].amount_label.winfo_manager())
        saved = app.row_data['Breakfast'][0]
        self.assertFalse(saved['_controller'].amount_entry.winfo_manager())
        self.assertEqual(saved['_controller'].amount_label.winfo_manager(), 'grid')

    def test_background_completion_reapplies_permissions_after_restore_and_callback(self):
        app = self.app
        operations = BackgroundOperations(app)
        self.addCleanup(operations.close)
        app._operations = operations
        app._save_status_text = Mock(get=Mock(return_value='Saved'))
        for fail in (False, True):
            with self.subTest(fail=fail):
                self.day = datetime.date.today()
                app._refresh_date_state(force=True)
                widget = app.profile_input_widgets[0][0]
                operations.busy = True
                operations._states = [(widget, 'normal')]
                widget.configure(state='disabled')
                operations._previous_status = 'Saved'
                operations._future = Future()
                # A callback can also replace/restore controls, so refresh last.
                operations._succeeded = lambda _: widget.configure(state='normal')
                operations._failed = lambda _: widget.configure(state='normal')
                self.next_day()
                app._check_profile_clock()
                if fail:
                    operations._future.set_exception(OSError('test failure'))
                    with self.assertLogs('NutritionStudio', level='ERROR'):
                        operations._poll()
                else:
                    operations._future.set_result(None)
                    operations._poll()
                self.assert_profile_state('disabled')
                self.assertEqual(app._context_state_text.get(), 'Historical — locked')


if __name__ == '__main__':
    unittest.main()
