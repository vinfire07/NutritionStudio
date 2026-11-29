# Optional body-fat goal estimate

Added 17 October 2026. This is a user-selected planning scenario, not a clinical
target recommendation or a dynamic weight-loss forecast.

## Calculation

With weight `W` in pounds, current body-fat fraction `C`, and target fraction `T`:

1. Lean mass = `W × (1 − C)`.
2. Estimated target weight = `lean mass / (1 − T)`.
3. Estimated fat loss needed = `max(0, W − target weight)`.
4. Rough calorie equivalent = `fat loss needed × 3500`.
5. Planned deficit = existing estimated TDEE minus the existing calorie target.
6. Remaining days = `ceil(calorie equivalent / planned deficit)`.
7. Estimated date = **selected log date** plus remaining days.

For 147 lbs, 21.6% current body fat, 13% target, and a hypothetical constant
393 kcal/day deficit: lean mass is 115.248 lbs, target weight is about 132.469 lbs,
fat loss needed is 14.531 lbs, calorie equivalent is 50,858.621 kcal, and remaining
time rounds up from 129.411 to 130 days. Starting 17 October 2026 gives
24 February 2027. The app's existing goal formula determines its own planned
deficit; it does not replace it with this illustrative 393 kcal/day value.

The calculation assumes constant lean mass and a constant daily deficit. The
3,500 kcal/lb rule is an approximation; changes in expenditure, body composition,
measurement error, and adherence are not modeled. The app does not recommend
13% universally, change calorie targets to meet a deadline, or infer that
logged deficits establish an actual change in body composition.

Sources: [ACE Fitness Math, pp. 16–18](https://www.acefitness.org/continuingeducation/courses/support_items/OLC-MATH-10/coursecontent.pdf)
for the constant-lean-mass weight calculation and the
[Endocrine Society scientific statement](https://pmc.ncbi.nlm.nih.gov/articles/PMC5888222/)
for the limitations of linear calorie-to-weight projections.

## UI and export behavior

- `domain/body_fat_goal.py` owns calculations, status, display precision, and
  the explanation shared by the main UI and HTML Calculation Breakdown.
- The optional input sits beside Goal in Nutrition Settings. Its four result
  labels appear below that group and hide when no target is set. Inputs and
  results wrap with the existing profile layout. Read-only labels never join
  the editable-control list. Existing historical and background-task locks apply.
- Values preview when profile inputs change. Enter/focus-out validates and
  saves, using the existing transaction/error behavior. Only finite percentages
  strictly between 0 and 100 are accepted; blank clears the optional goal.
- HTML shows a compact panel after client details and before the daily overview,
  with the full formula in both screen and print Calculation Breakdown.
- JPG includes current/target body fat, target weight in lbs/kg, and estimated
  date with days immediately after Goal. The assumption note is omitted from
  JPG at the user's request; it remains in the main UI and HTML report. The existing
  two-line footer, food totals, and nutrition table are retained.
- Both exports omit the goal summary when its target is blank. Missing current
  measurements or a nonpositive/missing planned deficit yields Estimate unavailable.
  Valid measurements can still provide target weight/fat loss without a timeline.
  Current body fat at/below the target yields Target reached, with no projected
  date. Invalid dates or date overflow produce an unavailable timeline.

## Storage and compatibility

`target_bodyfat` is optional metadata in profile/daily-profile JSON. Existing
SQLite schema version 1 supports it without an ALTER TABLE or database rewrite.
The input is saved with the selected day and updated into presets only on today,
following existing profile-save rules. Daily history does not inherit targets
from a newer preset. Future contexts continue using presets, as other profile
fields do. Duplicate retains the recorded target; switching meals does not move
profile metadata. Database Management can set/clear preset targets without
rewriting historical days.

Excel definitions use `TargetBodyFat` (also accept `Target Body Fat (%)` and
`TargetBF`). The log schema appends `TargetBodyFat` after the existing columns,
leaving prior column positions intact. Missing/blank target cells remain
optional, and known current BodyFat values are matched independently of the new
target header. The archived import workbook remains untouched. Explicit Excel
exports and the legacy XLSX adapter preserve target values through round trips.
Clearing a target clears its stored value; it does not delete previous days.
