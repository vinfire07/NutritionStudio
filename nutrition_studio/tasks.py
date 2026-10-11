"""Background execution and file operations using ordinary Python data only."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
import os
import tempfile

from nutrition_studio.exports.report import render_html_report
from nutrition_studio.storage.workbook import read_workbook, decode_log_rows, WorkbookData, JournalData
from nutrition_studio.storage.repository import load_storage, is_sqlite


class BackgroundTasks:
    """One ordered worker; the caller polls futures on its own event loop.

    Never schedule a widget method here. Submission copies captured arguments
    so subsequent changes to the caller's containers cannot change a task.
    """
    def __init__(self):
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="nutrition-io")

    def submit(self, function, *args, **kwargs):
        return self._executor.submit(function, *deepcopy(args), **deepcopy(kwargs))

    def close(self):
        self._executor.shutdown(wait=True, cancel_futures=True)


@dataclass(frozen=True)
class LoadedWorkbook:
    workbook: WorkbookData
    journal: JournalData


def load_workbook_state(path, workbook=None):
    """Compatibility name; the main application now passes its SQLite path."""
    data = load_storage(path, workbook)
    if is_sqlite(path):
        return LoadedWorkbook(WorkbookData(data.foods, data.profiles, [["SQLite journal"]], data.revision), data.journal)
    return LoadedWorkbook(data, decode_log_rows(data.log_rows, data.foods))


def save_html_report(data, path, generated_at=None):
    """Publish completed HTML atomically, keeping an earlier report on failure."""
    html = render_html_report(data, generated_at=generated_at)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".nutrition_report_", suffix=".html", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(html)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return path


def save_jpg_snapshot(data, path):
    # Keep Pillow optional until an image is requested, as in the existing app.
    from nutrition_studio.exports.screenshot import save_screenshot_jpg
    save_screenshot_jpg(data, path)
    return Path(path)
