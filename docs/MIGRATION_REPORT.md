# SQLite migration — 12 October 2026

Nutrition Studio now uses `data/nutrition_app.sqlite` as its primary store.
The migration imported and verified:

| Data | Records |
|---|---:|
| Food definitions | 200 |
| Client presets | 3 |
| Meal entries | 988 |
| Daily profile snapshots | 90 |
| Explicitly recorded weight readings | 3 |

SQLite integrity check: **ok**. Loaded foods, presets, complete meal records,
nutrition snapshots, daily profiles, measurement markers, and legacy appearance
metadata match the established workbook decoder exactly. The original XLSX is
unchanged, and its exact bytes are also retained in SQLite's `workbook_archive`
table, including custom sheets/cells, formulas, styles, and unrecognized rows.

Source SHA-256: `ae3391aceded23fb84afe2814c29df3cea31c2079abba14dbe3fd876bd4c2988`.

Normal edits now write changed day contexts transactionally. The original XLSX
is the migration archive; subsequent edits do not update it. Use Database
Management > Export Excel Workbook for a current spreadsheet, or Back Up Database
for a complete SQLite copy. Restart Nutrition Studio to load the new backend.
Close the app before transferring the primary database between Mac and Linux.
The database and completed backups remain trackable; temporary SQLite transaction
files are ignored.

All **161 tests passed**, including original Excel compatibility, SQLite migration,
transaction/lock/conflict/rollback behavior, recorded-weight and rename preservation,
backups/Excel exchange, native UI, and browser/PDF checks. Test writes used temporary
files. The real database was created only after these checks; final verification
opened it read-only.

The same-data storage benchmark measured 286.113 ms for a forced XLSX app save and
1.076 ms for a SQLite selected-day save (seven-run medians; excludes native widget
rendering). See `PERFORMANCE_REPORT.md` for method, limits, and remaining timings.

After project organization, the primary database is in `data/`, the original
workbook and spreadsheet backups are in `archives/`, and generated client
folders are in `exports/`. These files were moved without changing their bytes.

## Food-name correction — 3 November 2026

The brand spelling was corrected to **Grandbisco** in 10 food definitions and
18 saved meal entries, including their nutrient-snapshot names. Matching text
in all three workspace XLSX files and four existing JPG snapshots was corrected
as well. Amounts, nutrients, profile values, and the snapshots' original goal
estimates and layouts were preserved.

The workbook files in `archives/` now include this spelling correction. The
source SHA-256 above still identifies the original migration-time workbook,
whose unchanged bytes remain in SQLite's `workbook_archive` table. Original
food-name aliases and rename history remain internal export provenance so that
future Excel exports retain their original custom cells and styles while showing
the corrected names.

## Food-name corrections — 14 November 2026

Six food names were corrected in the active SQLite database and 13 linked meal
entries. The three workspace XLSX files were updated (45 matching cells total),
along with 15 matching entries in 11 saved HTML reports. JPG snapshots were
checked and contained none of these names. Food values, nutrient snapshots,
profile data, and other journal content were verified unchanged. The original
workbook archive stored in SQLite remains byte-for-byte unchanged; rename
provenance keeps future Excel exports consistent with the corrected names.
