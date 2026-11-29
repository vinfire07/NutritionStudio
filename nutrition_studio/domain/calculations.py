"""Nutrition calculations and interpretation independent of the GUI."""
import datetime
import math
from nutrition_studio.domain.metrics import MACROS

MEALS = ["Breakfast", "Lunch", "Dinner"]

def nonnegative_number(value, label="value", *, positive=False):
    number = float(str(value).strip().lstrip("'"))
    if not math.isfinite(number) or number < 0 or (positive and number == 0):
        raise ValueError(f"{label} must be a finite {'positive' if positive else 'nonnegative'} number")
    return number

def meal_nutrients(food, quantity, food_db, snapshot=None):
    """Return unrounded nutrients, honoring an unchanged historical snapshot."""
    if (snapshot and str(snapshot.get("food", "")).strip() == food
            and str(snapshot.get("amount", "")).strip() == quantity):
        nutrients = {
            key: nonnegative_number(snapshot[key], key)
            if snapshot.get(key) not in (None, "") else None for key in MACROS
        }
        return nutrients, snapshot.get("unit", "g")
    info = food_db[food]
    ratio = nonnegative_number(quantity, "quantity", positive=True) / nonnegative_number(
        info["base_amount"], "reference serving", positive=True)
    return {key: nonnegative_number(nonnegative_number(info[key], key) * ratio, key)
            for key in MACROS}, info["unit"]

LBS_TO_KG_RATIO = 2.20462

PROTEIN_G_PER_KG = 1.8  # Adult training reference, not a universal requirement

FAT_CALORIE_SHARE = 0.30

FIBER_G_PER_1000_MAINTENANCE_KCAL = 14.0  # Legacy import; fiber now uses age/sex AI.

# Dietary Reference Intakes (Health Canada): adult energy-share ranges and
# age/sex-specific adequate intakes. See docs/NUTRITION_REFERENCES.md.
CARB_ENERGY_RANGE = (0.45, 0.65)
FAT_ENERGY_RANGE = (0.20, 0.35)


def macro_energy_range(macro_key, calorie_target):
    """Convert an energy-share band to grams using planned goal calories."""
    if macro_key not in ("carbs", "fat"):
        raise ValueError("an energy-share range requires carbs or fat")
    lower, upper = CARB_ENERGY_RANGE if macro_key == "carbs" else FAT_ENERGY_RANGE
    kcal_per_gram = 4 if macro_key == "carbs" else 9
    return calorie_target * lower / kcal_per_gram, calorie_target * upper / kcal_per_gram


def fiber_adequate_intake(age, gender):
    """Daily AI; the supported age-18 boundary uses the adolescent fiber AI."""
    if gender == "Male":
        return 38.0 if age < 51 else 30.0
    if gender == "Female":
        return 26.0 if age < 19 else 25.0 if age < 51 else 21.0
    raise ValueError("a valid sex setting is required for the fiber reference")


def macro_range_text(macro_key, calorie_target):
    lower, upper = macro_energy_range(macro_key, calorie_target)
    return f"{lower:,.1f}–{upper:,.1f}"

ACTIVITY_MULTIPLIERS = {
    "Sedentary (office job)": 1.2,
    "Light Exercise (1-2 days/week)": 1.375,
    "Moderate Exercise (3-5 days/week)": 1.55,
    "Heavy Exercise (6-7 days/week)": 1.725,
    "Athlete (2x per day)": 1.9,
}

def adult_bmi_category(bmi):
    """Use the same adult BMI category and display status across exports and UI."""
    if bmi < 18.5:
        return "Underweight", "warning"
    if bmi < 25:
        return "Normal", "success"
    if bmi < 30:
        return "Overweight", "warning"
    return "Obese", "danger"

def estimate_adult_energy(*, weight_lbs, height_cm, age, gender,
                          activity, body_fat_percent=None):
    """Compute independent adult BMI-related energy inputs (BMR/TDEE).

    Logged-food estimates and unlogged calories are not inputs here:
    they must not alter an independent expenditure estimate.
    """
    values = (weight_lbs, height_cm, age)
    if not all(math.isfinite(float(v)) for v in values):
        raise ValueError("profile values must be finite numbers")
    weight_lbs, height_cm, age = (float(v) for v in values)
    if not (18 <= age <= 120):
        raise ValueError("adult calorie estimates require an age from 18 to 120")
    if weight_lbs <= 0 or height_cm <= 0:
        raise ValueError("height and weight must be positive")
    if gender not in ("Male", "Female"):
        raise ValueError("a valid sex setting (Male or Female) is required for this equation")
    if activity not in ACTIVITY_MULTIPLIERS:
        raise ValueError("select a supported activity level")
    weight_kg = weight_lbs / LBS_TO_KG_RATIO
    bf = None
    if body_fat_percent not in (None, ""):
        bf = float(body_fat_percent)
        if not math.isfinite(bf) or not (0 < bf < 100):
            raise ValueError("body-fat percentage must be between 0 and 100, or blank")
    if bf is None:
        modifier = 5 if gender == "Male" else -161
        bmr = 10 * weight_kg + 6.25 * height_cm - 5 * age + modifier
        formula_name = "Mifflin-St Jeor"
        formula_math = (f"(10 x {weight_kg:.1f}) + (6.25 x {height_cm:.1f}) "
                        f"- (5 x {age:g}) {('+ 5' if modifier == 5 else '- 161')}")
    else:
        lbm = weight_kg * (1 - bf / 100)
        bmr = 370 + 21.6 * lbm
        formula_name = "Katch-McArdle (body-fat estimate)"
        formula_math = f"370 + (21.6 x {lbm:.1f} kg estimated LBM)"
    if not math.isfinite(bmr) or bmr <= 0:
        raise ValueError("unable to calculate a plausible resting energy estimate")
    return {
        "bmr": bmr,
        "tdee": bmr * ACTIVITY_MULTIPLIERS[activity],
        "formula_name": formula_name,
        "formula_math": formula_math,
    }

def compute_adult_nutrition_targets(*, weight_lbs, height_cm, age, gender,
                                    activity, goal, adjustment_kcal=0.0,
                                    body_fat_percent=None):
    """Return adult energy estimates and target reference calculations.

    Calorie reference is calculated independently of any unlogged-food estimate.
    ``adjustment_kcal`` is retained only for compatibility with prior callers;
    it is intentionally ignored so old signed adjustments do not silently
    change the calorie reference.
    """
    energy = estimate_adult_energy(
        weight_lbs=weight_lbs, height_cm=height_cm, age=age, gender=gender,
        activity=activity, body_fat_percent=body_fat_percent,
    )
    if goal not in ("Lose Weight", "Maintain Weight", "Gain Weight"):
        raise ValueError("select a supported goal")
    tdee = energy["tdee"]
    weight_kg = float(weight_lbs) / LBS_TO_KG_RATIO
    # Keep the existing conservative goal formula and validation; an unlogged
    # intake estimate is never a reason to increase the target reduction.
    if goal == "Lose Weight":
        goal_offset = -min(500.0, tdee * 0.15)
    elif goal == "Gain Weight":
        goal_offset = min(300.0, tdee * 0.10)
    else:
        goal_offset = 0.0
    target_kcal = tdee + goal_offset
    if not math.isfinite(target_kcal) or not (0.8 * tdee <= target_kcal <= 1.2 * tdee):
        raise ValueError(
            "Selected goal falls outside the app's +/-20% TDEE validation "
            "range; this is an application guardrail, not a clinical threshold"
        )
    protein_g = weight_kg * PROTEIN_G_PER_KG
    fat_g = (target_kcal * FAT_CALORIE_SHARE) / 9
    carb_energy = target_kcal - protein_g * 4 - fat_g * 9
    if carb_energy <= 0:
        raise ValueError("protein and fat references exceed available calories; review target settings")
    carbs_g = carb_energy / 4
    fiber_g = fiber_adequate_intake(float(age), gender)
    carb_lower, carb_upper = macro_energy_range("carbs", target_kcal)
    fat_lower, fat_upper = macro_energy_range("fat", target_kcal)
    macros = {"cals": target_kcal, "pro": protein_g, "carbs": carbs_g,
              "fat": fat_g, "fib": fiber_g}
    if abs(protein_g * 4 + fat_g * 9 + carbs_g * 4 - target_kcal) > 0.01:
        raise ValueError("macronutrient references do not reconcile with calories")
    return {
        **energy, "macros": macros,
        "calorie_lower": target_kcal - (100 if goal == "Maintain Weight" else 50),
        "calorie_upper": target_kcal + (100 if goal == "Maintain Weight" else 50),
        "carb_lower": carb_lower,
        "carb_upper": carb_upper,
        "fat_lower": fat_lower,
        "fat_upper": fat_upper,
        "goal_offset": goal_offset,
    }

def estimate_total_intake(logged_kcal, unlogged_kcal):
    """Return logged + optional estimated unlogged energy, with validation.

    This is an accounting estimate, not a measured intake or a recommendation
    to change food consumption. Keep it separate from macro grams.
    """
    logged = float(logged_kcal)
    allowance = float(unlogged_kcal or 0)
    if not all(math.isfinite(v) for v in (logged, allowance)) or logged < 0 or allowance < 0:
        raise ValueError("logged and estimated unlogged calories must be finite, nonnegative values")
    return logged + allowance

def calculation_breakdown_sections(*, weight_lbs, height_cm, age, gender,
                                   activity, goal, body_fat_percent,
                                   logged_kcal, unlogged_kcal):
    """Explain the actual calculation engine using the currently entered values.

    Keep the explanatory results derived from the same functions that power
    the main UI. Invalid or underage profiles get an explanation, not invented
    adult macro targets.
    """
    sections = [(
        "How to read these figures",
        "All values are estimates, not strict limits. Calorie and macronutrient "
        "references are calculated from the profile fields shown in the main "
        "window. Calculations use full precision and round only for display."
    )]
    try:
        profile = dict(
            weight_lbs=float(weight_lbs), height_cm=float(height_cm),
            age=float(age), gender=gender, activity=activity,
            body_fat_percent=body_fat_percent if body_fat_percent not in ("", None) else None,
        )
        energy = estimate_adult_energy(**profile)
    except (ValueError, TypeError, OverflowError) as exc:
        sections.append((
            "Adult energy calculations unavailable",
            f"The profile does not support these adult calculation formulas: {exc}. "
            "Complete the adult profile to see the calculation breakdown."
        ))
        return sections

    weight_kg = profile["weight_lbs"] / LBS_TO_KG_RATIO
    bmr = energy["bmr"]
    tdee = energy["tdee"]
    multiplier = ACTIVITY_MULTIPLIERS[activity]
    formula = energy["formula_math"]
    if profile["body_fat_percent"] is not None:
        bf = float(profile["body_fat_percent"])
        lbm = weight_kg * (1 - bf / 100)
        bmr_extras = (f"Estimated lean body mass = {weight_kg:.2f} kg x "
                      f"(1 - {bf:g}/100) = {lbm:.2f} kg.\n")
    else:
        bmr_extras = "Body-fat percentage not supplied; uses the height/weight/age/sex equation.\n"
    sections.extend([
        ("1. Body weight conversion",
         f"{profile['weight_lbs']:,.1f} lb / {LBS_TO_KG_RATIO} = {weight_kg:.2f} kg."),
        ("2. Basal metabolic rate (BMR)",
         f"Method: {energy['formula_name']}.\n{bmr_extras}"
         f"BMR = {formula} = {bmr:,.0f} kcal/day.\n"
         "BMR estimates energy expenditure at rest."),
        ("3. Total daily energy expenditure (TDEE)",
         f"Activity: {activity}.\n"
         f"TDEE = BMR x activity factor = {bmr:,.1f} x {multiplier:g} "
         f"= {tdee:,.0f} kcal/day.\n"
         "The activity factor is an estimate, not a measured expenditure."),
    ])
    try:
        targets = compute_adult_nutrition_targets(**profile, goal=goal)
    except (ValueError, TypeError, ZeroDivisionError) as exc:
        sections.append((
            "Calorie and macro references unavailable",
            f"The energy estimates above remain available, but the goal-specific "
            f"references could not be calculated: {exc}"
        ))
    else:
        macros = targets["macros"]
        goal_offset = targets["goal_offset"]
        kcal = macros["cals"]
        protein = macros["pro"]
        fat = macros["fat"]
        carbs = macros["carbs"]
        if goal == "Lose Weight":
            goal_rule = (f"Goal offset = -min(500 kcal, 15% x {tdee:,.1f} kcal) "
                         f"= {goal_offset:+,.0f} kcal. This percentage is an app "
                         "planning assumption, not a universal clinical limit.")
        elif goal == "Gain Weight":
            goal_rule = (f"Goal offset = min(300 kcal, 10% x {tdee:,.1f} kcal) "
                         f"= {goal_offset:+,.0f} kcal.")
        else:
            goal_rule = "Goal offset = 0 kcal for Maintain Weight."
        sections.extend([
            ("4. Calorie reference",
             f"Selected goal: {goal}.\n{goal_rule}\n"
             f"Reference = TDEE + goal offset = {tdee:,.1f} "
             f"{goal_offset:+,.1f} = {kcal:,.0f} kcal/day.\n"
             f"UI near-reference band: {targets['calorie_lower']:,.0f} to "
             f"{targets['calorie_upper']:,.0f} kcal/day (display tolerance only).\n"
             "Estimated unlogged food does not change this reference."),
            ("5. Protein reference",
             f"Weight x {PROTEIN_G_PER_KG:g} g/kg = {weight_kg:.2f} x "
             f"{PROTEIN_G_PER_KG:g} = {protein:.1f} g/day.\n"
             "This fixed multiplier is an app reference for adults, not a requirement for everyone."),
            ("6. Fat reference",
             f"({kcal:,.1f} kcal x {FAT_CALORIE_SHARE:.0%}) / 9 kcal/g "
             f"= {fat:.1f} g/day.\n"
             f"The app's comparison band is {targets['fat_lower']:.1f} to "
             f"{targets['fat_upper']:.1f} g (20-35% of reference energy)."),
            ("7. Carbohydrate reference",
             "Remaining energy after allocating protein and fat:\n"
             f"({kcal:,.1f} - ({protein:.2f} x 4) - ({fat:.2f} x 9)) / 4 "
             f"= {carbs:.1f} g/day.\n"
             f"Comparison range: {targets['carb_lower']:.1f} to "
             f"{targets['carb_upper']:.1f} g (45-65% of goal-adjusted calories).\n"
             "The allocation remains the gram target for the progress bar. "
             "Its percentage is logged grams / target grams, not percent of calories. "
             "Carb and fat ranges use the planned calorie target, not BMR, "
             "unadjusted TDEE, or current logged intake."),
            ("8. Fiber reference",
             f"Age {float(profile['age']):g}, {profile['gender']}: "
             f"adequate intake = {macros['fib']:.1f} g/day.\n"
             "Men 19-50: 38 g; men 51+: 30 g. Women 19-50: 25 g; women 51+: 21 g. "
             "At age 18: 38 g for males, 26 g for females.\n"
             "This is an adequate-intake reference, not a bounded range or upper limit. "
             "It does not decrease with a calorie deficit."),
        ])

    try:
        logged = float(logged_kcal)
        allowance = float(unlogged_kcal or 0)
        total = estimate_total_intake(logged, allowance)
    except (ValueError, TypeError, OverflowError):
        sections.append((
            "9. Energy intake accounting",
            "Enter valid, nonnegative logged and estimated unlogged calories "
            "to view the intake reconciliation."
        ))
    else:
        balance = total - tdee
        sections.append((
            "9. Energy intake accounting",
            f"Logged food = {logged:,.0f} kcal.\n"
            f"Estimated unlogged food = +{allowance:,.0f} kcal.\n"
            f"Estimated total = {logged:,.0f} + {allowance:,.0f} "
            f"= {total:,.0f} kcal.\n"
            f"Difference from estimated TDEE = {total:,.1f} - {tdee:,.1f} "
            f"= {balance:+,.0f} kcal.\n"
            "Negative indicates intake below estimated TDEE; positive is above. "
            "Unlogged calories do not add invented protein, carb, fat, or fiber grams. "
            "The balance is an estimate, not a measured outcome."
        ))
    return sections

def summarize_recorded_weight(history, report_date):
    """Compare recorded weights only; never invent trends from calorie models.

    The current and prior windows are calendar days relative to report_date.
    A weekly comparison requires at least two readings in each window.
    """
    if isinstance(report_date, datetime.datetime):
        report_date = report_date.date()
    recent, previous = [], []
    for date_value, kg in history:
        if isinstance(date_value, datetime.datetime):
            date_value = date_value.date()
        try:
            kg = float(kg)
            if not math.isfinite(kg) or kg <= 0:
                continue
            days_ago = (report_date - date_value).days
        except (TypeError, ValueError, OverflowError):
            continue
        if 0 <= days_ago < 7:
            recent.append(kg)
        elif 7 <= days_ago < 14:
            previous.append(kg)
    avg_recent = sum(recent) / len(recent) if recent else None
    avg_previous = sum(previous) / len(previous) if previous else None
    delta = (avg_recent - avg_previous if len(recent) >= 2 and len(previous) >= 2
             else None)
    return {
        "recent_count": len(recent), "previous_count": len(previous),
        "recent_avg_kg": avg_recent, "previous_avg_kg": avg_previous,
        "weekly_delta_kg": delta,
    }

def reconcile_report_energy(logged_kcal, unlogged_kcal, estimated_tdee):
    """Signed balance is intake minus expenditure, without asserting actual balance."""
    total = estimate_total_intake(logged_kcal, unlogged_kcal)
    tdee = float(estimated_tdee)
    if not math.isfinite(tdee) or tdee <= 0:
        raise ValueError("estimated TDEE must be positive")
    return {"logged": float(logged_kcal), "unlogged": float(unlogged_kcal),
            "intake": total, "tdee": tdee, "balance": total - tdee}


def calorie_balance_description(balance):
    """Describe estimated intake minus TDEE using the report's +/-50 kcal band."""
    balance = float(balance)
    if not math.isfinite(balance):
        raise ValueError("estimated calorie balance must be finite")
    category = "Deficit" if balance < -50 else "Surplus" if balance > 50 else "Near maintenance"
    return f"{category} ({round(balance):+,} kcal)"


def macro_reference_status(macro_key, percent, cons_val=0, *, cals_lower, cals_upper, fat_lower_limit, fat_upper_limit):
    if macro_key == "cals":
        if cons_val < cals_lower:
            return "⚠️ Below Reference"
        if cons_val <= cals_upper:
            return "✅ Near Reference"
        return "ℹ️ Above Reference"
    if macro_key == "pro":
        return "✅ Reference Met" if percent >= 100 else "ℹ️ Below Reference"
    if macro_key == "carbs":
        # The midpoint recovers the planned calorie target from its symmetric
        # UI comparison band, preserving this helper's public call signature.
        lower, upper = macro_energy_range("carbs", (cals_lower + cals_upper) / 2)
        if cons_val < lower:
            return "ℹ️ Below Reference"
        if cons_val > upper:
            return "ℹ️ Above Reference"
        return "✅ Within Reference Range"
    if macro_key == "fat":
        # Compare total fat with the 20-35% energy-share reference band.
        if cons_val < fat_lower_limit:
            return "ℹ️ Below Suggested Range"
        if cons_val > fat_upper_limit:
            return "ℹ️ Above Suggested Range"
        return "✅ Within Reference Range"
    if macro_key == "fib":
        return "✅ Reference Met" if percent >= 100 else "ℹ️ Below Reference"
    return ""
