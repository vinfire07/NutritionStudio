"""Application paths and atomic appearance preference storage."""
from pathlib import Path
import json
import os
import sys
import tempfile
import unicodedata

APP_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = APP_DIR / "data"
ARCHIVE_DIR = APP_DIR / "archives"
EXPORT_DIR = APP_DIR / "exports"

WORKBOOK_PATH = ARCHIVE_DIR / "nutrition_app.xlsx"
DATABASE_PATH = DATA_DIR / "nutrition_app.sqlite"

DEVELOPER_CREDIT = "Developed by Enteng Veluz"

def _client_export_directory(client_name, suffix):
    """Return a sanitized client-specific folder under the export directory.

    Remove whitespace and filesystem punctuation while retaining Unicode letters
    and digits, so a profile such as "Vincent Carlo Veluz" becomes
    "VincentCarloVeluz". Never use raw profile text as a path.
    """
    normalized_name = unicodedata.normalize("NFKC", str(client_name or ""))
    folder_stem = "".join(ch for ch in normalized_name if ch.isalnum())[:48] or "Client"
    return EXPORT_DIR / f"{folder_stem}_{suffix}"

def client_report_directory(client_name):
    """Return the client's HTML Reports folder under exports/."""
    return _client_export_directory(client_name, "Reports")

def client_snapshot_directory(client_name):
    """Return the client's JPG Snapshots folder under exports/."""
    return _client_export_directory(client_name, "Snapshots")

def user_ui_settings_path():
    """Save UI preferences independently of the Excel workbook or script location.

    On macOS this stays in Application Support, so replacing a downloaded
    nutrition_app.py or opening nutrition_app.xlsx in Excel will not discard it.
    """
    if sys.platform == "darwin":
        folder = Path.home() / "Library" / "Application Support" / "NutritionStudio"
    elif sys.platform == "win32":
        folder = Path(os.environ.get("APPDATA", str(Path.home()))) / "NutritionStudio"
    else:
        folder = Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config"))) / "NutritionStudio"
    return folder / "ui_settings.json"

def atomic_save_ui_settings(path, settings):
    """Write a tiny settings JSON atomically without opening the XLSX file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=".ui_settings_", suffix=".json", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(settings, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(temp_name, path)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)
