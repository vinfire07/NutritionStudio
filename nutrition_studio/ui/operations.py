"""Tk-side task coordination. Workers never call Tk, dialogs, or browsers."""
import tkinter as tk
import ttkbootstrap as ttk

from nutrition_studio.diagnostics import get_logger
from nutrition_studio.tasks import BackgroundTasks
from nutrition_studio.ui.widgets import ProfileChoiceDropdown

LOGGER = get_logger(__name__)


class BackgroundOperations:
    def __init__(self, app):
        self.app = app
        self.tasks = BackgroundTasks()
        self.busy = False
        self.closing = False
        self._poll_job = None
        self._states = []

    def _freeze_controls(self):
        app = self.app
        app.hide_autocomplete()
        app._cancel_meal_drag()
        stack = list(app.winfo_children())
        while stack:
            widget = stack.pop()
            # Open guides and dialogs manage their own controls. Main-window
            # editing, navigation, and repeated task submission are paused.
            if isinstance(widget, tk.Toplevel):
                continue
            stack.extend(widget.winfo_children())
            if widget is getattr(app, "guide_button", None):
                continue
            if isinstance(widget, (ttk.Button, ttk.Entry, ttk.Combobox,
                                   ttk.Checkbutton, ProfileChoiceDropdown)):
                state = widget.cget("state")
                self._states.append((widget, state))
                widget.configure(state="disabled")

    def _restore_controls(self):
        for widget, state in self._states:
            try:
                if widget.winfo_exists():
                    widget.configure(state=state)
            except tk.TclError:
                pass
        self._states.clear()

    def start(self, label, function, args, succeeded, failed):
        if self.busy or self.closing:
            return False
        self.busy = True
        self._previous_status = self.app._save_status_text.get()
        try:
            self._freeze_controls()
            self.app._save_status_text.set(label)
            self._future = self.tasks.submit(function, *args)
        except Exception as exc:
            self.busy = False
            self._restore_controls()
            self.app._save_status_text.set(self._previous_status)
            try:
                failed(exc)
            finally:
                self.app._refresh_date_state(force=True)
            return False
        self._succeeded, self._failed = succeeded, failed
        self._poll_job = self.app.after(25, self._poll)
        return True

    def _poll(self):
        self._poll_job = None
        if not self._future.done():
            self._poll_job = self.app.after(25, self._poll)
            return
        self.busy = False
        self._restore_controls()
        self.app._save_status_text.set(self._previous_status)
        try:
            result = self._future.result()
        except Exception as exc:
            LOGGER.exception("Background operation failed")
            self._failed(exc)
        else:
            self._succeeded(result)
        finally:
            # Saved widget states may predate midnight. Apply current permissions
            # after callbacks too, since a successful load can replace controls.
            self.app._refresh_date_state(force=True)
            if self.closing:
                # Retry the normal close path, including edit validation and
                # workbook conflict checks. A failed save keeps the app open.
                self.closing = False
                self.app.on_closing()

    def defer_close(self):
        if not self.busy:
            return False
        self.closing = True
        self.app._save_status_text.set("Finishing before closing…")
        return True

    def close(self):
        if self._poll_job is not None:
            self.app.after_cancel(self._poll_job)
            self._poll_job = None
        # Normal window close waits via polling first. Explicit destroy() also
        # joins the worker so nothing can outlive its resources or temp files.
        self.tasks.close()
