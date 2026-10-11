"""
Nutrition Tracker v2

Backward-compatible improvements over the original app:
- atomic Excel saves
- historical meal macro snapshots preserved during restoration and copying
- log saves preserve custom worksheet content and detect external workbook edits
- full-precision meal totals and explicit weight-measurement provenance
- safer report rendering and placeholder validation
- profile/food rename migration and duplicate protection
- adult-only BMI/calorie target guard for under-18 and incomplete profiles
- validated energy/macro targets, and consistent UI/report reference statuses
- separate estimated unlogged energy from meal logs and nutrition targets
"""

import tkinter as tk
from tkinter import font as tkfont
from tkinter import messagebox
import re
import datetime
import webbrowser
import logging
import math
import weakref
import json
from copy import deepcopy

# ttkbootstrap-compatible widgets are imported below. For titled panels, use
# ttk.Labelframe (lowercase f): ttk.LabelFrame may resolve to the classic
# tkinter.LabelFrame on some setups, which rejects the bootstyle option.
try:
    import ttkbootstrap as ttk
    import ttkbootstrap as tb
except ImportError:
    raise ImportError("The modernized UI requires ttkbootstrap. Please run: pip install ttkbootstrap")


# The launch module keeps these imports available for existing tools.
# Implementations live in the modules documented in ARCHITECTURE.md.
from nutrition_calculations import (
    MACROS,
    MEALS,
    nonnegative_number,
    macro_reference_status,
    meal_nutrients,
    LBS_TO_KG_RATIO,
    PROTEIN_G_PER_KG,
    FAT_CALORIE_SHARE,
    FIBER_G_PER_1000_MAINTENANCE_KCAL,
    ACTIVITY_MULTIPLIERS,
    adult_bmi_category,
    estimate_adult_energy,
    compute_adult_nutrition_targets,
    estimate_total_intake,
    calculation_breakdown_sections,
    summarize_recorded_weight,
    reconcile_report_energy,
)
from nutrition_settings import (
    APP_DIR,
    WORKBOOK_PATH,
    DEVELOPER_CREDIT,
    _client_export_directory,
    client_report_directory,
    client_snapshot_directory,
    user_ui_settings_path,
    atomic_save_ui_settings,
)
from nutrition_guide import (
    USER_GUIDE_SECTIONS,
)
from nutrition_appearance import (
    install_combobox_theme_switch_compatibility,
    install_combobox_element_recreation_compatibility,
    UI_FONT,
    developer_credit_label,
    UI_PAGE_PAD,
    UI_CARD_PAD,
    UI_SPACE_XS,
    UI_SPACE_SM,
    UI_SPACE_MD,
    UI_SPACE_LG,
    UI_SECTION_GAP,
    UI_NUTRIENT_ROW_PAD,
    UI_MEAL_ROW_PAD,
    UI_BUTTON_PADDING,
    UI_THEME_LIGHT,
    UI_THEME_DARK,
    UI_ZOOM_LEVELS,
    NAVIGATION_ICON_PNG,
    ACTION_ICON_PNG,
    nutrition_palette,
    configure_nutrition_contrast,
    nutrition_label_style,
)
from nutrition_widgets import (
    responsive_columns,
    popup_geometry,
    dialog_size,
    restored_window_size,
    ProfileChoiceDropdown,
    HoverHelp,
    ScrollableFrame,
    HorizontalTableFrame,
)
from nutrition_database_ui import (
    DatabaseEditorWindow,
)
from nutrition_workbook import (
    LOG_HEADERS,
    workbook_revision,
    atomic_save_workbook,
    format_log_cell,
    read_workbook, parse_food_rows, parse_profile_rows, serialize_log_records,
    log_record_key, write_logs_sheet, write_profile_updates, save_workbook_data, decode_log_rows,
)
from nutrition_report import (
    REPORT_TEMPLATE,
    render_calculation_breakdown_html,
    ReportData, render_html_report, InvalidReportEnergy,
)

install_combobox_theme_switch_compatibility()


install_combobox_element_recreation_compatibility()

try:
    from tkcalendar import Calendar
    HAS_TKCALENDAR = True
except ImportError:
    HAS_TKCALENDAR = False

def journal_mode(date_string, profile, unlocked_context, today=None):
    selected = datetime.datetime.strptime(date_string, "%d%b%Y").date()
    today = today or datetime.date.today()
    if selected > today:
        return "Future planning", "info"
    if selected < today:
        return ("Historical — editing", "warning") if unlocked_context == (date_string, profile) else ("Historical — locked", "info")
    return "Today", "success"


LOGGER = logging.getLogger(__name__)


# ==========================================
# WINDOW CLASSES
# ==========================================


class NutritionTrackerApp(tb.Window):
    def __init__(self):
        super().__init__(themename=UI_THEME_LIGHT)
        self.title("Nutrition Studio • Food & Fitness Journal")
        self._dark_mode = False
        # Restore workbook UI preferences once at startup, not each time the
        # food database is refreshed by the database editor.
        self._ui_preferences_restored = False
        self._ui_preferences_loading = True
        self._ui_settings_path = user_ui_settings_path()
        self._ui_preferences_save_job = None
        self._last_ui_window_size = None
        self._zoom_percent = 100
        self._zoom_display = tk.StringVar(value="100%")
        self._zoom_fonts = {}
        self._database_editors = weakref.WeakSet()
        configure_nutrition_contrast(self._dark_mode)
        self._configure_typography()
        
        self.protocol("WM_DELETE_WINDOW", self.on_closing)
        window_width = min(1440, max(1, self.winfo_screenwidth() - 90))
        window_height = min(900, max(1, self.winfo_screenheight() - 90))
        self.geometry(f"{window_width}x{window_height}")
        self._minimum_window_size = (min(940, window_width), min(600, window_height))
        self.minsize(*self._minimum_window_size)
        
        self._is_loading = False
        self.autocomplete_win = None
        self.autocomplete_lb = None
        
        self.food_db = {}
        self.profiles_db = {}
        self.all_temp_logs = {} 
        self.daily_profiles = {}
        self._database_load_failed = False
        self._has_unsaved_changes = False
        self._workbook_revision = None
        self._pending_profile_updates = {}
        self._last_saved_state = None
        self._current_weight_recorded = False
        self._weight_edited = False
        self._autocomplete_search_job = None
        self._save_status_text = tk.StringVar(value="Ready")
        self._context_state_text = tk.StringVar(value="Today")
        self._date_display = tk.StringVar()
        self._save_error = False
        self.meal_containers = {}
        self.meal_sections = {}
        self.meal_table_frames = {}
        # A past date is editable only while this exact (date, profile) context is unlocked.
        # Changing date/profile clears the unlock so historical logs are locked again.
        self._backdated_edit_context = None
        
        self.cals_lower = 0
        self.cals_upper = 0
        self.base_tdee = 0
        self.fat_lower_limit = 0
        self.fat_upper_limit = 0
        self.calculation_notice = ""
        self.bmr_formula_name = ""
        self.bmr_formula_math = ""
        
        self.ui_consumed_lbls = {}
        self.ui_slash_lbls = {}
        self.ui_target_lbls = {}
        self.ui_progress_bars = {}
        self.ui_gt_lbls = {}
        
        self.row_data = {m: [] for m in MEALS}
        self.row_counters = {m: 1 for m in MEALS} 
        self._meal_drag = None
        self._meal_drag_scroll_job = None
        
        self.subtotals = {m: {k: tk.StringVar(value="0.0") for k in MACROS} for m in MEALS}
        self.grand_totals = {k: tk.StringVar(value="0.0") for k in MACROS}
        self._logged_totals = {key: 0.0 for key in MACROS}
        self._meal_totals = {meal: dict(self._logged_totals) for meal in MEALS}
        self.target_macros = {k: 0.0 for k in MACROS}
        
        self.disp_consumed = {k: tk.StringVar(value="0" if k == "cals" else "0.0") for k in MACROS}
        self.disp_target = {k: tk.StringVar(value="--") for k in MACROS}
        self.prog_macros = {k: tk.DoubleVar(value=0.0) for k in MACROS}
        self.disp_pct = {k: tk.StringVar(value="--%") for k in MACROS}
        self.disp_status = {k: tk.StringVar(value="") for k in MACROS}

        # Keep nutrition references and the footer stationary while the journal
        # scrolls. The complete profile form lives in the collapsible journal panel.
        self.footer = ttk.Frame(self)
        self.footer.pack(side="bottom", fill="x")
        self.dashboard = ttk.Frame(self)
        self.dashboard.pack(side="top", fill="x")
        self.journal_pane = ttk.Frame(self)
        self.journal_pane.pack(side="top", fill="both", expand=True)
        self.main_frame = ScrollableFrame(self.journal_pane)
        self.main_frame.pack(fill="both", expand=True)
        # Build functions use self.content as the parent.  build_ui() switches
        # that parent after completing the fixed dashboard.
        self.content = self.dashboard
        self._profile_expanded = False
        self._profile_toggle_text = tk.StringVar(value="▸ Profile details")

        self.vcmd_int = (self.register(lambda v: v == "" or v.isdigit()), '%P')
        self.vcmd_float = (self.register(lambda v: v == "" or (v.replace('.', '', 1).isdigit())), '%P')
        self.vcmd_signed_float = (self.register(
            lambda v: v in ("", "-", ".", "-.") or bool(re.fullmatch(r"-?\d*(?:\.\d*)?", v))
        ), '%P')
        
        today_str = datetime.datetime.now().strftime("%d%b%Y")
        self.date_var = tk.StringVar(value=today_str)
        self.prof_name = tk.StringVar()

        self.build_ui()
        # Independent JSON preferences take precedence over legacy Excel META.
        # If no JSON exists, load_database() may still restore the old META row.
        self._restore_ui_preferences_from_file()
        self.load_database()
        self._ui_preferences_loading = False
        self.bind("<Configure>", self._schedule_ui_preferences_save, add="+")
        self.bind("<Configure>", self._refresh_banner_compactness, add="+")
        self.bind("<Configure>", self._layout_fixed_regions, add="+")
        # Capture a stable, mapped window size after Tk finishes initial layout.
        self._initial_ui_preferences_job = self.after(1000, self._schedule_ui_preferences_save)

    def _get_ui_window_size(self):
        """Track the usable main-window size, not a short-lived minimized size."""
        try:
            if self.state() in ("iconic", "withdrawn"):
                return self._last_ui_window_size
            width, height = self.winfo_width(), self.winfo_height()
            if width >= self._minimum_window_size[0] and height >= self._minimum_window_size[1]:
                self._last_ui_window_size = f"{width}x{height}"
        except tk.TclError:
            pass
        return self._last_ui_window_size

    def _restore_ui_preferences_from_file(self):
        """Load settings before the workbook; older Excel META remains fallback."""
        try:
            if not self._ui_settings_path.is_file():
                return
            with self._ui_settings_path.open("r", encoding="utf-8") as fh:
                settings = json.load(fh)
            if not isinstance(settings, dict):
                raise ValueError("UI settings JSON is not an object")
            saved_size = restored_window_size(
                settings.get("window_size"),
                self.winfo_screenwidth(), self.winfo_screenheight(),
            )
            if saved_size:
                self.geometry(saved_size)
                self._last_ui_window_size = saved_size
            appearance = str(settings.get("appearance", "")).lower()
            if appearance in ("light", "dark") and (appearance == "dark") != self._dark_mode:
                self.toggle_appearance()
            # Older preferences do not contain zoom_percent: default to 100%.
            try:
                requested_zoom = int(settings.get("zoom_percent", 100))
            except (ValueError, TypeError, OverflowError):
                requested_zoom = 100
            if requested_zoom in UI_ZOOM_LEVELS:
                self.set_ui_zoom(requested_zoom, save=False)
            # If this is a valid settings file, do not undo it from an Excel
            # load triggered by updating or managing the food database.
            self._ui_preferences_restored = bool(saved_size or appearance in ("light", "dark")
                                                 or requested_zoom in UI_ZOOM_LEVELS)
            LOGGER.info("Restored UI preferences from %s: %s", self._ui_settings_path, settings)
        except (OSError, ValueError, json.JSONDecodeError, tk.TclError) as exc:
            LOGGER.warning("Unable to load UI preferences from %s: %s", self._ui_settings_path, exc)

    def _schedule_ui_preferences_save(self, event=None):
        """Debounce MacBook trackpad/WindowServer resize events; never rewrite XLSX."""
        if event is not None and getattr(event, "widget", None) is not self:
            return
        if self._ui_preferences_loading:
            return
        self._get_ui_window_size()
        if self._ui_preferences_save_job is not None:
            try:
                self.after_cancel(self._ui_preferences_save_job)
            except tk.TclError:
                pass
        self._ui_preferences_save_job = self.after(650, self._save_ui_preferences)

    def _save_ui_preferences(self, show_error=False):
        """Persist window dimensions and appearance even if Excel is unavailable."""
        self._ui_preferences_save_job = None
        size = self._get_ui_window_size()
        if not size:
            # Tk can briefly report 1x1 before the main window maps.
            if not show_error:
                return False
            messagebox.showwarning("Settings", "Window size is not yet available to save.")
            return False
        settings = {
            "version": 1,
            "window_size": size,
            "appearance": "dark" if self._dark_mode else "light",
            "zoom_percent": self._zoom_percent,
        }
        try:
            atomic_save_ui_settings(self._ui_settings_path, settings)
            LOGGER.info("Saved UI preferences to %s: %s", self._ui_settings_path, settings)
            return True
        except OSError as exc:
            LOGGER.exception("Unable to save UI preferences to %s", self._ui_settings_path)
            if show_error:
                messagebox.showwarning("Settings Save Error", f"Could not save appearance/window size:\n{exc}\n\nFile: {self._ui_settings_path}")
            return False

    def zoom_in(self):
        """Increase on-screen UI density/legibility without touching nutrition data."""
        index = UI_ZOOM_LEVELS.index(self._zoom_percent)
        self.set_ui_zoom(UI_ZOOM_LEVELS[min(index + 1, len(UI_ZOOM_LEVELS) - 1)])

    def zoom_out(self):
        index = UI_ZOOM_LEVELS.index(self._zoom_percent)
        self.set_ui_zoom(UI_ZOOM_LEVELS[max(0, index - 1)])

    @staticmethod
    def _zoom_padding(padding, factor):
        """Scale Tk geometry padding (a pixel value or a Tcl 2-item list)."""
        if padding is None or padding == "":
            return None
        if isinstance(padding, (int, float)):
            return max(0, round(float(padding) * factor))
        if isinstance(padding, (list, tuple)):
            items = list(padding)
        else:
            items = str(padding).split()
        try:
            values = [max(0, round(float(item) * factor)) for item in items]
        except (ValueError, TypeError):
            return None
        if len(values) == 1:
            return values[0]
        return tuple(values) if values else None

    def _zoom_widget(self, widget):
        """Remember original font/geometry once; never repeatedly zoom a zoomed value."""
        if not widget.winfo_exists():
            return
        scale = self._zoom_percent / 100.0
        if not hasattr(widget, "_nutrition_zoom_base_font"):
            base_font = None
            try:
                specification = widget.cget("font")
                # Named fonts already update through _configure_zoom_named_fonts.
                if specification and str(specification) not in self._zoom_named_font_sizes:
                    font_obj = tkfont.Font(root=self, font=specification)
                    details = font_obj.actual()
                    if details["size"] > 0:
                        base_font = details
            except (tk.TclError, AttributeError, TypeError):
                pass
            widget._nutrition_zoom_base_font = base_font
        details = widget._nutrition_zoom_base_font
        if details is not None:
            new_size = max(7, round(details["size"] * scale))
            font_key = (details["family"], new_size, details["weight"],
                        details["slant"], details["underline"], details["overstrike"])
            if font_key not in self._zoom_fonts:
                self._zoom_fonts[font_key] = tkfont.Font(
                    root=self, family=details["family"], size=new_size,
                    weight=details["weight"], slant=details["slant"],
                    underline=details["underline"], overstrike=details["overstrike"],
                )
            try:
                widget.configure(font=self._zoom_fonts[font_key])
            except tk.TclError:
                pass
        if not hasattr(widget, "_nutrition_zoom_geometry") or widget._nutrition_zoom_geometry is None:
            geom = None
            try:
                manager = widget.winfo_manager()
                if manager == "pack":
                    info = widget.pack_info()
                elif manager == "grid":
                    info = widget.grid_info()
                else:
                    info = {}
                if manager in ("pack", "grid"):
                    geom = (manager, info.get("padx"), info.get("pady"))
            except tk.TclError:
                pass
            widget._nutrition_zoom_geometry = geom
        geom = widget._nutrition_zoom_geometry
        if geom:
            manager, padx, pady = geom
            options = {}
            for name, value in (("padx", padx), ("pady", pady)):
                converted = self._zoom_padding(value, scale)
                if converted is not None:
                    options[name] = converted
            if options:
                try:
                    if manager == "pack" and widget.winfo_manager() == "pack":
                        widget.pack_configure(**options)
                    elif manager == "grid" and widget.winfo_manager() == "grid":
                        widget.grid_configure(**options)
                except tk.TclError:
                    pass
        if isinstance(widget, ttk.Progressbar):
            if not hasattr(widget, "_nutrition_zoom_bar_length"):
                widget._nutrition_zoom_bar_length = int(float(widget.cget("length")))
            widget.configure(length=round(widget._nutrition_zoom_bar_length * scale))
        # Icon buttons use explicit padding, unlike most themed buttons.
        if isinstance(widget, ttk.Button):
            if not hasattr(widget, "_nutrition_zoom_button_padding"):
                try:
                    widget._nutrition_zoom_button_padding = widget.cget("padding")
                except tk.TclError:
                    widget._nutrition_zoom_button_padding = ""
            if widget._nutrition_zoom_button_padding:
                scaled_padding = self._zoom_padding(widget._nutrition_zoom_button_padding, scale)
                if scaled_padding is not None:
                    widget.configure(padding=scaled_padding)
        if widget is getattr(self, "nut_notice_label", None):
            self._layout_nutrition()

    def _zoom_widget_tree(self, root):
        stack = [root]
        while stack:
            widget = stack.pop()
            if widget.winfo_exists():
                self._zoom_widget(widget)
                stack.extend(widget.winfo_children())

    def _configure_zoom_named_fonts(self):
        for name, base in self._zoom_named_font_sizes.items():
            try:
                tkfont.nametofont(name).configure(size=max(7, round(base * self._zoom_percent / 100)))
            except tk.TclError:
                pass

    def _configure_zoom_styles(self):
        """Restore scaled headings/controls after zooming or changing themes."""
        zoom = self._zoom_percent / 100
        style = tb.Style()
        for name, base in (("Nutrition.Section.TLabelframe.Label", 11),
                           ("Nutrition.Metric.TLabelframe.Label", 10)):
            style.configure(name, font=(UI_FONT, max(7, round(base * zoom)), "bold"))
        for name, base in (("Nutrition.Profile.TEntry", 11),
                           ("Nutrition.Profile.TCombobox", 11),
                           ("Nutrition.SelectValue.TLabel", 11),
                           ("Nutrition.SelectDisabled.TLabel", 11)):
            style.configure(name, font=(UI_FONT, max(7, round(base * zoom))))
        for name in ("Nutrition.Action.TButton", "Nutrition.Compact.TButton", "Nutrition.Banner.TButton",
                     "Nutrition.Edit.warning.Outline.TButton", "Nutrition.Editing.warning.TButton"):
            style.configure(name, font=self._popup_font(11),
                            padding=self._zoom_padding(UI_BUTTON_PADDING, zoom))

    def set_ui_zoom(self, percent, save=True):
        """Zoom the pinned dashboard and journal in place without rebuilding meals."""
        if percent not in UI_ZOOM_LEVELS:
            raise ValueError(f"Zoom must be one of {UI_ZOOM_LEVELS}")
        self._zoom_percent = percent
        self._zoom_display.set(f"{percent}%")
        self._configure_zoom_named_fonts()
        self._configure_zoom_styles()
        for panel in (self.dashboard, self.journal_pane, self.footer):
            self._zoom_widget_tree(panel)
        scale = percent / 100
        for container in self.meal_containers.values():
            container.grid_columnconfigure(0, minsize=round(180 * scale))
            for col in range(1, 7):
                container.grid_columnconfigure(col, minsize=round(72 * scale))
            container.grid_columnconfigure(7, minsize=round(140 * scale))
        self.log_actions_menu.configure(font=self._popup_font())
        self._refresh_meal_action_icons()
        self._refresh_date_navigation_icons()
        self._refresh_banner_compactness()
        self._layout_fixed_regions()
        if hasattr(self, "_profile_grid_groups"):
            self._schedule_profile_layout()
        if hasattr(self, "main_frame"):
            self.main_frame.schedule_scroll_bindings()
        if save:
            self._schedule_ui_preferences_save()

    def _refresh_banner_compactness(self, event=None):
        """Prioritize zoom/appearance controls over the optional banner tagline."""
        if event is not None and getattr(event, "widget", None) is not self:
            return
        tagline = getattr(self, "brand_tagline", None)
        if tagline is None or not tagline.winfo_exists():
            return
        threshold = 1360 if self._zoom_percent >= 120 else 1170
        if self.winfo_width() < threshold:
            tagline.pack_forget()
        elif not tagline.winfo_manager():
            tagline.pack(side="left", padx=(17, 0))

    def _meal_action_icon(self, action):
        """Return cached, crisp PNG icon embedded inside this one .py file."""
        theme = "dark" if self._dark_mode else "light"
        key = (theme, action, self._zoom_percent)
        if not hasattr(self, "_meal_action_icon_cache"):
            self._meal_action_icon_cache = {}
        cache = self._meal_action_icon_cache
        if key not in cache:
            source_key = (theme, action, "original")
            if source_key not in cache:
                cache[source_key] = tk.PhotoImage(master=self, data=ACTION_ICON_PNG[theme][action])
            if self._zoom_percent == 100:
                cache[key] = cache[source_key]
            else:
                # Tk-native integer scaling; no extra image library required.
                cache[key] = cache[source_key].zoom(self._zoom_percent // 10).subsample(10)
        return cache[key]

    def _refresh_meal_action_icons(self):
        """On theme switches, recolor icon images without changing row state."""
        for meal_rows in self.row_data.values():
            for row in meal_rows:
                for action, button in row.get("_action_buttons", {}).items():
                    if action == "cancel":
                        continue
                    if button.winfo_exists():
                        drag_state = self._meal_drag
                        drag_rows = self.row_data.get(drag_state.get("meal"), []) if drag_state else []
                        destination = drag_state.get("destination") if drag_state else None
                        active_drop = (action == "drag" and isinstance(destination, int)
                                       and 0 <= destination < len(drag_rows) - 1
                                       and drag_rows[destination] is row)
                        icon = "drop" if active_drop else "add" if action == "save" else action
                        button.configure(image=self._meal_action_icon(icon))
                self._schedule_meal_row_layout(row["_button_frame"].master.master, row)

    def _configure_typography(self):
        """Readable type on macOS while leaving ttkbootstrap in charge of colors."""
        self._zoom_named_font_sizes = {name: 11 for name in (
            "TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont")}
        for named, size in self._zoom_named_font_sizes.items():
            try:
                face = tkfont.nametofont(named)
                face.configure(family=UI_FONT, size=size)
            except tk.TclError:
                pass

    def toggle_appearance(self):
        """Switch compatible ttkbootstrap themes without recreating app state."""
        new_dark = not self._dark_mode
        new_theme = UI_THEME_DARK if new_dark else UI_THEME_LIGHT
        try:
            tb.Style().theme_use(new_theme)
        except (tk.TclError, ValueError) as exc:
            messagebox.showwarning("Appearance", f"Cannot switch theme: {exc}")
            return
        self._dark_mode = new_dark
        if hasattr(self, "theme_button"):
            self.theme_button.configure(text="☀ Light" if new_dark else "☾ Dark")
        configure_nutrition_contrast(self._dark_mode)
        self._configure_zoom_styles()
        self._refresh_meal_action_icons()
        self._refresh_date_navigation_icons()
        for editor in tuple(self._database_editors):
            if editor.winfo_exists():
                editor.apply_contrast_theme()
        if hasattr(self, "main_frame"):
            self.main_frame.canvas.configure(background=tb.Style().colors.bg)
        for table in self.meal_table_frames.values():
            table.canvas.configure(background=tb.Style().colors.bg)
        if hasattr(self, "main_frame"):
            self.main_frame.schedule_scroll_bindings()
        # Reapply semantic nutrient colors after the palette is switched.
        if hasattr(self, "nut_bmr"):
            self.update_progress_display()
        self._schedule_ui_preferences_save()

    def build_brand_header(self):
        """Simple high-contrast top banner; no images or extra dependencies."""
        # A single compact banner row leaves room for the pinned target panel
        # and food journal on smaller MacBook displays.
        banner = ttk.Frame(self.content, bootstyle="primary")
        banner.pack(fill="x", padx=UI_PAGE_PAD, pady=(4, 4))
        brand = ttk.Frame(banner, bootstyle="primary")
        brand.pack(side="left", fill="x", expand=True, padx=(18, 8), pady=6)
        ttk.Label(brand, text="NUTRITION STUDIO", bootstyle="inverse-primary",
                  font=(UI_FONT, 16, "bold")).pack(side="left")
        self.brand_tagline = ttk.Label(
            brand, text="Food journal   •   Nutrition   •   History",
            bootstyle="inverse-primary", font=(UI_FONT, 9))
        self.brand_tagline.pack(side="left", padx=(17, 0))
        self.theme_button = ttk.Button(
            banner, text="☾ Dark", command=self.toggle_appearance,
            style="Nutrition.Banner.TButton", width=8,
        )
        self.theme_button.pack(side="right", padx=(4, 16), pady=4)
        self.guide_button = ttk.Button(
            banner, text="?  User Guide", command=self.open_user_guide,
            style="Nutrition.Banner.TButton",
        )
        self.guide_button.pack(side="right", padx=(4, 6), pady=4)
        self.zoom_controls = ttk.Frame(banner, bootstyle="primary")
        self.zoom_controls.pack(side="right", padx=(6, 5), pady=7)
        zoom_out = ttk.Button(self.zoom_controls, text="−", width=3,
                              command=self.zoom_out, style="Nutrition.Banner.TButton")
        zoom_out.pack(side="left")
        zoom_reset = ttk.Button(self.zoom_controls, textvariable=self._zoom_display,
                                width=6, command=lambda: self.set_ui_zoom(100),
                                style="Nutrition.Banner.TButton")
        zoom_reset.pack(side="left", padx=2)
        zoom_in = ttk.Button(self.zoom_controls, text="+", width=3,
                             command=self.zoom_in, style="Nutrition.Banner.TButton")
        zoom_in.pack(side="left")
        HoverHelp(zoom_out, "Zoom out (smaller text and more journal space)")
        HoverHelp(zoom_reset, "Reset zoom to 100%")
        HoverHelp(zoom_in, "Zoom in (larger text)")

    def open_user_guide(self):
        """In-app, read-only instructions; no workbook or log changes."""
        previous = getattr(self, "_user_guide_popup", None)
        if previous is not None:
            try:
                if previous.winfo_exists():
                    previous.lift()
                    previous.focus_set()
                    return
            except tk.TclError:
                pass

        popup = tb.Toplevel(self)
        self._user_guide_popup = popup
        popup.title("Nutrition Studio | User Guide")
        popup.geometry(dialog_size(880, 680, self.winfo_screenwidth(), self.winfo_screenheight()))
        popup.minsize(min(540, self.winfo_screenwidth() - 60), min(420, self.winfo_screenheight() - 90))
        popup.transient(self)

        top = ttk.Frame(popup)
        top.pack(fill="x", padx=20, pady=(16, 9))
        ttk.Label(top, text="NUTRITION STUDIO  |  USER GUIDE",
                  font=self._popup_font(16, "bold"),
                  style="Nutrition.Heading.TLabel").pack(anchor="w")
        ttk.Label(top,
                  text="Daily food journal  •  Nutrition references  •  Historical logs",
                  font=self._popup_font(10), style="Nutrition.Muted.TLabel").pack(anchor="w", pady=(3, 0))

        tabs = ttk.Notebook(popup)
        tabs.pack(fill="both", expand=True, padx=20, pady=(0, 10))
        colors = tb.Style().colors
        accent = "#91CEFA" if self._dark_mode else "#135D95"

        for label, sections in USER_GUIDE_SECTIONS:
            page = ttk.Frame(tabs)
            tabs.add(page, text=label)
            frame = ttk.Frame(page)
            frame.pack(fill="both", expand=True, padx=8, pady=8)
            scroll = ttk.Scrollbar(frame, orient="vertical")
            body = tk.Text(
                frame, wrap="word", state="normal", font=self._popup_font(11),
                padx=16, pady=13, relief="flat", borderwidth=1,
                background=colors.inputbg, foreground=colors.inputfg,
                selectbackground=getattr(colors, "selectbg", "#21678E"),
                selectforeground=getattr(colors, "selectfg", "#FFFFFF"),
                highlightthickness=1, highlightbackground=colors.border,
                yscrollcommand=scroll.set, cursor="arrow",
            )
            scroll.configure(command=body.yview)
            scroll.pack(side="right", fill="y")
            body.pack(side="left", fill="both", expand=True)
            body.tag_configure("guide_heading", font=self._popup_font(12, "bold"),
                               foreground=accent, spacing1=12, spacing3=5)
            body.tag_configure("guide_text", spacing3=9, lmargin1=3, lmargin2=3)
            for heading, paragraph in sections:
                body.insert("end", heading + "\n", "guide_heading")
                body.insert("end", paragraph.strip() + "\n\n", "guide_text")
            body.configure(state="disabled")

        bottom = ttk.Frame(popup)
        bottom.pack(side="bottom", fill="x", before=top, padx=20, pady=(0, 8))
        developer_credit_label(bottom, self._popup_font(9)).pack(side="left")
        ttk.Button(bottom, text="Close", command=popup.destroy,
                   style="Nutrition.Action.TButton").pack(side="right")
        popup.bind("<Escape>", lambda _event: popup.destroy())
        popup.grab_set()
        tabs.focus_set()

    def _show_log_date(self, target_date):
        """Display a date through the normal save, reload, and historical-lock path."""
        selected = target_date.strftime("%d%b%Y")
        if self.date_var.get().strip() == selected:
            return
        self.date_var.set(selected)
        self.switch_context(selected, self.prof_name.get())

    def shift_log_date(self, days):
        """Move one calendar day from the selected date (including future days)."""
        try:
            current = datetime.datetime.strptime(self.date_var.get().strip(), "%d%b%Y").date()
            target = current + datetime.timedelta(days=days)
        except (ValueError, OverflowError):
            messagebox.showwarning("Date Navigation", "The selected log date cannot be moved further.")
            return
        self._show_log_date(target)

    def go_to_today(self):
        """Return to today's journal without opening the calendar."""
        self._show_log_date(datetime.date.today())

    def _date_navigation_icon(self, action):
        """Get an embedded zoom-aware date icon with no image-library dependency."""
        if not hasattr(self, "_date_navigation_icon_cache"):
            self._date_navigation_icon_cache = {}
        cache = self._date_navigation_icon_cache
        theme = "dark" if self._dark_mode else "light"
        # An image-only button must use the same content height as text buttons.
        button_font = tkfont.Font(root=self, font=tb.Style().lookup("Nutrition.Compact.TButton", "font"))
        icon_height = button_font.metrics("linespace")
        key = (theme, action, icon_height)
        if key not in cache:
            original_key = (theme, action, "original")
            if original_key not in cache:
                cache[original_key] = tk.PhotoImage(
                    master=self, data=NAVIGATION_ICON_PNG[theme][action])
            icon = cache[original_key]
            cache[key] = (icon if icon.height() == icon_height else
                          icon.zoom(icon_height).subsample(icon.height()))
        return cache[key]

    def _refresh_date_navigation_icons(self):
        """Keep date navigation buttons legible through zoom and theme changes."""
        for action, button in getattr(self, "_date_navigation_buttons", {}).items():
            if button.winfo_exists():
                button.configure(image=self._date_navigation_icon(action))

    def build_ui(self):
        self.content = self.dashboard
        self.build_brand_header()
        self.build_date_section()
        # Profile details scroll within the journal instead of consuming its viewport.
        self.content = self.main_frame.scrollable_inner_frame
        self.build_profile_section()
        self.profile_section.pack_forget()
        self._set_profile_toggle_text()
        self.content = self.dashboard
        self.build_nutrition_section()
        self.build_journal_navigation()
        self.content = self.main_frame.scrollable_inner_frame
        for meal in MEALS:
            self.build_meal_section(meal)
        self.content = self.footer
        self.build_grand_total_section()
        self.build_action_buttons()
        self.date_var.trace_add("write", lambda *_: self._refresh_context_state())
        self._refresh_context_state()
        self.main_frame.schedule_scroll_bindings()

    def build_journal_navigation(self):
        bar = ttk.Frame(self.journal_pane)
        bar.pack(side="top", fill="x", before=self.main_frame,
                 padx=UI_PAGE_PAD, pady=(0, 0))
        ttk.Label(bar, text="FOOD JOURNAL", style="Nutrition.Heading.TLabel",
                  font=(UI_FONT, 11, "bold")).pack(side="left", padx=(0, 12))
        for meal in MEALS:
            ttk.Button(bar, text=meal, style="Nutrition.Compact.TButton",
                       command=lambda selected=meal: self.jump_to_meal(selected)).pack(side="left", padx=3)

    def jump_to_meal(self, meal):
        section = self.meal_sections.get(meal)
        if section is None:
            return
        self.update_idletasks()
        total_height = max(1, self.main_frame.scrollable_inner_frame.winfo_height())
        self.main_frame.canvas.yview_moveto(section.winfo_y() / total_height)

    def _ensure_journal_visible(self, widget, meal=None):
        if not widget.winfo_exists() or not widget.winfo_manager():
            return
        self.update_idletasks()
        canvas = self.main_frame.canvas
        content = self.main_frame.scrollable_inner_frame
        height = max(1, content.winfo_height())
        top = widget.winfo_rooty() - content.winfo_rooty()
        bottom = top + widget.winfo_height()
        viewport_top = canvas.yview()[0] * height
        if top < viewport_top:
            canvas.yview_moveto(max(0, top - 8) / height)
        elif bottom > viewport_top + canvas.winfo_height():
            canvas.yview_moveto(max(0, bottom - canvas.winfo_height() + 8) / height)
        if meal is None:
            return
        table = self.meal_table_frames[meal]
        width = max(1, table.inner.winfo_width())
        left = widget.winfo_rootx() - table.inner.winfo_rootx()
        right = left + widget.winfo_width()
        viewport_left = table.canvas.xview()[0] * width
        if left < viewport_left:
            table.canvas.xview_moveto(max(0, left - 8) / width)
        elif right > viewport_left + table.canvas.winfo_width():
            table.canvas.xview_moveto(max(0, right - table.canvas.winfo_width() + 8) / width)

    def _refresh_context_state(self):
        if not hasattr(self, "_context_state_text"):
            return
        try:
            text, status = journal_mode(self.date_var.get(), self.prof_name.get(), self._backdated_edit_context)
            date = datetime.datetime.strptime(self.date_var.get(), "%d%b%Y")
            self._date_display.set(date.strftime("%d %b %Y"))
        except ValueError:
            text, status = "Invalid date", "warning"
            self._date_display.set(self.date_var.get())
        self._context_state_text.set(text)
        self.context_state_label.configure(style=nutrition_label_style(status))

    def _layout_context_toolbar(self, event=None):
        available = self.context_toolbar.winfo_width()
        required = self.context_profile.winfo_reqwidth() + self.context_date.winfo_reqwidth() + 16
        row = 0 if required <= available else 1
        self.context_date.grid(row=row, column=1 if row == 0 else 0,
                               columnspan=1 if row == 0 else 2, sticky="e", pady=(0, 4))

    def _show_log_actions(self):
        try:
            self.log_actions_menu.tk_popup(self.log_actions_button.winfo_rootx(),
                                           self.log_actions_button.winfo_rooty() + self.log_actions_button.winfo_height())
        finally:
            self.log_actions_menu.grab_release()

    def _set_profile_toggle_text(self):
        self._profile_toggle_text.set("▾ Hide profile details" if self._profile_expanded else "▸ Profile details")

    def toggle_profile_details(self):
        self._profile_expanded = not self._profile_expanded
        if self._profile_expanded:
            self.profile_section.pack(fill="x", padx=UI_PAGE_PAD, pady=(UI_SPACE_SM, UI_SECTION_GAP),
                                      before=self.meal_sections[MEALS[0]])
            self.main_frame.canvas.yview_moveto(0)
            self._schedule_profile_layout()
        else:
            self.profile_section.pack_forget()
        self._set_profile_toggle_text()

    def on_closing(self):
        if not self._finish_pending_rows():
            return
        # UI settings are independent of Excel and must save even when the
        # workbook is open/locked or there is no selected client profile.
        if getattr(self, "_initial_ui_preferences_job", None) is not None:
            try:
                self.after_cancel(self._initial_ui_preferences_job)
            except tk.TclError:
                pass
            self._initial_ui_preferences_job = None
        if self._ui_preferences_save_job is not None:
            try:
                self.after_cancel(self._ui_preferences_save_job)
            except tk.TclError:
                pass
            self._ui_preferences_save_job = None
        self._save_ui_preferences(show_error=True)
        if self.save_temp_data_silent(show_error=True) is not False:
            self.destroy()

    def hide_autocomplete(self, event=None):
        if self._autocomplete_search_job is not None:
            self.after_cancel(self._autocomplete_search_job)
            self._autocomplete_search_job = None
        if self.autocomplete_win: 
            self.autocomplete_win.destroy()
            self.autocomplete_win = None
            self.autocomplete_lb = None

    def _food_matches(self, term, limit=30):
        """Return the first visible matches, reusing normalized food names."""
        names = getattr(self, "_food_search_names", None)
        source = (id(self.food_db), len(self.food_db))
        if names is None or getattr(self, "_food_search_source", None) != source:
            self._food_search_names = names = [(name, name.casefold()) for name in self.food_db]
            self._food_search_source = source
        matches = []
        for name, folded in names:
            if term in folded and not self.food_db[name].get("is_hidden", False):
                matches.append(name)
                if len(matches) >= limit:
                    break
        return matches

    def load_database(self):
        previous = {key: getattr(self, key, None) for key in (
            "food_db", "profiles_db", "temp_data_cache", "all_temp_logs", "daily_profiles",
            "last_date", "last_profile", "_workbook_revision")}
        try:
            self._parse_xlsx(WORKBOOK_PATH)
            # Parsing into new containers leaves the previous session intact on failure.
            self.all_temp_logs = {}
            self.daily_profiles = {}
            self.apply_temp_data()
        except Exception as exc:
            for key, value in previous.items():
                setattr(self, key, value)
            self._is_loading = False
            self._database_load_failed = True
            self._set_save_status(True, error=True)
            LOGGER.exception("Unable to load nutrition database")
            messagebox.showerror("Database Load Error", f"Could not load the complete workbook:\n{exc}\n\nSaving is disabled until the workbook is successfully reloaded.")
            return False
        self._database_load_failed = False
        self._food_search_names = None
        self._pending_profile_updates.clear()
        self._last_saved_state = None
        self._set_save_status(False)
        if hasattr(self, 'profile_cb'):
            self.profile_cb['values'] = list(self.profiles_db.keys())
        return True

    def _parse_xlsx(self, file_path):
        data = read_workbook(file_path)
        self.food_db = data.foods
        self.profiles_db = data.profiles
        self.temp_data_cache = data.log_rows
        self._workbook_revision = data.revision

    def _populate_food_db(self, all_rows):
        self.food_db.update(parse_food_rows(all_rows))

    def _populate_profiles_db(self, all_rows):
        self.profiles_db.update(parse_profile_rows(all_rows))

    def build_date_section(self):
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
                  style="Nutrition.Value.TLabel", width=12, anchor="center").pack(side="left", padx=4)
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

        if HAS_TKCALENDAR:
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

                cal = Calendar(top, **self._calendar_options(), selectmode='day', firstweekday='sunday', 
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
                
                cal = Calendar(top, **self._calendar_options(), selectmode='day', firstweekday='sunday', mindate=today_obj, 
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
                
                cal = Calendar(top, **self._calendar_options(), selectmode='day', firstweekday='sunday', 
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

    def enable_backdated_log_editing(self):
        """Temporarily unlock meal-log editing for the currently selected past date."""
        date_str = self.date_var.get().strip()
        profile = self.prof_name.get().strip()

        if not profile:
            messagebox.showwarning("Missing Profile", "Please select a profile first.")
            return

        try:
            selected_date = datetime.datetime.strptime(date_str, "%d%b%Y").date()
        except ValueError:
            messagebox.showerror("Invalid Date", "The selected log date is invalid.")
            return

        today = datetime.datetime.now().date()
        if selected_date >= today:
            messagebox.showinfo("Edit Logs", "The Edit button is only needed for backdated logs.")
            return

        context = (date_str, profile)
        if self._backdated_edit_context == context:
            return

        confirmed = messagebox.askyesno(
            "Edit Backdated Logs",
            f"Unlock the logs for {date_str} for editing?\n\n"
            "Changes will be saved normally. Once you switch to another date or profile, "
            "this backdated log will be locked again."
        )
        if not confirmed:
            return

        self._backdated_edit_context = context

        # Rebuild the current historical context without the read-only lock.
        # Using switch_context keeps the same row behavior as current-day logs.
        self.switch_context(date_str, profile)

    def build_profile_section(self):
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
            ttk.Label(body, text=caption, style="Nutrition.Heading.TLabel",
                      font=(UI_FONT, 10, "bold")).pack(
                          anchor="w", pady=(UI_SPACE_SM, UI_SPACE_SM))
            container = ttk.Frame(body)
            container.pack(fill="x", pady=(0, UI_SPACE_SM))
            fields = []
            for spec in specs:
                field, control = add_field(container, **spec)
                fields.append(field)
                if spec["title"] == "BMI":
                    self.bmi_label = control
                if spec["title"] == "Name":
                    self.profile_cb = control
            self._profile_grid_groups[key] = (container, fields, maximum_columns)

        add_group("personal", "PERSONAL INFORMATION", [
            dict(title="Age", variable=self.prof_age,
                 validator=self.vcmd_int, preferred_width=90),
            dict(title="Gender", variable=self.prof_gender,
                 choices=["Male", "Female"], preferred_width=150),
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
            dict(title="Est. Unlogged Calories (kcal)",
                 variable=self.prof_unlogged, validator=self.vcmd_float,
                 preferred_width=250,
                 help_text=("Optional allowance for unlogged sauces, oils, "
                            "and condiments. Adds to estimated intake only, "
                            "not to the calorie reference. Older Adjustment "
                            "values are not converted.")),
        ], maximum_columns=3)

        # Resize and zoom change the placement, not the widgets or their values.
        self.profile_section.bind("<Configure>", self._schedule_profile_layout, add="+")
        self._layout_profile_groups()

    def _schedule_profile_layout(self, event=None):
        """Coalesce Configure events triggered by resize and font zoom."""
        if getattr(self, "_profile_layout_job", None) is None:
            self._profile_layout_job = self.after_idle(self._layout_profile_groups)

    def _layout_profile_groups(self):
        """Left-align proportionally sized fields, wrapping only when needed.

        Column weights stay at zero: a wide window must not stretch short
        numeric inputs to hundreds of pixels. Each field has its own minimum
        width spacer, so wrapped fields do not inherit a wider field's width
        from another row. Measurements and inputs scale with zoom.
        """
        self._profile_layout_job = None
        if not hasattr(self, "_profile_grid_groups"):
            return
        # Hidden panels briefly report a 1px width when being re-packed.
        scale = self._zoom_percent / 100
        available = self.profile_section.winfo_width() - round(2 * UI_CARD_PAD * scale)
        if available < 240:
            return
        gap = round(UI_SPACE_LG * scale)
        for key, (container, fields, max_cols) in self._profile_grid_groups.items():
            widths = [round(f._nutrition_preferred_width * scale) for f in fields]
            for field, target in zip(fields, widths):
                field._nutrition_width_spacer.configure(width=target)
            count = min(max_cols, len(fields))
            while count > 1:
                widest_row = max(
                    sum(widths[i:i + count]) + gap * (min(count, len(fields) - i) - 1)
                    for i in range(0, len(fields), count)
                )
                if widest_row <= available:
                    break
                count -= 1
            # Adjust minsize on every zoom event even if column count stays
            # the same. This also corrects widths after changing window size.
            former_cols = self._profile_grid_columns.get(key, 0)
            for field in fields:
                field.grid_forget()
            for col in range(max(former_cols, max_cols)):
                container.grid_columnconfigure(col, weight=0, minsize=0)
            for index, field in enumerate(fields):
                field.grid(row=index // count, column=index % count,
                           sticky="nw", padx=(0, gap), pady=(0, UI_SPACE_SM))
            self._profile_grid_columns[key] = count

    def _calendar_options(self):
        colors = tb.Style().colors
        return dict(font=self._popup_font(10), background=colors.bg, foreground=colors.fg,
                    headersbackground=colors.inputbg, headersforeground=colors.inputfg,
                    normalbackground=colors.inputbg, normalforeground=colors.inputfg,
                    weekendbackground=colors.inputbg, weekendforeground=colors.inputfg,
                    selectbackground=colors.selectbg, selectforeground=colors.selectfg)

    def open_maintain_menu(self):
        can_edit = not self._database_load_failed and self.save_temp_data_silent() is not False
        menu = tb.Toplevel(self)
        menu.title("Database Management")
        menu.transient(self)
        menu.grab_set()
        scale = self._zoom_percent / 100
        pad = round(UI_SPACE_LG * scale)
        gap = round(UI_SPACE_SM * scale)
        button_padding = (round(UI_SPACE_MD * scale), gap)
        body = ttk.Frame(menu, padding=pad)
        body.pack(fill="x")
        ttk.Label(body, text="Select Database to Manage:",
                  font=self._popup_font(10, "bold")).pack(anchor="w", pady=(0, round(UI_SPACE_MD * scale)))
        btn_frame = ttk.Frame(body)
        btn_frame.pack(fill="x")

        for text, style in [("Profiles", "info"), ("Food Items", "success")]:
            sheet_name = text.replace(" ", "")
            def create_cmd(nm=sheet_name):
                menu.destroy()
                self.open_table_editor(nm)
                
            ttk.Button(
                btn_frame, 
                text=text, 
                command=create_cmd, 
                bootstyle=style,
                padding=button_padding,
                state="normal" if can_edit else "disabled",
            ).pack(fill="x", pady=(0, gap))

        def reload_workbook():
            if self.reload_database():
                menu.destroy()
        ttk.Button(btn_frame, text="Reload Workbook", command=reload_workbook,
                   style="Nutrition.Action.TButton", padding=button_padding).pack(fill="x")
        # Let the content determine the height instead of expanding gaps to
        # consume a fixed-size window. Keep margins and button padding at zoom.
        menu.update_idletasks()
        menu.geometry(dialog_size(max(round(350 * scale), menu.winfo_reqwidth()), menu.winfo_reqheight(),
                                  menu.winfo_screenwidth(), menu.winfo_screenheight()))

    def reload_database(self):
        if self._has_unsaved_changes and not messagebox.askyesno(
                "Reload Workbook", "Reload the workbook from disk and discard this window's unsaved changes?"):
            return False
        return self.load_database()

    def open_table_editor(self, sheet_name):
        xlsx_path = WORKBOOK_PATH

        if xlsx_path.exists(): 
            editor = DatabaseEditorWindow(self, sheet_name, xlsx_path)
            if editor.winfo_exists():
                self._database_editors.add(editor)
        else: 
            messagebox.showerror("Error", "Excel database not found.")

    def _meal_log_from_row(self, row_vars):
        """Serialize a meal row with a frozen nutrition snapshot for data integrity."""
        if row_vars.get("_edit_before"):
            return deepcopy(row_vars["_edit_before"]["record"])
        food_val = row_vars["food"].get().strip()
        amount_val = row_vars["amount"].get().strip()
        existing_snapshot = row_vars.get("_snapshot") or {}
        food_info = self.food_db.get(food_val, {})
        unit = existing_snapshot.get("unit") or food_info.get("unit", "g")
        snapshot = {
            "food": food_val,
            "amount": amount_val,
            "unit": unit,
        }
        for macro in MACROS:
            raw = row_vars.get("_nutrients", {}).get(macro, row_vars[macro].get())
            snapshot[macro] = raw if raw not in (None, "", "--") else ""
        return {"food": food_val, "amount": amount_val, "snapshot": snapshot}

    def switch_context(self, new_date, new_prof, capture_old=True):
        old_date = getattr(self, "last_date", None)
        old_prof = getattr(self, "last_profile", None)
        
        if (capture_old and old_date and old_prof
                and (old_date != new_date or old_prof != new_prof)):
            if not self._finish_pending_rows() or self.save_temp_data_silent() is False:
                self.date_var.set(old_date)
                self.prof_name.set(old_prof)
                return False

        # Historical editing is intentionally temporary. Any date/profile change
        # re-locks the previously unlocked backdated log, including navigation
        # paths that deliberately reset last_date before calling switch_context.
        if self._backdated_edit_context != (new_date, new_prof):
            self._backdated_edit_context = None
            
        self.last_date = new_date
        self.last_profile = new_prof
        self._is_loading = True
        self.date_var.set(new_date)
        self.prof_name.set(new_prof)
        self.clear_ui_logs_only()

        try:
            sel_date_obj = datetime.datetime.strptime(new_date, "%d%b%Y").date()
            today_obj = datetime.datetime.now().date()
            is_future = sel_date_obj > today_obj
            is_past = sel_date_obj < today_obj
        except ValueError:
            is_future = False
            is_past = False

        if hasattr(self, 'profile_input_widgets'):
            for widget, default_state in self.profile_input_widgets:
                if is_future or is_past:
                    widget.configure(state="disabled")
                else:
                    widget.configure(state=default_state)
                    
        if hasattr(self, 'btn_clear_logs'):
            self.btn_clear_logs.configure(state="normal")
            if hasattr(self, 'btn_switch_logs'):
                self.btn_switch_logs.configure(state="normal")

        historical_editing = (
            is_past
            and bool(new_prof)
            and self._backdated_edit_context == (new_date, new_prof)
        )
        if hasattr(self, 'btn_edit_logs'):
            if historical_editing:
                self.btn_edit_logs.configure(text="🔓 Editing", state="disabled", style="Nutrition.Editing.warning.TButton")
            elif is_past and new_prof:
                self.btn_edit_logs.configure(text="✏️ Edit", state="normal", style="Nutrition.Edit.warning.Outline.TButton")
            else:
                self.btn_edit_logs.configure(text="✏️ Edit", state="disabled", style="Nutrition.Edit.warning.Outline.TButton")

        # STRICT CONTEXT FALLBACK LOGIC
        if is_future:
            dp = self.profiles_db.get(new_prof, {})
        elif (new_date, new_prof) in self.daily_profiles:
            dp = self.daily_profiles[(new_date, new_prof)]
        else:
            dp = self.profiles_db.get(new_prof, {})

        self._current_weight_recorded = bool(dp.get("weight_recorded", False)) if not is_future else False
        self._weight_edited = False
            
        self.prof_gender.set(dp.get("gender", "Male") or "Male")
        self.prof_age.set(dp.get("age", ""))
        self.prof_height.set(dp.get("height", ""))
        self.prof_weight.set(dp.get("weight", ""))
        self.prof_activity.set(dp.get("activity", "Moderate Exercise (3-5 days/week)") or "Moderate Exercise (3-5 days/week)")
        self.prof_goal.set(dp.get("goal", "Maintain Weight") or "Maintain Weight")
        self.prof_adjustment.set(dp.get("adjustment", "0") or "0")
        self.prof_unlogged.set(dp.get("unlogged", "0") or "0")
        
        bf_val = str(dp.get("bodyfat", "")).strip()
        if bf_val in ["0", "0.0"]:
            bf_val = ""
        self.prof_bf.set(bf_val)
        for control, message, label in getattr(self, "_profile_error_fields", {}).values():
            if message.get():
                message.set("")
                label.pack_forget()
                control.configure(style="Nutrition.Profile.TEntry")
            
        self.calculate_nutrition()
        
        temp_log = self.all_temp_logs.get((new_date, new_prof), {})
        for meal_name in MEALS:
            for item in temp_log.get(meal_name, []): 
                self.add_populated_row(meal_name, item["food"], item["amount"], item.get("snapshot"))
                
        self._is_loading = False
        self.update_all_totals()
        
        if is_past and not historical_editing:
            for meal_name in MEALS:
                if self.row_data[meal_name]:
                    blank_row = self.row_data[meal_name][-1]
                    for w in blank_row["_widgets"]:
                        try: w.grid_remove()
                        except Exception: pass
                            
                    for populated_row in self.row_data[meal_name][:-1]:
                        for btn in populated_row["_action_buttons"].values():
                            try: btn.configure(state="disabled")
                            except Exception: pass
        
        self._refresh_context_state()
        return True

    def add_populated_row(self, meal, food, amount, snapshot=None):
        last_row = self.row_data[meal][-1]
        last_row["_loaded_identity"] = (food, amount)
        last_row["_suspend_calc"] = True
        try:
            last_row["food"].set(food)
            last_row["amount"].set(amount)
            last_row["_snapshot"] = deepcopy(snapshot) if snapshot else None
        finally:
            last_row["_suspend_calc"] = False
        last_row["_calculate_macros"]()
        
        callback = last_row.get("_on_add")
        if callback:
            callback()

    def clear_ui_logs_only(self):
        self._cancel_meal_drag()
        self.hide_autocomplete()
        for meal_name in MEALS:
            for row_vars in self.row_data[meal_name]:
                self._release_meal_row_layout(self.meal_containers[meal_name], row_vars)
                for widget in row_vars.get("_widgets", []): 
                    if widget.winfo_exists(): 
                        widget.destroy()
                        
            self.row_data[meal_name].clear()
            self.row_counters[meal_name] = 1
            self.add_food_row(self.meal_containers[meal_name], meal_name)

    def build_nutrition_section(self):
        self.nutrition_section = ttk.Labelframe(self.content, text="NUTRITION REFERENCES",
                                               style="Nutrition.Section.TLabelframe")
        self.nutrition_section.pack(fill="x", padx=UI_PAGE_PAD, pady=(0, UI_SPACE_XS))
        metrics = ttk.Frame(self.nutrition_section)
        metrics.pack(fill="x", padx=UI_CARD_PAD, pady=(UI_SPACE_XS, 0))
        self.nut_bmr = tk.StringVar(value="--")
        self.nut_tdee = tk.StringVar(value="--")
        for caption, variable in (("BMR", self.nut_bmr), ("TDEE", self.nut_tdee)):
            ttk.Label(metrics, text=caption, style="Nutrition.Muted.TLabel").pack(side="left", padx=(0, 5))
            ttk.Label(metrics, textvariable=variable, font=(UI_FONT, 12, "bold"),
                      style="Nutrition.Metric.TLabel").pack(side="left")
            ttk.Label(metrics, text="kcal/day", style="Nutrition.Muted.TLabel").pack(side="left", padx=(5, 20))
        ttk.Button(metrics, text="Calculation Breakdown", command=self.open_calculation_breakdown,
                   style="Nutrition.Compact.TButton").pack(side="right")
        self.reference_grid = ttk.Frame(self.nutrition_section)
        self.reference_grid.pack(fill="x", padx=UI_CARD_PAD, pady=(UI_SPACE_XS, 0))
        self._reference_cards = {}
        self._reference_status = {}
        labels = (("cals", "Est. intake (kcal)"), ("pro", "Protein (g)"), ("carbs", "Carbs (g)"),
                  ("fat", "Fat (g)"), ("fib", "Fiber (g)"))
        for column, (key, caption) in enumerate(labels):
            self.reference_grid.grid_columnconfigure(column, weight=1, uniform="nutrients")
            card = ttk.Frame(self.reference_grid)
            card.grid(row=0, column=column, sticky="nsew", padx=(0, 6))
            ttk.Label(card, text=caption, style="Nutrition.Muted.TLabel", font=(UI_FONT, 10)).pack(anchor="w")
            values = ttk.Frame(card)
            values.pack(anchor="w")
            self.ui_consumed_lbls[key] = ttk.Label(values, textvariable=self.disp_consumed[key],
                                                   font=(UI_FONT, 10, "bold"), style="Nutrition.Value.TLabel")
            self.ui_consumed_lbls[key].pack(side="left")
            self.ui_slash_lbls[key] = ttk.Label(values, text=" / ", style="Nutrition.Value.TLabel")
            self.ui_slash_lbls[key].pack(side="left")
            self.ui_target_lbls[key] = ttk.Label(values, textvariable=self.disp_target[key],
                                                 font=(UI_FONT, 10, "bold"), style="Nutrition.Value.TLabel")
            self.ui_target_lbls[key].pack(side="left")
            progress = ttk.Frame(card)
            progress.pack(fill="x", pady=2)
            self.ui_progress_bars[key] = ttk.Progressbar(progress, variable=self.prog_macros[key], maximum=100, length=30)
            self.ui_progress_bars[key].pack(side="left", fill="x", expand=True)
            ttk.Label(progress, textvariable=self.disp_pct[key], font=(UI_FONT, 10), width=5,
                      anchor="e").pack(side="right", padx=(4, 0))
            text = tk.StringVar(value="")
            self._reference_status[key] = text
            status_label = ttk.Label(card, textvariable=text, font=(UI_FONT, 10),
                                     style="Nutrition.Muted.TLabel", wraplength=150)
            status_label.pack(anchor="w")
            self._reference_cards[key] = (card, status_label)
            self.disp_status[key].trace_add("write", lambda *_, selected=key: self._update_reference_status(selected))
            HoverHelp(card, lambda selected=key: self.disp_status[selected].get())
        self.nut_notice = tk.StringVar(value="Enter a complete adult profile to see estimates.")
        self._notice_summary = tk.StringVar()
        self.nut_notice_label = ttk.Label(self.nutrition_section, textvariable=self._notice_summary,
                                          style="Nutrition.Muted.TLabel", wraplength=800, font=(UI_FONT, 10), takefocus=True)
        self.nut_notice_label.pack(fill="x", padx=UI_CARD_PAD, pady=(UI_SPACE_XS, UI_SPACE_XS))
        self.nut_notice.trace_add("write", lambda *_: self._update_reference_notice())
        HoverHelp(self.nut_notice_label, lambda: self.nut_notice.get())
        self._update_reference_notice()
        self.nutrition_section.bind("<Configure>", self._layout_nutrition)

    def _update_reference_status(self, key):
        full = self.disp_status[key].get()
        has_icon = full.startswith(("✅", "⚠️", "❌", "ℹ️"))
        self._reference_status[key].set(full.split(" ", 1)[1] if has_icon else full)
        status = ("success" if full.startswith("✅") else "warning" if full.startswith("⚠️") else
                  "danger" if full.startswith("❌") else "info" if full else "secondary")
        self._reference_cards[key][1].configure(style=nutrition_label_style(status))

    def _update_reference_notice(self):
        if self.target_macros["cals"] > 0:
            text = "Estimates, not strict limits. Energy includes logged + estimated unlogged calories."
        elif self.base_tdee > 0:
            text = "Targets unavailable — open Profile details or Calculation Breakdown for the reason."
        else:
            text = "Estimates unavailable — open Profile details; hover or focus here for the reason."
        self._notice_summary.set(text)

    def _layout_nutrition(self, _event=None):
        self.nut_notice_label.configure(wraplength=max(200, self.nutrition_section.winfo_width() - 2 * UI_CARD_PAD))
        for card, label in self._reference_cards.values():
            label.configure(wraplength=max(80, card.winfo_width()))

    def open_calculation_breakdown(self):
        """Show a scrollable, read-only breakdown of the current calculations."""
        sections = calculation_breakdown_sections(
            weight_lbs=self.prof_weight.get(),
            height_cm=self.prof_height.get(),
            age=self.prof_age.get(),
            gender=self.prof_gender.get(),
            activity=self.prof_activity.get().strip(),
            goal=self.prof_goal.get().strip(),
            body_fat_percent=self.prof_bf.get().strip(),
            logged_kcal=self._macro_total("cals"),
            unlogged_kcal=self.prof_unlogged.get(),
        )
        popup = tb.Toplevel(self)
        popup.title("Calculation Breakdown")
        popup.geometry(dialog_size(840, 700, self.winfo_screenwidth(), self.winfo_screenheight()))
        popup.minsize(min(520, self.winfo_screenwidth() - 60), min(380, self.winfo_screenheight() - 90))
        popup.transient(self)

        header = ttk.Frame(popup)
        header.pack(fill="x", padx=20, pady=(16, 8))
        ttk.Label(
            header, text="How your nutrition references are calculated",
            font=self._popup_font(15, "bold"),
        ).pack(anchor="w")
        ttk.Label(
            header, text=f"Log date: {self.date_var.get()}  |  Current profile inputs",
            bootstyle="secondary",
        ).pack(anchor="w", pady=(3, 0))

        body = ttk.Frame(popup)
        body.pack(fill="both", expand=True, padx=20, pady=(0, 10))
        bar = ttk.Scrollbar(body, orient="vertical")
        details = tk.Text(
            body, wrap="word", relief="flat", borderwidth=1,
            font=self._popup_font(10), padx=15, pady=12,
            background=tb.Style().colors.inputbg, foreground=tb.Style().colors.inputfg,
            insertbackground=tb.Style().colors.inputfg,
            highlightthickness=1, highlightbackground=tb.Style().colors.border,
            yscrollcommand=bar.set,
        )
        bar.configure(command=details.yview)
        bar.pack(side="right", fill="y")
        details.pack(side="left", fill="both", expand=True)
        details.tag_configure("heading", font=self._popup_font(11, "bold"),
                              foreground=tb.Style().colors.primary, spacing1=15, spacing3=5)
        details.tag_configure("description", spacing3=7)
        for title, explanation in sections:
            details.insert("end", f"{title}\n", "heading")
            details.insert("end", f"{explanation}\n\n", "description")
        details.configure(state="disabled")

        footer = ttk.Frame(popup)
        footer.pack(side="bottom", fill="x", before=header, padx=20, pady=(0, 8))
        developer_credit_label(footer, self._popup_font(9)).pack(side="left")
        ttk.Label(header, text="Read-only explanation • Scroll to see all formulas",
                  style="Nutrition.Muted.TLabel", font=self._popup_font(9)).pack(anchor="w", pady=(3, 0))
        ttk.Button(footer, text="Close", command=popup.destroy,
                   bootstyle="secondary-outline").pack(side="right")
        popup.bind("<Escape>", lambda _event: popup.destroy())
        popup.grab_set()
        details.focus_set()

    def _clear_nutrition_targets(self, message):
        """Clear invalid *targets* while retaining valid BMI, BMR, and TDEE."""
        self.cals_lower = self.cals_upper = 0
        self.fat_lower_limit = self.fat_upper_limit = 0
        self.target_macros.update({k: 0.0 for k in MACROS})
        self.calculation_notice = message
        self.nut_notice.set(message)
        if hasattr(self, "nut_notice_label"):
            self.nut_notice_label.configure(style="Nutrition.Warning.TLabel")
        self.update_progress_display()

    def _estimated_intake(self):
        return estimate_total_intake(self._macro_total("cals"), self.prof_unlogged.get())

    def _clear_nutrition_estimates(self, message):
        """Clear all estimates only when the underlying profile is invalid."""
        self.base_tdee = 0
        self.nut_bmr.set("--")
        self.nut_tdee.set("--")
        self.bmr_formula_name = "Unavailable"
        self.bmr_formula_math = ""
        self._clear_nutrition_targets(message)

    def calculate_nutrition(self):
        """Calculate valid adult energy estimates separately from goal targets."""
        bmi_valid = False
        try:
            age_str = self.prof_age.get().strip()
            age = float(age_str)
            if not math.isfinite(age) or not (18 <= age <= 120):
                self.disp_bmi.set("-- (adult BMI categories unavailable)")
                if hasattr(self, 'bmi_label'):
                    self.bmi_label.configure(style="Nutrition.Info.TLabel")
                self._clear_nutrition_estimates(
                    "Adult target estimates are unavailable: enter a valid age of 18 or older. "
                    "Profiles under 18 require age-appropriate professional guidance."
                )
                return
            weight_lbs = float(self.prof_weight.get())
            height_cm = float(self.prof_height.get())
            if not math.isfinite(weight_lbs) or not math.isfinite(height_cm) or height_cm <= 0 or weight_lbs <= 0:
                raise ValueError("enter valid height and weight")
            bmi = (weight_lbs / LBS_TO_KG_RATIO) / (height_cm / 100) ** 2
            category, style = adult_bmi_category(bmi)
            self.disp_bmi.set(f"{bmi:.1f} ({category})")
            bmi_valid = True
            if hasattr(self, 'bmi_label'):
                self.bmi_label.configure(style=nutrition_label_style(style))

            # Goal errors must not blank independent BMR and TDEE estimates.
            profile_values = {
                "weight_lbs": weight_lbs,
                "height_cm": height_cm,
                "age": age,
                "gender": self.prof_gender.get(),
                "activity": self.prof_activity.get().strip(),
                "body_fat_percent": self.prof_bf.get().strip() or None,
            }
            energy = estimate_adult_energy(**profile_values)
            self.nut_bmr.set(f"{energy['bmr']:.0f}")
            self.nut_tdee.set(f"{energy['tdee']:.0f}")
            self.base_tdee = energy['tdee']
            self.bmr_formula_name = energy['formula_name']
            self.bmr_formula_math = energy['formula_math']

            try:
                result = compute_adult_nutrition_targets(
                    **profile_values,
                    goal=self.prof_goal.get().strip(),
                )
            except (ValueError, TypeError, ZeroDivisionError) as exc:
                LOGGER.info("Goal target unavailable; energy estimates retained: %s", exc)
                self._clear_nutrition_targets(
                    f"Calorie/macro targets unavailable: {exc}. "
                    "BMI, BMR, and TDEE are still valid estimates."
                )
                return

            self.cals_lower, self.cals_upper = result['calorie_lower'], result['calorie_upper']
            self.fat_lower_limit, self.fat_upper_limit = result['fat_lower'], result['fat_upper']
            self.target_macros.update(result['macros'])
            self.calculation_notice = (
                "Estimates only, not strict limits. Carbs/fat are reference allocations; "
                "fiber is based on estimated maintenance energy."
            )
            self.nut_notice.set(self.calculation_notice)
            if hasattr(self, "nut_notice_label"):
                self.nut_notice_label.configure(style="Nutrition.Muted.TLabel")
            self.update_progress_display()
        except (ValueError, TypeError, ZeroDivisionError) as exc:
            LOGGER.warning("Energy estimation skipped because profile data is invalid: %s", exc)
            if not bmi_valid:
                self.disp_bmi.set("--")
                if hasattr(self, 'bmi_label'):
                    self.bmi_label.configure(style="Nutrition.Muted.TLabel")
            self._clear_nutrition_estimates(f"Energy estimates unavailable: {exc}")

    def _get_macro_bootstyle(self, macro_key, percent, cons_val=0, flex_dieting=False):
        """Consistent palette for the reference status shown in UI and report."""
        status = self._get_macro_status(macro_key, percent, cons_val, flex_dieting)
        if status.startswith("✅"):
            return "success"
        if status.startswith("⚠️"):
            return "warning"
        if status.startswith("❌"):
            return "danger"
        return "info"

    def _get_macro_status(self, macro_key, percent, cons_val=0, flex_dieting=False):
        return macro_reference_status(macro_key, percent, cons_val,
            cals_lower=self.cals_lower, cals_upper=self.cals_upper,
            fat_lower_limit=self.fat_lower_limit, fat_upper_limit=self.fat_upper_limit)

    def update_progress_display(self):
        consumed = dict(self._logged_totals)
        try:
            consumed["cals"] = self._estimated_intake()
            intake_valid = True
        except (ValueError, TypeError):
            intake_valid = False
        
        for macro_key in MACROS: 
            val = consumed[macro_key]
            formatted_val = ("--" if macro_key == "cals" and not intake_valid
                             else f"{val:.0f}" if macro_key == "cals" else f"{val:.1f}")
            self.disp_consumed[macro_key].set(formatted_val)

        if self.target_macros["cals"] > 0:
            for macro_key in MACROS:
                if macro_key == "cals":
                    self.disp_target[macro_key].set(f"{self.target_macros['cals']:.0f}")
                else:
                    self.disp_target[macro_key].set(f"{self.target_macros[macro_key]:.1f}")
                    
            for macro_key in MACROS:
                cons_val = consumed[macro_key]
                target_val = self.target_macros[macro_key]
                
                if target_val > 0 and (macro_key != "cals" or intake_valid):
                    percent = (cons_val / target_val) * 100
                else:
                    percent = 0
                
                self.prog_macros[macro_key].set(max(0, min(percent, 100)))
                self.disp_pct[macro_key].set(f"{percent:.0f}%")
                
                if cons_val == 0:
                    style = "secondary"
                else:
                    style = self._get_macro_bootstyle(macro_key, percent, cons_val)
                    
                status_text = ("Check unlogged estimate" if macro_key == "cals" and not intake_valid
                               else "" if target_val == 0 else self._get_macro_status(macro_key, percent, cons_val))
                self.disp_status[macro_key].set(status_text)
                
                for ui_dict in (self.ui_consumed_lbls, self.ui_target_lbls,
                                self.ui_gt_lbls):
                    if macro_key in ui_dict:
                        ui_dict[macro_key].configure(style=nutrition_label_style(style))
                if macro_key in self.ui_slash_lbls:
                    self.ui_slash_lbls[macro_key].configure(style="Nutrition.Value.TLabel")
                if macro_key in self.ui_progress_bars:
                    self.ui_progress_bars[macro_key].configure(bootstyle=style)
        else:
            for macro_key in MACROS:
                self.disp_target[macro_key].set("--")
                self.prog_macros[macro_key].set(0.0)
                self.disp_pct[macro_key].set("--%")
                self.disp_status[macro_key].set("")
                
                for ui_dict in (self.ui_consumed_lbls, self.ui_slash_lbls,
                                self.ui_target_lbls, self.ui_gt_lbls):
                    if macro_key in ui_dict:
                        ui_dict[macro_key].configure(style="Nutrition.Value.TLabel")
                if macro_key in self.ui_progress_bars:
                    self.ui_progress_bars[macro_key].configure(
                        bootstyle="light" if self._dark_mode else "dark")

    def _on_weight_changed(self, *_):
        if not self._is_loading:
            self._weight_edited = True
            self._mark_unsaved()

    def _validate_profile_inputs(self):
        fields = (("Age", self.prof_age, "age"), ("Height (cm)", self.prof_height, "positive"),
                  ("Weight (lbs)", self.prof_weight, "positive"), ("Body Fat (%)", self.prof_bf, "percentage"),
                  ("Est. Unlogged Calories (kcal)", self.prof_unlogged, "nonnegative"))
        valid = True
        for title, variable, rule in fields:
            text = variable.get().strip()
            message = ""
            try:
                if rule == "age" and text and (not re.fullmatch(r"[0-9]+", text) or int(text) < 1):
                    raise ValueError("Enter a positive whole number.")
                if rule == "positive" and text:
                    nonnegative_number(text, title, positive=True)
                if rule == "percentage" and text and not 0 < nonnegative_number(text, title) < 100:
                    raise ValueError("Enter a percentage above 0 and below 100.")
                if rule == "nonnegative":
                    nonnegative_number(text or "0", title)
            except (ValueError, TypeError):
                message = ("Enter a positive whole number." if rule == "age" else
                           "Enter a percentage above 0 and below 100." if rule == "percentage" else
                           "Enter a number above zero." if rule == "positive" else "Enter zero or a positive number.")
                valid = False
            field = getattr(self, "_profile_error_fields", {}).get(title)
            if field:
                control, error_text, label = field
                error_text.set(message)
                control.configure(style="Nutrition.Invalid.TEntry" if message else "Nutrition.Profile.TEntry")
                if message:
                    label.pack(anchor="w", fill="x", pady=(3, 0))
                else:
                    label.pack_forget()
        return valid

    def _ensure_profile_visible(self, widget):
        self._ensure_journal_visible(widget)

    def _show_profile_error(self):
        if not hasattr(self, "profile_section"):
            return
        if not self._profile_expanded:
            self.toggle_profile_details()
        self.update_idletasks()
        for control, message, _label in self._profile_error_fields.values():
            if message.get():
                self._ensure_profile_visible(control)
                control.focus_set()
                break

    def update_profile(self, *_):
        if self._is_loading:
            return
        if not self._validate_profile_inputs():
            if hasattr(self, "nut_bmr") and hasattr(self, "nut_tdee"):
                self._clear_nutrition_estimates("Check the highlighted profile fields before using nutrition references.")
                self.disp_bmi.set("--")
                self.bmi_label.configure(style="Nutrition.Muted.TLabel")
            self._mark_unsaved()
            return False
        self.calculate_nutrition()
        return self.save_temp_data_silent()

    def _write_profile_updates(self, workbook):
        return write_profile_updates(workbook, self._pending_profile_updates)

    def build_meal_section(self, meal_name):
        frame_container = ttk.Labelframe(self.content,
                                         text=f"{meal_name.upper()}   •   FOOD LOG",
                                         style="Nutrition.Section.TLabelframe")
        frame_container.pack(fill="x", padx=UI_PAGE_PAD, pady=(0, UI_SECTION_GAP))
        
        self.meal_sections[meal_name] = frame_container
        table = HorizontalTableFrame(frame_container)
        table.pack(fill="x", padx=UI_CARD_PAD, pady=(UI_SPACE_SM, UI_SPACE_SM))
        self.meal_table_frames[meal_name] = table
        container = table.inner
        self.meal_containers[meal_name] = container
        
        headers = [
            "Food Item", "Amount (g/ml)", "kcal", "Protein (g)", 
            "Carbs (g)", "Fat (g)", "Fiber (g)", "Action"
        ]
        
        for i, header_text in enumerate(headers): 
            align = "e" if 1 <= i <= 6 else "w"
            pad = (10, 2) if i == 7 else 2
            
            label = ttk.Label(container, text=header_text, font=(UI_FONT, 10, "bold"),
                              style="Nutrition.Heading.TLabel", anchor=align)
            label.grid(row=0, column=i, sticky="we", padx=pad, pady=UI_SPACE_SM)
            
        container.grid_columnconfigure(0, weight=1, minsize=180)
        for i in range(1, 7):
            container.grid_columnconfigure(i, weight=0, minsize=72)
        container.grid_columnconfigure(7, weight=0, minsize=140)
        
        subtotal_label = ttk.Label(container, text=f"{meal_name} Subtotal:", font=(UI_FONT, 10, "bold"))
        subtotal_label.grid(row=1000, column=0, columnspan=2, sticky="w",
                            padx=UI_SPACE_XS, pady=(UI_SPACE_LG, UI_SPACE_SM))
        
        for i, macro_key in enumerate(MACROS, start=2): 
            macro_label = ttk.Label(
                container, 
                textvariable=self.subtotals[meal_name][macro_key], 
                font=(UI_FONT, 10, "bold"), 
                anchor="e"
            )
            macro_label.grid(row=1000, column=i, sticky="we",
                                 padx=UI_SPACE_XS, pady=(UI_SPACE_LG, UI_SPACE_SM))
            
        self.add_food_row(container, meal_name)

    def build_grand_total_section(self):
        frame = ttk.Frame(self.footer)
        frame.pack(fill="x", padx=UI_PAGE_PAD, pady=(UI_SPACE_XS, 0))
        self._footer_totals = ttk.Frame(frame)
        self._footer_totals.pack(side="right")
        self._footer_caption = ttk.Label(self._footer_totals, text="Logged totals:",
                                         style="Nutrition.Heading.TLabel", font=(UI_FONT, 10, "bold"))
        self._footer_caption.grid(row=0, column=0, sticky="e", padx=(0, UI_SPACE_MD))
        names = {"cals": "kcal", "pro": "Protein (g)", "carbs": "Carbs (g)", "fat": "Fat (g)", "fib": "Fiber (g)"}
        self._footer_total_groups = []
        for column, key in enumerate(MACROS, start=1):
            group = ttk.Frame(self._footer_totals)
            group.grid(row=0, column=column, sticky="e", padx=(UI_SPACE_SM, 0), pady=2)
            self._footer_total_groups.append(group)
            caption = ttk.Label(group, text=names[key], style="Nutrition.Muted.TLabel", font=(UI_FONT, 10))
            caption.pack(side="left", padx=(0, 5))
            if key == "cals":
                self._footer_energy_caption = caption
            label = ttk.Label(group, textvariable=self.grand_totals[key], font=(UI_FONT, 11, "bold"),
                              style="Nutrition.Value.TLabel")
            label.pack(side="left")
            self.ui_gt_lbls[key] = label
        HoverHelp(self._footer_totals, "Logged daily totals for all three meals; excludes estimated unlogged calories.")

    def build_action_buttons(self):
        self._footer_bar = bar = ttk.Frame(self.footer)
        bar.pack(fill="x", padx=UI_PAGE_PAD, pady=(0, UI_SPACE_XS))
        bar.grid_columnconfigure(1, weight=1)
        self.developer_credit = developer_credit_label(bar)
        self.developer_credit.grid(row=0, column=0, sticky="w", padx=(0, UI_SPACE_MD))
        self._footer_actions = actions = ttk.Frame(bar)
        actions.grid(row=0, column=1, sticky="e")
        actions.grid_columnconfigure(1, weight=1)
        self._footer_status = status = ttk.Frame(actions)
        status.grid(row=0, column=0, sticky="w", padx=(0, UI_SPACE_SM))
        self._footer_exports = exports = ttk.Frame(actions)
        exports.grid(row=0, column=1, sticky="e")
        self.save_status_label = ttk.Label(status, textvariable=self._save_status_text,
                                           style="Nutrition.Muted.TLabel", font=(UI_FONT, 10))
        self.save_status_label.pack(side="left", padx=(0, UI_SPACE_SM))
        self.reload_button = ttk.Button(status, text="Reload Workbook", command=self.reload_database,
                                         style="Nutrition.Compact.TButton")
        self.jpg_screenshot_button = ttk.Button(exports, text="Generate JPG Snapshot", command=self.generate_jpg_screenshot,
                                             bootstyle="outline-success", padding=(8, 3))
        self.jpg_screenshot_button.pack(side="right")
        self.html_report_button = ttk.Button(exports, text="Generate HTML Report", command=self.generate_report,
                                             bootstyle="success", padding=(8, 3))
        self.html_report_button.pack(side="right", padx=(0, UI_SPACE_SM))
        bar.bind("<Configure>", lambda _event: self._layout_fixed_regions(), add="+")
        status.bind("<Configure>", lambda _event: self._layout_fixed_regions(), add="+")
        exports.bind("<Configure>", lambda _event: self._layout_fixed_regions(), add="+")
        self._footer_totals.master.bind("<Configure>", lambda _event: self._layout_fixed_regions(), add="+")

    def _popup_font(self, size=11, weight="normal"):
        return (UI_FONT, max(9, round(size * self._zoom_percent / 100)), weight)

    def _layout_fixed_regions(self, event=None):
        if event is not None and event.widget is not self:
            return
        if not hasattr(self, "_footer_exports"):
            return
        scale = self._zoom_percent / 100
        gap = round(UI_SPACE_SM * scale)
        status_row = int(self._footer_status.winfo_reqwidth() + self._footer_exports.winfo_reqwidth() + gap
                         > self._footer_bar.winfo_width())
        self._footer_status.grid_configure(row=status_row, column=0, columnspan=2 if status_row else 1,
                                            sticky="e" if status_row else "w", padx=0 if status_row else (0, gap))
        available = max(1, self._footer_totals.master.winfo_width())
        widths = [group.winfo_reqwidth() + gap for group in self._footer_total_groups]
        # Natural widths keep totals together at the right; wrap only if needed.
        compact = sum(widths) + self._footer_caption.winfo_reqwidth() + round(UI_SPACE_MD * scale) > available
        self._footer_energy_caption.configure(text="Logged kcal" if compact else "kcal")
        if compact:
            self._footer_caption.grid_remove()
        else:
            self._footer_caption.grid()
        widths[0] = self._footer_total_groups[0].winfo_reqwidth() + gap
        row, column, used = 0, int(not compact), 0
        for group, width in zip(self._footer_total_groups, widths):
            if used and used + width > available:
                row, column, used = row + 1, 0, 0
            group.grid_configure(row=row, column=column, padx=(gap, 0), pady=2)
            column += 1
            used += width
        credit_row = int(self.developer_credit.winfo_reqwidth() + self._footer_actions.winfo_reqwidth()
                         + round(UI_SPACE_MD * scale) > self._footer_bar.winfo_width())
        self.developer_credit.grid_configure(row=credit_row, column=0, columnspan=2 if credit_row else 1,
                                            sticky="e" if credit_row else "w")

    def _mark_unsaved(self, *_):
        if not self._is_loading:
            self._set_save_status(True)

    def _has_pending_edits(self):
        for rows in self.row_data.values():
            for row in rows:
                if row.get("_edit_before"):
                    continue
                before = row.get("_edit_before")
                if before and (row["food"].get(), row["amount"].get()) != (before["food"], before["amount"]):
                    return True
                if not row.get("_committed", False) and (row["food"].get() or row["amount"].get()):
                    return True
        return False

    def _finish_pending_rows(self):
        for meal, rows in self.row_data.items():
            for row in list(rows):
                if row.get("_edit_before") is not None or (not row.get("_committed", False) and (row["food"].get() or row["amount"].get())):
                    if not self._validate_meal_row(row):
                        row["_widgets"][0].focus_set()
                        return False
                    row["_on_add"](persist=False)
        return True

    def _validate_meal_row(self, row):
        food, quantity = row["food"].get().strip(), row["amount"].get().strip()
        error = ""
        if food not in self.food_db and not (row.get("_loaded_identity") == (food, quantity) and food and quantity):
            error = "Select a saved food."
        else:
            try:
                nonnegative_number(quantity, "quantity", positive=True)
            except (ValueError, TypeError):
                error = "Enter a quantity above zero."
        if "error" in row:
            row["error"].set(error)
            row["_widgets"][0].configure(style="Nutrition.Invalid.TEntry" if error.startswith("Select") else "TEntry")
            row["_widgets"][1].configure(style="Nutrition.Invalid.TEntry" if error.startswith("Enter") else "TEntry")
            if error:
                row["_error_label"].pack(side="top", anchor="w", before=row["_button_frame"])
            else:
                row["_error_label"].pack_forget()
        return not error

    def _move_meal_row(self, meal, row, offset):
        if row not in self.row_data[meal]:
            return "break"
        current = self.row_data[meal].index(row)
        destination = current + offset
        if self._reorder_meal_row(meal, current, destination):
            self.row_data[meal][destination]["_drag_handle"].focus_set()
        return "break"

    def delete_food_row(self, widgets, meal_name, row_vars):
        if self._meal_drag is not None:
            self._cancel_meal_drag()
        self._release_meal_row_layout(self.meal_containers[meal_name], row_vars)
        for widget in widgets: 
            if widget.winfo_exists(): 
                widget.destroy()
                
        if row_vars in self.row_data[meal_name]: 
            self.row_data[meal_name].remove(row_vars)
            
        self.update_all_totals()
        self.save_temp_data_silent() 

    def _meal_can_reorder(self, meal_name, row_vars):
        """Keep the historical date lock effective for mouse-driven ordering."""
        if self._is_loading or row_vars not in self.row_data.get(meal_name, ()):
            return False
        rows = self.row_data[meal_name]
        if row_vars is rows[-1] or len(rows) < 3:
            return False  # the trailing input row is never draggable
        if not row_vars["food"].get().strip() or not row_vars["amount"].get().strip():
            return False
        try:
            date = datetime.datetime.strptime(self.date_var.get(), "%d%b%Y").date()
        except ValueError:
            return False
        if date < datetime.date.today():
            return self._backdated_edit_context == (self.date_var.get(), self.prof_name.get())
        return True

    def _reorder_meal_row(self, meal_name, from_index, to_index):
        """Shift complete food records, including frozen historical macros.

        Row widgets keep their original grid positions: replacing their StringVars
        avoids destroying entries, disrupting Tk focus, or creating a new row.
        """
        rows = self.row_data[meal_name]
        count = len(rows) - 1  # final element is the empty Add row
        if not (0 <= from_index < count and 0 <= to_index < count) or from_index == to_index:
            return False
        if not self._meal_can_reorder(meal_name, rows[from_index]):
            return False

        low, high = sorted((from_index, to_index))
        # Complete any pending edits before exchanging the underlying records.
        for row in rows[low:high + 1]:
            entry = row["_widgets"][0]
            if entry.winfo_manager() == "grid" and row["food"].get().strip() and row["amount"].get().strip():
                if not self._validate_meal_row(row):
                    return False
                row["_on_add"](persist=False)

        states = [{
            "food": row["food"].get(),
            "amount": row["amount"].get(),
            "snapshot": dict(row.get("_snapshot") or {}) or None,
            "loaded_identity": row.get("_loaded_identity"),
        } for row in rows[:count]]
        selected = states.pop(from_index)
        states.insert(to_index, selected)
        changed = rows[low:high + 1]
        for row in changed:
            row["_suspend_calc"] = True
        try:
            for i in range(low, high + 1):
                row, state = rows[i], states[i]
                row["food"].set(state["food"])
                row["amount"].set(state["amount"])
                row["_snapshot"] = state["snapshot"]
                row["_loaded_identity"] = state["loaded_identity"]
        finally:
            for row in changed:
                row["_suspend_calc"] = False
        for row in changed:
            row["_calculate_macros"]()
        self.update_all_totals()
        self.save_temp_data_silent()
        return True

    def _drag_destination_index(self, meal_name, pointer_root_y):
        """Find the closest populated row in a meal at a screen Y coordinate."""
        rows = self.row_data[meal_name][:-1]
        if not rows:
            return None
        container = self.meal_containers[meal_name]
        origin_y = container.winfo_rooty()
        return min(range(len(rows)), key=lambda i: abs(
            origin_y + container.grid_bbox(0, rows[i]["_grid_row"])[1]
            + container.grid_bbox(0, rows[i]["_grid_row"])[3] / 2 - pointer_root_y
        ))

    def _drag_start(self, event, meal_name, row_vars):
        if not self._meal_can_reorder(meal_name, row_vars):
            return "break"
        self._cancel_meal_drag()
        self.hide_autocomplete()
        self._meal_drag = {
            "meal": meal_name, "row": row_vars,
            "start_y": event.y_root, "root_y": event.y_root,
            "destination": self.row_data[meal_name].index(row_vars),
            "moved": False,
        }
        return "break"

    def _drag_mark_destination(self, data, dest):
        rows = self.row_data[data["meal"]]
        previous = data.get("destination")
        if previous == dest:
            return
        if previous is not None and 0 <= previous < len(rows) - 1:
            btn = rows[previous].get("_drag_handle")
            if btn is not None and btn.winfo_exists():
                btn.configure(image=self._meal_action_icon("drag"), bootstyle="outline-secondary")
        data["destination"] = dest
        if dest is not None and 0 <= dest < len(rows) - 1:
            btn = rows[dest].get("_drag_handle")
            if btn is not None and btn.winfo_exists():
                btn.configure(image=self._meal_action_icon("drop"), bootstyle="outline-info")

    def _drag_motion(self, event):
        data = self._meal_drag
        if data is None:
            return "break"
        data["root_y"] = event.y_root
        if not data["moved"] and abs(event.y_root - data["start_y"]) < 6:
            return "break"
        data["moved"] = True
        dest = self._drag_destination_index(data["meal"], event.y_root)
        self._drag_mark_destination(data, dest)
        if self._meal_drag_scroll_job is None:
            self._meal_drag_scroll_job = self.after(55, self._drag_autoscroll)
        return "break"

    def _drag_autoscroll(self):
        self._meal_drag_scroll_job = None
        data = self._meal_drag
        if not data or not data["moved"]:
            return
        canvas = self.main_frame.canvas
        if not canvas.winfo_exists():
            return
        y = data["root_y"]
        top = canvas.winfo_rooty()
        bottom = top + canvas.winfo_height()
        # The journal is the only scrollable pane; nutrition references stay fixed.
        if y < top + 46:
            canvas.yview_scroll(-18, "units")
        elif y > bottom - 46:
            canvas.yview_scroll(18, "units")
        self._drag_mark_destination(data, self._drag_destination_index(data["meal"], y))
        self._meal_drag_scroll_job = self.after(55, self._drag_autoscroll)

    def _cancel_meal_drag(self):
        if self._meal_drag_scroll_job is not None:
            self.after_cancel(self._meal_drag_scroll_job)
            self._meal_drag_scroll_job = None
        data = self._meal_drag
        self._meal_drag = None
        if data:
            for row in self.row_data.get(data["meal"], [])[:-1]:
                btn = row.get("_drag_handle")
                if btn is not None and btn.winfo_exists():
                    btn.configure(image=self._meal_action_icon("drag"), bootstyle="outline-secondary")

    def _drag_release(self, event):
        data = self._meal_drag
        if data is None:
            return "break"
        dest = self._drag_destination_index(data["meal"], event.y_root) if data["moved"] else None
        rows = self.row_data[data["meal"]]
        source = rows.index(data["row"]) if data["row"] in rows else None
        self._cancel_meal_drag()
        if source is not None and dest is not None and source != dest:
            self._reorder_meal_row(data["meal"], source, dest)
        return "break"

    def add_food_row(self, container, meal_name):
        existing_rows = self.row_data.get(meal_name, [])
        for row in existing_rows:
            if not row["food"].get().strip() or not row["amount"].get().strip():
                return None 
                
        row_idx = self.row_counters[meal_name]
        self.row_counters[meal_name] += 1
        
        row_vars = {}
        for key in ["food", "amount"] + MACROS:
            default_val = "--" if key not in ["food", "amount"] else ""
            row_vars[key] = tk.StringVar(value=default_val)
            
        row_vars["amount_disp"] = tk.StringVar(value="")
        row_vars["_snapshot"] = None
        row_vars["_nutrients"] = {key: None for key in MACROS}
        row_vars["_suspend_calc"] = False
        row_vars["_grid_row"] = row_idx
        row_vars["_committed"] = False
        row_vars["_edit_before"] = None
        row_vars["error"] = tk.StringVar(value="")
        self.row_data[meal_name].append(row_vars)

        def calculate_macros(*args):
            if row_vars.get("_suspend_calc"):
                return

            self._mark_unsaved()
            food_name = row_vars["food"].get().strip()
            amount_str = row_vars["amount"].get().strip()
            snapshot = row_vars.get("_snapshot")

            if not (snapshot and str(snapshot.get("food", "")).strip() == food_name
                    and str(snapshot.get("amount", "")).strip() == amount_str):
                row_vars["_snapshot"] = None
            try:
                nutrients, unit = meal_nutrients(food_name, amount_str, self.food_db, row_vars["_snapshot"])
                row_vars["amount_disp"].set(f"{amount_str}{unit}")
            except (KeyError, ValueError, TypeError, OverflowError):
                nutrients = {key: None for key in MACROS}
                row_vars["amount_disp"].set(amount_str)
            row_vars["_nutrients"] = nutrients
            for macro in MACROS:
                value = nutrients[macro]
                row_vars[macro].set(f"{value:.1f}" if value is not None else "--")
                
            self.update_all_totals(meal_name)

        row_vars["_calculate_macros"] = calculate_macros
            
        row_vars["food"].trace_add("write", calculate_macros)
        row_vars["amount"].trace_add("write", calculate_macros)
        
        food_entry = ttk.Entry(container, textvariable=row_vars["food"], width=24, font=(UI_FONT, 11))
        amount_entry = ttk.Entry(
            container, 
            textvariable=row_vars["amount"], 
            width=8, 
            validate='key', 
            validatecommand=self.vcmd_float, 
            justify="right"
        )
        for control in (food_entry, amount_entry):
            control.bind("<FocusIn>", lambda event: self._ensure_journal_visible(event.widget, meal_name))
        
        food_label = ttk.Label(container, textvariable=row_vars["food"], width=24, font=(UI_FONT, 11), anchor="w")
        amount_label = ttk.Label(container, textvariable=row_vars["amount_disp"], width=7, font=(UI_FONT, 11), anchor="e")
        
        action_frame = ttk.Frame(container)
        button_frame = ttk.Frame(action_frame)
        button_frame.pack(side="top", anchor="w")
        row_vars["_button_frame"] = button_frame
        entry_hint = ttk.Label(button_frame, text="Press Enter", style="Nutrition.Muted.TLabel", font=(UI_FONT, 10))
        entry_hint.pack(anchor="w")
        row_vars["_entry_hint"] = entry_hint
        row_vars["_error_label"] = ttk.Label(action_frame, textvariable=row_vars["error"],
                                             style="Nutrition.Warning.TLabel", wraplength=150, font=(UI_FONT, 10))
        # Icon-only buttons reduce the width of the Action column. Images are
        # embedded PNG assets (no Pillow dependency on the user's Mac).
        actions = (
            ("save", "outline-success", "Save changes to this food item", "normal"),
            ("edit", "outline-primary", "Edit food item or quantity", "disabled"),
            ("delete", "outline-danger", "Delete food item", "disabled"),
            ("drag", "outline-secondary", "Drag to reorder within this meal", "disabled"),
        )
        action_buttons = {}
        for action, color_style, hint, state in actions:
            btn = ttk.Button(
                button_frame, image=self._meal_action_icon("add" if action == "save" else action),
                text="Save" if action == "save" else "", compound="left",
                bootstyle=color_style, state=state, padding=(5, 4), takefocus=True,
            )
            HoverHelp(btn, hint)
            action_buttons[action] = btn
        cancel_btn = ttk.Button(button_frame, text="Cancel", style="Nutrition.Action.TButton")
        action_buttons["cancel"] = cancel_btn
        save_btn = action_buttons["save"]
        edit_btn = action_buttons["edit"]
        delete_btn = action_buttons["delete"]
        drag_btn = action_buttons["drag"]
        row_vars["_action_buttons"] = action_buttons
        row_vars["_drag_handle"] = drag_btn
        HoverHelp(drag_btn, "Drag to reorder, or focus this grip and press Up/Down")
        drag_btn.bind("<Up>", lambda _event: self._move_meal_row(meal_name, row_vars, -1))
        drag_btn.bind("<Down>", lambda _event: self._move_meal_row(meal_name, row_vars, 1))
        drag_btn.bind("<ButtonPress-1>", lambda e: self._drag_start(e, meal_name, row_vars))
        drag_btn.bind("<B1-Motion>", self._drag_motion)
        drag_btn.bind("<ButtonRelease-1>", self._drag_release)
        
        macro_labels = [ttk.Label(container, textvariable=row_vars[k], width=8, anchor="e", font=(UI_FONT, 11)) for k in MACROS]
        row_vars["_widgets"] = [food_entry, amount_entry, food_label, amount_label] + macro_labels + [action_frame]

        def show_cell(widget, column):
            widget.grid(row=row_idx, column=column, sticky="we", padx=2, pady=UI_MEAL_ROW_PAD)
            if self._zoom_percent != 100:
                self._zoom_widget(widget)

        def show_action(button, trailing_gap=True):
            button.pack(side="left", padx=(0, 3) if trailing_gap else 0)
            if self._zoom_percent != 100:
                self._zoom_widget(button)

        def show_saved_actions():
            entry_hint.pack_forget()
            save_btn.pack_forget()
            cancel_btn.pack_forget()
            show_action(edit_btn)
            show_action(delete_btn)
            show_action(drag_btn)
            edit_btn.configure(state="normal")
            delete_btn.configure(state="normal")
            drag_btn.configure(state="normal")

        def handle_add(*args, persist=True):
            if not self._is_loading and not self._validate_meal_row(row_vars):
                return "break"
            if row_vars["food"].get().strip() and row_vars["amount"].get().strip():
                food_entry.grid_remove()
                amount_entry.grid_remove()
                show_cell(food_label, 0)
                show_cell(amount_label, 1)
                row_vars["_committed"] = True
                row_vars["_edit_before"] = None
                show_saved_actions()
                new_widget = self.add_food_row(container, meal_name)
                if new_widget and not self._is_loading:
                    new_widget.focus_set()
                if persist:
                    self.save_temp_data_silent()
            return "break"

        def handle_edit(*args):
            if row_vars["_edit_before"] is None:
                row_vars["_edit_before"] = {
                    "food": row_vars["food"].get(), "amount": row_vars["amount"].get(),
                    "snapshot": deepcopy(row_vars.get("_snapshot")),
                    "loaded_identity": row_vars.get("_loaded_identity"),
                    "record": self._meal_log_from_row(row_vars),
                }
            food_label.grid_remove()
            amount_label.grid_remove()
            show_cell(food_entry, 0)
            show_cell(amount_entry, 1)
            for button in (edit_btn, delete_btn, drag_btn):
                button.pack_forget()
            save_btn.configure(state="normal")
            show_action(save_btn)
            show_action(cancel_btn, trailing_gap=False)
            drag_btn.configure(state="disabled")
            food_entry.focus_set()
            food_entry.icursor(tk.END)
            return "break"

        def handle_cancel(*args):
            before = row_vars.get("_edit_before")
            row_vars["_suspend_calc"] = True
            try:
                row_vars["food"].set(before["food"] if before else "")
                row_vars["amount"].set(before["amount"] if before else "")
                row_vars["_snapshot"] = deepcopy(before["snapshot"]) if before else None
                row_vars["_loaded_identity"] = before.get("loaded_identity") if before else None
                row_vars["_edit_before"] = None
            finally:
                row_vars["_suspend_calc"] = False
            row_vars["error"].set("")
            row_vars["_error_label"].pack_forget()
            food_entry.configure(style="TEntry")
            amount_entry.configure(style="TEntry")
            calculate_macros()
            if before:
                food_entry.grid_remove()
                amount_entry.grid_remove()
                show_cell(food_label, 0)
                show_cell(amount_label, 1)
                show_saved_actions()
            self.save_temp_data_silent()
            return "break"

        cancel_btn.configure(command=handle_cancel)
        amount_entry.bind("<Escape>", handle_cancel)
        row_vars["_on_cancel"] = handle_cancel
        row_vars["_on_edit"] = handle_edit

        row_vars["_on_add"] = handle_add
        save_btn.configure(command=handle_add)
        edit_btn.configure(command=handle_edit)
        amount_entry.bind("<Return>", handle_add)
        
        delete_btn.configure(command=lambda: self.delete_food_row(row_vars["_widgets"], meal_name, row_vars))

        def refresh_autocomplete():
            self._autocomplete_search_job = None
            search_term = food_entry.get().strip()
            if not search_term:
                return self.hide_autocomplete()
                
            term = search_term.casefold()
            matches = self._food_matches(term)
            if not matches: 
                return self.hide_autocomplete()
                
            if self.autocomplete_win and getattr(self, '_autocomplete_owner', None) is not food_entry:
                self.hide_autocomplete()
            if self.autocomplete_win is None:
                self.autocomplete_win = tb.Toplevel(food_entry)
                self._autocomplete_owner = food_entry
                self.autocomplete_win.wm_overrideredirect(True)
                self.autocomplete_win.attributes('-topmost', True)
            
            width = food_entry.winfo_width()
            height_calc = min(len(matches), 6) * round(25 * self._zoom_percent / 100) + 4
            x_pos = food_entry.winfo_rootx()
            y_pos = food_entry.winfo_rooty() + food_entry.winfo_height()
            self.autocomplete_win.geometry(popup_geometry(x_pos, food_entry.winfo_rooty(), food_entry.winfo_height(),
                                                         max(width, round(320 * self._zoom_percent / 100)), height_calc,
                                                         self.winfo_screenwidth(), self.winfo_screenheight()))
            
            if self.autocomplete_lb is None:
                self.autocomplete_lb = tk.Listbox(
                    self.autocomplete_win, font=self._popup_font(), relief="solid",
                    borderwidth=1, selectbackground="#0f3460", selectforeground="#ffffff",
                    activestyle="none")
                self.autocomplete_lb.pack(fill="both", expand=True)
            colors = tb.Style().colors
            self.autocomplete_lb.configure(font=self._popup_font(), background=colors.inputbg,
                                             foreground=colors.inputfg, selectbackground=colors.selectbg,
                                             selectforeground=colors.selectfg)
            self.autocomplete_lb.delete(0, tk.END)
            self._autocomplete_matches = matches
            for match in matches:
                info = self.food_db[match]
                cue = " · auto-add" if info.get("has_default") else ""
                self.autocomplete_lb.insert(tk.END, f"{match}  ·  {info['base_amount']:g}{info['unit']} · {info['cals']:g} kcal{cue}")
            self.autocomplete_lb.selection_set(0)
            
            def select_autocomplete_item(event=None):
                if not self.autocomplete_lb.curselection(): 
                    return
                selection = self._autocomplete_matches[self.autocomplete_lb.curselection()[0]]
                row_vars["food"].set(selection)
                self.hide_autocomplete()
                
                food_info = self.food_db[selection]
                if food_info.get("has_default"): 
                    base_amount = food_info['base_amount']
                    amount_str = f"{int(base_amount)}" if base_amount.is_integer() else str(base_amount)
                    row_vars["amount"].set(amount_str)
                    container.update_idletasks()
                    handle_add()
                else: 
                    amount_entry.focus_set()
                    food_entry.icursor(tk.END)
                    
            self.autocomplete_lb.bind("<ButtonRelease-1>", select_autocomplete_item)

        def on_key_release(event):
            if event.keysym in ('Up', 'Down', 'Return', 'Tab', 'Escape', 'Shift_L', 'Shift_R', 'Caps_Lock', 'Control_L', 'Alt_L', 'Alt_R'):
                return
            if self._autocomplete_search_job is not None:
                self.after_cancel(self._autocomplete_search_job)
            self._autocomplete_search_job = self.after(100, refresh_autocomplete)

        def on_key_press(event):
            if event.keysym == 'Escape':
                if self.autocomplete_win is not None or self._autocomplete_search_job is not None:
                    self.hide_autocomplete()
                    return "break"
                return handle_cancel()
            if not self.autocomplete_lb: 
                return None
                
            if event.keysym == 'Down':
                sel = self.autocomplete_lb.curselection()
                idx = sel[0] if sel else -1
                if idx >= 0: 
                    self.autocomplete_lb.selection_clear(idx)
                next_idx = min(self.autocomplete_lb.size() - 1, idx + 1)
                self.autocomplete_lb.selection_set(next_idx)
                self.autocomplete_lb.see(next_idx)
                return "break"
                
            elif event.keysym == 'Up':
                sel = self.autocomplete_lb.curselection()
                if sel and sel[0] > 0:
                    idx = sel[0]
                    self.autocomplete_lb.selection_clear(idx)
                    self.autocomplete_lb.selection_set(idx - 1)
                    self.autocomplete_lb.see(idx - 1)
                return "break"
                
            elif event.keysym == 'Escape':
                self.hide_autocomplete()
                return "break"
                
            return None

        food_entry.bind('<KeyRelease>', on_key_release)
        food_entry.bind('<KeyPress>', on_key_press)
        
        def handle_autocomplete_accept(event):
            if event.keysym == "Tab" and getattr(event, "state", 0) & 0x0001:
                self.hide_autocomplete()
                return None
            if self._autocomplete_search_job is not None:
                self.after_cancel(self._autocomplete_search_job)
                refresh_autocomplete()
            if self.autocomplete_lb and self.autocomplete_lb.size() > 0:
                selections = self.autocomplete_lb.curselection() or [0]
                selection = self._autocomplete_matches[selections[0]]
                row_vars["food"].set(selection)
                self.hide_autocomplete()
                
                food_info = self.food_db[selection]
                if food_info.get("has_default"): 
                    base_amount = food_info['base_amount']
                    amount_str = f"{int(base_amount)}" if base_amount.is_integer() else str(base_amount)
                    row_vars["amount"].set(amount_str)
                    container.update_idletasks()
                    handle_add()
                else: 
                    amount_entry.focus_set()
                    food_entry.icursor(tk.END)
                    
            elif (term := food_entry.get().strip()) in self.food_db:
                food_info = self.food_db[term]
                if food_info.get("has_default"): 
                    base_amount = food_info['base_amount']
                    amount_str = f"{int(base_amount)}" if base_amount.is_integer() else str(base_amount)
                    row_vars["amount"].set(amount_str)
                    container.update_idletasks()
                    handle_add()
                else: 
                    amount_entry.focus_set()
            else:
                return None if event.keysym == "Tab" else "break"
            return "break"

        food_entry.bind("<Return>", handle_autocomplete_accept)
        food_entry.bind("<Tab>", handle_autocomplete_accept)
        
        def handle_focus_out(event):
            def hide_if_still_outside():
                if getattr(self, '_autocomplete_owner', None) is food_entry and self.focus_get() is not food_entry:
                    self.hide_autocomplete()
            self.after(150, hide_if_still_outside)
        food_entry.bind('<FocusOut>', handle_focus_out)
        
        food_entry.grid(row=row_idx, column=0, sticky="we", padx=2, pady=UI_MEAL_ROW_PAD)
        amount_entry.grid(row=row_idx, column=1, sticky="we", padx=2, pady=UI_MEAL_ROW_PAD)
        
        for i, widget in enumerate(macro_labels, start=2): 
            widget.grid(row=row_idx, column=i, sticky="we", padx=2, pady=UI_MEAL_ROW_PAD)
            
        action_frame.grid(row=row_idx, column=7, sticky="w", padx=(10, 2), pady=UI_MEAL_ROW_PAD)
        if self._zoom_percent != 100:
            for widget in row_vars["_widgets"] + list(action_buttons.values()) + [entry_hint]:
                self._zoom_widget(widget)
        for widget in (food_entry, amount_entry, *action_buttons.values()):
            widget.bind("<Configure>", lambda _event: self._schedule_meal_row_layout(container, row_vars), add="+")
        self._schedule_meal_row_layout(container, row_vars)
        return food_entry

    def _schedule_meal_row_layout(self, container, row):
        if row.get("_layout_job") is None:
            row["_layout_job"] = self.after_idle(lambda: self._sync_meal_row_layout(container, row))

    def _release_meal_row_layout(self, container, row):
        """Remove reserved space when a row's widgets leave the journal."""
        if row.get("_layout_job") is not None:
            self.after_cancel(row["_layout_job"])
            row["_layout_job"] = None
        container.grid_rowconfigure(row["_grid_row"], minsize=0)

    def _sync_meal_row_layout(self, container, row):
        row["_layout_job"] = None
        frame = row["_button_frame"]
        if not container.winfo_exists() or not frame.winfo_exists():
            return
        buttons = row["_action_buttons"]
        save_width = buttons["save"].winfo_reqwidth()
        scale = self._zoom_percent / 100
        gap = round(3 * scale)
        saved_width = sum(buttons[key].winfo_reqwidth() + gap for key in ("edit", "delete", "drag"))
        width = max(saved_width, row["_entry_hint"].winfo_reqwidth(),
                    save_width + gap + buttons["cancel"].winfo_reqwidth())
        height = max(button.winfo_reqheight() for button in buttons.values())
        frame.pack_propagate(False)
        frame.configure(width=width, height=height)
        row_height = max(height, *(widget.winfo_reqheight() for widget in row["_widgets"][:4]))
        container.grid_rowconfigure(row["_grid_row"], minsize=row_height + 2 * round(UI_MEAL_ROW_PAD * scale))

    def _macro_total(self, key):
        return self._logged_totals.get(key, 0.0)

    def update_all_totals(self, changed_meal=None):
        if self._is_loading:
            return
        grand_totals = {key: 0.0 for key in MACROS}
        if changed_meal not in MEALS or any(meal not in self._meal_totals for meal in MEALS):
            changed_meals = MEALS
        else:
            changed_meals = [changed_meal]
        for meal in changed_meals:
            totals = {key: 0.0 for key in MACROS}
            for row in self.row_data[meal]:
                for key in MACROS:
                    value = row.get("_nutrients", {}).get(key)
                    if value is not None:
                        totals[key] += nonnegative_number(value, key)
            self._meal_totals[meal] = totals
            for key in MACROS:
                self.subtotals[meal][key].set(f"{totals[key]:.1f}")
        for meal in MEALS:
            for key in MACROS:
                grand_totals[key] += self._meal_totals[meal][key]
        self._logged_totals = grand_totals
        for key in MACROS:
            self.grand_totals[key].set(f"{grand_totals[key]:.1f}")
        self.update_progress_display()

    def _capture_daily_state(self, date, profile):
        """Snapshot the on-screen journal before persisting the workbook."""
        for rows in self.row_data.values():
            for row in rows:
                food, amount = row["food"].get().strip(), row["amount"].get().strip()
                if food and amount and row.get("_loaded_identity") != (food, amount):
                    try:
                        meal_nutrients(food, amount, self.food_db, row.get("_snapshot"))
                    except (KeyError, ValueError, TypeError, OverflowError) as exc:
                        raise ValueError(f"Invalid journal entry for {food!r}: select a saved food and enter a positive quantity") from exc
        if self._weight_edited:
            self._current_weight_recorded = bool(self.prof_weight.get().strip())
            self._weight_edited = False
        self.all_temp_logs[(date, profile)] = {
            meal: [record for row in self.row_data[meal]
                   for record in [self._meal_log_from_row(row)]
                   if record["food"] not in ("", "--") and record["amount"]]
            for meal in MEALS
        }
        body_fat = self.prof_bf.get().strip()
        if body_fat in ("0", "0.0"):
            body_fat = ""
        self.daily_profiles[(date, profile)] = {
            "gender": self.prof_gender.get(),
            "age": self.prof_age.get(),
            "height": self.prof_height.get(),
            "weight": self.prof_weight.get(),
            "activity": self.prof_activity.get(),
            "goal": self.prof_goal.get(),
            "adjustment": self.prof_adjustment.get(),
            "unlogged": self.prof_unlogged.get(),
            "bodyfat": body_fat,
            "weight_recorded": self._current_weight_recorded,
        }
        if date == datetime.date.today().strftime("%d%b%Y") and profile in self.profiles_db:
            updated = dict(self.daily_profiles[(date, profile)])
            updated.pop("weight_recorded", None)
            if self.profiles_db[profile] != updated:
                self.profiles_db[profile] = updated
                self._pending_profile_updates[profile] = updated

    def _sorted_log_records(self):
        return serialize_log_records(self.all_temp_logs, self.daily_profiles)

    @staticmethod
    def _log_record_key(values):
        return log_record_key(values)

    def _write_logs_sheet(self, workbook, date, profile):
        return write_logs_sheet(workbook, date, profile,
            self._get_ui_window_size() or self.geometry(), self._dark_mode,
            self._sorted_log_records())

    def _save_state_signature(self, date, profile):
        return json.dumps([date, profile, self._sorted_log_records()], sort_keys=True)

    def _set_save_status(self, unsaved, saving=False, error=False):
        pending = self._has_pending_edits()
        self._has_unsaved_changes = unsaved or pending
        self._save_error = error
        self.title("Nutrition Studio • Food & Fitness Journal" + (" — Unsaved changes" if self._has_unsaved_changes else ""))
        if hasattr(self, "_save_status_text"):
            message = "Saving…" if saving else "Save failed — changes retained" if error else "Unsaved changes" if self._has_unsaved_changes else "Saved"
            self._save_status_text.set(message)
            self.save_status_label.configure(style="Nutrition.Warning.TLabel" if self._has_unsaved_changes else "Nutrition.Muted.TLabel")
            if error or self._database_load_failed:
                self.reload_button.pack(side="left", padx=(0, UI_SPACE_SM))
            else:
                self.reload_button.pack_forget()

    def save_temp_data_silent(self, show_error=True, capture_current=True):
        """Save logs and pending profile edits together; failures retain in-memory data."""
        if self._is_loading:
            return True
        current_date = getattr(self, "last_date", None) or self.date_var.get().strip()
        current_prof = getattr(self, "last_profile", None) or self.prof_name.get().strip()
        if not current_date or not current_prof:
            return True
        try:
            if self._database_load_failed:
                raise ValueError("The complete workbook has not been loaded. Reload it successfully before saving.")
            if capture_current:
                if current_date == datetime.date.today().strftime("%d%b%Y") and not self._validate_profile_inputs():
                    self._set_save_status(True)
                    self._show_profile_error()
                    return False
                self._capture_daily_state(current_date, current_prof)
            signature = self._save_state_signature(current_date, current_prof)
            if self._workbook_revision is not None and workbook_revision(WORKBOOK_PATH) != self._workbook_revision:
                raise ValueError("The workbook changed outside this window. Reload it before saving to avoid overwriting other changes.")
            if signature == self._last_saved_state and not self._pending_profile_updates:
                self._set_save_status(False)
                return True
            self._set_save_status(True, saving=True)
            if hasattr(self, "save_status_label"):
                self.update_idletasks()
            self._workbook_revision = save_workbook_data(WORKBOOK_PATH,
                revision=self._workbook_revision, date=current_date, profile=current_prof,
                geometry=self._get_ui_window_size() or self.geometry(), dark_mode=self._dark_mode,
                log_records=self._sorted_log_records(), profile_updates=self._pending_profile_updates)
            self._pending_profile_updates.clear()
            self._last_saved_state = signature
            self._set_save_status(False)
            return True
        except Exception as exc:
            self._set_save_status(True, error=True)
            LOGGER.exception("Failed to save nutrition data")
            if show_error:
                messagebox.showerror("Save Error", f"Could not save nutrition data:\n{exc}\n\nYour unsaved changes remain in this window.")
            return False

    def apply_temp_data(self):
        curr_prof = self.prof_name.get().strip()
        curr_date = self.date_var.get()
        journal = decode_log_rows(getattr(self, "temp_data_cache", []), self.food_db)
        self.all_temp_logs = journal.logs
        self.daily_profiles = journal.profiles
        self.last_date = self.last_profile = None
        if not getattr(self, "temp_data_cache", []):
            self._ui_preferences_restored = True
            return self.switch_context(curr_date, curr_prof)
        if not self._ui_preferences_restored:
            for metadata in journal.metadata:
                try:
                    window_size = restored_window_size(metadata["geometry"],
                        self.winfo_screenwidth(), self.winfo_screenheight())
                    if window_size:
                        self.geometry(window_size)
                except (tk.TclError, ValueError):
                    LOGGER.debug("Ignoring invalid saved window geometry", exc_info=True)
                appearance = metadata["appearance"]
                if appearance in ("light", "dark") and (appearance == "dark") != self._dark_mode:
                    self.toggle_appearance()
        self._ui_preferences_restored = True
        target_prof = journal.last_profile
        if curr_prof and curr_prof in self.profiles_db:
            target_prof = curr_prof
        elif journal.meta_profile and journal.meta_profile in self.profiles_db:
            target_prof = journal.meta_profile
        if target_prof and target_prof in self.profiles_db:
            self.prof_name.set(target_prof)
        # Do not capture stale on-screen data back into newly loaded records.
        self.switch_context(self.date_var.get(), self.prof_name.get(), capture_old=False)

    def _persist_log_operation(self, target_date, profile, logs, profiles):
        old_logs, old_profiles = self.all_temp_logs, self.daily_profiles
        self.all_temp_logs, self.daily_profiles = logs, profiles
        if self.save_temp_data_silent(capture_current=False) is False:
            self.all_temp_logs, self.daily_profiles = old_logs, old_profiles
            return False
        self.date_var.set(target_date)
        self.switch_context(target_date, profile, capture_old=False)
        return True

    def duplicate_logs_to(self, target_date, profile):
        if not self._finish_pending_rows() or self.save_temp_data_silent() is False:
            return False
        source = (self.date_var.get(), profile)
        target = (target_date, profile)
        logs, profiles = deepcopy(self.all_temp_logs), deepcopy(self.daily_profiles)
        logs[target] = deepcopy(logs.get(source, {meal: [] for meal in MEALS}))
        if source in profiles:
            profiles[target] = deepcopy(profiles[source])
            # A copied profile value is not a new weight measurement.
            profiles[target]["weight_recorded"] = False
        return self._persist_log_operation(target_date, profile, logs, profiles)

    def switch_logs_with(self, target_date, profile):
        if not self._finish_pending_rows() or self.save_temp_data_silent() is False:
            return False
        source = (self.date_var.get(), profile)
        target = (target_date, profile)
        if not any(self.all_temp_logs.get(source, {}).values()) or not any(self.all_temp_logs.get(target, {}).values()):
            messagebox.showerror("Error", "Both dates must have existing food logs to perform a switch.")
            return False
        logs = deepcopy(self.all_temp_logs)
        logs[source], logs[target] = logs[target], logs[source]
        # Measurements belong to their recorded dates; exchange only meals.
        return self._persist_log_operation(target_date, profile, logs, deepcopy(self.daily_profiles))

    def clear_data(self):
        if not messagebox.askokcancel("Clear Logs", "Are you sure you want to clear the logs for this date?\n\nClick 'OK' to proceed or 'Cancel' to abort."):
            return
        if self.save_temp_data_silent() is False:
            return
        date, profile = self.date_var.get(), self.prof_name.get()
        logs, profiles = deepcopy(self.all_temp_logs), deepcopy(self.daily_profiles)
        logs.pop((date, profile), None)
        profiles.pop((date, profile), None)
        if self._persist_log_operation(date, profile, logs, profiles):
            messagebox.showinfo("Cleared", "Food logs and profile snapshot for this specific date have been reset.")

    def _jpg_screenshot_data(self):
        """Capture the selected client/date using the existing reference engine."""
        client = self.prof_name.get().strip()
        if not client:
            raise ValueError("Select a client before generating a snapshot")
        date = datetime.datetime.strptime(self.date_var.get(), "%d%b%Y")
        reference = compute_adult_nutrition_targets(
            weight_lbs=self.prof_weight.get(), height_cm=self.prof_height.get(), age=self.prof_age.get(),
            gender=self.prof_gender.get(), activity=self.prof_activity.get().strip(),
            goal=self.prof_goal.get().strip(), body_fat_percent=self.prof_bf.get().strip() or None)
        logged = {key: nonnegative_number(self._macro_total(key), key) for key in MACROS}
        unlogged = nonnegative_number(self.prof_unlogged.get() or 0, "estimated unlogged calories")
        intake = nonnegative_number(estimate_total_intake(logged["cals"], unlogged), "estimated total intake")
        weight, height = float(self.prof_weight.get()), float(self.prof_height.get())
        weight_kg = weight / LBS_TO_KG_RATIO
        bmi = weight_kg / (height / 100) ** 2
        category, _style = adult_bmi_category(bmi)
        profile = [f"Age: {self.prof_age.get()}  |  Gender: {self.prof_gender.get()}",
                   f"Height: {height:g} cm  |  Weight: {weight:g} lbs ({weight_kg:.1f} kg)",
                   f"BMI: {bmi:.1f} ({category})"]
        if self.prof_bf.get().strip():
            profile.append(f"Body fat: {float(self.prof_bf.get()):g}%")
        profile.extend((f"Activity: {self.prof_activity.get()}", f"Goal: {self.prof_goal.get()}"))
        meals = {}
        for meal in MEALS:
            meals[meal] = []
            for row in self.row_data[meal]:
                name, quantity = row["food"].get().strip(), row["amount"].get().strip()
                if name and quantity:
                    unit = (row.get("_snapshot") or {}).get("unit") or self.food_db.get(name, {}).get("unit", "g")
                    meals[meal].append({"food": name, "amount": f"{quantity}{unit}"})
        targets = reference["macros"]
        return {"client": client, "date": date.strftime("%d %b %Y"), "profile": profile, "meals": meals,
                "energy": [("BMR", f"{reference['bmr']:,.0f} kcal/day"),
                           ("TDEE", f"{reference['tdee']:,.0f} kcal/day"),
                           ("Logged calories", f"{logged['cals']:,.0f} kcal"),
                           ("Est. unlogged", f"{unlogged:,.0f} kcal")],
                "references": [("Energy (kcal)", f"{intake:,.0f}",
                                f"{reference['calorie_lower']:,.0f}-{reference['calorie_upper']:,.0f}",
                                f"{intake / targets['cals'] * 100:.0f}%"),
                               *[(label, f"{logged[key]:,.1f}", f"{targets[key]:,.1f}",
                                  f"{logged[key] / targets[key] * 100:.0f}%") for key, label in
                                 (("pro", "Protein (g)"), ("carbs", "Carbs (g)"),
                                  ("fat", "Fat (g)"), ("fib", "Fiber (g)"))]],
                "credit": DEVELOPER_CREDIT}

    def generate_jpg_screenshot(self):
        if not self._validate_profile_inputs():
            self._show_profile_error()
            return
        if not self._finish_pending_rows():
            return
        try:
            data = self._jpg_screenshot_data()
        except (ValueError, TypeError, OverflowError) as exc:
            messagebox.showwarning("Snapshot Unavailable", f"A valid adult profile and log date are required.\n\n{exc}")
            return
        safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", data["client"]).strip("._") or "Client"
        date = datetime.datetime.strptime(self.date_var.get(), "%d%b%Y").strftime("%Y%m%d")
        path = client_snapshot_directory(data["client"]) / f"{safe_name}_{date}_Snapshot.jpg"
        try:
            from nutrition_screenshot import save_screenshot_jpg
            save_screenshot_jpg(data, path)
        except (ImportError, OSError, ValueError) as exc:
            LOGGER.exception("Could not save JPG snapshot to %s", path)
            messagebox.showerror("Snapshot Save Error", f"Could not create the JPG snapshot:\n{path}\n\n{exc}")
            return
        webbrowser.open(path.resolve().as_uri())
        return path

    def _html_report_data(self):
        """Capture plain values once, keeping the renderer independent of Tk."""
        profile = {field: getattr(self, "prof_" + field).get()
                   for field in ("age", "gender", "height", "weight", "activity", "goal", "bf", "unlogged")}
        meals = {}
        for meal in MEALS:
            meals[meal] = []
            for row in self.row_data[meal]:
                food = row["food"].get().strip()
                meals[meal].append({
                    "food": food, "amount": row["amount"].get().strip(),
                    "unit": (row.get("_snapshot") or {}).get("unit") or self.food_db.get(food, {}).get("unit", "g"),
                    **{key: row[key].get() for key in MACROS},
                })
        return ReportData(
            client_name=self.prof_name.get(), date=self.date_var.get(), profile=profile,
            dark_mode=getattr(self, "_dark_mode", False),
            logged_totals={key: self._macro_total(key) for key in MACROS},
            target_macros=dict(self.target_macros), bmr=self.nut_bmr.get(), base_tdee=self.base_tdee,
            cals_lower=self.cals_lower, cals_upper=self.cals_upper,
            fat_lower_limit=self.fat_lower_limit, fat_upper_limit=self.fat_upper_limit,
            daily_profiles=deepcopy(self.daily_profiles), meals=meals,
            meal_totals=deepcopy(self._meal_totals),
            bmr_formula_name=getattr(self, "bmr_formula_name", "Mifflin-St Jeor"),
            bmr_formula_math=getattr(self, "bmr_formula_math", ""))

    def generate_report(self):
        if not self._validate_profile_inputs():
            self._show_profile_error()
            return
        if not self._finish_pending_rows():
            return
        client_name = self.prof_name.get()
        try:
            profile_age = float(self.prof_age.get())
        except (ValueError, TypeError):
            profile_age = None
        if profile_age is None or not math.isfinite(profile_age) or not (18 <= profile_age <= 120):
            messagebox.showwarning(
                "Adult Targets Unavailable",
                "Nutrition target reports require a complete valid adult profile (age 18+)."
            )
            return
        if not client_name or self.target_macros["cals"] <= 0:
            messagebox.showwarning("Missing Profile", "Please enter a valid adult profile and calculate macros before generating a report.")
            return

        data = self._html_report_data()
        try:
            html = render_html_report(data)
        except InvalidReportEnergy as exc:
            messagebox.showwarning("Invalid Energy Estimates", str(exc))
            return
        except ValueError as exc:
            LOGGER.exception("Could not render HTML report")
            messagebox.showerror("Report Error", str(exc))
            return
        report_date = self.date_var.get()
        try:
            date_compact = datetime.datetime.strptime(report_date, "%d%b%Y").strftime("%Y%m%d")
        except ValueError:
            date_compact = report_date

        safe_client_filename = re.sub(r"[^A-Za-z0-9._-]+", "_", client_name).strip("._") or "Client"
        report_filename = f"{safe_client_filename}_{date_compact}_Report.html"
        report_dir = client_report_directory(client_name)
        report_path = report_dir / report_filename

        try:
            report_dir.mkdir(parents=True, exist_ok=True)
            report_path.write_text(html, encoding="utf-8")
        except OSError as exc:
            LOGGER.exception("Could not save HTML report to %s", report_path)
            messagebox.showerror(
                "Report Save Error",
                f"Could not save the HTML report to:\n{report_path}\n\n{exc}"
            )
            return

        webbrowser.open(report_path.resolve().as_uri())


if __name__ == "__main__":
    app = NutritionTrackerApp()
    app.mainloop()
