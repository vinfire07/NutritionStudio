# Nutrition Studio project instructions

- Keep the embedded user guide (`USER_GUIDE_SECTIONS` in `nutrition_studio/guide.py`, displayed by `nutrition_app.py`) current with every program enhancement. Review and update the affected entries in the same change as the enhancement.
- Check instructions against actual controls, validation rules, save/reload behavior, historical data handling, and report output. Use the exact UI labels and explain changes that affect how users work with their data.
- For enhancements that do not change user-facing behavior, verify that the guide remains accurate; do not add implementation details solely to document an internal change.
- Preserve unrelated functionality and guide content. Mention guide updates or the result of the guide review when reporting changes.
- Run checks appropriate to code changes. Tests that save or alter workbooks/databases must use temporary files or copies; never modify the user's `archives/nutrition_app.xlsx` or `data/nutrition_app.sqlite` during testing.
- Keep calculation, workbook, settings, and export modules independent of Tk widgets, `nutrition_studio/app.py`, and the `nutrition_app.py` launcher. The main app captures interface values and handles dialogs; storage and renderers accept ordinary Python data. See `docs/ARCHITECTURE.md` for module boundaries.

- Follow `CONTRIBUTING.md` for maintenance and verification conventions. Keep journal records and edit snapshots in `nutrition_studio/domain/state.py`, nutrient metadata in `nutrition_studio/domain/metrics.py`, and row widgets/callbacks in `nutrition_studio/ui/meal_row.py`. Preserve compatibility adapters when moving existing interfaces.

- Preserve actual birth date metadata through profile editing, journal saves, and Excel exchange. Never invent a birthday from a legacy age. Main Age/Gender are read-only; calculate ages for their selected date without rewriting saved historical demographics.
