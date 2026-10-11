"""Reusable controls and responsive window geometry policies."""
import re
import sys
import ttkbootstrap as tb
import tkinter as tk
import ttkbootstrap as ttk
from nutrition_studio.ui.appearance import UI_FONT

def responsive_columns(available, preferred_width, maximum, gap=12):
    return max(1, min(maximum, int((max(0, available) + gap) // (preferred_width + gap))))

def popup_geometry(x, y, anchor_height, width, height, screen_width, screen_height):
    """Place suggestions below their field, or above it when space is limited."""
    width = min(width, max(1, screen_width - 16))
    height = min(height, max(1, screen_height - 16))
    x = max(0, min(x, screen_width - width))
    below = y + anchor_height
    top = below if below + height <= screen_height else y - height
    top = max(0, min(top, screen_height - height))
    return f"{int(width)}x{int(height)}+{int(x)}+{int(top)}"

def dialog_size(width, height, screen_width, screen_height):
    return f"{min(width, max(1, screen_width - 60))}x{min(height, max(1, screen_height - 90))}"

def restored_window_size(saved_geometry, screen_width, screen_height,
                         min_width=940, min_height=600):
    """Return a safe WxH for the current display, ignoring old screen positions.

    Tk stores geometry as 'WIDTHxHEIGHT+X+Y'. The old X/Y may be off-screen
    when a MacBook is unplugged from an external display, so restore size only.
    """
    match = re.fullmatch(r"\s*(\d{3,5})x(\d{3,5})(?:[+-]\d+[+-]\d+)?\s*",
                         str(saved_geometry or ""))
    if not match:
        return None
    width, height = (int(value) for value in match.groups())
    if width <= 0 or height <= 0:
        return None
    max_width = max(1, int(screen_width) - 50)
    max_height = max(1, int(screen_height) - 65)
    min_width = min(min_width, max_width)
    min_height = min(min_height, max_height)
    return f"{max(min_width, min(width, max_width))}x{max(min_height, min(height, max_height))}"

class ProfileChoiceDropdown(ttk.Frame):
    """A true selection-only profile dropdown with a theme-consistent field.

    On some macOS Tk builds, readonly native comboboxes ignore fieldbackground.
    A normal combobox with input validation looks right but displays a text caret.
    This control uses a label (never an Entry) and a native popup menu instead.
    The public hooks mirror the small part of Combobox used by this program.
    """

    def __init__(self, master, *, textvariable, values, width=16):
        super().__init__(master, style="Nutrition.SelectBorder.TFrame",
                         padding=1, takefocus=1)
        self._value_variable = textvariable
        self._values = list(values)
        self._state = "normal"
        self._menu = tk.Menu(self, tearoff=False)
        self._field = ttk.Frame(self, style="Nutrition.SelectField.TFrame",
                                padding=(8, 4))
        self._field.pack(fill="both", expand=True)
        self._text = ttk.Label(self._field, textvariable=textvariable,
                               style="Nutrition.SelectValue.TLabel", anchor="w",
                               width=width)
        self._text.pack(side="left", fill="x", expand=True)
        self._arrow = ttk.Label(self._field, text="▾", width=2, anchor="center",
                                style="Nutrition.SelectValue.TLabel")
        self._arrow.pack(side="right")
        # A click anywhere in the field opens choices; there is never an
        # insertion caret, editable selection, or free-form text input.
        for part in (self, self._field, self._text, self._arrow):
            part.bind("<Button-1>", self._on_click)
        self.bind("<Return>", self._on_open_key)
        self.bind("<space>", self._on_open_key)
        self.bind("<Down>", self._on_open_key)
        self.bind("<Up>", self._on_open_key)
        self.bind("<FocusIn>", lambda _event: super(ProfileChoiceDropdown, self).configure(style="Nutrition.SelectFocus.TFrame"))
        self.bind("<FocusOut>", lambda _event: super(ProfileChoiceDropdown, self).configure(style="Nutrition.SelectBorder.TFrame"))

    def _on_click(self, event=None):
        self.focus_set()
        self._show_menu()
        return "break"

    def _on_open_key(self, event=None):
        self._show_menu()
        return "break"

    def _show_menu(self):
        if self._state == "disabled" or not self._values:
            return
        # Keep the popup alive while it is open. Destroying a Tk menu during
        # its native macOS event loop can swallow the user's selection.
        self._menu.delete(0, "end")
        for value in self._values:
            self._menu.add_command(label=str(value),
                                   command=lambda selected=value: self._select(selected))
        try:
            self._menu.tk_popup(self.winfo_rootx(), self.winfo_rooty() + self.winfo_height())
        finally:
            try:
                self._menu.grab_release()
            except tk.TclError:
                pass

    def _select(self, value):
        if self._state == "disabled":
            return
        self._value_variable.set(str(value))
        self.event_generate("<<ComboboxSelected>>")

    def selection_clear(self):
        """Compatibility with the application's ComboboxSelected handlers."""
        return None

    def get(self):
        return self._value_variable.get()

    def set(self, value):
        self._value_variable.set(value)

    def current(self, index=None):
        if index is None:
            try:
                return self._values.index(self.get())
            except ValueError:
                return -1
        self._select(self._values[index])

    def configure(self, cnf=None, **kwargs):
        if isinstance(cnf, dict):
            kwargs = {**cnf, **kwargs}
            cnf = None
        if "values" in kwargs:
            self._values = list(kwargs.pop("values"))
        if "state" in kwargs:
            state = kwargs.pop("state")
            self._state = state
            kwargs["takefocus"] = 0 if state == "disabled" else 1
            field_style = ("Nutrition.SelectDisabled.TLabel" if state == "disabled"
                           else "Nutrition.SelectValue.TLabel")
            self._text.configure(style=field_style)
            self._arrow.configure(style=field_style)
            self._field.configure(style=("Nutrition.SelectDisabledField.TFrame"
                                         if state == "disabled"
                                         else "Nutrition.SelectField.TFrame"))
        if cnf is None and not kwargs:
            return super().configure() if cnf is None else None
        return super().configure(cnf, **kwargs)

    config = configure

    def cget(self, key):
        if key == "state":
            return self._state
        if key == "values":
            return tuple(self._values)
        return super().cget(key)

    def __setitem__(self, key, value):
        if key in ("values", "state"):
            self.configure(**{key: value})
        else:
            super().__setitem__(key, value)

    def __getitem__(self, key):
        if key in ("values", "state"):
            return self.cget(key)
        return super().__getitem__(key)

class HoverHelp:
    """Small, accessible hover/focus label for icon-only Tk buttons.

    Unlike Tk button text, the full action name remains discoverable without
    using precious horizontal space in the meal journal.
    """
    def __init__(self, widget, label):
        self.widget = widget
        self.label = label
        self._job = None
        self._window = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<FocusIn>", self._schedule, add="+")
        widget.bind("<FocusOut>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")
        widget.bind("<Destroy>", self._hide, add="+")

    def _schedule(self, event=None):
        self._hide()
        if self.widget.winfo_exists():
            self._job = self.widget.after(450, self._show)

    def _show(self):
        self._job = None
        if not self.widget.winfo_exists() or self._window is not None:
            return
        try:
            win = tk.Toplevel(self.widget)
            win.wm_overrideredirect(True)
            background, foreground = "#293C4C", "#FFFFFF"
            message = self.label() if callable(self.label) else self.label
            label = tk.Label(win, text=message, bg=background, fg=foreground,
                             font=(UI_FONT, 10), padx=9, pady=5,
                             highlightbackground="#B1C2D0", highlightthickness=1, wraplength=500)
            label.pack()
            x = self.widget.winfo_rootx() + 2
            y = self.widget.winfo_rooty() + self.widget.winfo_height() + 5
            win.geometry(f"+{x}+{y}")
            self._window = win
        except tk.TclError:
            self._window = None

    def _hide(self, event=None):
        if self._job is not None:
            try:
                self.widget.after_cancel(self._job)
            except tk.TclError:
                pass
            self._job = None
        if self._window is not None:
            try:
                self._window.destroy()
            except tk.TclError:
                pass
            self._window = None

class ScrollableFrame(ttk.Frame):
    """Scrollable content with Tk 8/9 mouse and Mac trackpad support.

    Tk 9 delivers two-finger gestures as <TouchpadScroll> instead of
    <MouseWheel>.  Bind a dedicated tag on every child of this frame so that
    hovering over labels, entries and buttons works too.  This tag is only
    applied to the main content; popups and their native scrolling are left
    untouched.
    """
    def __init__(self, container, *args, **kwargs):
        super().__init__(container, *args, **kwargs)
        # With yscrollincrement=1 a canvas 'unit' is a pixel.  Using pixels
        # avoids Tk's default (one tenth of the viewport) jump per event.
        self.canvas = tk.Canvas(self, borderwidth=0, highlightthickness=0,
                                bg=tb.Style().colors.bg, yscrollincrement=1)
        self.scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)

        self._scroll_tag = f"NutritionMainScroll_{id(self)}"
        self._scroll_refresh_pending = False
        self._scroll_pixel_remainder = 0.0
        self.bind_class(self._scroll_tag, "<MouseWheel>", self._on_mousewheel)
        # Tk 9 / macOS trackpads emit TouchpadScroll, *not* MouseWheel.
        # Tk 8.6 does not know this event name, so gracefully skip it there.
        try:
            self.bind_class(self._scroll_tag, "<TouchpadScroll>", self._on_touchpad_scroll)
        except tk.TclError:
            pass
        # X11/Tk 8 wheels produce Button-4/5; newer Tk can use MouseWheel.
        self.bind_class(self._scroll_tag, "<Button-4>", self._on_mousewheel)
        self.bind_class(self._scroll_tag, "<Button-5>", self._on_mousewheel)
        
        self.scrollable_inner_frame = ttk.Frame(self.canvas)
        self.scrollable_inner_frame.bind(
            "<Configure>", self._on_content_configure
        )
        
        self.window_id = self.canvas.create_window((0, 0), window=self.scrollable_inner_frame, anchor="nw")
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        
        self.canvas.pack(side="left", fill="both", expand=True)
        self.scrollbar.pack(side="right", fill="y")
        
        self.canvas.bind(
            "<Configure>", 
            lambda e: self.canvas.itemconfig(self.window_id, width=e.width)
        )
        self.schedule_scroll_bindings()

    def _on_content_configure(self, _event=None):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        # When food rows are dynamically inserted, bind their new widgets.
        self.schedule_scroll_bindings()

    def schedule_scroll_bindings(self):
        """Coalesce UI changes into one traversal of the main content tree."""
        if not self._scroll_refresh_pending:
            self._scroll_refresh_pending = True
            self.after_idle(self._refresh_scroll_bindings)

    def _refresh_scroll_bindings(self):
        self._scroll_refresh_pending = False
        if not self.winfo_exists():
            return
        stack = [self, self.canvas, self.scrollbar, self.scrollable_inner_frame]
        visited = set()
        while stack:
            widget = stack.pop()
            if str(widget) in visited or not widget.winfo_exists():
                continue
            visited.add(str(widget))
            if (isinstance(widget, ScrollableFrame) and widget is not self) or isinstance(widget, tk.Toplevel):
                continue
            tags = widget.bindtags()
            if self._scroll_tag not in tags:
                # Before the widget's own class handlers, some of which
                # consume <MouseWheel> before a global binding can run.
                widget.bindtags((self._scroll_tag,) + tags)
            stack.extend(widget.winfo_children())

    def _scroll_pixels(self, pixels):
        """Scroll by signed pixels, retaining subpixel trackpad movement."""
        if not pixels:
            return None
        self._scroll_pixel_remainder += max(-240.0, min(240.0, pixels))
        whole_pixels = int(self._scroll_pixel_remainder)
        if whole_pixels:
            self._scroll_pixel_remainder -= whole_pixels
            self.canvas.yview_scroll(whole_pixels, "units")
        app = self.winfo_toplevel()
        if hasattr(app, "hide_autocomplete"):
            app.hide_autocomplete()
        return "break"

    def _on_mousewheel(self, event):
        # Shift+wheel is conventionally horizontal scrolling on a Mac.
        if getattr(event, "state", 0) & 0x0001:
            return None
        num = getattr(event, "num", None)
        if num == 4:
            pixels = -48
        elif num == 5:
            pixels = 48
        else:
            delta = getattr(event, "delta", 0)
            if not delta:
                return None
            # Tk 8.6 on macOS typically reports +/-1; Tk 9 typically uses
            # +/-120 for conventional mouse wheels (as Windows already did).
            scale = 32.0 if sys.platform == "darwin" and abs(delta) < 60 else 48.0 / 120.0
            pixels = -float(delta) * scale
        return self._scroll_pixels(pixels)

    def _on_touchpad_scroll(self, event):
        """Decode Tk 9's packed signed 16-bit x/y precise-scroll deltas."""
        raw = int(getattr(event, "delta", 0)) & 0xFFFFFFFF
        delta_y = raw & 0xFFFF
        if delta_y >= 0x8000:
            delta_y -= 0x10000
        # Horizontal-only gestures should be left to any native widget.
        # Tk's native precise-scroll bindings use -delta_y for yview.
        return self._scroll_pixels(-delta_y) if delta_y else None

class HorizontalTableFrame(ttk.Frame):
    """Let a meal table fill the journal, with scrolling when columns cannot fit."""
    def __init__(self, parent):
        super().__init__(parent)
        self.canvas = tk.Canvas(self, highlightthickness=0, borderwidth=0,
                                background=tb.Style().colors.bg)
        self.canvas.pack(fill="x")
        self.scrollbar = ttk.Scrollbar(self, orient="horizontal", command=self.canvas.xview)
        self.canvas.configure(xscrollcommand=self.scrollbar.set)
        self.inner = ttk.Frame(self.canvas)
        self.window = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self._sync_job = None
        self.canvas.bind("<Configure>", self.schedule_layout)
        self.inner.bind("<Configure>", self.schedule_layout)

    def schedule_layout(self, _event=None):
        if self._sync_job is None:
            self._sync_job = self.after_idle(self._sync_layout)

    def _sync_layout(self):
        self._sync_job = None
        if not self.winfo_exists():
            return
        available = max(1, self.canvas.winfo_width())
        requested = self.inner.winfo_reqwidth()
        self.canvas.itemconfigure(self.window, width=max(available, requested))
        height = max(1, self.inner.winfo_reqheight())
        if self.canvas.winfo_pixels(self.canvas.cget("height")) != height:
            self.canvas.configure(height=height)
        self.canvas.configure(scrollregion=(0, 0, max(available, requested), height))
        if requested > available:
            self.scrollbar.pack(fill="x")
        else:
            self.scrollbar.pack_forget()
            self.canvas.xview_moveto(0)
