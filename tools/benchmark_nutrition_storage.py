"""Compare complete app saves and storage loads using temporary source copies."""
import sys
from pathlib import Path

# Allow direct execution as well as python3 -m tools.<name>.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import argparse
import hashlib
import json
import statistics
import time

import nutrition_studio.app
import tests.test_nutrition_app as regression
from nutrition_studio.storage.sqlite import migrate_workbook
from nutrition_studio.tasks import load_workbook_state


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workbook", type=Path, default=nutrition_studio.app.WORKBOOK_PATH)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.resolve() == args.workbook.resolve():
        parser.error("The result cannot overwrite the source workbook")
    source = args.workbook.read_bytes()
    result = {"source_sha256": hashlib.sha256(source).hexdigest(), "repeats": 7}

    def measure(action):
        samples = []
        for _ in range(result["repeats"]):
            started = time.perf_counter(); action()
            samples.append((time.perf_counter() - started) * 1000)
        return round(statistics.median(samples), 3)

    case = regression.NutritionRegressionTests("test_loading_recalculates_totals_once")
    try:
        case.setUp()
        case.workbook_path.write_bytes(source)
        db = case.workbook_path.with_suffix(".sqlite")
        migration = migrate_workbook(case.workbook_path, db)
        result["meal_entries"], result["daily_profiles"] = migration["meal_entries"], migration["daily_profiles"]
        for label, path in (("xlsx", case.workbook_path), ("sqlite", db)):
            with regression.patch("nutrition_studio.app.DATABASE_PATH", path):
                assert case.app.load_database()
                def force_save():
                    case.app._last_saved_state = None
                    assert case.app.save_temp_data_silent()
                result[label + "_save_ms"] = measure(force_save)
                result[label + "_unchanged_save_ms"] = measure(lambda: case.app.save_temp_data_silent())
                result[label + "_load_ms"] = measure(lambda: load_workbook_state(path))
    finally:
        case.doCleanups()
    assert args.workbook.read_bytes() == source, "Source workbook changed"
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
