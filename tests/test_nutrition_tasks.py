"""Task isolation, atomic publication, lifecycle, and diagnostic checks."""
import datetime
import logging
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch

from nutrition_studio.diagnostics import configure_logging, close_logging, get_logger
from nutrition_studio.ui.operations import BackgroundOperations
from nutrition_studio.tasks import BackgroundTasks, load_workbook_state, save_html_report
from nutrition_studio.exports.report import render_html_report
from tests.test_nutrition_report import ReportFixture


class Value:
    def __init__(self, value): self.value = value
    def get(self): return self.value
    def set(self, value): self.value = value


class EventLoop:
    """No Tk required; callbacks are drained by the calling test thread."""
    def __init__(self):
        self._save_status_text = Value("Saved")
        self.jobs = {}
        self.index = 0
        self.hide_autocomplete = Mock()
        self._cancel_meal_drag = Mock()
        self.on_closing = Mock()
        self._refresh_date_state = Mock()
    def winfo_children(self): return []
    def after(self, delay, callback):
        self.index += 1
        self.jobs[self.index] = callback
        return self.index
    def after_cancel(self, key): self.jobs.pop(key, None)
    def tick(self):
        for key, callback in list(self.jobs.items()):
            self.jobs.pop(key)
            callback()


class OperationTests(unittest.TestCase):
    def setUp(self):
        self.app = EventLoop()
        self.operations = BackgroundOperations(self.app)
        self.addCleanup(self.operations.close)
        self.gate = threading.Event()
        self.addCleanup(self.gate.set)
        self.success = Mock()
        self.failure = Mock()

    def finish(self):
        self.gate.set()
        deadline = time.monotonic() + 3
        while self.operations.busy and time.monotonic() < deadline:
            self.app.tick()
            time.sleep(.002)
        self.assertFalse(self.operations.busy)
        self.assertFalse(self.app.jobs)

    def test_task_returns_immediately_and_copies_input_before_worker_uses_it(self):
        original = {"nested": ["captured"]}
        def operation(data):
            self.gate.wait(3)
            return threading.get_ident(), data
        started = time.monotonic()
        self.assertTrue(self.operations.start("Working…", operation, (original,), self.success, self.failure))
        self.assertLess(time.monotonic() - started, .5)
        self.assertTrue(self.operations.busy)
        self.assertEqual(self.app._save_status_text.get(), "Working…")
        original["nested"][0] = "changed"
        self.finish()
        worker, data = self.success.call_args.args[0]
        self.assertNotEqual(worker, threading.get_ident())
        self.assertEqual(data, {"nested": ["captured"]})
        self.assertEqual(self.app._save_status_text.get(), "Saved")
        self.failure.assert_not_called()
        self.app._refresh_date_state.assert_called_once_with(force=True)

    def test_duplicate_task_is_rejected_and_callbacks_run_on_polling_thread(self):
        callback_threads = []
        def operation():
            self.gate.wait(3)
            return "done"
        self.assertTrue(self.operations.start("Working…", operation, (),
                                             lambda value: callback_threads.append(threading.get_ident()), self.failure))
        self.assertFalse(self.operations.start("Other", operation, (), self.success, self.failure))
        self.finish()
        self.assertEqual(callback_threads, [threading.get_ident()])
        self.success.assert_not_called()

    def test_failure_restores_status_and_close_waits_then_retries_normal_close(self):
        error = OSError("disk unavailable")
        def operation():
            self.gate.wait(3)
            raise error
        self.operations.start("Working…", operation, (), self.success, self.failure)
        self.assertTrue(self.operations.defer_close())
        self.assertTrue(self.operations.closing)
        self.app.on_closing.assert_not_called()
        with self.assertLogs("NutritionStudio", level="ERROR"):
            self.finish()
        self.failure.assert_called_once_with(error)
        self.app._refresh_date_state.assert_called_once_with(force=True)
        self.success.assert_not_called()
        self.app.on_closing.assert_called_once()
        self.assertFalse(self.operations.closing)
        self.assertEqual(self.app._save_status_text.get(), "Saved")

    def test_submission_failure_restores_controls_and_does_not_schedule_poll(self):
        with patch.object(self.operations.tasks, "submit", side_effect=RuntimeError("closed")):
            self.assertFalse(self.operations.start("Working…", lambda: None, (), self.success, self.failure))
        self.assertFalse(self.operations.busy)
        self.assertEqual(self.app._save_status_text.get(), "Saved")
        self.assertFalse(self.app.jobs)
        self.failure.assert_called_once()
        self.app._refresh_date_state.assert_called_once_with(force=True)


class FileTaskTests(ReportFixture, unittest.TestCase):
    def test_worker_load_decodes_without_changing_source_or_interface(self):
        path = self.case.workbook_path
        before = path.read_bytes()
        tasks = BackgroundTasks()
        self.addCleanup(tasks.close)
        loaded = tasks.submit(load_workbook_state, path).result(timeout=3)
        self.assertIn("Example", loaded.workbook.profiles)
        self.assertTrue(loaded.journal.logs)
        self.assertEqual(path.read_bytes(), before)

    def test_html_task_matches_pure_renderer_and_leaves_no_temporary_files(self):
        directory = Path(self.case.temp.name) / "Reports"
        path = directory / "report.html"
        data = self.case.app._html_report_data()
        stamp = datetime.datetime(2026, 10, 11, 12)
        self.assertEqual(save_html_report(data, path, stamp), path)
        self.assertEqual(path.read_text(), render_html_report(data, generated_at=stamp))
        self.assertEqual(list(directory.iterdir()), [path])

    def test_failed_html_publication_preserves_previous_export(self):
        directory = Path(self.case.temp.name) / "Reports"
        directory.mkdir()
        path = directory / "report.html"
        path.write_text("previous report")
        with patch("nutrition_studio.tasks.os.replace", side_effect=PermissionError("locked")):
            with self.assertRaises(PermissionError):
                save_html_report(self.case.app._html_report_data(), path)
        self.assertEqual(path.read_text(), "previous report")
        self.assertEqual(list(directory.iterdir()), [path])


class DiagnosticTests(unittest.TestCase):
    def test_rotation_tracebacks_and_handler_cleanup(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "nutrition.log"
            handler = configure_logging(path)
            try:
                handler.maxBytes = 150
                logger = get_logger("test")
                for index in range(8): logger.info("diagnostic entry %s %s", index, "x" * 50)
                try: raise ValueError("failure detail")
                except ValueError: logger.exception("Operation failed")
                handler.flush()
                self.assertTrue(path.with_name("nutrition.log.1").exists())
                self.assertLessEqual(len(list(Path(directory).iterdir())), 4)
                self.assertIn("ValueError: failure detail", path.read_text())
            finally:
                close_logging(handler)
            self.assertNotIn(handler, logging.getLogger("NutritionStudio").handlers)

    def test_unwritable_log_location_has_stderr_fallback(self):
        with patch("nutrition_studio.diagnostics.RotatingFileHandler", side_effect=PermissionError("read only")):
            with self.assertLogs("NutritionStudio", level="WARNING"):
                handler = configure_logging("unused.log")
        try:
            self.assertIsInstance(handler, logging.StreamHandler)
        finally:
            close_logging(handler)


if __name__ == "__main__":
    unittest.main()
