# Nutrition Studio

A desktop food and fitness journal with SQLite storage, Excel exchange,
HTML reports, and JPG snapshots. Log saved database foods or use **One-off…**
in a meal’s Action heading to enter a food/drink serving and its nutrition totals
without adding a food definition.

## Run

From this project folder:

```sh
python3 -m pip install -r requirements.txt
python3 nutrition_app.py
```

Alternatively, use `python3 -m nutrition_studio`. The launcher also works from
another working directory when invoked by its full path. Keep the project
folder together when copying it between machines.

## Project layout

| Location | Purpose |
| --- | --- |
| `nutrition_app.py` | Compatibility launcher and established import interface. |
| `nutrition_studio/app.py` | Main window and application coordination. |
| `nutrition_studio/ui/` | Windows, controls, appearance, and widgets. |
| `nutrition_studio/domain/` | Journal state, calculations, and nutrient metadata. |
| `nutrition_studio/storage/` | SQLite, workbook compatibility, and Excel exchange. |
| `nutrition_studio/exports/` | HTML/JPG renderers and the required HTML template. |
| `nutrition_studio/settings.py`, `guide.py`, `tasks.py`, `diagnostics.py` | Paths, embedded guide, background operations, and logging. |
| `tests/` | Regression, module-boundary, UI, and browser tests. |
| `tools/` | Migration and performance commands. |
| `docs/` | Architecture, migration verification, and performance findings. |
| `data/nutrition_app.sqlite` | Authoritative current journal database. |
| `archives/` | Original migration workbook and spreadsheet backups. |
| `exports/` | Existing and new client-specific `*_Reports` and `*_Snapshots` folders. |

No package installation or packaging framework is required; dependencies are
listed in `requirements.txt`. New imports should use `nutrition_studio` module
paths. `import nutrition_app` still exposes the application module for existing
callers. Helper modules formerly in the project root now live in the package.

## Data and machine handoffs

Close Nutrition Studio before synchronizing the project between Mac and Linux,
and use one machine at a time. Keep the completed `data/nutrition_app.sqlite`,
the application package and template, launcher, dependencies, and any desired
archives and exports. These data folders remain trackable by Git; caches and
temporary transaction files are ignored.

The original `archives/nutrition_app.xlsx` is retained unchanged and is not
updated by later edits. Use **Database Management > Export Excel Workbook** for
a current spreadsheet, or **Back Up Database** for a consistent database copy.
Restore a backup to `data/nutrition_app.sqlite` with the application closed.
Appearance preferences and diagnostic logs retain their per-user locations.

## Maintenance commands

```sh
python3 -B -m unittest discover -s tests -t . -p 'test_*.py' -q
NUTRITION_GUI_TESTS=1 NUTRITION_BROWSER_TESTS=1 python3 -B -m unittest discover -s tests -t . -p 'test_*.py' -q
python3 tools/migrate_nutrition_data.py --help
python3 tools/benchmark_nutrition_storage.py --output /tmp/nutrition-storage.json
python3 tools/benchmark_nutrition_performance.py --output /tmp/nutrition-performance.json
```

Tools also support `python3 -m tools.<module_name>`. Migration refuses an
existing destination and does not merge workbooks into the active database.
Tests and benchmarks write to temporary databases/workbook copies.

See [CONTRIBUTING.md](CONTRIBUTING.md), [the architecture](docs/ARCHITECTURE.md),
[the migration report](docs/MIGRATION_REPORT.md), and
[the performance report](docs/PERFORMANCE_REPORT.md).
The [nutrition reference rules](docs/NUTRITION_REFERENCES.md) explain the
calorie basis, carb/fat ranges, fiber adequate intakes, and target percentages.
The [body-fat goal estimate](docs/BODY_FAT_GOAL.md) describes optional goal
planning, its assumptions, saved metadata, and report/snapshot summaries.

## Shared standards maintenance

Read this repository's [AGENTS.md](AGENTS.md),
[PROJECT_STANDARDS.md](PROJECT_STANDARDS.md), and
[PROJECT_INSTRUCTIONS.md](PROJECT_INSTRUCTIONS.md) before maintenance.
The shared files are included in each project for GitHub checkouts; project
instructions preserve application-specific contracts.

Before editing shared policies, run `python3 -B tools/sync_project_standards.py --check`
and reconcile divergent copies. Add reusable standards to `PROJECT_STANDARDS.md`,
update its version/date, run `python3 -B tools/sync_project_standards.py`, then
repeat `--check`. All available sibling project copies are synchronized; local
project instructions remain distinct. Missing checkouts are not created, and
no files are committed or pushed automatically. These maintenance files/tools
are independent of application runtime and its user guide.
