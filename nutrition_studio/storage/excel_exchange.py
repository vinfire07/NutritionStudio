"""Explicit Excel export from SQLite, preserving the archived workbook's extras."""
from contextlib import closing
from copy import copy
from io import BytesIO
from pathlib import Path
import openpyxl
from openpyxl.formula.translate import Translator

from nutrition_studio.storage.sqlite import read_database, _open, _meta, _token, FOOD_HEADERS, PROFILE_HEADERS, PROFILE_KEYS
from nutrition_studio.domain.metrics import NUTRIENTS, MACROS
from nutrition_studio.domain.profiles import profile_age
from nutrition_studio.storage.workbook import (PROFILE_FIELDS, BIRTHDAY_FIELD, TARGET_BODY_FAT_FIELD, normalize_header, write_logs_sheet,
                                serialize_log_records, atomic_save_workbook)

FOOD_ALIASES = [
    ("fooditem", "food", "name"), ("quantity", "servingquantity", "servingamount", "serving", "amount", "servingqty", "qty"),
    *(nutrient.food_aliases for nutrient in NUTRIENTS), ("hasdefault", "default"), ("hidden",)]

FOOD_RATIO_KEYS = {
    **{f"kcalper{alias}": "base_amount" for alias in FOOD_ALIASES[1]},
    **{f"kcalper{alias}": nutrient.key for nutrient in NUTRIENTS if nutrient.key != "cals"
       for alias in nutrient.food_aliases},
}


def _write_food_ratios(ws, header_row, foods):
    """Refresh recognized ratio values using the archive's padded text convention."""
    columns = [(cell.column, FOOD_RATIO_KEYS[normalize_header(cell.value)])
               for cell in ws[header_row] if normalize_header(cell.value) in FOOD_RATIO_KEYS]
    if not columns:
        return
    for row_number, food in enumerate(foods.values(), start=header_row + 1):
        for column, key in columns:
            cell = ws.cell(row_number, column)
            # Preserve custom spreadsheet formulas, already translated with the row.
            if cell.data_type == "f":
                continue
            denominator = food[key]
            cell.value = f"'{food['cals'] / denominator:06.2f}" if denominator > 0 else None


def _write_definitions(workbook, sheet, headings, aliases, records, origins):
    if sheet not in workbook.sheetnames:
        workbook.create_sheet(sheet)
    ws = workbook[sheet]
    header_row = next((row for row in range(1, ws.max_row + 1)
                       if any(normalize_header(cell.value) in aliases[0] for cell in ws[row])), 1)
    columns = {}
    for column, cell in enumerate(ws[header_row], start=1):
        for index, accepted in enumerate(aliases):
            if normalize_header(cell.value) in accepted and index not in columns:
                columns[index] = column
    for index, heading in enumerate(headings):
        if heading == "Birth date" and index in columns:
            ws.cell(header_row, columns[index]).value = heading
        if index not in columns:
            column = 1 if ws.max_column == 1 and ws.cell(header_row, 1).value is None else ws.max_column + 1
            ws.cell(header_row, column).value = heading
            columns[index] = column
    templates = {}
    for row in range(header_row + 1, ws.max_row + 1):
        name = str(ws.cell(row, columns[0]).value or "").strip().lstrip("'")
        if name:
            templates[name] = [copy(cell) for cell in ws[row]]
    ws.delete_rows(header_row + 1, max(0, ws.max_row - header_row))
    for offset, record in enumerate(records, start=1):
        row_number = header_row + offset
        template = templates.get(origins.get(record[0], record[0]), [])
        for column, original in enumerate(template, start=1):
            target = ws.cell(row_number, column)
            target.value = original.value
            if original.data_type == "f":
                target.value = Translator(original.value, origin=original.coordinate).translate_formula(target.coordinate)
            target._style = copy(original._style)
            target.comment = copy(original.comment)
            target.hyperlink = copy(original.hyperlink)
        for index, value in enumerate(record):
            ws.cell(row_number, columns[index]).value = value if value != "" else None
    return header_row


def export_excel(database, destination):
    """Export current app data; never write the original import workbook."""
    data = read_database(database)
    with closing(_open(database)) as connection:
        connection.execute("BEGIN")
        archive = connection.execute("SELECT filename,contents FROM workbook_archive WHERE id=1").fetchone()
        info = _meta(connection, "journal_info")
        food_origins = dict(connection.execute("SELECT name,origin_name FROM foods"))
        profile_origins = dict(connection.execute("SELECT name,origin_name FROM profiles"))
        migration = _meta(connection, "migration")
        renames = _meta(connection, "rename_history")
        if _token(connection, database) != data.revision:
            raise ValueError("The database changed while the export was being captured. Retry the export.")
    destination = Path(destination)
    source_file = Path(database).parent / migration["source"]
    original_path = Path(migration.get("source_path", source_file))
    if destination.resolve() in (Path(database).resolve(), source_file.resolve(), original_path.resolve()):
        raise ValueError("The active database and original workbook cannot be overwritten by an export.")
    workbook = openpyxl.load_workbook(BytesIO(archive[1])) if archive else openpyxl.Workbook()
    try:
        foods = [[name, f"{food['base_amount']:g}{food['unit']}", *(food[key] for key in MACROS),
                  "Y" if food.get("has_default") else "", "Y" if food.get("is_hidden") else ""]
                 for name, food in data.foods.items()]
        food_header_row = _write_definitions(workbook, "FoodItems", FOOD_HEADERS, FOOD_ALIASES, foods, food_origins)
        _write_food_ratios(workbook["FoodItems"], food_header_row, data.foods)
        # Include the legacy Adjustment column when present in the archive.
        headers = [*PROFILE_HEADERS, "Adjustment", "Birth date", "TargetBodyFat"]
        aliases = [*(field[2] for field in PROFILE_FIELDS), ("adjustment",), BIRTHDAY_FIELD[2], TARGET_BODY_FAT_FIELD[2]]
        profiles = [[name, *(profile_age(profile) if key == "age" else profile.get(key, "") for key in PROFILE_KEYS), profile.get("adjustment", "0"), profile.get("birthday", ""), profile.get("target_bodyfat", "")]
                    for name, profile in data.profiles.items()]
        _write_definitions(workbook, "Profiles", headers, aliases, profiles, profile_origins)
        if "Logs" in workbook.sheetnames:
            logs = workbook["Logs"]
            entry_type_column = next((cell.column for cell in logs[1]
                                      if normalize_header(cell.value) == "logentrytype"), None)
            for row in range(2, logs.max_row + 1):
                first = str(logs.cell(row, 1).value or "").strip().lstrip("'")
                profile_column = 3 if first.upper() == "META" else 2
                client = str(logs.cell(row, profile_column).value or "").strip().lstrip("'")
                if client in renames["profiles"]:
                    logs.cell(row, profile_column).value = renames["profiles"][client]
                if str(logs.cell(row, 3).value or "").strip().lstrip("'") in ("Breakfast", "Lunch", "Dinner"):
                    if entry_type_column and str(logs.cell(row, entry_type_column).value).strip().lstrip("'") == "custom":
                        continue
                    food = str(logs.cell(row, 4).value or "").strip().lstrip("'")
                    if food in renames["foods"]:
                        logs.cell(row, 4).value = renames["foods"][food]
        metadata = info.get("metadata") or [{}]
        write_logs_sheet(workbook, info.get("last_date", ""), info.get("last_profile", ""),
            metadata[-1].get("geometry", "1000x700"), metadata[-1].get("appearance") == "dark",
            serialize_log_records(data.journal.logs, data.journal.profiles))
        atomic_save_workbook(workbook, destination)
    finally:
        workbook.close()
    return destination
