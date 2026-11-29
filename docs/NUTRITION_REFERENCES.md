# Nutrition reference calculations

Reviewed 14 October 2026 against [Health Canada's Dietary Reference Intake
tables](https://www.canada.ca/en/health-canada/services/food-nutrition/healthy-eating/dietary-reference-intakes/tables/reference-values-macronutrients.html).
These general references describe healthy populations, not personalized treatment.
The app does not collect pregnancy/lactation status or clinical dietary needs.

## Planned calorie basis

The existing BMR, activity multiplier, goal adjustment, calorie comparison
tolerance, and 1.8 g/kg exercise protein target are preserved. Ranges use the
goal-adjusted calorie target: TDEE plus the selected goal offset. They do not
use BMR, unadjusted TDEE, or logged calories. For weight loss the existing offset
is minus the smaller of 500 kcal or 15% of TDEE.

- Carbs: 45–65% of planned calories divided by 4 kcal/g. This replaces the
  previous ±10% comparison tolerance around the carb allocation.
- Fat: 20–35% of planned calories divided by 9 kcal/g, retaining the existing
  adult band. The app continues accepting ages 18–120; this adult fat convention
  is unchanged, although the source's 4–18-year fat band is 25–35%.
- Fiber: age/sex-based adequate intake, replacing 14 g per 1,000 TDEE calories.
  Men 19–50: 38 g; men 51+: 30 g; women 19–50: 25 g; women 51+: 21 g.
  At the supported age-18 boundary use the adolescent AI: males 38 g, females 26 g.
  Fiber is an adequate intake rather than a bounded range; no formal upper
  intake limit is established. Lack of an upper limit does not imply unlimited
  intake is appropriate.

## Range status versus target progress

Carb and fat status use inclusive gram ranges and full-precision intake.
Protein and fiber report Reference Met at 100% of their targets or more.
The carb target remains the energy left after protein and 30%-energy fat are
allocated; its allocation is not changed to the range midpoint. For unusual
profiles that allocation can fall outside the general carb range. The two
comparisons are displayed separately rather than silently changing protein.

Progress bars and **% Target** divide intake by the single target (kcal or g).
They do not show percent of dietary energy. A bar can be below 100% with a
Within Reference Range status. Percentages above 100% remain visible while bar
widths are capped at 100%. The HTML cards show range references and target
progress labels; the JPG shows only the intake, target, and target-percentage
columns, omitting the separate range rows and explanatory text at the user's
request. The JPG footer retains its two attribution lines.

Fiber uses the age/sex already resolved for the selected day, including recorded
historical demographics. Existing food nutrient snapshots, journal amounts,
database records, archived workbooks, and previously generated exports are not
rewritten. Newly generated reports use the revised reference rules.

`domain/calculations.py` owns the rules, range formatting, and statuses shared
by the UI and HTML renderer. `FIBER_G_PER_1000_MAINTENANCE_KCAL` remains available
for compatibility with older imports but no longer sets the fiber target.
