# Nutrition Studio modules

Launch the application with `python3 nutrition_app.py`. Keep the application
Python modules together; no packaging framework or additional dependency is
required. Install the existing dependencies with `pip install -r requirements.txt`.

| Module | Responsibility |
| --- | --- |
| `nutrition_app.py` | Main window, profile and food-journal controls, pending edits, context navigation, and coordination of saves and exports. |
| `nutrition_calculations.py` | Full-precision nutrition calculations, BMI categories, reference statuses, calculation explanations, and recorded-weight trends. |
| `nutrition_workbook.py` | Excel schemas, validated reading, historical log decoding, log serialization, profile updates, custom-cell preservation, and atomic saves with conflict checks. |
| `nutrition_report.py` | HTML template and pure rendering from `ReportData`, including light/dark styling, print layout, meal tables, and explanations. |
| `nutrition_screenshot.py` | Pillow JPG layout and atomic image export from plain snapshot data. |
| `nutrition_database_ui.py` | Database management window, forms, search, sorting, validation feedback, and approved schema cleanup. |
| `nutrition_widgets.py` | Reusable controls, scrolling containers, hover help, and responsive window geometry. |
| `nutrition_appearance.py` | Shared palettes, styles, fonts, icon assets, spacing, and Tk compatibility fixes. |
| `nutrition_settings.py` | Project-relative workbook/export paths, developer credit, and atomic appearance preference storage. |
| `nutrition_guide.py` | The embedded user-guide content displayed by the main app. |

## Boundaries

- Calculations, workbook storage, settings, and export modules do not import the
  main application or require Tk. Database and reusable-widget modules may
  depend on these modules; the dependency does not run in the reverse direction.
- `read_workbook(path)` returns a complete validated `WorkbookData` result.
  The app adopts it only after reading succeeds. `decode_log_rows` preserves
  historical nutrient snapshots and weight-measurement markers and returns
  legacy window metadata for the app to restore.
- `save_workbook_data` accepts explicit records, profile updates, geometry,
  appearance, and the expected workbook revision. The app retains responsibility
  for completing edits, save-status feedback, and navigation after successful
  saving. Custom worksheet content and external-edit checks remain in storage.
- `_html_report_data` captures ordinary Python values into `ReportData`.
  `render_html_report` returns HTML without opening a window, saving a file, or
  reading interface variables. The app handles export filenames, browser opening,
  and error dialogs. The renderer accepts an optional generation timestamp for
  deterministic tests.
- JPG rendering remains separate and receives plain data. Historical nutrient
  snapshots in workbook records are distinct from the JPG Nutrition Snapshot.
- `nutrition_app.py` re-exports established helper names for existing tools.
  New code should import helpers from the module that owns them. Tests that mock
  a dependency must patch the module where that dependency is actually used.

## Paths and behavior

`nutrition_settings.APP_DIR` resolves to the directory containing the application
modules, independently of the working directory. The workbook remains
`nutrition_app.xlsx`; client export folders remain `*_Reports` and `*_Snapshots`.
Appearance preferences retain their existing per-user location. Existing exports
and workbooks are not migrated by this refactor.

## Verification

- `python3 -B -m unittest -q test_nutrition_app test_nutrition_modules test_nutrition_report`
  checks application behavior, module isolation, data adapters, and report content.
- `NUTRITION_GUI_TESTS=1 python3 -B -m unittest -v test_nutrition_ui`
  runs native window tests in a graphical session.
- `NUTRITION_BROWSER_TESTS=1 python3 -B -m unittest -v test_nutrition_report`
  enables local Chrome responsive-layout and PDF checks when Chrome is installed.
- `benchmark_nutrition_performance.py` remains a development tool, using
  temporary workbook copies to measure saving, totals, autocomplete, and search.

All checks that write workbooks use temporary files or copies.
