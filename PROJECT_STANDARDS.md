# Shared Project Standards

<!-- Shared project policy: synchronized copies. -->

Version 9 · Updated 20 October 2026

These are the shared maintenance standards for NutritionStudio,
ArboleafGenerator, Billwise, and future projects. Identical copies of this file
and `AGENTS.md` live inside every project repository, so each GitHub checkout
contains its own complete shared guidance. Project-specific instructions live
in `PROJECT_INSTRUCTIONS.md` and `CONTRIBUTING.md` and remain independent.
Optional parent-folder copies are convenience copies, not required dependencies.

Each application remains independently
runnable and retains its own purpose, calculations, data, and features.

## Maintaining synchronized copies

- Record each new or changed reusable standard in `PROJECT_STANDARDS.md` in the
  project where the change originates, and update this document's version/date.
  Changes specific to one application's business rules belong in that project's
  `PROJECT_INSTRUCTIONS.md` or `CONTRIBUTING.md` instead.
- `AGENTS.md`, `PROJECT_STANDARDS.md`, and `tools/sync_project_standards.py` are
  shared files; their contents must match in all available project repositories.
  They must remain eligible for Git commits. Do not overwrite project-specific
  instructions with the shared copies.
- Before editing shared policies, check for drift and reconcile divergent edits:

  ```sh
  python3 -B tools/sync_project_standards.py --check
  ```

- After reviewing the authoritative project's changes, synchronize from that
  project and verify again:

  ```sh
  python3 -B tools/sync_project_standards.py
  python3 -B tools/sync_project_standards.py --check
  ```

- The tool uses the project containing it as the source. `--source-project` and
  `--projects-root` allow explicit source/workspace locations. It finds the three
  named sibling projects and additional siblings with managed standards copies;
  it never creates missing project checkouts. Copy the shared files/tool into a
  new project once to register it for subsequent synchronization.
- The tool publishes files atomically and checks for edits during its run.
  `--check` changes nothing and returns a nonzero status for missing/different
  copies. It does not merge divergent policy text automatically. Existing marked
  parent-folder copies are updated too; a standalone clone works without them
  and does not create policy files in an unrelated parent directory.
- Synchronize in the same change that introduces the standard. Report missing
  checkouts, permissions failures, or unresolved conflicts honestly. Repeat the
  sync when those projects become available; do not claim continuous background
  or cross-machine synchronization.
- Commit the local policy files/tool along with the relevant project changes in
  each repository when requested. Synchronization alone does not stage, commit,
  push to GitHub, or reconcile changes across separate computers.

## Using these standards

When the user says **apply standards**, **standardize this project**, or asks
for consistency with the other projects:

1. Read this repository's shared `AGENTS.md` and this file, the target
   project's `PROJECT_INSTRUCTIONS.md` if present, `CONTRIBUTING.md`, README, architecture, and current code.
2. Identify the requested project. Apply changes to that project; change
   multiple projects only when the user requests them.
3. Compare the project against every applicable section below. Briefly explain
   the gaps and intended changes, then implement the authorized work.
4. Preserve existing functionality, public launchers, saved data, calculation
   rules, and unrelated user changes. Use compatibility adapters when moving
   established interfaces.
5. Update the built-in guide and affected maintenance documents. Run the
   appropriate checks using temporary data.
6. Report what changed, what was verified, guide updates or review, and any
   applicable standard that remains unmet. Explain why a standard is not
   applicable instead of forcing an unrelated feature into the application.

The user's current instructions take precedence. Project-specific instructions
refine these shared rules. Resolve a material conflict before changing the
conflicting behavior; continue independent work where possible. The shared Git
policy below is an explicit user choice and supersedes earlier ignore rules
that excluded completed project data or exports.

Saving this document does not claim that every project already meets every
standard. An **apply standards** request requires inspection and implementation,
not just a statement that the file has been read.

## 1. Preserve the application and its data

- Keep every existing feature unless the user explicitly requests its removal.
- Keep the established main filename and supported launch methods. Preserve
  existing imported application/helper identities where callers rely on them.
- Retain validation, units, precision, date handling, historical records,
  identifiers, notes, and report content. Avoid silent recalculation of history.
- For time-derived fields, use the relevant record/report date and refresh when
  that context changes. Preserve recorded historical values and known source
  metadata; never fabricate missing source dates from a cached derived value.
- Standardization alone does not authorize replacing a storage backend,
  changing business rules, deleting records, or overwriting user data.
- Respect existing publication rules: some outputs replace only after
  confirmation; others receive unique filenames. Do not change those policies
  merely to make the code look alike.
- Prefer completed temporary files and atomic publication for replacement.
  Failed saves must retain the earlier file and the user's pending work.
- Preserve revision/conflict checks, content verification, transactions, and
  established backup behavior. Never present a queued or failed save as saved.

## 2. Project organization

Use the following organization where the application has those responsibilities:

```text
Project/
  existing_launcher.py
  application_package/
    __init__.py
    __main__.py
    app.py
    settings.py
    tasks.py
    diagnostics.py
    guide.py
    ui/
    domain/
    storage/
    exports/
      report_template.html
      assets/
  docs/
  tests/
  tools/
  README.md
  CONTRIBUTING.md
  AGENTS.md
  PROJECT_STANDARDS.md
  PROJECT_INSTRUCTIONS.md
  requirements.txt
  .gitignore
```

- The root launcher stays small; application coordination lives in `app.py`.
- `ui/` owns widgets, windows, callbacks, layout, appearance, and scrolling.
- `domain/` owns plain records, edit snapshots, validation, calculations,
  metric metadata, and result formatting.
- `storage/` owns persistence, parsing, revisions, migrations, and backups.
- The package's `exports/` owns renderers and export publication helpers.
  Put required templates/assets beside the renderer.
- `docs/` owns technical documents and any Markdown user guide. A built-in
  Python guide can remain in the package's `guide.py`.
- `tests/` owns regression, boundary, layout, interface, and browser tests.
  `tools/` owns actual maintenance/migration/benchmark commands.
- Create folders for actual responsibilities, not empty folders solely to match
  the example. Separate user-data/archive/export folders are appropriate when
  the app owns those locations; preserve chosen external CSV locations.
- Resolve resources and owned data paths independently of the current working
  directory. Keep per-user preferences and logs at their established locations.
- Package initializers must not load Tk or the main application. Support the
  established script launcher and a package entry point when reorganizing.
- For file relocation, check destinations first, preserve contents, update
  references and guides, and verify data/assets before and after the move.
  Never overwrite an existing destination silently. Document moved paths.

## 3. Clean code and module boundaries

- Keep calculations, state, settings, storage, and rendering independent of Tk,
  the app module, and its launcher. They accept and return ordinary Python data.
- The app captures interface values and handles dialogs and browser opening.
  Renderers do not read widgets; storage does not display dialogs.
- Keep functions focused. Use meaningful names, named records for related
  values, short domain steps, and guard clauses for unavailable input.
- Centralize repeated metric definitions, units, validation, formatting, and
  palette rules in their owning modules. Preserve precision until display.
- Use explicit package imports. Preserve compatibility adapters where moving
  responsibilities would break established callers.
- Keep the projects independent. Reuse conventions, not imports from another
  app or shared live Tk styles. Do not add a shared runtime library merely to
  implement a consistent appearance.

## 4. Consistent desktop appearance and usability

NutritionStudio's current interface is the visual reference. Use its general
conventions while retaining each app's identity and existing framework:

- Blue branding, readable system sans-serif fonts, consistent spacing,
  grouped controls, clear primary actions, and readable results/tables.
- Light and dark modes with readable text, input, selection, warning, disabled,
  and chart colours. Labels must not be cropped at supported sizes or zooms.
- Zoom from 80% to 130% in 10% steps; clicking the percentage resets to 100%.
  Scale fonts and spacing together, including open utility windows.
- Remember the last usable window size, light/dark appearance, and zoom.
  Fit restored windows to the current screen and handle older settings.
- Responsive layout: controls remain reachable on narrow windows. Scroll long
  forms, allow necessary table scrolling, and keep key actions accessible.
- Mouse wheels and macOS trackpads must work over labels, fields, buttons,
  and empty areas. Scrolling over a selector must not change its chosen value.
- Keyboard focus stays visible. Support F1 for help, Escape for suitable
  dismissible windows, Enter for the relevant action, and Command equivalents
  on macOS where other platforms use Ctrl. Preserve existing app shortcuts.
- Date inputs show the expected format and offer a calendar where practical.
  Provide convenient month/year navigation for older dates. Opening, browsing,
  and cancelling a picker must not commit a guessed/default date; apply dates
  only after an explicit selection/confirmation.
- Use useful saved workspace choices for each app. Validate reopened files and
  selections; do not restore stale calculations or silently perform actions.
- Display **Developed by Enteng Veluz** consistently in the main app and
  reports. Keep utility windows consistent with their existing credit policy.
- Keep product text understandable. Show developer details in maintenance
  documents or diagnostic output rather than ordinary user workflows.

## 5. Consistent reports

- Follow NutritionStudio's report conventions: branded blue header, readable
  typography, compact client/date information, rounded cards, clear sections,
  useful section links, and developer credit.
- Preserve each app's calculations, tables, notes, warnings, charts, precision,
  and export choices. Consistency is not a reason to omit useful information.
- Keep long source paths out of prominent headers. Put file locations in the
  application's appropriate details area.
- Capture the selected light/dark mode when exporting. Print with a readable
  light palette; hide controls/navigation and retain the selected report view.
- Keep responsive layouts and tables usable on small screens. Prevent clipped
  labels and charts in screen and print output.
- HTML reports remain self-contained and usable offline. Embed required assets;
  keep third-party licenses with the project and exported assets as required.
- Chart display optimizations must preserve complete calculation inputs and
  clearly disclose reduced detail. Keep full detail available when it already
  exists. Preserve real dates, estimates, and averages correctly.
- Distinguish measured values from estimates in graphs and comparisons. Label
  aggregate points with their period and observation count, identify long gaps
  without fabricating readings, and hide unused scales when their series are
  hidden. Keep date labels readable on narrow charts and in print.
- Retain each app's supported PDF, CSV, HTML, and image workflows. Do not add an
  export type just because another project has it.

## 6. Background work, errors, and performance

- Keep Tk calls on the main thread. Workers receive captured ordinary data and
  return outcomes; they do not receive widgets, Tk variables, or app callbacks
  that access the interface.
- During long operations, show progress and temporarily disable conflicting
  actions while preserving reading/help where possible. Restore valid control
  states on success, failure, and submission errors.
- Normal closing must finish or safely resolve pending work, handle unsaved
  edits, save preferences, release workers/logs, and then destroy the window.
  Preserve each app's draft-validation and failure behavior.
- Do not introduce asynchronous writes until their success, rollback,
  navigation, conflict, and shutdown contracts are defined.
- Core failures raise useful exceptions; the UI gives actionable feedback.
  Keep bounded rotating diagnostic logs in a per-user location. Protect secrets
  and sensitive content in log output, including exception messages/chains.
- Measure suspected performance problems with realistic synthetic data before
  optimizing. Reduce repeated scans, unnecessary copies, redraws, and parsing;
  use bounded chunks/caches when suitable. Define cache invalidation clearly.
- Record measured methods, limitations, and memory/time tradeoffs. Avoid timing
  claims based on a single unqualified run or tests that merely mirror code.

## 7. Git and synchronization

**User decision: completed data and exports remain trackable in all three
projects.** Do not blanket-ignore databases, CSVs, workbooks, archives, backups,
HTML reports, or snapshots solely because they contain application data.

Keep a common `.gitignore` approach:

- Ignore Python bytecode/caches, test/lint caches, coverage output, virtual
  environments, build output, and package metadata.
- Ignore local preferences, environment secrets, diagnostic logs, editor/OS
  files, workbook lock files, and incomplete temporary saves.
- Ignore active SQLite transaction files: `*-journal`, `*-wal`, and `*-shm`
  for the database extensions actually used. Keep completed databases/backups
  trackable. Exclude incomplete migration/backup temporary files specifically.
- Keep example configuration, source code, templates, offline assets/licenses,
  documentation, and intended test fixtures trackable.
- Verify ignore patterns with Git in a temporary repository, including
  case-insensitive matching. Report templates must remain trackable on macOS.
- An ignore-rule change does not stage, commit, push, or publish data. Do those
  actions only within the user's requested scope. Existing tracked files need
  special care: adding an ignore rule does not remove them from history.
- Close database-writing apps before copying/synchronizing their primary data,
  and use one active writer at a time during machine handoffs. Preserve normal
  revision/conflict checks. Exports are not a substitute for database backups.
- Keep passwords and credential material out of Git, app databases, preferences,
  logs, and exports. Use the native credential store where supported.

## 8. Documentation and verification

- Keep the built-in User Guide current with every enhancement or bug fix that
  changes how a user works. Use plain language, task-oriented steps, examples,
  exact UI labels, and important limits. Put technical explanations in `docs/`.
- For internal-only changes, review guide accuracy and record that review;
  do not add implementation details to the everyday user guide.
- Keep README launch/setup commands, layout, dependency instructions,
  architecture, and CONTRIBUTING accurate. Update moved links and test imports.
- Maintain project instructions and the registry below when paths/contracts
  change. Do not change the shared policy casually as part of an unrelated fix.
- Run checks appropriate to the change: core validation/calculations/persistence,
  package boundaries and launchers, native UI, and browser/print/PDF behavior
  where affected. Match optional dependencies to the tests being run.
- All tests and benchmarks must use synthetic data, temporary files or copies,
  temporary preferences/logs/browser profiles, and dummy credential providers.
  Inject temporary storage paths before constructing an app. Never test saves
  against real user databases, workbooks, CSVs, or OS credentials.
- For reorganizations, verify both entry points, imports, resource loading from
  another working directory, and unchanged representative output. Verify moved
  data/assets by hashes or equivalent content checks.
- Report changes, verification results, guide review, remaining limitations,
  and user-visible restart/copying instructions. Do not invent passing checks.

## 9. Project registry and specific contracts

This registry describes current paths, not a substitute for inspecting files.
All three applications now use project-local packages. Preserve their supported
launchers, public imports, data locations, and project-specific contracts.

| Project | Established launcher | Runtime organization | Built-in guide | Primary data |
| --- | --- | --- | --- | --- |
| NutritionStudio | `nutrition_app.py` | `nutrition_studio/` | `nutrition_studio/guide.py` | `data/nutrition_app.sqlite`; original workbook in `archives/` |
| ArboleafGenerator | `arboleaf_generator.py` | `arboleaf/` | `docs/USER_GUIDE.md`, read by `arboleaf/guide.py` | User-selected CSVs; corrected copies/reports beside the source |
| Billwise | `billwise_app.py` and `Launch Billwise.command` | `billwise/` | `billwise/guide.py`, displayed by `billwise/ui/guide.py` | `data/billwise.sqlite3`; supports a separate database argument |

**NutritionStudio:** preserve frozen historical nutrients, explicit weight
markers, custom Excel content, and revision-checked SQLite transactions. Keep
journal/edit state in `nutrition_studio/domain/state.py`, nutrient metadata in
`domain/metrics.py`, and row widgets/callbacks in `ui/meal_row.py`. SQLite stays
the authoritative store; Excel exchange does not replace it.

**ArboleafGenerator:** preserve daily-reading selection, CSV validation,
correction provenance/content checks, forecasting limits, forecast freshness,
and complete calculation inputs when chart detail is reduced. Changing profile
height does not rewrite historical readings. Correction keeps the original CSV;
report naming preserves existing reports.

**Billwise:** preserve exact integer-centavo accounting, unknown versus zero
minimum payments, full-balance billing with cumulative partial-payment tracking,
1080-pixel-wide JPG monthly receipts with content-dependent height (replacing
CSV/HTML generation at the user's request). Receipts save automatically to
exports/Billwise_YYYY-MM_Receipt.jpg, atomically refresh the same month's file,
and open in the default browser after successful publication; skip opening while
closing. Copy previous month is removed at the user's request; retain existing
copied history/provenance. Verify completeness remembers one-time billers from all
saved earlier months, with reversible monthly expectations and no amount copying.
Preserve recurrence provenance and exclusions, duplicate-statement checks, and
local PDF-import workflows. Keep
passwordless imports without credential access. At the user's explicit request,
remembered PDF passwords use a separate portable SQLite file,
`<bills filename>.passwords.sqlite3`, beside the primary bills database. This is
a Billwise-specific exception to native-only credential storage: its private file
is unencrypted and must stay out of Git, preferences, logs, and reports. Copy
older native credentials without deleting them; preserve preferred associations
and try every unique saved password. Its credential-sensitive diagnostics retain useful stack locations without leaking
exception values or chains. Preserve automatic use of its local `.venv` and
existing launch scripts when reorganizing.

## 10. Current verification commands

Run these from the relevant project folder. Recheck the project's CONTRIBUTING
file after future reorganizations. Graphical checks need a desktop session;
browser checks need the project's supported Chrome/Chromium setup.

**NutritionStudio**

```sh
python3 -B -m unittest discover -s tests -t . -p 'test_*.py' -q
NUTRITION_GUI_TESTS=1 NUTRITION_BROWSER_TESTS=1 python3 -B -m unittest discover -s tests -t . -p 'test_*.py' -q
```

**ArboleafGenerator**

```sh
python3 -B -m unittest discover -s tests -t . -p 'test_*.py' -q
ARBOLEAF_GUI_TESTS=1 ARBOLEAF_BROWSER_TESTS=1 python3 -B -m unittest discover -s tests -t . -p 'test_*.py' -q
```

**Billwise**

```sh
python3 -B -m unittest discover -s tests -t . -p 'test_*.py' -q
BILLWISE_GUI_TESTS=1 .venv/bin/python -B -m unittest discover -s tests -t . -p 'test_*.py' -q
```

Use Billwise's project environment for the complete optional PDF suite.
Project-specific guide and architecture instructions still apply to each change.
