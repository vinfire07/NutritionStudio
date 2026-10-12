"""A birth date calendar that changes the form only after explicit confirmation."""
import calendar
import datetime
import tkinter as tk
import ttkbootstrap as ttk

from nutrition_studio.domain.profiles import normalize_birthday


class BirthDatePicker(ttk.Toplevel):
    def __init__(self, editor, variable):
        from tkcalendar import Calendar

        self._closing = False
        super().__init__(editor)
        self.editor, self.variable = editor, variable
        self.title("Select Birth date")
        self.transient(editor)
        self.grab_set()
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.bind("<Escape>", lambda event: self.destroy())
        today = datetime.date.today()
        try:
            selected = datetime.date.fromisoformat(normalize_birthday(variable.get()))
        except ValueError:
            selected = None
        displayed = selected or today
        font = editor.parent._popup_font(10)
        body = ttk.Frame(self, padding=12)
        body.pack(fill="both", expand=True)
        navigation = ttk.Frame(body)
        navigation.pack(fill="x", pady=(0, 8))
        ttk.Label(navigation, text="Month", font=font).pack(side="left", padx=(0, 4))
        self.month = tk.StringVar(self, calendar.month_name[displayed.month])
        self.month_control = ttk.Combobox(navigation, textvariable=self.month,
                                         values=list(calendar.month_name)[1:], state="readonly",
                                         width=12, font=font)
        self.month_control.pack(side="left", padx=(0, 12))
        self.month_control.bind("<<ComboboxSelected>>", self.browse)
        ttk.Label(navigation, text="Year", font=font).pack(side="left", padx=(0, 4))
        self.year = tk.StringVar(self, str(displayed.year))
        self.year_control = ttk.Spinbox(navigation, textvariable=self.year, from_=1,
                                       to=today.year, width=6, font=font, command=self.browse)
        self.year_control.pack(side="left")
        self.year_control.bind("<Return>", self.browse)
        self.year_control.bind("<FocusOut>", self.browse)
        self.calendar = Calendar(body, **editor.parent._calendar_options(),
                                 selectmode="day", firstweekday="sunday", mindate=datetime.date.min, maxdate=today,
                                 date_pattern="yyyy-mm-dd", showweeknumbers=False,
                                 year=displayed.year, month=displayed.month, day=displayed.day)
        self.calendar.pack(fill="both", expand=True)
        self.selection = tk.StringVar(self)
        ttk.Label(body, textvariable=self.selection, font=font,
                  style="Nutrition.Muted.TLabel").pack(anchor="w", pady=8)
        buttons = ttk.Frame(body)
        buttons.pack(fill="x")
        ttk.Button(buttons, text="Cancel", command=self.destroy,
                   style="Nutrition.Action.TButton").pack(side="left")
        self.use_button = ttk.Button(buttons, text="Use date", command=self.confirm,
                                     style="Nutrition.Action.TButton")
        self.use_button.pack(side="right")
        self.calendar.bind("<<CalendarSelected>>", self.update_selection)
        self.calendar.bind("<<CalendarMonthChanged>>", self.month_changed)
        self.calendar.bind("<Return>", lambda event: self.confirm())
        self.use_button.bind("<Return>", lambda event: self.confirm())
        if selected is None:
            self.calendar.selection_clear()
        self.update_selection()
        self.update_idletasks()
        self.geometry(f"+{editor.winfo_rootx() + 40}+{editor.winfo_rooty() + 40}")
        self.calendar.focus_set()

    def browse(self, event=None):
        if self._closing:
            return "break"
        try:
            year = int(self.year.get())
            month = list(calendar.month_name).index(self.month.get())
            if not 1 <= year <= datetime.date.today().year:
                raise ValueError("Year is outside the supported range")
            displayed = datetime.date(year, month, 1)
        except ValueError:
            self.selection.set("Choose a valid month and year.")
            self.use_button.configure(state="disabled")
            return "break"
        # Changing month/year is navigation, not choosing a birth date.
        if self.calendar.get_displayed_month() != (displayed.month, displayed.year):
            self.calendar.see(displayed)
            self.month_changed()
        else:
            self.update_selection()
        return "break"

    def month_changed(self, event=None):
        month, year = self.calendar.get_displayed_month()
        self.month.set(calendar.month_name[month])
        self.year.set(str(year))
        self.calendar.selection_clear()
        self.update_selection()

    def update_selection(self, event=None):
        selected = self.calendar.selection_get()
        self.selection.set(f"Selected: {selected:%d %b %Y}" if selected else "Select a day, then choose Use date.")
        self.use_button.configure(state="normal" if selected else "disabled")

    def confirm(self):
        selected = self.calendar.selection_get()
        if selected is None or str(self.use_button.cget("state")) == "disabled":
            return
        self.variable.set(normalize_birthday(selected))
        self.destroy()

    def destroy(self):
        if self._closing:
            return
        self._closing = True
        super().destroy()
        try:
            if self.editor.winfo_exists():
                self.editor.grab_set()
        except tk.TclError:
            pass
