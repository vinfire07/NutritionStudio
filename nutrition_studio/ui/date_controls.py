"""Client/date toolbar and calendar dialogs; journal operations stay in the app."""
import datetime
import tkinter as tk
from tkinter import messagebox
import ttkbootstrap as ttk
import ttkbootstrap as tb
from nutrition_studio.ui.widgets import ProfileChoiceDropdown, HoverHelp
from nutrition_studio.ui.appearance import (UI_PAGE_PAD, UI_CARD_PAD, UI_SPACE_XS, UI_FONT, developer_credit_label)

def build_date_controls(self, calendar_class=None):
    toolbar = ttk.Frame(self.content)
    toolbar.pack(fill="x", padx=UI_PAGE_PAD, pady=(0, UI_SPACE_XS))
    self.context_toolbar = ttk.Frame(toolbar)
    self.context_toolbar.pack(fill="x", padx=UI_CARD_PAD, pady=(UI_SPACE_XS, 0))
    self.context_toolbar.grid_columnconfigure(0, weight=1)
    self.context_profile = ttk.Frame(self.context_toolbar)
    self.context_profile.grid(row=0, column=0, sticky="w", pady=(0, 4))
    ttk.Label(self.context_profile, text="Client", style="Nutrition.Muted.TLabel").pack(side="left", padx=(0, 8))
    self.profile_cb = ProfileChoiceDropdown(self.context_profile, textvariable=self.prof_name,
                                            values=list(self.profiles_db), width=20)
    self.profile_cb.pack(side="left")
    self.context_date = ttk.Frame(self.context_toolbar)
    self.context_date.grid(row=0, column=1, sticky="e", pady=(0, 4))
    self._date_navigation_buttons = {}
    previous = ttk.Button(self.context_date, image=self._date_navigation_icon("previous"),
                          command=lambda: self.shift_log_date(-1), style="Nutrition.Compact.TButton")
    previous.pack(side="left", padx=3)
    self._date_navigation_buttons["previous"] = previous
    HoverHelp(previous, "Previous day")
    ttk.Label(self.context_date, textvariable=self._date_display, font=(UI_FONT, 11, "bold"),
              style="Nutrition.Value.TLabel", width=20, anchor="center").pack(side="left", padx=4)
    following = ttk.Button(self.context_date, image=self._date_navigation_icon("next"),
                           command=lambda: self.shift_log_date(1), style="Nutrition.Compact.TButton")
    following.pack(side="left", padx=3)
    self._date_navigation_buttons["next"] = following
    HoverHelp(following, "Next day")
    today = ttk.Button(self.context_date, text="Today", command=self.go_to_today,
                       style="Nutrition.Compact.TButton")
    today.pack(side="left", padx=3)
    HoverHelp(today, "Return to today's journal")
    frame = ttk.Frame(toolbar)
    frame.pack(fill="x", padx=UI_CARD_PAD, pady=(0, UI_SPACE_XS))
    self.profile_toggle = ttk.Button(frame, textvariable=self._profile_toggle_text,
                                    command=self.toggle_profile_details, style="Nutrition.Compact.TButton")
    self.profile_toggle.pack(side="left", padx=(0, 8))
    self.context_state_label = ttk.Label(frame, textvariable=self._context_state_text,
                                        style="Nutrition.Info.TLabel", font=(UI_FONT, 10, "bold"))
    self.context_state_label.pack(side="left", padx=8)
    ttk.Button(frame, text="Database Management", command=self.open_maintain_menu,
               style="Nutrition.Compact.TButton").pack(side="right", padx=(8, 0))
    self.log_actions_button = ttk.Button(frame, text="Log actions ▾", command=self._show_log_actions,
                                         style="Nutrition.Compact.TButton")
    self.log_actions_button.pack(side="right")
    self.log_actions_menu = tk.Menu(self.log_actions_button, tearoff=False, font=(UI_FONT, 11))
    self.context_toolbar.bind("<Configure>", self._layout_context_toolbar)

    if calendar_class is not None:
        def highlight_calendar_dates(cal, mode="select"):
            self.save_temp_data_silent()
            curr_prof = self.prof_name.get().strip()
            if not curr_prof: 
                return

            today_obj = datetime.datetime.now().date()
            curr_date_str = self.date_var.get()

            cal.tag_config('valid', background='#27ae60', foreground='white')
            cal.tag_config('warning', background='#f39c12', foreground='white')
            cal.tag_config('today_valid', background='#0f3460', foreground='#82e0aa')
            cal.tag_config('today_warning', background='#0f3460', foreground='#f5a623')

            for (d_str, p_str), meals in self.all_temp_logs.items():
                if p_str == curr_prof:
                    if any(len(items) > 0 for items in meals.values()):
                        try:
                            d_obj = datetime.datetime.strptime(d_str, "%d%b%Y").date()
                            is_today = (d_obj == today_obj)

                            if mode == "select":
                                cal.calevent_create(d_obj, 'Log', 'today_valid' if is_today else 'valid')
                            elif mode == "switch":
                                if d_str != curr_date_str:
                                    cal.calevent_create(d_obj, 'Switchable', 'today_valid' if is_today else 'valid')
                            elif mode == "duplicate":
                                if d_obj >= today_obj and d_str != curr_date_str:
                                    cal.calevent_create(d_obj, 'Overwrite', 'today_warning' if is_today else 'warning')
                        except ValueError: 
                            pass

        def open_calendar():
            top = tb.Toplevel(self)
            top.transient(self)
            top.grab_set()
            top.bind("<Escape>", lambda _event: top.destroy())
            top.geometry(f"+{self.winfo_rootx() + 120}+{self.winfo_rooty() + 50}")
            top.title("Select Date")

            try:
                curr_date_obj = datetime.datetime.strptime(self.date_var.get(), "%d%b%Y").date()
            except ValueError:
                curr_date_obj = datetime.datetime.now().date()

            cal = calendar_class(top, **self._calendar_options(), selectmode='day', firstweekday='sunday', 
                           todaybackground='#0f3460', todayforeground='#ffffff',
                           showothermonthdays=False,
                           year=curr_date_obj.year, month=curr_date_obj.month, day=curr_date_obj.day)
            cal.pack(padx=10, pady=10)
            highlight_calendar_dates(cal, mode="select")
            ttk.Label(top, text="Highlighted dates contain saved meals.", style="Nutrition.Muted.TLabel", wraplength=320,
                      font=self._popup_font(10)).pack(padx=10, pady=(0, 6))

            def confirm_date():
                selected = cal.selection_get().strftime("%d%b%Y")
                self.date_var.set(selected)
                self.switch_context(selected, self.prof_name.get())
                top.destroy()

            ttk.Button(top, text="Confirm", command=confirm_date, bootstyle="outline-primary").pack(pady=(0,10))

        def open_duplicate_calendar():
            curr_prof = self.prof_name.get()
            if not curr_prof:
                messagebox.showwarning("Missing Profile", "Please select a profile first.")
                return

            top = tb.Toplevel(self)
            top.transient(self)
            top.grab_set()
            top.bind("<Escape>", lambda _event: top.destroy())
            top.geometry(f"+{self.winfo_rootx() + 120}+{self.winfo_rooty() + 50}")
            top.title("Duplicate Logs To...")
            developer_credit_label(top, self._popup_font(9)).pack(
                side="bottom", anchor="e", padx=10, pady=(0, 6))

            today_obj = datetime.datetime.now().date()
            try:
                curr_date_obj = datetime.datetime.strptime(self.date_var.get(), "%d%b%Y").date()
                if curr_date_obj < today_obj: curr_date_obj = today_obj
            except ValueError:
                curr_date_obj = today_obj

            cal = calendar_class(top, **self._calendar_options(), selectmode='day', firstweekday='sunday', mindate=today_obj, 
                           todaybackground='#0f3460', todayforeground='#ffffff',
                           showothermonthdays=False,
                           year=curr_date_obj.year, month=curr_date_obj.month, day=curr_date_obj.day)
            cal.pack(padx=10, pady=10)
            highlight_calendar_dates(cal, mode="duplicate")
            ttk.Label(top, text="Highlighted dates already contain meals; copying asks before overwriting.", style="Nutrition.Muted.TLabel", wraplength=320,
                      font=self._popup_font(10)).pack(padx=10, pady=(0, 6))

            btn_confirm = ttk.Button(top, text="📋 Duplicate Here", bootstyle="info")

            def validate_selection(event=None):
                try:
                    target_date_obj = cal.selection_get()
                    target_date = target_date_obj.strftime("%d%b%Y")
                    curr_date = self.date_var.get()

                    is_valid = True
                    if target_date == curr_date:
                        is_valid = False

                    if is_valid:
                        btn_confirm.configure(state="normal")
                    else:
                        btn_confirm.configure(state="disabled")
                except Exception:
                    pass

            cal.bind("<<CalendarSelected>>", validate_selection)

            def confirm_duplicate():
                target_date_obj = cal.selection_get()
                target_date = target_date_obj.strftime("%d%b%Y")
                curr_date = self.date_var.get()

                if target_date == curr_date:
                    messagebox.showinfo("Info", "Cannot duplicate to the same date.")
                    return

                if target_date_obj < datetime.datetime.now().date():
                    messagebox.showerror("Error", "Cannot duplicate logs to a past date. Historical data is locked.")
                    return

                if self.save_temp_data_silent() is False:
                    return
                target_logs = self.all_temp_logs.get((target_date, curr_prof), {})
                if any(target_logs.values()) and not messagebox.askyesno(
                        "Overwrite Logs", f"Logs already exist for {target_date}.\n\nAre you sure you want to overwrite them?"):
                    return
                if not self.duplicate_logs_to(target_date, curr_prof):
                    return

                top.destroy()
                messagebox.showinfo("Success", f"Logs successfully duplicated to {target_date}.")

            btn_confirm.configure(command=confirm_duplicate)
            validate_selection()
            btn_confirm.pack(pady=(0,10))

        def open_switch_calendar():
            curr_prof = self.prof_name.get()
            if not curr_prof:
                messagebox.showwarning("Missing Profile", "Please select a profile first.")
                return

            top = tb.Toplevel(self)
            top.transient(self)
            top.grab_set()
            top.bind("<Escape>", lambda _event: top.destroy())
            top.geometry(f"+{self.winfo_rootx() + 120}+{self.winfo_rooty() + 50}")
            top.title("Switch Logs With...")
            developer_credit_label(top, self._popup_font(9)).pack(
                side="bottom", anchor="e", padx=10, pady=(0, 6))

            try:
                curr_date_obj = datetime.datetime.strptime(self.date_var.get(), "%d%b%Y").date()
            except ValueError:
                curr_date_obj = datetime.datetime.now().date()

            cal = calendar_class(top, **self._calendar_options(), selectmode='day', firstweekday='sunday', 
                           todaybackground='#0f3460', todayforeground='#ffffff',
                           showothermonthdays=False,
                           year=curr_date_obj.year, month=curr_date_obj.month, day=curr_date_obj.day)
            cal.pack(padx=10, pady=10)
            highlight_calendar_dates(cal, mode="switch")
            ttk.Label(top, text="Highlighted dates contain meals available for switching.", style="Nutrition.Muted.TLabel", wraplength=320,
                      font=self._popup_font(10)).pack(padx=10, pady=(0, 6))

            btn_confirm = ttk.Button(top, text="🔄 Switch Here", bootstyle="info")

            def validate_selection(event=None):
                try:
                    target_date_obj = cal.selection_get()
                    target_date = target_date_obj.strftime("%d%b%Y")
                    curr_date = self.date_var.get()

                    is_valid = True
                    if target_date == curr_date:
                        is_valid = False
                    else:
                        target_logs = self.all_temp_logs.get((target_date, curr_prof), {})
                        if not any(len(items) > 0 for items in target_logs.values()):
                            is_valid = False

                    if is_valid:
                        btn_confirm.configure(state="normal")
                    else:
                        btn_confirm.configure(state="disabled")
                except Exception:
                    pass

            cal.bind("<<CalendarSelected>>", validate_selection)

            def confirm_switch():
                target_date_obj = cal.selection_get()
                target_date = target_date_obj.strftime("%d%b%Y")
                curr_date = self.date_var.get()

                if target_date == curr_date:
                    messagebox.showinfo("Info", "Cannot switch a date with itself.")
                    return

                if not messagebox.askyesno("Confirm Switch", f"Are you sure you want to switch logs between {curr_date} and {target_date}?"):
                    return

                if not self.switch_logs_with(target_date, curr_prof):
                    return

                top.destroy()
                messagebox.showinfo("Success", f"Logs successfully switched between {curr_date} and {target_date}.")

            btn_confirm.configure(command=confirm_switch)
            validate_selection()
            btn_confirm.pack(pady=(0,10))

        ttk.Button(self.context_date, text="Select Date", command=open_calendar,
                   style="Nutrition.Compact.TButton").pack(side="left", padx=3)
        self.log_actions_menu.add_command(label="Duplicate Logs…", command=open_duplicate_calendar)
        self.log_actions_menu.add_command(label="Switch Logs…", command=open_switch_calendar)
        self.log_actions_menu.add_separator()
    self.log_actions_menu.add_command(label="Clear Logs…", command=self.clear_data)
    self.btn_edit_logs = ttk.Button(frame, text="Edit", command=self.enable_backdated_log_editing,
                                   style="Nutrition.Edit.warning.Outline.TButton", state="disabled")
    self.btn_edit_logs.pack(side="left", padx=8, before=self.context_state_label)
    HoverHelp(self.btn_edit_logs, "Unlock meal editing for the selected past date")

