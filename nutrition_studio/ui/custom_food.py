"""A modal editor for nutrition that belongs to one meal entry only."""
import tkinter as tk
import ttkbootstrap as ttk

from nutrition_studio.domain.custom_food import custom_food_record, is_custom_food
from nutrition_studio.domain.metrics import NUTRIENTS
from nutrition_studio.ui.widgets import dialog_size


class CustomFoodDialog(ttk.Toplevel):
    def __init__(self, app, meal, row):
        super().__init__(app)
        self.app, self.meal, self.row = app, meal, row
        self.context = (app.date_var.get(), app.prof_name.get())
        snapshot = row.get("_snapshot") or {}
        editing = is_custom_food(snapshot)
        self.entry_id = snapshot.get("entry_id") if editing else None
        self.title("Edit one-off food/drink" if editing else "One-off food/drink")
        self.transient(app)
        self.grab_set()
        self.bind("<Escape>", lambda _event: self.destroy())
        font = app._popup_font(10)
        pad = round(12 * app._zoom_percent / 100)
        body = ttk.Frame(self, padding=pad)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text=f"{meal} · {app.prof_name.get()}", font=app._popup_font(11, "bold"),
                  style="Nutrition.Heading.TLabel").grid(row=0, column=0, columnspan=3, sticky="w")
        ttk.Label(body, text="Enter nutrition totals for this amount, not per 100 g/ml.\n"
                            "This entry is saved in the journal only.", font=font,
                  style="Nutrition.Muted.TLabel").grid(row=1, column=0, columnspan=3,
                                                        sticky="w", pady=(4, pad))
        self.values, self.controls = {}, {}
        fields = [("name", "Food or drink", row["food"].get() or "Custom food/drink", 2, 0, 3),
                  ("amount", "Amount", row["amount"].get(), 3, 0, 1),
                  ("unit", "Unit", snapshot.get("unit", "g"), 3, 1, 1),
                  ("cals", "Calories (kcal)", snapshot.get("cals", "") if editing else "", 3, 2, 1)]
        fields += [(nutrient.key, nutrient.table_heading,
                    snapshot.get(nutrient.key, "0") if editing else "0", 4 + i // 3, i % 3, 1)
                   for i, nutrient in enumerate(NUTRIENTS[1:])]
        for key, label, initial, grid_row, column, span in fields:
            frame = ttk.Frame(body)
            frame.grid(row=grid_row, column=column, columnspan=span, sticky="ew", pady=(0, pad),
                       padx=(0, pad if column + span < 3 else 0))
            ttk.Label(frame, text=label, font=font, style="Nutrition.Muted.TLabel").pack(anchor="w")
            variable = tk.StringVar(self, value=str(initial))
            self.values[key] = variable
            if key == "unit":
                control = ttk.Combobox(frame, textvariable=variable, values=("g", "ml"),
                                       state="readonly", width=8, font=font)
                for event in ("<MouseWheel>", "<Button-4>", "<Button-5>", "<TouchpadScroll>"):
                    try:
                        control.bind(event, lambda _event: "break")
                    except tk.TclError:  # TouchpadScroll is unavailable on Tk 8.
                        pass
            else:
                control = ttk.Entry(frame, textvariable=variable, width=42 if key == "name" else 12,
                                    font=font)
                control.bind("<Return>", self._confirm_event)
            control.pack(fill="x")
            self.controls[key] = control
        for column in range(3):
            body.grid_columnconfigure(column, weight=1)
        self.error = tk.StringVar(self)
        ttk.Label(body, textvariable=self.error, style="Nutrition.Warning.TLabel", font=font,
                  wraplength=round(470 * app._zoom_percent / 100)).grid(
                      row=6, column=0, columnspan=3, sticky="ew", pady=(0, pad))
        buttons = ttk.Frame(body)
        buttons.grid(row=7, column=0, columnspan=3, sticky="ew")
        ttk.Button(buttons, text="Cancel", command=self.destroy,
                   style="Nutrition.Action.TButton").pack(side="left")
        self.save_button = ttk.Button(buttons, text="Save entry", command=self.confirm,
                                      style="Nutrition.Action.TButton")
        self.save_button.pack(side="right")
        self.save_button.bind("<Return>", self._confirm_event)
        self.update_idletasks()
        self.geometry(dialog_size(self.winfo_reqwidth(), self.winfo_reqheight(),
                                  self.winfo_screenwidth(), self.winfo_screenheight()))
        self.controls["name"].focus_set()

    def _confirm_event(self, _event):
        self.confirm()
        return "break"

    def confirm(self):
        try:
            record = custom_food_record(self.values["name"].get(), self.values["amount"].get(),
                self.values["unit"].get(), {nutrient.key: self.values[nutrient.key].get()
                                          for nutrient in NUTRIENTS}, entry_id=self.entry_id)
            self.entry_id = record["snapshot"]["entry_id"]
            saved = self.app._commit_custom_food(self.meal, self.row, record, self.context)
        except ValueError as exc:
            self.error.set(str(exc))
            return False
        if not saved:
            self.error.set("Could not save. Any applied entry is retained in the journal. "
                           "Check the profile or save error, then retry.")
            return False
        self.destroy()
        self.app.row_data[self.meal][-1]["_widgets"][0].focus_set()
        return True
