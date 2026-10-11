# Nutrition Studio performance comparison

Measured on 10 October 2026 using the same machine and identical workbook bytes. The workspace workbook was verified unchanged.

## Measurements

| Operation | Before (ms) | After (ms) | Reduction |
|---|---:|---:|---:|
| Full workbook save | 673.969 | 250.779 | 62.8% |
| Logs sheet rewrite | 511.717 | 79.063 | 84.5% |
| Unchanged-save check | 4.487 | 4.457 | 0.7% |
| Database search burst: keyboard handler work | 2.952 | 0.159 | 94.6% |
| Database search burst: total refresh work | 2.878 | 2.240 | 22.2% |
| One-meal totals update, 30 total rows | 0.040 | 0.017 | 57.5% |
| One-meal totals update, 300 total rows | 0.287 | 0.100 | 65.2% |
| One-meal totals update, 3,000 total rows | 2.750 | 0.944 | 65.7% |
| Autocomplete, 10,000 foods, common match | 0.669 | 0.001 | 99.9% |
| Autocomplete, 10,000 foods, no match | 0.281 | 0.121 | 56.9% |

The seven-character database search burst performed **7 refreshes before and 1 after**.

## What changed

- Log writing caches the worksheet width and groups unmatched records by meal, avoiding repeated whole-sheet dimension scans and history searches. Original custom cells, styles, formulas, and historical nutrition values remain covered by regression tests.
- Database search waits 150 ms after the latest keystroke, cancels superseded searches, and reuses table rows. Clear search and sorting refresh immediately. Pending searches are cancelled when the editor closes.
- Food/amount editing recomputes the affected meal and combines its totals with cached totals from the other meals. Structural operations and context reloads still recompute all meals. Nutrient values retain full precision.
- Autocomplete caches normalized names and stops at the first 30 visible matches while retaining insertion order. Reloading refreshes the cache; hidden flags are checked against current food records.

## Method and limits

- Storage measurements are medians of five unprofiled runs on temporary copies of the current workbook, containing 1,059 managed history records. They include loading and serializing the workbook but exclude native journal rendering.
- The database-search benchmark uses the native Tk UI and 199 foods. It types c → ch → chi → chic → chick → chicke → chicken as one rapid burst. The keyboard-handler timing excludes the intentional 150 ms debounce wait. Refresh work includes the final scheduled refresh; it does not measure perceived end-to-end typing latency.
- Meal totals and autocomplete timings use synthetic larger datasets, 100 repeated measurements, and warmed caches. Totals are split evenly across three meals; display variables use Tcl, with journal widgets and progress rendering replaced by test doubles.
- Millisecond-scale timings vary with system load. The unchanged-save check is effectively unchanged. The rounded microsecond autocomplete result indicates very little work, rather than a precise speedup factor.
- Saves still complete synchronously before navigation, closing, and save-dependent actions. The measured full save is about 251 ms, so some brief UI blocking remains; background saving was deferred to preserve transactional navigation and failure recovery.

## Reproducing the benchmark

Run `python3 -B tools/benchmark_nutrition_performance.py --output /private/tmp/nutrition_after.json --gui` in a graphical desktop session. Omit `--gui` for storage and calculation benchmarks only. The script writes only temporary workbook copies and its explicitly named JSON output.

The before-version source snapshot and input workbook are in `/private/tmp/nutrition_performance_before_ahfw9kes`. Add `--module-dir /private/tmp/nutrition_performance_before_ahfw9kes --workbook /private/tmp/nutrition_performance_before_ahfw9kes/nutrition_app.xlsx` to benchmark that version while it remains available.

## Validation

- 63 regression tests passed.
- 23 native UI tests passed, including search debounce, selected-row reuse, sort order, unfinished edits, pending-search cancellation, full-precision totals, historical snapshots, and custom worksheet-cell preservation.
- The embedded user guide was updated for the short search delay and immediate clear/sort behavior.
- The workspace workbook hash matches the untouched benchmark source.

## Raw results

```json
{
  "before": {
    "workbook_sha256": "73371c1013e3b3e25f5c0bd0b1f6c988c2590d1b29bfe35d8e89dce096b6c069",
    "repeats": 5,
    "history_records": 1059,
    "full_save_ms": 673.969,
    "unchanged_save_ms": 4.487,
    "log_rewrite_ms": 511.717,
    "one_meal_totals_30_rows_ms": 0.04,
    "one_meal_totals_300_rows_ms": 0.287,
    "one_meal_totals_3000_rows_ms": 2.75,
    "autocomplete_10000_common_ms": 0.669,
    "autocomplete_10000_no_match_ms": 0.281,
    "database_records": 199,
    "search_burst_callback_ms": 2.878,
    "search_burst_key_handler_ms": 2.952,
    "search_burst_refresh_count": 7
  },
  "after": {
    "workbook_sha256": "73371c1013e3b3e25f5c0bd0b1f6c988c2590d1b29bfe35d8e89dce096b6c069",
    "repeats": 5,
    "history_records": 1059,
    "full_save_ms": 250.779,
    "unchanged_save_ms": 4.457,
    "log_rewrite_ms": 79.063,
    "one_meal_totals_30_rows_ms": 0.017,
    "one_meal_totals_300_rows_ms": 0.1,
    "one_meal_totals_3000_rows_ms": 0.944,
    "autocomplete_10000_common_ms": 0.001,
    "autocomplete_10000_no_match_ms": 0.121,
    "database_records": 199,
    "search_burst_callback_ms": 2.24,
    "search_burst_key_handler_ms": 0.159,
    "search_burst_refresh_count": 1
  }
}
```

## SQLite migration comparison — 12 October 2026

The primary store is now `data/nutrition_app.sqlite`; the original XLSX is retained.
Measured on identical source bytes with 988 meal entries and 90 daily
profile snapshots. The source workbook was verified unchanged.

| Operation | XLSX (ms) | SQLite (ms) |
|---|---:|---:|
| Forced app save | 286.113 | 1.076 |
| Unchanged-save check | 4.717 | 0.400 |
| Storage load and history decode | 84.656 | 46.641 |

The forced-save reduction was 99.6% on this machine. SQLite saves
only changed day contexts and related preset updates in one transaction.
The workbook adapter reloads/serializes the complete XLSX. These timings are
medians of seven runs on temporary copies, with Tcl values and widget doubles;
they include app capture/signature/revision/save work, but exclude native widget
rendering, migration, Excel export, backup, file synchronization, and browser work.
Storage loads still read the complete history for calendars and trends.
An unchanged save does not perform a new transaction. Results vary by machine
and data; this is not a general SQLite-versus-Excel speed guarantee.

Reproduce with:

```sh
python3 -B tools/benchmark_nutrition_storage.py --output /private/tmp/storage.json
```

Source SHA-256: `ae3391aceded23fb84afe2814c29df3cea31c2079abba14dbe3fd876bd4c2988`.

```json
{
  "source_sha256": "ae3391aceded23fb84afe2814c29df3cea31c2079abba14dbe3fd876bd4c2988",
  "repeats": 7,
  "meal_entries": 988,
  "daily_profiles": 90,
  "xlsx_save_ms": 286.113,
  "xlsx_unchanged_save_ms": 4.717,
  "xlsx_load_ms": 84.656,
  "sqlite_save_ms": 1.076,
  "sqlite_unchanged_save_ms": 0.4,
  "sqlite_load_ms": 46.641
}
```
