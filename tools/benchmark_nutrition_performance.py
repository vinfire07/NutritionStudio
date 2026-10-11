"""Compare application versions using temporary workbook copies only."""
import sys
from pathlib import Path

# Allow direct execution as well as python3 -m tools.<name>.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import argparse
import hashlib
import inspect
import io
import json
import statistics
import time


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--module-dir", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--workbook", type=Path, default=Path(__file__).resolve().parents[1] / "archives" / "nutrition_app.xlsx")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--gui", action="store_true", help="Requires a graphical session")
    args = parser.parse_args()
    if args.output.resolve() == args.workbook.resolve():
        parser.error("The output must be a JSON file separate from the source workbook")
    sys.path.insert(0, str(args.module_dir))
    import openpyxl
    import importlib
    nutrition = importlib.import_module("nutrition_app")
    test_prefix = "tests." if (args.module_dir / "tests" / "test_nutrition_app.py").is_file() else ""
    NutritionRegressionTests = importlib.import_module(test_prefix + "test_nutrition_app").NutritionRegressionTests

    source = args.workbook.read_bytes()
    results = {"workbook_sha256": hashlib.sha256(source).hexdigest(), "repeats": 5}

    def measure(action, repeats=5):
        samples = []
        for _ in range(repeats):
            start = time.perf_counter()
            action()
            samples.append((time.perf_counter() - start) * 1000)
        return round(statistics.median(samples), 3)

    case = NutritionRegressionTests("test_loading_recalculates_totals_once")
    try:
        case.setUp()
        case.workbook_path.write_bytes(source)
        assert case.app.load_database()
        app = case.app
        app._capture_daily_state(app.date_var.get(), app.prof_name.get())
        results["history_records"] = len(app._sorted_log_records())

        def force_save():
            app._last_saved_state = None
            assert app.save_temp_data_silent()

        results["full_save_ms"] = measure(force_save)
        results["unchanged_save_ms"] = measure(lambda: app.save_temp_data_silent())
        rewrite_samples = []
        for _ in range(5):
            book = openpyxl.load_workbook(io.BytesIO(source))
            try:
                start = time.perf_counter()
                app._write_logs_sheet(book, app.date_var.get(), app.prof_name.get())
                rewrite_samples.append((time.perf_counter() - start) * 1000)
            finally:
                book.close()
        results["log_rewrite_ms"] = round(statistics.median(rewrite_samples), 3)

        for count in (30, 300, 3000):
            app.row_data = {meal: [{"_nutrients": dict(zip(nutrition.MACROS, (100, 10, 15, 2, .5)))}
                                   for _ in range(count // 3)] for meal in nutrition.MEALS}
            app.update_all_totals()
            update = (lambda: app.update_all_totals("Breakfast")) if "changed_meal" in inspect.signature(
                app.update_all_totals).parameters else app.update_all_totals
            results[f"one_meal_totals_{count}_rows_ms"] = measure(update, 100)

        app.food_db = {f"Demo food {i}": {"is_hidden": False} for i in range(10000)}
        for term, label in (("food", "common"), ("missing", "no_match")):
            match = (lambda: app._food_matches(term)) if hasattr(app, "_food_matches") else (
                lambda: [name for name in app.food_db if term in name.casefold()
                         and not app.food_db[name].get("is_hidden", False)][:30])
            match()
            results[f"autocomplete_10000_{label}_ms"] = measure(match, 100)
    finally:
        case.doCleanups()

    if args.gui:
        NativeLayoutTests = importlib.import_module(test_prefix + "test_nutrition_ui").NativeLayoutTests
        NativeLayoutTests.setUpClass()
        editor = None
        try:
            path = NativeLayoutTests.directory / "benchmark_database.xlsx"
            path.write_bytes(source)
            editor = nutrition.DatabaseEditorWindow(NativeLayoutTests.app, "FoodItems", path)
            NativeLayoutTests.app.update()
            refresh = editor.refresh_tree
            durations = []

            def timed_refresh():
                start = time.perf_counter()
                refresh()
                durations.append((time.perf_counter() - start) * 1000)

            editor.refresh_tree = timed_refresh
            search_work, calls, key_work = [], [], []
            for _ in range(5):
                editor.search_var.set("")
                NativeLayoutTests.app.update()
                durations.clear()
                start = time.perf_counter()
                for value in ("c", "ch", "chi", "chic", "chick", "chicke", "chicken"):
                    editor.search_var.set(value)
                key_work.append((time.perf_counter() - start) * 1000)
                while getattr(editor, "_search_refresh_job", None) is not None:
                    NativeLayoutTests.app.update()
                    time.sleep(.005)
                NativeLayoutTests.app.update()
                search_work.append(sum(durations))
                calls.append(len(durations))
            results["database_records"] = len(editor.all_records)
            results["search_burst_callback_ms"] = round(statistics.median(search_work), 3)
            results["search_burst_key_handler_ms"] = round(statistics.median(key_work), 3)
            results["search_burst_refresh_count"] = statistics.median(calls)
        finally:
            if editor is not None:
                editor.wb.close()
                editor.destroy()
            NativeLayoutTests.tearDownClass()

    assert args.workbook.read_bytes() == source, "Benchmark source workbook changed"
    args.output.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
