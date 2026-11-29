# Nutrition Studio modules

Launch with `python3 nutrition_app.py` or `python3 -m nutrition_studio` from the
project root. Install dependencies with `pip install -r requirements.txt`.
The root launcher remains an import-compatible adapter to `nutrition_studio.app`;
new code uses package imports. No packaging framework or editable installation
is required. `nutrition_studio/__init__.py` and subpackage initializers do not
load widgets or the main app, preserving headless storage/rendering imports.

Runtime modules are grouped into `ui/`, `domain/`, `storage/`, and `exports/`.
Shared settings, guide, background tasks, and diagnostics live directly in the
package. Tests are in `tests/`, CLI commands in `tools/`, and technical documents
in `docs/`. See `../README.md` for the full layout and commands. The HTML template
lives beside its renderer at `nutrition_studio/exports/report_template.html`.

| Module | Responsibility |
| --- | --- |
| `nutrition_app.py`, `nutrition_studio/__main__.py` | Supported launchers; importing nutrition_app aliases the real app module for compatibility. |
| `nutrition_studio/app.py` | Main window, profile and food-journal controls, pending edits, context navigation, and coordination of saves and exports. |
| `nutrition_studio/ui/date_controls.py` | Client/date toolbar construction and Select Date, Duplicate, and Switch calendar dialogs. |
| `nutrition_studio/ui/birth_date.py` | Birth date calendar with month/year navigation, explicit confirmation, cancellation, and restoration of the profile editor modal grab. |
| `nutrition_studio/ui/profile_controls.py` | Profile field/group construction, validation bindings, and selection controls. |
| `nutrition_studio/ui/operations.py` | Main-thread task polling, temporary control locks, error callbacks, and deferred closing. |
| `nutrition_studio/tasks.py` | One ordered background worker, validated storage loading, and file export operations from captured ordinary values. |
| `nutrition_studio/diagnostics.py` | Application-owned rotating diagnostic handlers and module loggers. |
| `nutrition_studio/domain/state.py` | Plain journal records, row drafts, committed/edit snapshots, context, weight provenance, pending profile updates, and save feedback. |
| `nutrition_studio/domain/body_fat_goal.py` | Optional constant-lean-mass goal scenario, planned-deficit timeline, shared result formatting and calculation explanation. |
| `nutrition_studio/ui/meal_row.py` | One row's widgets, keyboard actions, edit controls, preview updates, and autocomplete; record metadata delegates to `MealRowState`. |
| `nutrition_studio/ui/custom_food.py` | Modal serving/nutrition form for one-off journal entries; confirmation rechecks context and date locks before saving. |
| `nutrition_studio/domain/custom_food.py` | One-off record validation and identity, without adding or mutating food definitions. |
| `nutrition_studio/domain/metrics.py` | Nutrient names, units, formatting precision, worksheet aliases, and HTML token mappings shared by calculations, UI, storage, and reports. |
| `nutrition_studio/domain/profiles.py` | Birth date validation, completed-year ages at a selected date, and legacy-age fallback without widgets/storage imports. |
| `nutrition_studio/domain/calculations.py` | Full-precision nutrition calculations, BMI categories, reference statuses, calculation explanations, and recorded-weight trends. |
| `nutrition_studio/storage/workbook.py` | Excel schemas, validated reading, historical log decoding, log serialization, profile updates, custom-cell preservation, and atomic saves with conflict checks. |
| `nutrition_studio/storage/sqlite.py` | Primary SQLite schema, validated migration, indexed journal records, selected-day transactions, definition/rename transactions, revision checks, and consistent backups. |
| `nutrition_studio/storage/repository.py` | Storage dispatch and revision boundary; explicit XLSX adapters retain existing maintenance tools. |
| `nutrition_studio/storage/excel_exchange.py` | Current-data Excel exports based on the original workbook archive, retaining custom content and translating formulas. |
| `tools/migrate_nutrition_data.py` | Non-destructive CLI migration into a new database; existing destinations are refused. |
| `nutrition_studio/exports/report.py` | Pure rendering from `ReportData`, including light/dark styling, print layout, meal tables, and explanations. |
| `nutrition_studio/exports/report_template.html` | HTML/CSS template loaded relative to the renderer module, independently of the working directory. |
| `nutrition_studio/exports/screenshot.py` | Pillow JPG layout and atomic image export from plain snapshot data. |
| `nutrition_studio/ui/database.py` | Database management window, forms, search, sorting, validation feedback, and approved schema cleanup. |
| `nutrition_studio/ui/widgets.py` | Reusable controls, scrolling containers, hover help, and responsive window geometry. |
| `nutrition_studio/ui/appearance.py` | Shared palettes, styles, fonts, icon assets, spacing, and Tk compatibility fixes. |
| `nutrition_studio/settings.py` | Project-relative workbook/export paths, developer credit, and atomic appearance preference storage. |
| `nutrition_studio/guide.py` | The embedded user-guide content displayed by the main app. |

## Boundaries

- The default primary store is `data/nutrition_app.sqlite`. SQLite modules never import
  Tk or the main app. Connections are created and closed inside each operation;
  no connection crosses worker/main-thread boundaries. Schema/application IDs
  reject unrelated or unsupported databases. DELETE journaling and full default
  synchronization allow a completed, closed database to be transferred as one file.
- Foods/profiles retain exact domain payloads alongside queryable keys and food
  fields. Meal logs have indexed ISO dates, profile/meal/order, amounts, units, and
  nutrient projections, with payloads preserving original snapshot types and
  missing values. Daily profiles retain explicit measurement markers. Historical
  records can outlive deleted presets/foods; they deliberately do not cascade-delete.
- Normal saves compare only the current context's signature and replace that day's
  rows in one transaction. Copy/switch/clear/distribution/consolidation explicitly
  identify all changed contexts before publication. Related preset edits commit in
  the same transaction. Unrelated days are not rewritten. Revision checks combine
  database identity, committed version, and file fingerprint, checked again under
  BEGIN IMMEDIATE; stale or locked writes retain UI data and block navigation.
- Migration reads/decodes the XLSX using established validation, imports into a
  temporary database, verifies integrity and exact parsed-data equality, then
  publishes without overwriting an existing destination. The full original XLSX
  is retained as a BLOB with source digest and path, in addition to the untouched
  original file. Unknown sheets/cells, formulas, and styles remain recoverable.
- SQLite editor saves validate definitions and rename both historical references
  and snapshot identities transactionally. Rename histories and definition origins
  let Excel exports retain archived custom data. SQLite editing never prunes XLSX
  columns. Legacy XLSX editor cleanup remains an explicit compatibility behavior.
- Excel exchange recognizes archived FoodItems `KCAL per Amount`/`Quantity`
  (including legacy serving aliases) and nutrient-ratio columns. Non-formula
  ratio cells are regenerated from current food values for every exported row,
  including additions and renames, using literal apostrophe-prefixed text with
  at least three integer digits and two decimal places (`'000.81`). Zero
  denominators produce blank cells. Original formulas are translated and
  retained; unrelated custom columns, comments, and styles remain preserved.
  The archive and SQLite data are never rewritten by this export normalization.
- Calendar and weight-trend functions still use a complete in-memory journal loaded
  at startup/reload. SQLite makes saves incremental; this change does not claim
  lazy loading of the entire interface/history. The existing `LoadedWorkbook` name
  is a compatibility DTO for either backend, including its already-decoded journal.

- Calculations, workbook storage, settings, and export modules do not import the
  main application or require Tk. Database and reusable-widget modules may
  depend on these modules; the dependency does not run in the reverse direction.
- `JournalState` owns the plain ledger and save/context flags. Compatibility
  properties on `JournalStateOwner` retain established app attributes while
  delegating their storage. `MealRowState` owns draft values and committed edit
  snapshots; `MealRowBindings` keeps Tk variables and layout references separate.
  Saving another field during a row edit preserves that row's committed record.
  The app captures widget values before asking the state model to capture a day.
- One-off foods store complete serving totals in the existing journal nutrient
  snapshot with `entry_type="custom"` and an `entry_id`; SQLite needs no schema
  migration or synthetic food definition. Row capture retains both markers.
  Manual snapshots never fall back to a same-named food preset. The modal edits
  a copy until confirmation; Save revalidates the context, historical lock, and
  finite positive amount / finite nonnegative nutrients. Failed writes retain
  the applied row, and retry updates that same row. Normal food validation stays
  unchanged. Distribution copies the identity and scales nutrients; consolidation
  matches that identity so separately entered generic foods cannot merge by name.
  Food-definition renames skip one-off records. HTML/JPG use the same captured
  row values and totals as regular entries. Excel Logs appends optional `Log Entry
  Type` and `Log Entry ID` columns, preserving existing column positions and
  manual identity through export/reimport. Legacy logs without these headers keep
  their existing behavior; known manual entries with incomplete nutrition fail
  validation instead of becoming ordinary foods.
- `distribute_meal_entry` in `nutrition_studio/domain/state.py` returns a new day's meal ledger
  for one selected entry. Decimal arithmetic conserves entered amounts; recorded
  nutrient snapshots scale proportionally without rereading food database values.
  Other entries retain their order and data. The app verifies edit/date locks,
  completes pending edits, and publishes the transformed ledger through the
  existing storage transaction before rebuilding the row UI; save failure rolls
  back to the original ledger. Zero-sized portions never create invalid food rows.
- `food_in_other_meals` and `consolidate_meal_entry` implement the reverse action
  for exact food-name matches. Consolidation adds amounts using Decimal and sums
  recorded nutrients, retaining frozen values rather than recalculating them.
  Different units or mixed known/unknown nutrient values are rejected before
  transformation. The context-aware UI calls `transfer_food_row`; the explicit
  `distribute_food_row` adapter remains available to existing tools. Row icons and
  callable tooltips reflect committed matches, refreshing after saves, deletion,
  restoration, and food-name changes. Amount-only previews retain the optimized
  per-meal totals path without rescanning all transfer actions.
- The XLSX migration/compatibility reader `read_workbook(path)` returns a complete validated `WorkbookData` result.
  The app adopts it only after reading succeeds. `decode_log_rows` preserves
  historical nutrient snapshots and weight-measurement markers and returns
  legacy window metadata for the app to restore.
- The explicit XLSX adapter `save_workbook_data` accepts records, profile updates, geometry,
  appearance, and the expected workbook revision. The app retains responsibility
  for completing edits, save-status feedback, and navigation after successful
  saving. Custom worksheet content and external-edit checks remain in storage.
- `_html_report_data` captures ordinary Python values into `ReportData`.
  `render_html_report` returns HTML without opening a window, saving a file, or
  reading interface variables. The app handles export filenames, browser opening,
  and error dialogs. The renderer accepts an optional generation timestamp for
  deterministic tests.
- Report construction is a sequence of named steps for profile data, calculation
  explanations, trends, nutrition notes, cards, and meals. One substitution pass
  interprets only original template tokens, retaining literal token-like text
  entered by users. The existing generated layout and number precision are retained.
- JPG rendering remains separate and receives plain data. Historical nutrient
  snapshots in workbook records are distinct from the JPG Nutrition Snapshot.
- Startup and user-requested Reload Database loading, HTML generation,
  and JPG generation run in one worker. The app captures values before submission;
  submission copies those ordinary arguments. Tk polling handles results, dialogs,
  browser opening, and adoption of loaded data on the main thread. Workers never
  receive widgets, Tk variables, or application methods.
- Main-window editing/navigation controls pause during these operations. Their
  prior states return before completion callbacks run; the current date's
  permissions are reapplied after success/failure callbacks, including submission
  failures, so a task crossing midnight cannot restore stale locks. Keyboard
  callbacks also check the busy state.
  Reading, scrolling, and User Guide remain available. Closing defers until the
  operation completes, then runs normal edit validation and database saving.
  Failure keeps the window open when saving cannot succeed. Explicit destruction
  cancels polling and joins the worker before releasing logging/window resources.
- `_refresh_date_state` updates date labels, profile locks, meal controls, and
  the historical Edit action in place. The minute timer and focus events check
  for a changed local day; Today on the selected day and background completion
  force a refresh. Busy/loading operations defer this work until completion.
  Passive refresh never saves, switches context, or rebuilds rows, preserving
  drafts, edit snapshots, recorded demographics, and weight provenance. Empty
  historical input rows are hidden, while unfinished rows stay visible and
  disabled until the user confirms Edit. Historical unlocking also uses this
  path, so it cannot discard overnight drafts. Profile measurements remain
  locked outside today, even with historical meal editing enabled.
- SQLite autosaves and database-editor transactions remain synchronous: their
  boolean success contract controls navigation, rollback, and editor closing.
  Moving those writes to the worker requires converting the whole transaction
  workflow, rather than treating queued work as a successful save. Existing
  `load_database()`, `generate_report()`, and `generate_jpg_screenshot()` calls
  retain their synchronous behavior; GUI load/export requests use background mode.
- HTML publication now uses a completed same-directory temporary file and atomic
  replacement, retaining a prior export if publication fails. JPG and workbook
  atomic publication and workbook revision checks remain in their owning modules.
- `nutrition_studio.app` re-exports established helper names (also available through `nutrition_app`) for existing tools.
  New code should import helpers from the module that owns them. Tests that mock
  a dependency must patch the module where that dependency is actually used.

## Paths and behavior

`nutrition_studio.settings.APP_DIR` resolves to the project root independently
of the working directory. `DATA_DIR`, `ARCHIVE_DIR`, and `EXPORT_DIR` identify
`data/`, `archives/`, and `exports/`. The authoritative store is
`data/nutrition_app.sqlite`; the original migration workbook and spreadsheet
backups are retained unchanged in `archives/`. Existing HTML/JPG files have been
moved unchanged to `exports/<client>_Reports/` and `exports/<client>_Snapshots/`;
new exports use those folders and the same filenames. Appearance preferences
and diagnostic logs retain their per-user locations.

Moving the package later must retain an explicit project/data path policy rather
than treating the current working directory as the data root. Test writes and
export-folder overrides must target temporary paths. Mac/Linux handoffs copy the
project structure with the app closed, using one machine at a time.

Diagnostics use `nutrition.log` beside the per-user settings JSON, with a 1 MB
rotation threshold and three backups. Importing modules does not create logs;
the main window owns handler setup and cleanup. Unwritable log locations fall
back to stderr. Unexpected Tk callbacks and load/save/export failures retain
tracebacks. Tests redirect logs, settings, exports, and workbook writes to temp paths.

## Verification

- `python3 -B -m unittest discover -s tests -t . -p 'test_*.py' -q`
  checks application behavior, module isolation, data adapters, and report content.
- `NUTRITION_GUI_TESTS=1 python3 -B -m unittest -v tests.test_nutrition_ui`
  runs native window tests in a graphical session.
- `NUTRITION_BROWSER_TESTS=1 python3 -B -m unittest -v tests.test_nutrition_report`
  enables local Chrome responsive-layout and PDF checks when Chrome is installed.
- `tools/benchmark_nutrition_performance.py` remains a development tool, using
  temporary workbook copies to measure saving, totals, autocomplete, and search.

All checks that write workbooks use temporary files or copies.

`tests/test_project_layout.py` verifies that the established import aliases the
real application module, both launchers dispatch correctly from another working
directory, and all three tools support direct and module execution. The module
boundary checks also verify the relocated database/archive/export paths and
template loading without importing Tk or the main application.

`tests/test_nutrition_sqlite.py` verifies real SQLite migration, transactions, rollback,
conflicts/locks, renames, snapshots, backups, Excel exchange, and app workflows.
`NativeSQLiteTests` verifies actual SQLite-backed controls. Older workbook regression
fixtures explicitly select the XLSX adapter; no test uses the workspace database.
`tools/benchmark_nutrition_storage.py --output /private/tmp/storage.json` compares actual
app save paths and storage loads using identical source bytes and temporary copies.

See [NUTRITION_REFERENCES.md](NUTRITION_REFERENCES.md) for the goal-calorie-based
carb/fat ranges, age/sex fiber references, and distinction between range status
and target progress. These rules remain in the pure calculation module.
See [BODY_FAT_GOAL.md](BODY_FAT_GOAL.md) for optional target metadata, planning
assumptions, date handling, and UI/HTML/JPG behavior.

See [CONTRIBUTING.md](../CONTRIBUTING.md) for maintenance conventions shared with Arboleaf Generator.

## Birth date and age

Profile payloads can contain an ISO `birthday`; the existing SQLite schema and
legacy `age` field remain compatible. New Profiles forms edit Birth date and show
calculated Age, while existing age-only profiles remain usable until a real
birthday is provided. Do not infer birthdays from an age. New profiles require
a birthday; existing known birthdays cannot be cleared. Main Age/Gender fields
are labels. Current/future ages follow the selected date; existing historical
profile snapshots retain their recorded demographics. No birthday metadata is
required in historical log rows. Journal captures merge preset metadata so daily
measurement changes retain birthdays. Profile reads and editor rows derive
current ages without mutating database files merely to display them. Open editors
refresh age displays at a day change, checked once a minute; window destruction
cancels that timer. Feb 29 birthdays advance on March 1 in non-leap years.

Excel import recognizes Birthday, Birthdate, Date of Birth, and DOB columns,
including native Excel date cells. Excel exports append Birth date and refresh the
preset Age, retaining original archives and frozen journal ages. Profile table
widths use measured headings, fixed-format examples, choice maxima, and current
record values; remaining width is shared by Name, Activity Level, and Goal.

The Profiles date field is labeled **Birth date (YYYY-MM-DD)** with a **Select…**
button. Its calendar has Month and Year controls, limits dates to today or
earlier, and commits only on **Use date**. An unknown date starts unselected;
opening/cancelling/navigation do not write a guessed date or alter profile data.
Stored `birthday` payloads and public helper names retain backward compatibility;
old Birthday/Birthdate/DOB Excel headings remain accepted. Exported date headings
use Birth date even when the workbook archive originally used Birthday.
