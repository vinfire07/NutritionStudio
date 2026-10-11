# Nutrition Studio project instructions

- Keep the embedded user guide (`USER_GUIDE_SECTIONS` in `nutrition_guide.py`, displayed by `nutrition_app.py`) current with every program enhancement. Review and update the affected entries in the same change as the enhancement.
- Check instructions against actual controls, validation rules, save/reload behavior, historical data handling, and report output. Use the exact UI labels and explain changes that affect how users work with their data.
- For enhancements that do not change user-facing behavior, verify that the guide remains accurate; do not add implementation details solely to document an internal change.
- Preserve unrelated functionality and guide content. Mention guide updates or the result of the guide review when reporting changes.
- Run checks appropriate to code changes. Tests that save or alter workbooks must use temporary files or copies; never modify the user's `nutrition_app.xlsx` during testing.
- Keep calculation, workbook, settings, and export modules independent of Tk widgets and of `nutrition_app.py`. The main app captures interface values and handles dialogs; storage and renderers accept ordinary Python data. See `ARCHITECTURE.md` for module boundaries.
