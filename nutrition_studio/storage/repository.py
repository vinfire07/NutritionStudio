"""Storage boundary; XLSX support remains an explicit compatibility adapter."""
from pathlib import Path
from nutrition_studio.storage.sqlite import database_revision, ensure_database, read_database
from nutrition_studio.storage.workbook import read_workbook, workbook_revision


def is_sqlite(path):
    return Path(path).suffix.lower() != ".xlsx"


def storage_revision(path):
    return database_revision(path) if is_sqlite(path) else workbook_revision(path)


def load_storage(path, workbook=None):
    if not is_sqlite(path):
        return read_workbook(path)
    if workbook is not None:
        ensure_database(path, workbook)
    return read_database(path)
