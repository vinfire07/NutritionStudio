"""Responsive client-profile controls, bindings, and field groups."""
import tkinter as tk
import ttkbootstrap as ttk
from nutrition_studio.ui.widgets import ProfileChoiceDropdown, HoverHelp
from nutrition_studio.ui.appearance import (UI_PAGE_PAD, UI_CARD_PAD, UI_SPACE_XS, UI_SPACE_SM, UI_SECTION_GAP, UI_FONT)

def build_profile_controls(self):
    """Compact, responsive profile editor with content-sized fields.

    Widths are preferred pixels at 100% zoom (not arbitrary full-width
    columns). Widgets retain their existing variables, selection events,
    historical locks, and validation; only the presentation changes.
    """
    self.profile_section = ttk.Labelframe(
        self.content, text="01   CLIENT PROFILE",
        style="Nutrition.Section.TLabelframe",
    )
    self.profile_section.pack(fill="x", padx=UI_PAGE_PAD, pady=(0, UI_SECTION_GAP))
    self.profile_body = ttk.Frame(self.profile_section)
    self.profile_body.pack(fill="x", padx=UI_CARD_PAD, pady=UI_SPACE_SM)
    body = self.profile_body
    self._profile_error_fields = {}

    self.prof_gender = tk.StringVar()
    self.prof_age = tk.StringVar()
    self.prof_height = tk.StringVar()
    self.prof_weight = tk.StringVar()
    self.prof_activity = tk.StringVar()
    self.prof_goal = tk.StringVar()
    self.prof_adjustment = tk.StringVar(value="0")  # Legacy workbook field only.
    self.prof_unlogged = tk.StringVar(value="0")
    self.prof_bf = tk.StringVar(value="")
    self.prof_target_bf = tk.StringVar(value="")
    self.disp_bmi = tk.StringVar(value="")
    self.profile_input_widgets = []
    self._profile_grid_groups = {}
    self._profile_grid_columns = {}
    self._profile_layout_job = None

    activity_options = [
        "Sedentary (office job)",
        "Light Exercise (1-2 days/week)",
        "Moderate Exercise (3-5 days/week)",
        "Heavy Exercise (6-7 days/week)",
        "Athlete (2x per day)",
    ]

    def commit_and_blur(event=None):
        self.update_profile()
        self.focus_set()

    def add_field(parent, title, variable=None, choices=None, validator=None,
                  preferred_width=130, read_only=False, help_text=None):
        """Consistent top-aligned font, field height, and preferred width."""
        field = ttk.Frame(parent)
        field._nutrition_preferred_width = preferred_width
        # This one-pixel spacer sets a minimum *per field*, not per grid
        # column. A wrapped short field stays short even when a wider
        # field shares its column on another row.
        field._nutrition_width_spacer = ttk.Frame(
            field, width=preferred_width, height=1)
        field._nutrition_width_spacer.pack(side="bottom")
        caption = ttk.Frame(field)
        caption.pack(fill="x", pady=(0, UI_SPACE_XS))
        ttk.Label(caption, text=title, style="Nutrition.Muted.TLabel",
                  font=(UI_FONT, 10)).pack(side="left")
        if help_text:
            hint = ttk.Label(caption, text="  ⓘ", style="Nutrition.Info.TLabel")
            hint.pack(side="left")
            HoverHelp(hint, help_text)
        if read_only:
            control = ttk.Label(field, textvariable=variable,
                                style="Nutrition.Muted.TLabel",
                                font=(UI_FONT, 11, "bold"))
            control.pack(anchor="w", fill="x", pady=(3, 0))
            return field, control
        if choices is not None:
            # The custom selector is a label + popup, not an editable Entry.
            # A minimal internal text width lets the parent grid determine
            # the pixel width, just like it does for a normal text field.
            control = ProfileChoiceDropdown(
                field, textvariable=variable, values=choices, width=1)
            control.bind("<<ComboboxSelected>>", lambda e: commit_and_blur())
        else:
            control = ttk.Entry(field, textvariable=variable, width=1,
                                validate="key", validatecommand=validator,
                                style="Nutrition.Profile.TEntry",
                                font=(UI_FONT, 11))
            control.bind("<Return>", commit_and_blur)
            control.bind("<Tab>", self.update_profile)
            control.bind("<FocusOut>", self.update_profile)
        self.profile_input_widgets.append((control, "normal"))
        control.pack(anchor="w", fill="x")
        control.bind("<FocusIn>", lambda event: self._ensure_profile_visible(event.widget), add="+")
        error_text = tk.StringVar(value="")
        error_label = ttk.Label(field, textvariable=error_text, style="Nutrition.Warning.TLabel",
                                 font=(UI_FONT, 10), wraplength=preferred_width)
        self._profile_error_fields[title] = (control, error_text, error_label)
        variable.trace_add("write", self._mark_unsaved)
        return field, control

    def add_group(key, caption, specs, maximum_columns):
        heading = ttk.Label(body, text=caption, style="Nutrition.Heading.TLabel",
                            font=(UI_FONT, 10, "bold"))
        heading.pack(anchor="w", pady=(UI_SPACE_SM, UI_SPACE_SM))
        container = ttk.Frame(body)
        container.pack(fill="x", pady=(0, UI_SPACE_SM))
        fields = []
        for spec in specs:
            field, control = add_field(container, **spec)
            fields.append(field)
            if spec["title"] == "BMI":
                self.bmi_label = control
            if spec["title"] == "Age":
                self.age_label = control
            if spec["title"] == "Gender":
                self.gender_label = control
            if spec["title"] == "Name":
                self.profile_cb = control
        self._profile_grid_groups[key] = (container, fields, maximum_columns)
        return heading, container

    add_group("personal", "PERSONAL INFORMATION", [
        dict(title="Age", variable=self.prof_age,
             read_only=True, preferred_width=90,
             help_text="Calculated from Birth date in Database Management > Profiles for the selected log date. Existing historical logs retain their recorded age."),
        dict(title="Gender", variable=self.prof_gender,
             read_only=True, preferred_width=150,
             help_text="Change Gender in Database Management > Profiles."),
    ], maximum_columns=3)

    # Profile switching saves the previous date/profile context first.
    def on_profile_selected(event):
        event.widget.selection_clear()
        self.switch_context(self.date_var.get(), self.prof_name.get())
        self.profile_cb.focus_set()

    self.profile_cb.unbind("<<ComboboxSelected>>")
    self.profile_cb.bind("<<ComboboxSelected>>", on_profile_selected)
    # A historical log locks editing, but profile selection stays available.
    self.profile_input_widgets = [
        (widget, state) for widget, state in self.profile_input_widgets
        if widget is not self.profile_cb
    ]

    ttk.Separator(body, orient="horizontal").pack(
        fill="x", pady=(UI_SPACE_XS, UI_SPACE_SM))
    add_group("measurements", "BODY MEASUREMENTS", [
        dict(title="Height (cm)", variable=self.prof_height,
             validator=self.vcmd_float, preferred_width=130),
        dict(title="Weight (lbs)", variable=self.prof_weight,
             validator=self.vcmd_float, preferred_width=130),
        dict(title="Body Fat (%)", variable=self.prof_bf,
             validator=self.vcmd_float, preferred_width=130),
        dict(title="BMI", variable=self.disp_bmi,
             preferred_width=130, read_only=True),
    ], maximum_columns=4)
    self.prof_weight.trace_add("write", self._on_weight_changed)

    ttk.Separator(body, orient="horizontal").pack(
        fill="x", pady=(UI_SPACE_XS, UI_SPACE_SM))
    add_group("nutrition", "NUTRITION SETTINGS", [
        dict(title="Activity Level", variable=self.prof_activity,
             choices=activity_options, preferred_width=350),
        dict(title="Goal", variable=self.prof_goal,
             choices=["Lose Weight", "Maintain Weight", "Gain Weight"],
             preferred_width=180),
        dict(title="Target Body Fat (%)", variable=self.prof_target_bf,
             validator=self.vcmd_float, preferred_width=180,
             help_text="Optional body-fat goal, e.g. 13 for 13%. Estimates assume lean mass is preserved; this does not change calorie or macro targets."),
        dict(title="Est. Unlogged Calories (kcal)",
             variable=self.prof_unlogged, validator=self.vcmd_float,
             preferred_width=250,
             help_text=("Optional allowance for unlogged sauces, oils, "
                        "and condiments. Adds to estimated intake only, "
                        "not to the calorie reference. Older Adjustment "
                        "values are not converted.")),
    ], maximum_columns=4)

    self._body_fat_goal_values = {key: tk.StringVar(value="--") for key in ("weight", "loss", "days", "date")}
    heading, estimates = add_group("body_fat_goal", "BODY FAT GOAL ESTIMATE", [
        dict(title="Target weight", variable=self._body_fat_goal_values["weight"], read_only=True, preferred_width=230),
        dict(title="Fat loss needed", variable=self._body_fat_goal_values["loss"], read_only=True, preferred_width=170),
        dict(title="Days remaining", variable=self._body_fat_goal_values["days"], read_only=True, preferred_width=150),
        dict(title="Estimated goal date", variable=self._body_fat_goal_values["date"], read_only=True, preferred_width=230),
    ], maximum_columns=4)
    self._body_fat_goal_notice = tk.StringVar()
    notice = ttk.Label(body, textvariable=self._body_fat_goal_notice, style="Nutrition.Muted.TLabel",
                       font=(UI_FONT, 9), wraplength=800)
    notice.bind("<Configure>", lambda event: notice.configure(wraplength=max(160, event.width - 2)))
    self._body_fat_goal_panels = (heading, estimates, notice)
    for panel in self._body_fat_goal_panels:
        panel.pack_forget()
    for variable in (self.prof_weight, self.prof_height, self.prof_age, self.prof_gender,
                     self.prof_activity, self.prof_goal, self.prof_bf, self.prof_target_bf):
        variable.trace_add("write", self._refresh_body_fat_goal)

    # Resize and zoom change the placement, not the widgets or their values.
    self.profile_section.bind("<Configure>", self._schedule_profile_layout, add="+")
    self._layout_profile_groups()

