"""Food and profile database management interface."""
from pathlib import Path
import datetime
import math
from tkinter import messagebox
import re
import shutil
import ttkbootstrap as tb
import tkinter as tk
from tkinter import font as tkfont
import ttkbootstrap as ttk
from nutrition_studio.ui.appearance import UI_SPACE_MD, UI_SPACE_SM, UI_SPACE_XS, developer_credit_label, nutrition_palette
from nutrition_studio.domain.calculations import ACTIVITY_MULTIPLIERS, nonnegative_number
from nutrition_studio.domain.metrics import NUTRIENTS
from nutrition_studio.domain.profiles import normalize_birthday, profile_age
from nutrition_studio.ui.widgets import dialog_size
from nutrition_studio.ui.birth_date import BirthDatePicker
from nutrition_studio.storage.workbook import PROFILE_FIELDS, BIRTHDAY_FIELD, TARGET_BODY_FAT_FIELD, normalize_header, atomic_save_workbook, workbook_revision
from nutrition_studio.storage.repository import is_sqlite
from nutrition_studio.storage.sqlite import editor_table, database_revision, save_editor_records

from nutrition_studio.diagnostics import get_logger

LOGGER = get_logger(__name__)


class DatabaseEditorWindow(tb.Toplevel):
    """A popup window that acts as an Excel-like grid editor for the Database."""
    def __init__(self, parent, sheet_name, xlsx_path):
        super().__init__(parent)
        self.parent = parent
        self.sheet_name = sheet_name
        self.xlsx_path = xlsx_path
        self._is_sqlite = is_sqlite(xlsx_path)
        if sheet_name == "Profiles":
            self.PROFILE_FIELDS = (*PROFILE_FIELDS, TARGET_BODY_FAT_FIELD, BIRTHDAY_FIELD)
        self.renames = {}
        self._search_refresh_job = None
        self.bind("<Destroy>", self._cancel_search_refresh, add="+")
        self.title(f"Database Management - {sheet_name}")
        
        preferred_width, preferred_height = (1250, 700) if self.sheet_name == "FoodItems" else (1250, 720)
        self.geometry(dialog_size(preferred_width, preferred_height, parent.winfo_screenwidth(), parent.winfo_screenheight()))
        self.bind("<Escape>", lambda _event: self.destroy())

        self.transient(parent)
        self.grab_set()
        
        try:
            if self._is_sqlite:
                self.wb = self.ws = None
                self._workbook_revision = database_revision(self.xlsx_path)
                self.data = editor_table(self.xlsx_path, self.sheet_name)
            else:
                import openpyxl
                self.wb = openpyxl.load_workbook(self.xlsx_path)
                self._workbook_revision = workbook_revision(self.xlsx_path)
                if self.sheet_name not in self.wb.sheetnames:
                    self.wb.create_sheet(self.sheet_name)
                self.ws = self.wb[self.sheet_name]
                self.data = list(self.ws.iter_rows(values_only=True))
        except Exception as e:
            LOGGER.exception("Failed to load database editor workbook")
            messagebox.showerror("Error", f"Failed to load database:\n{e}")
            self.destroy()
            return

        self.initialize_data()
        self.build_ui()

    # The editor exposes active fields; supported worksheet-only columns are
    # protected separately. Unknown columns are removed only after approval.
    FOOD_FIELDS = (
        ("Food Item", ("fooditem", "food", "name")),
        ("Quantity", ("quantity", "servingquantity", "servingamount", "serving", "amount",
                      "servingqty", "qty")),  # Legacy workbook header aliases.
        *((nutrient.food_header, nutrient.food_aliases) for nutrient in NUTRIENTS),
        ("Has Default", ("hasdefault", "default")),
        ("Hidden", ("hidden",)),
    )

    # Supported worksheet-only fields backing the Food Items ratio sorting.
    # Keep these in Excel even though the editor presents only nine editable
    # columns. Do not mistake a non-editable column for an unused column.
    FOOD_SORT_FIELDS = (
        ("KCAL per Quantity", ("kcalperquantity",)),
        ("KCAL per Protein", ("kcalperprotein",)),
        ("KCAL per Carbs", ("kcalpercarbs", "kcalpercarb")),
        ("KCAL per Fat", ("kcalperfat",)),
        ("KCAL per Fiber", ("kcalperfiber", "kcalperfibre")),
    )

    def initialize_data(self):
        if self.sheet_name == "Profiles":
            self._initialize_profile_data()
        elif self.sheet_name == "FoodItems":
            self._initialize_food_data()
        else:
            self.headers = []
            self.rows = []

    def _initialize_food_data(self):
        """Show editable food fields and track protected sorting columns."""
        self.headers = [field[0] for field in self.FOOD_FIELDS]
        self.rows = []
        self._food_raw_headers = []
        self._food_column_index = {}
        self._food_sort_column_index = {}
        self._food_original_rows = {}
        self._food_original_row_numbers = {}
        if not self.data:
            return
        header_idx = next((idx for idx, row in enumerate(self.data)
                           if any(self._profile_header_key(c) in ("calories", "calorieskcal", "kcal")
                                  for c in row)), 0)
        self._food_raw_headers = list(self.data[header_idx])
        by_key = {}
        for idx, header in enumerate(self._food_raw_headers):
            key = self._profile_header_key(header)
            if key and key not in by_key:
                by_key[key] = idx
        for display, aliases in self.FOOD_FIELDS:
            match = next((by_key[alias] for alias in aliases if alias in by_key), None)
            if match is not None:
                self._food_column_index[display] = match
        for label, aliases in self.FOOD_SORT_FIELDS:
            match = next((by_key[alias] for alias in aliases if alias in by_key), None)
            if match is not None:
                self._food_sort_column_index[label] = match

        food_idx = self._food_column_index.get("Food Item", 0)
        for row_number, record in enumerate(self.data[header_idx + 1:], start=header_idx + 2):
            if food_idx >= len(record) or not record[food_idx]:
                continue
            original_key = str(record[food_idx]).strip().lstrip("'").casefold()
            self._food_original_rows[original_key] = list(record)
            self._food_original_row_numbers[original_key] = row_number
            self.rows.append([
                str(record[idx]).strip().lstrip("'") if idx < len(record) and record[idx] is not None else ""
                for display in self.headers
                for idx in [self._food_column_index.get(display, len(record))]
            ])

    @staticmethod
    def _food_sort_ratio(calories, denominator):
        """Calorie-to-serving/nutrient ratio, or blank when undefined."""
        try:
            cals = float(str(calories).strip().lstrip("'"))
            unit_match = re.search(r"\d+(?:\.\d+)?", str(denominator))
            divisor = float(unit_match.group(0)) if unit_match else 0.0
            return round(cals / divisor, 8) if divisor > 0 else None
        except (ValueError, TypeError, ZeroDivisionError):
            return None

    def _food_sheet_rows(self, records):
        """Save nine editable fields AND every existing sorting ratio column.

        Preserve original ratio values for unchanged foods (including Excel
        formulas). When a food's quantities/macros change, refresh its ratios.
        The supported ratio columns are not added if the workbook lacks them.
        """
        source_sort_fields = [label for label, _aliases in self.FOOD_SORT_FIELDS
                              if label in self._food_sort_column_index]
        headings = [label for label, _aliases in self.FOOD_FIELDS]
        headings.extend(self._food_raw_headers[self._food_sort_column_index[label]]
                        for label in source_sort_fields)
        result = [headings]
        reverse_renames = {new: old for old, new in self.renames.items()}
        for output_row_number, record in enumerate(records, start=2):
            fields = [str(val).strip().lstrip("'") if val is not None else ""
                      for val in record]
            name = fields[0]
            old_name = reverse_renames.get(name, name)
            original_key = old_name.casefold()
            original = self._food_original_rows.get(original_key, [])
            nutrition_unchanged = all(
                self._profile_cell_matches(
                    original[self._food_column_index[label]]
                    if label in self._food_column_index
                    and self._food_column_index[label] < len(original) else None,
                    fields[i])
                for i, label in enumerate(self.headers[1:7], start=1)
            )
            active = [
                float(value) if idx in (2, 3, 4, 5, 6)
                and re.fullmatch(r"[+]?(?:\d+(?:\.\d*)?|\.\d+)", value)
                else value
                for idx, value in enumerate(fields)
            ]
            ratios = {
                "KCAL per Quantity": self._food_sort_ratio(fields[2], fields[1]),
                "KCAL per Protein": self._food_sort_ratio(fields[2], fields[3]),
                "KCAL per Carbs": self._food_sort_ratio(fields[2], fields[4]),
                "KCAL per Fat": self._food_sort_ratio(fields[2], fields[5]),
                "KCAL per Fiber": self._food_sort_ratio(fields[2], fields[6]),
            }
            for sort_position, label in enumerate(source_sort_fields, start=10):
                original_idx = self._food_sort_column_index[label]
                previous = original[original_idx] if original_idx < len(original) else None
                if nutrition_unchanged and previous is not None:
                    if isinstance(previous, str) and previous.startswith("="):
                        # Moving a food alphabetically can change its Excel row;
                        # translate relative formula references to the new row.
                        try:
                            from openpyxl.formula.translate import Translator
                            from openpyxl.utils import get_column_letter
                            old_row = self._food_original_row_numbers[original_key]
                            origin = f"{get_column_letter(original_idx + 1)}{old_row}"
                            target = f"{get_column_letter(sort_position)}{output_row_number}"
                            stored = Translator(previous, origin=origin).translate_formula(target)
                        except (KeyError, ValueError, TypeError, IndexError):
                            stored = ratios[label]
                    else:
                        stored = previous
                else:
                    stored = ratios[label]
                active.append(stored)
            result.append(active)
        return result

    # Keep the editor aligned with Client Profile, independently of columns
    # retained for compatibility with earlier versions of the workbook.
    PROFILE_FIELDS = PROFILE_FIELDS

    @staticmethod
    def _profile_header_key(header):
        return normalize_header(header)

    def _initialize_profile_data(self):
        """Display only fields supported by the main Client Profile editor.

        Source column indexes are retained until confirmed cleanup on save.
        """
        self.headers = [field[0] for field in self.PROFILE_FIELDS]
        self._profile_original_rows = {}
        self._profile_column_index = {}
        self._profile_prefix_rows = []
        self._profile_raw_headers = []
        self.rows = []
        if not self.data:
            return

        header_idx = next((idx for idx, row in enumerate(self.data)
                           if any(self._profile_header_key(c) == "name" for c in row)), 0)
        self._profile_prefix_rows = [list(r) for r in self.data[:header_idx]]
        self._profile_raw_headers = list(self.data[header_idx])
        by_key = {}
        for idx, header in enumerate(self._profile_raw_headers):
            key = self._profile_header_key(header)
            if key and key not in by_key:
                by_key[key] = idx
        for display, _stored, aliases in self.PROFILE_FIELDS:
            match = next((by_key[alias] for alias in aliases if alias in by_key), None)
            if match is not None:
                self._profile_column_index[display] = match

        name_idx = self._profile_column_index.get("Name", 0)
        for record in self.data[header_idx + 1:]:
            record = list(record)
            if name_idx >= len(record) or not record[name_idx]:
                continue
            name = str(record[name_idx]).strip().lstrip("'")
            self._profile_original_rows[name] = record
            self.rows.append([
                str(record[idx]).strip().lstrip("'") if idx < len(record) and record[idx] is not None else ""
                for display in self.headers
                for idx in [self._profile_column_index.get(display, len(record))]
            ])
            if "Birth date" in self.headers:
                column = self._profile_column_index.get("Birth date")
                birthday = record[column] if column is not None and column < len(record) else None
                if birthday not in (None, ""):
                    birthday = normalize_birthday(birthday)
                    self.rows[-1][self.headers.index("Birth date")] = birthday
                    self.rows[-1][self.headers.index("Age")] = profile_age({"birthday": birthday})

    @staticmethod
    def _profile_cell_matches(old, new):
        """Leave unchanged cell values (and their original Excel types) intact."""
        old_text = str(old if old is not None else "").strip().lstrip("'")
        new_text = str(new if new is not None else "").strip().lstrip("'")
        if old_text == new_text:
            return True
        try:
            return bool(old_text and new_text and float(old_text) == float(new_text))
        except ValueError:
            return False

    def _profile_sheet_rows(self, records):
        """Build the exact active profile schema, retaining original cell types."""
        source_headers = [field[1] for field in self.PROFILE_FIELDS]
        reverse_renames = {new: old for old, new in self.renames.items()}
        result = [
            [prefix[self._profile_column_index[display]]
             if display in self._profile_column_index
             and self._profile_column_index[display] < len(prefix) else None
             for display in self.headers]
            for prefix in self._profile_prefix_rows
        ]
        result.append(source_headers)
        for values in records:
            name = str(values[0]).strip().lstrip("'")
            original_name = reverse_renames.get(name, name)
            saved = self._profile_original_rows.get(original_name, [])
            output = []
            for col, display in enumerate(self.headers):
                idx = self._profile_column_index.get(display)
                previous = saved[idx] if idx is not None and idx < len(saved) else None
                text = str(values[col] if col < len(values) else "").strip().lstrip("'")
                if self._profile_cell_matches(previous, text):
                    output.append(previous)
                elif not text:
                    output.append(None)
                elif display == "Age":
                    output.append(int(text))
                elif display in ("Height (cm)", "Weight (lbs)",
                                 "Body Fat (%)", "Target Body Fat (%)", "Est. Unlogged Calories (kcal)"):
                    output.append(float(text))
                else:
                    output.append(text)
            result.append(output)
        return result

    def unused_excel_columns(self):
        """Return old 1-based column indexes and labels missing from the active schema."""
        if getattr(self, "_is_sqlite", False) is True:
            return []
        if self.sheet_name == "Profiles":
            raw = self._profile_raw_headers
            used = set(self._profile_column_index.values())
        elif self.sheet_name == "FoodItems":
            raw = self._food_raw_headers
            # Five KCAL-per-* fields support the Food Items sorting feature;
            # do not delete them merely because they aren't form inputs.
            used = set(self._food_column_index.values())
            used.update(self._food_sort_column_index.values())
        else:
            return []  # Historical Logs contain snapshots and must not be pruned.
        return [(index + 1, str(header).strip() if header is not None and str(header).strip()
                 else f"(unnamed column {index + 1})")
                for index, header in enumerate(raw) if index not in used]

    def _confirm_column_cleanup(self, columns):
        """Ask before deleting workbook columns, creating a restorable backup."""
        if not columns:
            return True
        names = "\n".join(f" • {name} (column {index})" for index, name in columns)
        return messagebox.askyesno(
            "Permanently Delete Unused Excel Columns",
            f"The {self.sheet_name} sheet contains {len(columns)} columns not used by "
            f"the current application:\n\n{names}\n\n"
            "These ENTIRE columns and their values will be permanently removed "
            "from nutrition_app.xlsx (not merely cleared).\n\n"
            "A timestamped copy of the original workbook will be saved "
            "beside it before changes are written.\n\n"
            "Continue with saving and deleting these columns?",
            parent=self,
        )

    def _backup_before_column_cleanup(self):
        """Require a successful backup before any permanent schema cleanup."""
        original = Path(self.xlsx_path)
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        dest = original.with_name(f"{original.stem}_before_column_cleanup_{stamp}{original.suffix}")
        shutil.copy2(original, dest)
        return dest

    def format_val_for_display(self, val, header):
        if val is None or str(val).strip() == "": 
            return ""
        
        val_str = str(val).strip().lstrip("'")
        keywords = ["weight", "protein", "carbs", "carb", "fat", "fiber", "fib"]
        if any(keyword in header.lower() for keyword in keywords):
            try:
                number = float(val_str)
                if math.isfinite(number):
                    return str(number)
            except ValueError:
                pass
        return val_str

    def build_ui(self):
        self.all_records = [[self.format_val_for_display(row[i] if i < len(row) else "", header)
                             for i, header in enumerate(self.headers)] for row in self.rows if any(row)]
        self.current_sort_macro = "Default"
        self._selected_record = None
        self._form_errors = {}
        buttons = ttk.Frame(self)
        buttons.pack(side="bottom", fill="x", padx=12, pady=8)
        self.form_panel = form_panel = ttk.Labelframe(self, text="Edit Selected Record / Add New")
        form_panel.pack(side="bottom", fill="x", padx=12, pady=(0, 8))
        filters = ttk.Frame(self)
        filters.pack(side="top", fill="x", padx=12, pady=(10, 4))
        table = ttk.Frame(self)
        table.pack(side="top", fill="both", expand=True, padx=12, pady=4)
        self.build_treeview(table)
        self.build_filters(filters)
        self.build_form(form_panel)
        self.build_action_buttons(buttons)

    def build_treeview(self, container):
        scroll_y = ttk.Scrollbar(container, orient="vertical")
        scroll_x = ttk.Scrollbar(container, orient="horizontal")
        self.tree = ttk.Treeview(
            container, 
            columns=self.headers, 
            show="headings", 
            yscrollcommand=scroll_y.set, 
            xscrollcommand=scroll_x.set,
            style="Nutrition.DB.Treeview",
        )
        
        scroll_y.config(command=self.tree.yview)
        scroll_x.config(command=self.tree.xview)
        scroll_y.pack(side="right", fill="y")
        scroll_x.pack(side="bottom", fill="x")
        self.tree.pack(side="left", fill="both", expand=True)

        self.apply_contrast_theme()

        measuring_font = tkfont.nametofont("TkDefaultFont")
        col_widths = {col: measuring_font.measure(col) + 30 for col in self.headers}

        for row in self.all_records:
            if any(row):
                for i, col in enumerate(self.headers):
                    if i < len(row):
                        val_str = str(row[i]) if row[i] is not None else ""
                        val_len = measuring_font.measure(val_str) + 30
                        if val_len > col_widths[col]: 
                            col_widths[col] = val_len

        for col in self.headers:
            col_lower = col.lower()
            
            if self.sheet_name == "Profiles":
                align = "w"
            else:
                align_right = ["quantity", "amount", "cal", "pro", "carb", "fat", "fib", "age", "height", "weight"]
                if any(k in col_lower for k in align_right):
                    align = "e"
                elif "default" in col_lower or "hidden" in col_lower:
                    align = "c"
                else:
                    align = "w"
                
            self.tree.heading(col, text=col, anchor="w" if self.sheet_name == "Profiles" else "center")
            self.tree.column(col, width=min(320, col_widths[col]), minwidth=70,
                             stretch="name" in col_lower or "food" in col_lower, anchor=align)

        self._tree_rows = {}
        for row_idx, row in enumerate(self.all_records):
            if any(row): 
                tags = ("evenrow" if row_idx % 2 == 0 else "oddrow",)
                formatted_values = ["" if x is None else str(x) for x in row]
                item = self.tree.insert("", "end", values=formatted_values, tags=tags)
                self._tree_rows[item] = (tuple(formatted_values), tags)
                
        self.tree.bind("<<TreeviewSelect>>", self.on_select)
        if self.sheet_name == "Profiles":
            order = ["Name", "Gender", "Birth date", "Age"]
            self.tree.configure(displaycolumns=[col for col in order if col in self.headers] +
                                [col for col in self.headers if col not in order])
            self.tree.bind("<Configure>", self._resize_profile_columns, add="+")
            self._resize_profile_columns()

    def _resize_profile_columns(self, event=None):
        """Measure maximum values, keeping numeric columns compact at any zoom."""
        face = tkfont.Font(font=self.parent._popup_font())
        heading = tkfont.Font(font=self.parent._popup_font(10, "bold"))
        scale = self.parent._zoom_percent / 100
        examples = {"Name": ["A reasonably long client name"], "Gender": ["Female"],
                    "Birth date": ["2000-12-31"], "Age": ["120"],
                    "Height (cm)": ["999.9"], "Weight (lbs)": ["999.9"],
                    "Body Fat (%)": ["99.9"], "Est. Unlogged Calories (kcal)": ["9999.9"],
                    "Activity Level": list(ACTIVITY_MULTIPLIERS),
                    "Goal": ["Lose Weight", "Maintain Weight", "Gain Weight"]}
        widths = {}
        for index, col in enumerate(self.headers):
            caption = "Unlogged (kcal)" if "unlogged" in col.lower() else col
            values = examples.get(col, []) + [str(row[index] or "") for row in self.all_records if index < len(row)]
            widths[col] = min(round(340 * scale), max(heading.measure(caption),
                              max((face.measure(value) for value in values), default=0)) + round(24 * scale))
            self.tree.heading(col, text=caption, anchor="w")
        available = (event.width if event is not None else self.tree.winfo_width()) - round(4 * scale)
        flexible = [col for col in ("Name", "Activity Level", "Goal") if col in widths]
        extra = max(0, available - sum(widths.values()))
        weight = sum(widths[col] for col in flexible)
        for col, preferred in widths.items():
            width = preferred + round(extra * preferred / weight) if col in flexible and weight else preferred
            self.tree.column(col, width=width, minwidth=preferred, stretch=False, anchor="w")

    def apply_contrast_theme(self):
        """Recolor *both* foreground and background of database rows."""
        if not hasattr(self, "tree") or not self.tree.winfo_exists():
            return
        palette = nutrition_palette(getattr(self.parent, "_dark_mode", False))
        style = tb.Style()
        style.configure("Nutrition.DB.Treeview", font=self.parent._popup_font(),
                        rowheight=round(28 * self.parent._zoom_percent / 100))
        style.configure("Nutrition.DB.Treeview.Heading", font=self.parent._popup_font(10, "bold"))
        self.tree.tag_configure("evenrow", background=palette["tree_even"],
                                foreground=palette["text"])
        self.tree.tag_configure("oddrow", background=palette["tree_odd"],
                                foreground=palette["text"])
        if self.sheet_name == "Profiles":
            self._resize_profile_columns()

    def build_filters(self, container):
        search = ttk.Frame(container)
        search.pack(fill="x")
        ttk.Label(search, text="Find by name", font=self.parent._popup_font(10),
                  style="Nutrition.Muted.TLabel").pack(side="left", padx=(0, 8))
        self.search_var = tk.StringVar()
        ttk.Entry(search, textvariable=self.search_var, width=28, font=self.parent._popup_font()).pack(side="left", fill="x", expand=True)
        self.search_var.trace_add("write", self._schedule_search_refresh)
        ttk.Button(search, text="Clear search", command=lambda: self.search_var.set(""),
                   style="Nutrition.Action.TButton").pack(side="left", padx=8)
        if self.sheet_name != "FoodItems":
            return
        direction = ttk.Frame(container)
        direction.pack(fill="x", pady=4)
        self.radio_var = tk.StringVar(value="Deficit")
        for text, value in (("Deficit · lower ratio first", "Deficit"), ("Surplus · higher ratio first", "Surplus")):
            ttk.Radiobutton(direction, text=text, variable=self.radio_var, value=value).pack(side="left", padx=(0, 14))
        self.radio_var.trace_add("write", lambda *_: self.refresh_tree())
        self._sort_description = tk.StringVar(value="Name order")
        ttk.Label(direction, textvariable=self._sort_description, style="Nutrition.Muted.TLabel").pack(side="left")
        sorts = ttk.Frame(container)
        sorts.pack(fill="x")
        for column, text in enumerate(("Default", "Calories", "Protein", "Carbs", "Fat", "Fiber")):
            sorts.grid_columnconfigure(column, weight=1)
            ttk.Button(sorts, text=text, style="Nutrition.Action.TButton",
                       command=lambda selected=text: self.sort_data(selected)).grid(row=0, column=column, sticky="ew", padx=3)

    def build_form(self, container):
        self.form_grid = ttk.Frame(container)
        self.form_grid.pack(fill="x", padx=12, pady=8)
        self.entries = {}
        self._form_fields = []
        self._form_groups = []
        self._form_layout_width = None
        self._form_caption = tk.StringVar(value="New record")
        ttk.Label(self.form_grid, textvariable=self._form_caption, style="Nutrition.Heading.TLabel",
                  font=self.parent._popup_font(10, "bold")).pack(anchor="w", pady=(0, 8))
        if self.sheet_name == "Profiles":
            ttk.Label(self.form_grid,
                      text="Birth date: choose Select… or type YYYY-MM-DD (for example, 1990-10-13). Age is calculated automatically.",
                      style="Nutrition.Muted.TLabel", font=self.parent._popup_font(10),
                      wraplength=1000).pack(anchor="w", pady=(0, 8))
        # Food inputs share one row; profiles retain their grouped layout.
        form_headers = list(self.headers)
        if self.sheet_name == "Profiles" and "Birth date" in form_headers:
            form_headers.remove("Birth date")
            form_headers.insert(form_headers.index("Age"), "Birth date")
        if self.sheet_name == "Profiles" and "Target Body Fat (%)" in form_headers:
            # Align wide controls with wide controls on the next row, allowing
            # short measurements to share compact columns at large zoom.
            form_headers = form_headers[:4] + [
                "Activity Level", "Goal", "Body Fat (%)", "Height (cm)",
                "Est. Unlogged Calories (kcal)", "Target Body Fat (%)", "Weight (lbs)"]
        split = len(self.headers) if self.sheet_name == "FoodItems" else 4
        widths = {"Food Item": 360, "Quantity": 95, "Calories": 85,
                  "Protein": 85, "Carbs": 85, "Fat": 85, "Fiber": 85,
                  "Has Default": 90, "Hidden": 70, "Name": 225,
                  "Gender": 110, "Birth date": 250, "Age": 65, "Height (cm)": 90,
                  "Weight (lbs)": 90, "Activity Level": 270, "Goal": 180,
                  "Body Fat (%)": 100, "Target Body Fat (%)": 160, "Est. Unlogged Calories (kcal)": 210}
        scale = self.parent._zoom_percent / 100
        caption_font = tkfont.Font(font=self.parent._popup_font(10))
        input_font = tkfont.Font(font=self.parent._popup_font())
        for index, col in enumerate(form_headers):
            if index in (0, split):
                group = ttk.Frame(self.form_grid)
                group.pack(fill="x")
                self._form_groups.append((group, []))
            field = ttk.Frame(group)
            width = round(widths.get(col, 100) * scale)
            field._nutrition_preferred_width = width
            field._nutrition_width_spacer = ttk.Frame(field, width=width, height=1)
            field._nutrition_width_spacer.pack(side="bottom")
            caption = "Birth date (YYYY-MM-DD)" if col == "Birth date" else col
            field._nutrition_caption = ttk.Label(field, text=caption, style="Nutrition.Muted.TLabel",
                                                 font=self.parent._popup_font(10), wraplength=width)
            field._nutrition_caption.pack(anchor="w", pady=(0, 4))
            variable = tk.StringVar(value="")
            lower = col.lower()
            flag_input = col in ("Has Default", "Hidden")
            short_input = flag_input or col == "Est. Unlogged Calories (kcal)"
            options = (["Male", "Female"] if "gender" in lower else
                       ["Lose Weight", "Maintain Weight", "Gain Weight"] if lower == "goal" else
                       list(ACTIVITY_MULTIPLIERS) if "activity" in lower else None)
            if col == "Birth date":
                holder = ttk.Frame(field)
                holder.pack(fill="x")
                self.birth_date_button = ttk.Button(holder, text="Select…", command=self.open_birth_date_calendar,
                                                     style="Nutrition.Action.TButton")
                self.birth_date_button.pack(side="right", padx=(round(6 * scale), 0))
                control = ttk.Entry(holder, textvariable=variable, width=1,
                                    font=self.parent._popup_font())
                control._nutrition_base_style = "TEntry"
            elif col == "Age" and "Birth date" in self.headers:
                control = ttk.Label(field, textvariable=variable, style="Nutrition.Muted.TLabel",
                                    font=self.parent._popup_font())
                control._nutrition_base_style = "Nutrition.Muted.TLabel"
            elif flag_input:
                control = ttk.Checkbutton(field, variable=variable, onvalue="Y", offvalue="",
                                          bootstyle="primary")
                control._nutrition_base_style = control.cget("style")
            elif options:
                control = ttk.Combobox(field, textvariable=variable, values=options, state="readonly", width=1,
                                       font=self.parent._popup_font())
                control.bind("<<ComboboxSelected>>", lambda event: event.widget.selection_clear())
                control._nutrition_base_style = "TCombobox"
            else:
                control = ttk.Entry(field, textvariable=variable,
                                    width=10 if short_input else 1,
                                    font=self.parent._popup_font())
                control._nutrition_base_style = "TEntry"
            control.pack(anchor="w", fill="none" if short_input else "x",
                         pady=(round(5 * scale), 0) if flag_input else 0)
            if options:
                control.bind("<FocusIn>", lambda event: event.widget.selection_clear())
            self.entries[col] = variable
            message = tk.StringVar(value="")
            error = ttk.Label(field, textvariable=message, style="Nutrition.Warning.TLabel",
                               font=self.parent._popup_font(10), wraplength=width)
            self._form_errors[col] = (control, message, error)
            field._nutrition_error_label = error
            if col == "Food Item":
                minimum = max(round(120 * scale), caption_font.measure(col) + 4)
            elif flag_input:
                minimum = max(caption_font.measure(col) + 4, control.winfo_reqwidth())
            else:
                sample = "YYYY-MM-DD" if col == "Birth date" else "1000ml" if col == "Quantity" else "0000.0"
                minimum = max(caption_font.measure(col) + 4, input_font.measure(sample) + 20)
                if col == "Birth date":
                    minimum += self.birth_date_button.winfo_reqwidth() + round(6 * scale)
            field._nutrition_min_width = minimum
            self._form_fields.append(field)
            self._form_groups[-1][1].append(field)
        self.form_grid.bind("<Configure>", self._layout_form_fields)
        if self.sheet_name == "Profiles" and "Birth date" in self.entries:
            self.entries["Birth date"].trace_add("write", self._refresh_form_age)
        if self.sheet_name == "FoodItems":
            minimum_width = sum(field._nutrition_min_width for field in self._form_fields)
            minimum_width += round(UI_SPACE_SM * scale) * (len(self._form_fields) - 1) + 48
            self.minsize(min(minimum_width, self.winfo_screenwidth() - 60), self.minsize()[1])

    def open_birth_date_calendar(self):
        picker = getattr(self, "_birth_date_picker", None)
        if picker is not None and picker.winfo_exists():
            picker.lift()
            return
        try:
            self._birth_date_picker = BirthDatePicker(self, self.entries["Birth date"])
        except ImportError:
            messagebox.showerror("Calendar Unavailable", "Install requirements.txt to use the calendar. You can also type Birth date as YYYY-MM-DD.", parent=self)

    def _layout_form_fields(self, _event=None):
        available = self.form_grid.winfo_width()
        if available <= 1 or available == self._form_layout_width:
            return
        self._form_layout_width = available
        if self.sheet_name == "FoodItems":
            self._layout_food_form_row(available)
            return
        gap = round(UI_SPACE_MD * self.parent._zoom_percent / 100)
        for _group, fields in self._form_groups:
            widths = [field._nutrition_preferred_width for field in fields]
            columns = len(fields)
            while columns > 1:
                required = sum(max(widths[column::columns]) for column in range(columns)) + gap * (columns - 1)
                if required <= available:
                    break
                columns -= 1
            for index, field in enumerate(fields):
                field.grid(row=index // columns, column=index % columns, sticky="nw",
                           padx=(0, gap if index % columns < columns - 1 else 0), pady=(0, 8))

    def _layout_food_form_row(self, available):
        """Keep nine inputs in one row, using spare width for the food name."""
        gap = round(UI_SPACE_SM * self.parent._zoom_percent / 100)
        fields = self._form_fields
        budget = available - gap * (len(fields) - 1)
        widths = [max(field._nutrition_preferred_width, field._nutrition_min_width) for field in fields]
        capacity = [width - field._nutrition_min_width for field, width in zip(fields[1:], widths[1:])]
        excess = max(0, sum(widths[1:]) + fields[0]._nutrition_min_width - budget)
        if excess and sum(capacity):
            ratio = min(1, excess / sum(capacity))
            widths[1:] = [width - math.ceil(slack * ratio) for width, slack in zip(widths[1:], capacity)]
        widths[0] = max(fields[0]._nutrition_min_width, budget - sum(widths[1:]))
        for column, (field, width) in enumerate(zip(fields, widths)):
            field._nutrition_width_spacer.configure(width=width)
            field._nutrition_caption.configure(wraplength=width)
            field._nutrition_error_label.configure(wraplength=width)
            field.grid(row=0, column=column, sticky="nw",
                       padx=(0, gap if column < len(fields) - 1 else 0), pady=(0, 8))

    def build_action_buttons(self, container):
        actions = (("Clear Form", self.clear_form), ("Add New Record", self.add_record),
                   ("Update Selected", self.update_record), ("Delete Selected", self.delete_record),
                   ("Save to Database & Close", self.save_and_close))
        scale = self.parent._zoom_percent / 100
        gap = round(UI_SPACE_XS * scale)
        self.action_buttons = []
        for index, (text, command) in enumerate(actions):
            container.grid_columnconfigure(index, weight=1)
            options = ({"style": "Nutrition.Action.TButton"} if text == "Save to Database & Close" else
                       {"bootstyle": "outline-danger" if text == "Delete Selected" else "secondary"})
            button = ttk.Button(container, text=text, command=command,
                                padding=(round(UI_SPACE_SM * scale), round(5 * scale)), **options)
            button.grid(row=0, column=index, sticky="ew", padx=gap, pady=3)
            self.action_buttons.append(button)
        developer_credit_label(container, self.parent._popup_font(9)).grid(
            row=1, column=0, columnspan=len(actions), sticky="e", padx=gap, pady=(3, 0))
        # Keep every label readable when the editor is narrowed manually.
        minimum_width = sum(button.winfo_reqwidth() + 2 * gap for button in self.action_buttons) + 24
        self.minsize(max(self.minsize()[0], min(minimum_width, self.winfo_screenwidth() - 60)),
                     self.minsize()[1])

    def sort_data(self, macro):
        self.current_sort_macro = macro
        self.refresh_tree()

    def _cancel_search_refresh(self, event=None):
        if event is not None and event.widget is not self:
            return
        job = getattr(self, "_search_refresh_job", None)
        if job is not None:
            self.after_cancel(job)
            self._search_refresh_job = None

    def _schedule_search_refresh(self, *_):
        self._cancel_search_refresh()
        if not self.search_var.get().strip():
            self.refresh_tree()
        else:
            self._search_refresh_job = self.after(150, self._refresh_search_results)

    def _refresh_search_results(self):
        self._search_refresh_job = None
        self.refresh_tree()

    def refresh_tree(self):
        self._cancel_search_refresh()
        macro = getattr(self, 'current_sort_macro', "Default")
        
        def get_idx(keywords):
            for i, header in enumerate(self.headers):
                if any(kw in header.lower() for kw in keywords): 
                    return i
            return -1
            
        indices = {
            "amount": get_idx(["quantity", "amount", "serving"]),
            "cal": get_idx(["cal"]),
            "pro": get_idx(["pro"]),
            "carb": get_idx(["carb"]),
            "fat": get_idx(["fat"]),
            "fib": get_idx(["fib"]),
            "name": get_idx(["food item", "name"])
        }

        def get_val(row, idx):
            if 0 <= idx < len(row):
                try: 
                    return float(re.sub(r'[^\d.]', '', str(row[idx])))
                except ValueError: 
                    pass
            return 0.0

        selected = self.tree.selection()
        selected_values = list(self.tree.item(selected[0], "values")) if selected else getattr(self, "_selected_record", None)
        search = self.search_var.get().strip().casefold() if hasattr(self, "search_var") else ""
        if hasattr(self, "_sort_description"):
            self._sort_description.set("Name order" if macro == "Default" else "kcal / serving quantity" if macro == "Calories" else f"kcal / gram of {macro.lower()}")
        filtered_rows = []
        for row in self.all_records:
            if search and search not in str(row[0]).casefold():
                continue
            include_row = True
            sort_val = 0
            
            if macro == "Default":
                if 0 <= indices["name"] < len(row):
                    sort_val = str(row[indices["name"]]).lower()
                else:
                    sort_val = ""
            else:
                if macro == "Calories":
                    amount = get_val(row, indices["amount"])
                    cals = get_val(row, indices["cal"])
                    
                    if amount > 0:
                        sort_val = cals / amount
                    else:
                        include_row = False 
                else:
                    cals = get_val(row, indices["cal"])
                    if macro == "Carbs":
                        macro_val = get_val(row, indices["carb"])
                    else:
                        macro_val = get_val(row, indices[macro[:3].lower()])
                        
                    if macro_val > 0:
                        sort_val = cals / macro_val
                    else:
                        include_row = False 

            if include_row:
                filtered_rows.append((sort_val, row))

        is_reverse = False if macro == "Default" else not (getattr(self, 'radio_var', None) and self.radio_var.get() == "Deficit")
        filtered_rows.sort(key=lambda x: x[0], reverse=is_reverse)
        
        # Reuse rows that remain in the results, preserving their item identity.
        children = self.tree.get_children()
        existing_items = {}
        cached_rows = getattr(self, "_tree_rows", {})
        for index, item in enumerate(children):
            cached = cached_rows.get(item)
            values, tags = cached if cached is not None else (
                tuple(self.tree.item(item, "values")), tuple(self.tree.item(item, "tags")))
            existing_items[str(values[0]).casefold()] = (item, values, tags, index)
        retained = set()
        new_cache = {}
        for row_idx, (_, row) in enumerate(filtered_rows): 
            tags = ("evenrow" if row_idx % 2 == 0 else "oddrow",)
            rendered_values = tuple(str(value) for value in row)
            previous = existing_items.get(str(row[0]).casefold())
            if previous:
                item, values, old_tags, old_index = previous
                if values != rendered_values or old_tags != tags:
                    self.tree.item(item, values=row, tags=tags)
                if old_index != row_idx:
                    self.tree.move(item, "", row_idx)
            else:
                item = self.tree.insert("", row_idx, values=row, tags=tags)
            retained.add(item)
            new_cache[item] = (rendered_values, tags)
            if selected_values is not None and self._normalized_row(row) == self._normalized_row(selected_values):
                if self.tree.selection() != (item,):
                    self.tree.selection_set(item)
        removed = [item for item in children if item not in retained]
        if removed:
            self.tree.delete(*removed)
        self._tree_rows = new_cache
        if self.sheet_name == "Profiles" and hasattr(self, "_resize_profile_columns"):
            self._resize_profile_columns()

    def warn(self, col_name, requirement):
        field = getattr(self, "_form_errors", {}).get(col_name)
        if field:
            control, text, label = field
            text.set(f"Must be {requirement}.")
            control.configure(style="Nutrition.Invalid." + control._nutrition_base_style)
            label.pack(fill="x", pady=(3, 0))
            control.focus_set()
        else:
            messagebox.showwarning("Validation Error", f"'{col_name}' must be {requirement}.")
        return None

    def _refresh_form_age(self, *_):
        birthday = self.entries["Birth date"].get().strip()
        if birthday:
            try:
                self.entries["Age"].set(profile_age({"birthday": normalize_birthday(birthday)}))
            except ValueError:
                self.entries["Age"].set("")
        else:
            selected = getattr(self, "_selected_record", None)
            age = selected[self.headers.index("Age")] if selected and not selected[self.headers.index("Birth date")] else ""
            self.entries["Age"].set(age)

    def refresh_profile_ages(self):
        """Refresh an open Profiles window when the calendar day changes."""
        if self.sheet_name != "Profiles" or "Birth date" not in self.headers:
            return
        age_index, birthday_index = self.headers.index("Age"), self.headers.index("Birth date")
        for row in self.all_records:
            if row[birthday_index]:
                row[age_index] = profile_age({"birthday": row[birthday_index]})
        selected = getattr(self, "_selected_record", None)
        if selected and selected[birthday_index]:
            selected[age_index] = profile_age({"birthday": selected[birthday_index]})
        self._refresh_form_age()
        self.refresh_tree()

    def validate_and_format_record(self):
        for control, text, label in getattr(self, "_form_errors", {}).values():
            text.set("")
            label.pack_forget()
            control.configure(style=control._nutrition_base_style)
        if self.sheet_name == "Profiles" and "Birth date" in self.headers:
            birthday = self.entries["Birth date"].get().strip()
            if birthday:
                try:
                    birthday = normalize_birthday(birthday)
                except ValueError:
                    return self.warn("Birth date", "a valid YYYY-MM-DD date that is not in the future")
                self.entries["Birth date"].set(birthday)
                self.entries["Age"].set(profile_age({"birthday": birthday}))
            else:
                selected = getattr(self, "_selected_record", None)
                if not selected or selected[self.headers.index("Birth date")]:
                    return self.warn("Birth date", "a valid date in YYYY-MM-DD format")
        values = []
        for col in self.headers:
            val = self.entries[col].get().strip().lstrip("'")
            col_lower = col.lower()
            
            if ("name" in col_lower or "food item" in col_lower) and not val:
                return self.warn(col, "filled out")
            
            if (not val and "default" not in col_lower
                    and not any(k in col_lower for k in ["body fat", "bodyfat", "hidden", "unlogged", "birthday", "birth date"])):
                return self.warn(col, "filled out")

            if self.sheet_name == "Profiles":
                if col_lower == "age":
                    if not val.isdigit() or int(val) < (0 if "Birth date" in self.headers else 1):
                        return self.warn(col, "a positive whole number")
                elif "height" in col_lower or "weight" in col_lower:
                    try:
                        num = float(val)
                        if not math.isfinite(num) or num <= 0:
                            raise ValueError("nonpositive measurement")
                        val = f"{num:.1f}"
                    except ValueError:
                        return self.warn(col, "a positive number")
                elif "unlogged" in col_lower:
                    try:
                        num = float(val or "0")
                        if not math.isfinite(num) or num < 0:
                            raise ValueError("negative allowance")
                        val = f"{num:.1f}"
                    except ValueError:
                        return self.warn(col, "a nonnegative number")
                elif "body fat" in col_lower or "bodyfat" in col_lower:
                    if val:
                        try:
                            num = float(val)
                            if not math.isfinite(num) or not 0 < num < 100:
                                raise ValueError("invalid percentage")
                            if col_lower != "target body fat (%)":
                                val = f"{num:.1f}"
                        except ValueError:
                            return self.warn(col, "a percentage between 0 and 100, or blank")
                elif col_lower == "gender" and val not in ("Male", "Female"):
                    return self.warn(col, "either 'Male' or 'Female'")
                elif "activity" in col_lower and all(k not in val for k in ("Exercise", "Sedentary", "Athlete")):
                    return self.warn(col, "a valid Activity Level")
                elif col_lower == "goal" and val not in ("Lose Weight", "Maintain Weight", "Gain Weight"):
                    return self.warn(col, "a valid Goal")

            elif self.sheet_name == "FoodItems":
                if any(k in col_lower for k in ["quantity", "amount", "serving"]):
                    is_valid_format = (val.lower().endswith('g') or val.lower().endswith('ml'))
                    if is_valid_format:
                        numeric_part = val[:-1] if val.lower().endswith('g') else val[:-2]
                        if not re.fullmatch(r"[0-9]+", numeric_part) or int(numeric_part) <= 0:
                            is_valid_format = False
                    if not is_valid_format:
                        return self.warn(col, "a positive whole number ending with 'g' or 'ml'")
                elif any(k in col_lower for k in ["calories", "cal"]) and "kcal" not in col_lower:
                    try:
                        if not re.fullmatch(r"[0-9]+", val):
                            raise ValueError("not a whole number")
                        nonnegative_number(val, col)
                    except ValueError:
                        return self.warn(col, "a finite nonnegative whole number")
                elif any(k in col_lower for k in ["protein", "carbs", "fat", "fiber"]):
                    try: 
                        val = str(nonnegative_number(val, col))
                    except ValueError: 
                        return self.warn(col, "a finite nonnegative number")
                elif "default" in col_lower or "hidden" in col_lower:
                    if val.upper() not in ["Y", ""]: 
                        return self.warn(col, "'Y' or left blank")
                    val = val.upper()
            
            values.append(val) 
        return values

    def on_select(self, event):
        selected = self.tree.selection()
        if selected:
            values = self.tree.item(selected[0], "values")
            if getattr(self, "_selected_record", None) == list(values):
                return
            self._selected_record = list(values)
            if hasattr(self, "_form_caption"):
                self._form_caption.set(f"Editing: {values[0]}")
            for i, col in enumerate(self.headers): 
                value = values[i] if i < len(values) else ""
                if self.sheet_name == "FoodItems" and col in ("Has Default", "Hidden"):
                    value = "Y" if str(value).strip().lstrip("'").upper() in ("Y", "YES", "TRUE") else ""
                self.entries[col].set(value)

    def _has_duplicate_primary_key(self, values, exclude_values=None):
        primary_key = str(values[0]).strip().lstrip("'").casefold()
        excluded = [str(x).lstrip("'") for x in exclude_values] if exclude_values is not None else None
        for row in self.all_records:
            normalized_row = [str(x).lstrip("'") for x in row]
            if excluded is not None and normalized_row == excluded:
                continue
            if row and str(row[0]).strip().lstrip("'").casefold() == primary_key:
                return True
        return False

    @staticmethod
    def _normalized_row(values):
        """Compare displayed Treeview rows independent of Excel text prefixes."""
        return [str(value).lstrip("'") for value in values]

    def _commit_form_record(self, selected_item=None, selected_values=None):
        """Validate and add/update a food or profile without saving the workbook.

        The Add, Update, and Save & Close actions all share the same duplicate
        checks, rename handling, and record replacement rules.
        """
        values = self.validate_and_format_record()
        if not values:
            return False

        old_values = (list(self.tree.item(selected_item, "values"))
                      if selected_item is not None else selected_values)
        if self._has_duplicate_primary_key(values, exclude_values=old_values):
            messagebox.showwarning("Duplicate Detected", f"'{values[0]}' already exists.")
            return False

        if old_values is None:
            if self.sheet_name == "Profiles" and "Birth date" in self.headers and not values[self.headers.index("Birth date")]:
                self.warn("Birth date", "a valid date for a new profile")
                return False
            self.all_records.append(values)
        else:
            if self.sheet_name in ("FoodItems", "Profiles"):
                old_name = str(old_values[0]).strip().lstrip("'")
                new_name = str(values[0]).strip().lstrip("'")
                if old_name != new_name:
                    original_name = next(
                        (name for name, renamed in self.renames.items() if renamed == old_name),
                        old_name,
                    )
                    self.renames[original_name] = new_name

            normalized_old = self._normalized_row(old_values)
            for index, record in enumerate(self.all_records):
                if self._normalized_row(record) == normalized_old:
                    self.all_records[index] = values
                    break
        return True

    def add_record(self):
        if self._commit_form_record():
            self.refresh_tree()
            self.clear_form()

    def update_record(self):
        selected = self.tree.selection()
        if (selected or getattr(self, "_selected_record", None)) and self._commit_form_record(
                selected[0] if selected else None, selected_values=getattr(self, "_selected_record", None)):
            self.refresh_tree()
            self.clear_form()

    def delete_record(self):
        for item in self.tree.selection(): 
            old_values = list(self.tree.item(item, "values"))
            for i, r in enumerate(self.all_records):
                if self._normalized_row(r) == self._normalized_row(old_values):
                    del self.all_records[i]
                    break
            self.tree.delete(item)
            
        self.refresh_tree()
        self.clear_form()

    def clear_form(self):
        self._selected_record = None
        if hasattr(self, "_form_caption"):
            self._form_caption.set("New record")
        for control, text, label in getattr(self, "_form_errors", {}).values():
            text.set("")
            label.pack_forget()
            control.configure(style=control._nutrition_base_style)
        for var in self.entries.values(): 
            var.set("")
        self.tree.selection_remove(self.tree.selection())

    def save_and_close(self):
        # Commit an unfinished edit exactly as the Add/Update buttons would.
        primary_col = self.headers[0]
        if self.entries[primary_col].get().strip().lstrip("'"):
            selected = self.tree.selection()
            if not self._commit_form_record(selected[0] if selected else None,
                                            selected_values=getattr(self, "_selected_record", None)):
                return

        try:
            if getattr(self, "_is_sqlite", False) is True:
                records = sorted(self.all_records, key=lambda row: str(row[0]).casefold()) if self.sheet_name == "FoodItems" else list(self.all_records)
                save_editor_records(self.xlsx_path, self.sheet_name, records, self.renames, self._workbook_revision)
                if self.sheet_name == "Profiles" and self.parent.prof_name.get().strip() in self.renames:
                    self.parent.prof_name.set(self.renames[self.parent.prof_name.get().strip()])
                if self.parent.load_database():
                    self.destroy()
                return
            if workbook_revision(self.xlsx_path) != self._workbook_revision:
                raise ValueError("The workbook changed outside this editor. Reopen the editor before saving.")
            all_rows = list(self.all_records)
            columns_to_remove = self.unused_excel_columns()
            if columns_to_remove and not self._confirm_column_cleanup(columns_to_remove):
                return  # No workbook save and no column deletion without permission.
            if columns_to_remove:
                self._backup_before_column_cleanup()  # Abort on backup failure.

            if self.sheet_name == "FoodItems":
                food_idx = 0
                for i, h in enumerate(self.headers):
                    if "food" in h.lower() or "name" in h.lower():
                        food_idx = i
                        break
                all_rows.sort(key=lambda r: str(r[food_idx]).lstrip("'").lower() if len(r) > food_idx else "")

            # Physically remove each unused XLSX column from right to left.
            # Clearing cells alone would leave obsolete columns in the sheet.
            for column_index, _label in sorted(columns_to_remove, reverse=True):
                self.ws.delete_cols(column_index, 1)
            self.ws.delete_rows(1, self.ws.max_row)
            if self.sheet_name == "Profiles":
                for profile_row in self._profile_sheet_rows(all_rows):
                    self.ws.append(profile_row)
            elif self.sheet_name == "FoodItems":
                for food_row in self._food_sheet_rows(all_rows):
                    self.ws.append(food_row)
            
            if hasattr(self, 'renames') and self.renames and "Logs" in self.wb.sheetnames:
                ws_logs = self.wb["Logs"]
                entry_type_column = next((cell.column for cell in ws_logs[1]
                                          if normalize_header(cell.value) == "logentrytype"), None)
                for row in range(2, ws_logs.max_row + 1):
                    if self.sheet_name == "FoodItems":
                        if entry_type_column and str(ws_logs.cell(row, entry_type_column).value).strip().lstrip("'") == "custom":
                            continue
                        type_val = str(ws_logs.cell(row=row, column=3).value).strip().lstrip("'")
                        if type_val in ["Breakfast", "Lunch", "Dinner"]:
                            food_cell = ws_logs.cell(row=row, column=4)
                            food_val = str(food_cell.value).strip().lstrip("'")
                            if food_val in self.renames:
                                food_cell.value = f"'{self.renames[food_val]}"
                    elif self.sheet_name == "Profiles":
                        first_val = str(ws_logs.cell(row=row, column=1).value).strip().lstrip("'")
                        profile_col = 3 if first_val.upper() == "META" else 2
                        profile_cell = ws_logs.cell(row=row, column=profile_col)
                        profile_val = str(profile_cell.value).strip().lstrip("'")
                        if profile_val in self.renames:
                            profile_cell.value = self.renames[profile_val]

            atomic_save_workbook(self.wb, self.xlsx_path, self._workbook_revision)
            self._workbook_revision = workbook_revision(self.xlsx_path)
            if self.sheet_name == "Profiles" and self.renames:
                current_name = self.parent.prof_name.get().strip()
                if current_name in self.renames:
                    self.parent.prof_name.set(self.renames[current_name])
            if not self.parent.load_database():
                return
            # A successful Save & Close is its own confirmation. Avoid a modal
            # success dialog; validation and save errors remain visible.
            self.destroy()
            
        except Exception as e:
            LOGGER.exception("Failed to save database editor changes")
            messagebox.showerror("Save Error", f"Failed to save database changes:\n{e}")
