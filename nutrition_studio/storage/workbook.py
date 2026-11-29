"""Workbook schemas and storage without graphical dependencies."""
from pathlib import Path
import hashlib
import os
import re
import datetime
from copy import copy
from collections import defaultdict, deque
from dataclasses import dataclass
import openpyxl
from nutrition_studio.domain.calculations import MACROS, MEALS, nonnegative_number
from nutrition_studio.domain.metrics import NUTRIENTS
from nutrition_studio.domain.profiles import normalize_birthday, profile_age
from nutrition_studio.domain.body_fat_goal import optional_target_body_fat
from nutrition_studio.domain.custom_food import is_custom_food, validate_custom_food
import tempfile

LOG_HEADERS = [
    "Date", "Profile", "Meal/Type", "Food/Gender", "Amount/Age", "Height", "Weight",
    "Activity Level", "Goal", "Adjustment", "BodyFat", "Log Unit",
    *(nutrient.log_header for nutrient in NUTRIENTS),
    "UnloggedCalories", "UI Appearance", "Weight Recorded", "TargetBodyFat",
    "Log Entry Type", "Log Entry ID",
]

def workbook_revision(path):
    """Detect a workbook edited since this app (or editor) loaded it."""
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()

def atomic_save_workbook(workbook, destination, expected_revision=None):
    """Save an openpyxl workbook using a same-directory temporary file then replace."""
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{destination.stem}_", suffix=destination.suffix, dir=destination.parent)
    os.close(fd)
    try:
        workbook.save(temp_name)
        if expected_revision is not None and workbook_revision(destination) != expected_revision:
            raise ValueError("The workbook changed outside this window. Reload it before saving to avoid overwriting other changes.")
        os.replace(temp_name, destination)
    except Exception:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise

def format_log_cell(index, value):
    """Preserve text-like Excel log fields, especially dates and quantities.

    Leading apostrophes and the legacy column positions are part of the
    existing Logs worksheet format; old workbooks must remain readable.
    """
    text = str(value).strip() if value is not None else ""
    if index == 4:
        quantity = text.lstrip("'")
        if quantity.endswith(".0"):
            try:
                if float(quantity).is_integer():
                    text = quantity[:-2]
            except ValueError:
                pass
    if index in (0, 4, 5, 6, 9, 10) and text and not text.startswith("'"):
        return f"'{text}"
    return text


PROFILE_FIELDS = (
    ("Name", "Name", ("name",)),
    ("Gender", "Gender", ("gender", "sex")),
    ("Age", "Age", ("age",)),
    ("Height (cm)", "Height", ("height", "heightcm", "cm")),
    ("Weight (lbs)", "Weight", ("weight", "weightlbs", "lbs")),
    ("Activity Level", "Activity Level", ("activitylevel", "activity", "level")),
    ("Goal", "Goal", ("goal",)),
    ("Body Fat (%)", "BodyFat", ("bodyfat", "bf")),
    ("Est. Unlogged Calories (kcal)", "UnloggedCalories", ("unloggedcalories", "unlogged")),
)


BIRTHDAY_FIELD = ("Birth date", "Birth date", ("birthday", "birthdate", "dateofbirth", "dob"))
TARGET_BODY_FAT_FIELD = ("Target Body Fat (%)", "TargetBodyFat", ("targetbodyfat", "targetbf"))


def normalize_header(header):
    return re.sub(r"[^a-z0-9]", "", str(header or "").lower())


def parse_food_rows(all_rows):
    foods = {}
    if not all_rows: 
        return foods

    header_idx = 0
    for i, row in enumerate(all_rows):
        if any("cal" in str(x).lower() for x in row if x):
            header_idx = i
            break

    headers = [str(x).lower().strip().lstrip("'") if x else "" for x in all_rows[header_idx]]

    for row in all_rows[header_idx + 1:]:
        if not row or not row[0]:
            continue

        first_col = str(row[0]).lower().strip().lstrip("'")
        if first_col in ["food item", "food", "name"]: 
            continue

        row_dict = dict(zip(headers, row))

        def get_val(keywords, fallback_idx=None):
            for kw in keywords:
                for key, val in row_dict.items():
                    if kw in key: 
                        return str(val).lstrip("'") if val is not None else None
            if fallback_idx is not None and 0 <= fallback_idx < len(row):
                return str(row[fallback_idx]).lstrip("'") if row[fallback_idx] is not None else None
            return None

        food_name = get_val(["food", "item", "name"], 0)
        if not food_name: 
            continue

        serving_val_raw = get_val(["serving", "qty", "quantity", "amount"], 1)
        serving_val = str(serving_val_raw or "100").lower().strip()
        if serving_val.startswith("-"):
            raise ValueError(f"{food_name} reference serving must be positive")

        nums = re.findall(r'\d+(?:\.\d+)?', serving_val)
        if not nums:
            raise ValueError(f"{food_name} reference serving must contain a positive number")
        unit_match = re.search(r'[a-z]+', serving_val)
        unit = unit_match.group(0) if unit_match else "g"

        has_def_raw = get_val(["has default", "default"])
        has_default_flag = str(has_def_raw).strip().upper() in ["Y", "YES", "TRUE"]

        is_hidden_raw = get_val(["hidden"])
        is_hidden_flag = str(is_hidden_raw).strip().upper() in ["Y", "YES", "TRUE"]

        food_record = {
            "base_amount": float(nums[-1]),
            "unit": unit, 
            "has_default": has_default_flag,
            "is_hidden": is_hidden_flag,
            "cals": float(get_val(["cal", "kcal"], 2) or 0), 
            "pro": float(get_val(["pro"], 3) or 0),
            "carbs": float(get_val(["carb"], 4) or 0), 
            "fat": float(get_val(["fat"], 5) or 0), 
            "fib": float(get_val(["fib"], 6) or 0)
        }
        nonnegative_number(food_record["base_amount"], f"{food_name} serving", positive=True)
        for macro in MACROS:
            nonnegative_number(food_record[macro], f"{food_name} {macro}")
        foods[str(food_name).strip()] = food_record
    return foods


def parse_profile_rows(all_rows):
    profiles = {}
    if not all_rows: 
        return profiles

    header_idx = -1
    for i, row in enumerate(all_rows):
        if any("name" in str(x).lower() for x in row if x):
            header_idx = i
            break

    if header_idx == -1: 
        return 

    headers = [str(x).lower().strip().lstrip("'") if x else "" for x in all_rows[header_idx]]

    for row in all_rows[header_idx + 1:]:
        if not row or not row[0]:
            continue

        if str(row[0]).lower().strip().lstrip("'") == "name": 
            continue

        row_dict = dict(zip(headers, row))

        def get_val(keywords, fallback_idx):
            for kw in keywords:
                for key in row_dict:
                    if kw in key and row_dict[key] is not None:
                        return str(row_dict[key]).strip().lstrip("'")

            if len(row) > fallback_idx and row[fallback_idx] is not None:
                return str(row[fallback_idx]).strip().lstrip("'")
            return ""

        goal_val = (str(row_dict.get("goal") or "").strip().lstrip("'")
                    or get_val(["goal"], 6))
        if goal_val == "Weight Loss": goal_val = "Lose Weight"
        if goal_val == "Weight Gain": goal_val = "Gain Weight"

        name = get_val(["name"], 0)
        if name:
            age_val = get_val(["age"], 2)
            if age_val and age_val.replace('.', '', 1).isdigit():
                age_val = str(int(float(age_val)))

            # A target column must never supply the current body-fat reading.
            current_bf_headers = [key for key in row_dict if normalize_header(key) in ("bodyfat", "bf")]
            bodyfat = row_dict[current_bf_headers[0]] if current_bf_headers else ""
            if not current_bf_headers and not any(normalize_header(key) in TARGET_BODY_FAT_FIELD[2] for key in row_dict):
                bodyfat = get_val(["bodyfat", "body fat", "bf"], 8)
            profiles[name] = {
                "gender": get_val(["gender", "sex"], 1), 
                "age": age_val,
                "height": get_val(["height", "cm"], 3), 
                "weight": get_val(["weight", "lbs"], 4), 
                "activity": get_val(["activity", "level"], 5),
                "goal": goal_val, 
                "adjustment": get_val(["adjustment", "margin", "adj"], 10000) or "0",
                "unlogged": get_val(["unloggedcalories", "unlogged calories", "unlogged"], 10000) or "0",
                "bodyfat": str(bodyfat or "").strip().lstrip("'")
            }
            target = next((value for key, value in row_dict.items()
                           if normalize_header(key) in TARGET_BODY_FAT_FIELD[2]), "")
            if target not in (None, ""):
                profiles[name]["target_bodyfat"] = optional_target_body_fat(target)
            birthday = next((value for header, value in row_dict.items()
                             if normalize_header(header) in BIRTHDAY_FIELD[2]), None)
            if birthday not in (None, ""):
                profiles[name]["birthday"] = normalize_birthday(birthday)
                profiles[name]["age"] = profile_age(profiles[name])
    return profiles


@dataclass
class WorkbookData:
    """A complete validated workbook read, with no interface state."""
    foods: dict
    profiles: dict
    log_rows: list
    revision: str


def read_workbook(file_path):
    wb = None
    try:
        wb = openpyxl.load_workbook(file_path, data_only=True)
        if not {"FoodItems", "Profiles"}.issubset(wb.sheetnames):
            raise ValueError("The workbook must contain FoodItems and Profiles sheets")

        if "FoodItems" in wb.sheetnames: 
            foods = parse_food_rows(list(wb["FoodItems"].iter_rows(values_only=True)))

        if "Profiles" in wb.sheetnames: 
            profiles = parse_profile_rows(list(wb["Profiles"].iter_rows(values_only=True)))

        if "Logs" in wb.sheetnames:
            rows = list(wb["Logs"].iter_rows(values_only=True))
        else:
            rows = []
        for row in rows[1:]:
            if len(row) < 3:
                continue
            kind = str(row[2] or "").strip().lstrip("'")
            if kind in (*MEALS, "PROFILE_SNAP"):
                datetime.datetime.strptime(str(row[0]).strip().lstrip("'"), "%d%b%Y")
                if kind in MEALS:
                    if len(row) < 5 or not row[3] or not row[4]:
                        raise ValueError("A meal log is missing its food or quantity")
                    nonnegative_number(row[4], "logged quantity", positive=True)
        # Optional macro columns are identified by their actual headers.
        log_headers = {str(value or "").strip().lstrip("'").lower(): index
                       for index, value in enumerate(rows[0])} if rows else {}
        for row in rows[1:]:
            if len(row) >= 3 and str(row[2] or "").strip().lstrip("'") in MEALS:
                for header in ("log calories", "log protein", "log carbs", "log fat", "log fiber"):
                    column = log_headers.get(header)
                    if column is not None and column < len(row) and row[column] not in (None, ""):
                        nonnegative_number(row[column], header)
        return WorkbookData(foods, profiles, rows, workbook_revision(file_path))
    finally:
        if wb is not None:
            wb.close()


def serialize_log_records(logs, profiles):
    """Build Excel-compatible profile and meal records with frozen snapshots."""
    records = []
    for date_str, prof_str in set(logs) | set(profiles):
        profile = profiles.get((date_str, prof_str))
        if profile is not None:
            values = [date_str, prof_str, "PROFILE_SNAP",
                      profile.get("gender", ""), profile.get("age", ""),
                      profile.get("height", ""), profile.get("weight", ""),
                      profile.get("activity", ""), profile.get("goal", ""),
                      profile.get("adjustment", "0"), profile.get("bodyfat", ""),
                      "", "", "", "", "", "", profile.get("unlogged", "0"), "",
                      "Y" if profile.get("weight_recorded", False) else "N",
                      profile.get("target_bodyfat", "")]
            records.append((date_str, prof_str, "PROFILE_SNAP", values))

        for meal, items in logs.get((date_str, prof_str), {}).items():
            for item in items:
                snapshot = item.get("snapshot") or {}
                values = [date_str, prof_str, meal, item["food"], item["amount"],
                          "", "", "", "", "", "",
                          snapshot.get("unit", ""), snapshot.get("cals", ""),
                          snapshot.get("pro", ""), snapshot.get("carbs", ""),
                          snapshot.get("fat", ""), snapshot.get("fib", ""), ""]
                if is_custom_food(snapshot):
                    values += [""] * (21 - len(values))
                    values += ["custom", snapshot["entry_id"]]
                records.append((date_str, prof_str, meal, values))

    # Python's stable sort keeps the original food order within each meal.
    order = {"PROFILE_SNAP": 0, "Breakfast": 1, "Lunch": 2, "Dinner": 3}
    def sort_key(record):
        date_str, profile, kind, _ = record
        try:
            date = datetime.datetime.strptime(date_str, "%d%b%Y")
        except ValueError:
            date = datetime.datetime.min
        return date, profile.lower(), order.get(kind, 99)

    records.sort(key=sort_key)
    return [[format_log_cell(index, value) for index, value in enumerate(values)]
            for _, _, _, values in records]


def log_record_key(values):
    text = [str(value or "").strip().lstrip("'") for value in values]
    if text[0].upper() == "META":
        return ("META",)
    if text[2] == "PROFILE_SNAP":
        return tuple(text[:3])
    if text[2] in MEALS:
        if len(text) > 22 and text[21] == "custom" and text[22]:
            return (*text[:3], "__custom__", text[22])
        text[4] = format_log_cell(4, text[4]).lstrip("'")
        return tuple(text[:5])
    return None


def write_logs_sheet(workbook, date, profile, geometry, dark_mode, log_records):
    """Update managed log rows, retaining custom cells and worksheet metadata."""
    sheet = workbook["Logs"] if "Logs" in workbook.sheetnames else workbook.create_sheet("Logs")
    existing = {normalize_header(cell.value): cell.column
                for cell in sheet[1] if cell.value}
    max_column = sheet.max_column
    columns = []
    for header in LOG_HEADERS:
        key = normalize_header(header)
        column = existing.get(key)
        if header == "Amount/Age" and column is None:
            # Reuse the old column so saving does not split existing logs.
            column = existing.get("qtyage")
            if column is not None:
                sheet.cell(1, column).value = header
        if header == "BodyFat":
            column = column or existing.get("bf")
        if column is None:
            column = 1 if max_column == 1 and sheet.cell(1, 1).value is None else max_column + 1
            sheet.cell(1, column, header)
            max_column = max(max_column, column)
        columns.append(column)
    previous = defaultdict(deque)
    slots = []
    for row in sheet.iter_rows(min_row=2, max_col=max_column):
        values = [sheet.cell(row[0].row, column).value for column in columns]
        key = log_record_key(values)
        if key is not None:
            slots.append(row[0].row)
            previous[key].append((row[0].row, [copy(cell) for cell in row],
                                  copy(sheet.row_dimensions[row[0].row])))
    metadata = ["META", date, profile, geometry] + [""] * (len(LOG_HEADERS) - 4)
    metadata[18] = "dark" if dark_mode else "light"
    records = [[format_log_cell(i, value) for i, value in enumerate(metadata)]]
    records.extend(log_records)
    # Match unchanged rows first. Remaining rows in the same date/profile/
    # meal can be edits of a food or quantity, and retain their custom cells.
    originals = []
    for record in records:
        key = log_record_key(record)
        originals.append(previous[key].popleft() if previous[key] else None)
    remaining_by_meal = defaultdict(deque)
    for old_key, rows in previous.items():
        if len(old_key) == 5:
            remaining_by_meal[old_key[:3]].extend(rows)
    for index, record in enumerate(records):
        key = log_record_key(record)
        if originals[index] is None and len(key) == 5:
            candidates = remaining_by_meal[key[:3]]
            originals[index] = candidates.popleft() if candidates else None
    managed_columns = set(columns)
    next_row = sheet.max_row + 1
    for index, record in enumerate(records):
        row_number = slots[index] if index < len(slots) else next_row
        if index >= len(slots):
            next_row += 1
        original = originals[index]
        for column in range(1, max_column + 1):
            cell = sheet.cell(row_number, column)
            cell.value = None
            cell.comment = None
            cell.hyperlink = None
            if original and column <= len(original[1]):
                source = original[1][column - 1]
                cell._style = copy(source._style)
                cell.comment = copy(source.comment)
                cell.hyperlink = copy(source.hyperlink)
                if column not in managed_columns:
                    value = source.value
                    if source.data_type == "f" and original[0] != row_number:
                        from openpyxl.formula.translate import Translator
                        value = Translator(value, origin=source.coordinate).translate_formula(cell.coordinate)
                    cell.value = value
        if original:
            dimension = original[2]
            dimension.index = row_number
            sheet.row_dimensions[row_number] = dimension
        for index_in_record, value in enumerate(record):
            sheet.cell(row_number, columns[index_in_record]).value = value
    for row_number in slots[len(records):]:
        for cell in next(sheet.iter_rows(min_row=row_number, max_row=row_number, max_col=max_column)):
            cell.value = None
            cell.comment = None
            cell.hyperlink = None


def write_profile_updates(workbook, updates):
    if not updates:
        return
    sheet = workbook["Profiles"]
    header_row = next((row for row in sheet.iter_rows()
                       if any(normalize_header(cell.value) == "name"
                              for cell in row)), None)
    if header_row is None:
        raise ValueError("Profiles has no Name header")
    existing = {normalize_header(cell.value): cell.column
                for cell in header_row if cell.value}
    fields = ("name", "gender", "age", "height", "weight", "activity", "goal", "bodyfat", "unlogged")
    columns = {}
    for key, (_display, stored, aliases) in zip(fields, PROFILE_FIELDS):
        columns[key] = next((existing[a] for a in aliases if a in existing), None)
        if columns[key] is None:
            columns[key] = sheet.max_column + 1
            sheet.cell(header_row[0].row, columns[key], stored)
    for name, profile in updates.items():
        row_number = next((row for row in range(header_row[0].row + 1, sheet.max_row + 1)
                           if str(sheet.cell(row, columns["name"]).value or "").strip().lstrip("'") == name), None)
        if row_number is None:
            raise ValueError(f"Profile {name!r} no longer exists in the workbook")
        if "target_bodyfat" in profile:
            target_column = next((existing[alias] for alias in TARGET_BODY_FAT_FIELD[2] if alias in existing), None)
            if target_column is None:
                target_column = sheet.max_column + 1
                sheet.cell(header_row[0].row, target_column, TARGET_BODY_FAT_FIELD[1])
                existing["targetbodyfat"] = target_column
            sheet.cell(row_number, target_column).value = optional_target_body_fat(profile["target_bodyfat"]) or None
        for key in fields[1:]:
            value = profile.get(key, "")
            if key == "age" and value:
                value = int(value)
            elif key in ("height", "weight", "bodyfat", "unlogged") and value:
                value = nonnegative_number(value, key, positive=key in ("height", "weight"))
            sheet.cell(row_number, columns[key]).value = value or (0 if key == "unlogged" else None)


def save_workbook_data(path, *, revision, date, profile, geometry, dark_mode,
                       log_records, profile_updates):
    """Write one transaction; preserve custom content and detect external changes."""
    workbook = openpyxl.load_workbook(path)
    try:
        write_logs_sheet(workbook, date, profile, geometry, dark_mode, log_records)
        write_profile_updates(workbook, profile_updates)
        atomic_save_workbook(workbook, path, revision)
    finally:
        workbook.close()
    return workbook_revision(path)


@dataclass
class JournalData:
    """Decoded historical records and legacy UI metadata."""
    logs: dict
    profiles: dict
    metadata: list
    meta_profile: str | None
    last_profile: str | None


def decode_log_rows(rows, food_db):
    """Decode historical snapshots without creating widgets or measurements."""
    logs, profiles, metadata = {}, {}, []
    headers = []
    if len(rows) > 0 and rows[0] and str(rows[0][0]).strip().lstrip("'").lower() == "date":
        headers = [str(x).lower().strip().lstrip("'") if x else "" for x in rows[0]]

    h_map = {h: i for i, h in enumerate(headers)}
    c_gender = h_map.get("food/gender", 3)
    c_age = h_map.get("amount/age", h_map.get("qty/age", 4))
    c_height = h_map.get("height", 5)
    c_weight = h_map.get("weight", 6)
    c_activity = h_map.get("activity level", 7)
    c_goal = h_map.get("goal", 8)

    c_adjustment = h_map.get("adjustment", 9)
    c_unlogged = h_map.get("unloggedcalories")  # missing in old workbooks -> 0
    c_appearance = h_map.get("ui appearance")  # missing in old workbooks -> light
    c_weight_recorded = h_map.get("weight recorded")
    c_bf = h_map.get("bodyfat", h_map.get("body fat", h_map.get("bf", 10)))
    c_target_bf = next((i for key, i in h_map.items()
                        if normalize_header(key) in TARGET_BODY_FAT_FIELD[2]), None)
    c_log_unit = h_map.get("log unit", None if headers else 11)
    c_entry_type, c_entry_id = h_map.get("log entry type"), h_map.get("log entry id")
    macro_columns = {nutrient.key: h_map.get(nutrient.log_header.lower(), None if headers else 12 + index)
                     for index, nutrient in enumerate(NUTRIENTS)}

    meta_date = None
    meta_prof = None
    last_date = None
    last_prof = None

    for row in rows:
        if not row or not row[0]:
            continue

        row_type = str(row[0]).strip().lstrip("'").lower()
        if row_type == "date": 
            continue 

        row_type_upper = str(row[0]).strip().lstrip("'").upper()

        if row_type_upper == "META": 
            meta_date = str(row[1]).strip().lstrip("'")
            meta_prof = str(row[2]).strip().lstrip("'")
            last_date = meta_date
            last_prof = meta_prof

            metadata.append({
                "geometry": row[3] if len(row) > 3 else None,
                "appearance": (str(row[c_appearance]).strip().lstrip("'").lower()
                               if c_appearance is not None and len(row) > c_appearance
                               and row[c_appearance] is not None else ""),
            })

        elif len(row) >= 3 and str(row[2]).strip().lstrip("'").upper() == "PROFILE_SNAP":
            last_date = str(row[0]).strip().lstrip("'")
            last_prof = str(row[1]).strip().lstrip("'")

            def safe_get(idx, default=""):
                val_raw = (str(row[idx]).strip() if idx is not None and 0 <= idx < len(row)
                           and row[idx] is not None else default)
                if val_raw.startswith("'"):
                    val_raw = val_raw[1:]
                return val_raw if val_raw != "" else default

            raw_goal = safe_get(c_goal)
            if raw_goal == "Weight Loss": raw_goal = "Lose Weight"
            if raw_goal == "Weight Gain": raw_goal = "Gain Weight"

            raw_age = safe_get(c_age)
            age_val = str(int(float(raw_age))) if raw_age.replace('.', '', 1).isdigit() else raw_age

            bf_val = safe_get(c_bf, "")
            if bf_val in ["0", "0.0"]:
                bf_val = ""

            profiles[(last_date, last_prof)] = {
                "gender": safe_get(c_gender),
                "age": age_val,
                "height": safe_get(c_height),
                "weight": safe_get(c_weight),
                "activity": safe_get(c_activity),
                "goal": raw_goal,
                "adjustment": safe_get(c_adjustment, "0"),
                "unlogged": safe_get(c_unlogged, "0"),
                "bodyfat": bf_val
            }
            profiles[(last_date, last_prof)]["weight_recorded"] = safe_get(c_weight_recorded).upper() == "Y"
            if safe_get(c_target_bf):
                profiles[(last_date, last_prof)]["target_bodyfat"] = optional_target_body_fat(safe_get(c_target_bf))

        elif len(row) >= 5 and str(row[2]).strip().lstrip("'") in MEALS:
            date_key = str(row[0]).strip().lstrip("'")
            prof_key = str(row[1]).strip().lstrip("'")
            meal_key = str(row[2]).strip().lstrip("'")

            if (date_key, prof_key) not in logs:
                logs[(date_key, prof_key)] = {m: [] for m in MEALS}

            amount_val = str(row[4]).strip().lstrip("'") if row[4] else ""
            if amount_val.endswith(".0"):
                try:
                    if float(amount_val).is_integer():
                        amount_val = amount_val[:-2]
                except ValueError:
                    pass

            food_name = str(row[3]).strip().lstrip("'") if row[3] else ""

            def meal_safe_get(idx):
                if idx is None or idx < 0 or len(row) <= idx or row[idx] is None:
                    return ""
                return str(row[idx]).strip().lstrip("'")

            saved_macros = {key: meal_safe_get(column) for key, column in macro_columns.items()}
            has_snapshot = any(value != "" for value in saved_macros.values())
            snapshot = None
            if has_snapshot:
                snapshot = {
                    "food": food_name,
                    "amount": amount_val,
                    "unit": meal_safe_get(c_log_unit) or food_db.get(food_name, {}).get("unit", "g"),
                    **saved_macros,
                }

            food_dict = {"food": food_name, "amount": amount_val, "snapshot": snapshot}
            if meal_safe_get(c_entry_type) == "custom":
                if snapshot is None:
                    raise ValueError("A one-off food entry is missing its nutrition values.")
                snapshot.update(entry_type="custom", entry_id=meal_safe_get(c_entry_id))
                validate_custom_food(food_name, amount_val, snapshot)
            logs[(date_key, prof_key)][meal_key].append(food_dict)

            last_date = date_key
            last_prof = prof_key
    return JournalData(logs, profiles, metadata, meta_prof, last_prof)
