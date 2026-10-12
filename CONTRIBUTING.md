# Maintenance conventions

Nutrition Studio and Arboleaf Generator use these conventions while remaining
independently runnable projects. Their GUI frameworks and data formats differ;
neither project imports the other.

## Module responsibilities

- Keep domain state, validation, calculations, and export inputs independent of Tk.
  Capture ordinary values at the interface boundary. Keep widgets and dialogs in UI code.
- Split large operations into named steps. Prefer guard clauses and small focused
  functions over deeply nested callbacks. Group reusable display metadata in one module.
- Preserve public entry points through explicit adapters when moving responsibilities.
  Core models should be directly testable without constructing a window.
- Preserve numerical precision until presentation. Review boundary cases before
  changing validation, rounding, units, or interpretation text.
- Keep the established appearance, zoom, keyboard, focus, and scrolling conventions.
  Put style definitions in the appearance module, without sharing live Tk styles
  between independent applications.

## Errors and persistence

- Core code raises useful exceptions; UI boundaries display the corresponding feedback.
  Log unexpected failures with their tracebacks. Catch specific expected exceptions
  where possible. Broad catches belong at transaction or task boundaries that must
  retain state and restore controls.
- Keep publication contracts explicit. Nutrition workbooks and JPG exports replace
  completed temporary files; workbook saves also check the expected revision.
  Retain custom worksheet content, historical nutrient snapshots, and weight provenance.
  Existing HTML and JPG exports for the same client/date retain their current naming policy.
- SQLite is the authoritative store. Save changed day contexts with preset changes
  in one revision-checked transaction. Retain frozen nutrient snapshots, row order,
  missing values, explicit weight markers, and history for deleted presets/foods.
  Migrations must verify source equality and publish a new database without overwrite.
  Tests must select temporary database paths before constructing the application;
  the workspace SQLite file and source workbook must never be used for test writes.
- Avoid introducing background saving without defining edit completion, snapshot
  ownership, conflict checks, success feedback, and shutdown behavior first.
- Background functions accept captured ordinary values. Never pass Tk variables,
  widgets, or application methods to the worker or call Tk from worker threads.
  Poll completion on the main thread; preserve prior control states and wait for
  pending operations before normal close validation/saving. Keep synchronous
  transaction adapters until their callers can handle asynchronous success/failure.
- Keep `nutrition_studio/exports/report_template.html` beside its report renderer. Template-only
  edits still require report content, responsive-layout, and print checks.

## Verification and documentation

Run ordinary checks with:

```sh
python3 -B -m unittest discover -s tests -t . -p 'test_*.py' -q
```

Run native interface and browser checks on a graphical machine with Chrome installed:

```sh
NUTRITION_GUI_TESTS=1 NUTRITION_BROWSER_TESTS=1 python3 -B -m unittest discover -s tests -t . -p 'test_*.py' -q
```

All saves, settings, logs, and exports in tests must use temporary files or copies.
Never modify the user's workbook during checks. Each native UI test starts from
its own reset fixture so earlier edits cannot affect later expectations.

Keep `nutrition_studio/guide.py` accurate whenever user-facing behavior changes. Review it
for internal refactors, without adding implementation details to the user workflow.
Update `docs/ARCHITECTURE.md` when module ownership changes. Use
`tools/benchmark_nutrition_performance.py` when modifying repeated work or large-data paths.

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
