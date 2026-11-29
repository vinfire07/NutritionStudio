"""Self-contained HTML nutrition report rendering."""
import html as html_lib
import datetime
import math
import re
from pathlib import Path
from dataclasses import dataclass
from nutrition_studio.domain.metrics import NUTRIENTS
from nutrition_studio.settings import DEVELOPER_CREDIT
from nutrition_studio.domain.body_fat_goal import (estimate_body_fat_goal, body_fat_goal_labels,
    body_fat_goal_breakdown, ASSUMPTIONS as BODY_FAT_GOAL_ASSUMPTIONS)
from nutrition_studio.domain.calculations import (MACROS, LBS_TO_KG_RATIO, calculation_breakdown_sections,
    summarize_recorded_weight, reconcile_report_energy, macro_reference_status, macro_range_text)

REPORT_TEMPLATE = Path(__file__).with_name("report_template.html").read_text(encoding="utf-8")

def render_calculation_breakdown_html(sections):
    """Render the very same breakdown used by the Tk pop-up as safe HTML.

    This function formats explanatory strings only; numerical calculations remain
    exclusively in calculation_breakdown_sections(), shared by the UI and report.
    """
    cards = []
    for title, explanation in sections:
        cards.append(
            '<div class="calculation-item">'
            f'<h3>{html_lib.escape(str(title), quote=True)}</h3>'
            f'<p>{html_lib.escape(str(explanation), quote=True)}</p>'
            '</div>'
        )
    return '\n'.join(cards)


@dataclass
class ReportData:
    """Values captured from the journal; rendering never reads Tk widgets."""
    client_name: str
    date: str
    profile: dict
    dark_mode: bool
    logged_totals: dict
    target_macros: dict
    bmr: str
    base_tdee: float
    cals_lower: float
    cals_upper: float
    fat_lower_limit: float
    fat_upper_limit: float
    daily_profiles: dict
    meals: dict
    meal_totals: dict
    bmr_formula_name: str = "Mifflin-St Jeor"
    bmr_formula_math: str = ""


class InvalidReportEnergy(ValueError):
    """Energy estimates cannot be reconciled for this report."""


def _format_value(val, decimals=1):
    if str(val).replace('.', '', 1).isdigit():
        return f"{float(val):,.{decimals}f}"
    return str(val)


@dataclass(frozen=True)
class ReportContext:
    report_date: str
    date_compact: str
    current_date_obj: datetime.datetime
    report_theme_class: str
    report_generated_at: str
    weight_kg: float
    energy: dict


def _report_context(data, generated_at):
    report_theme_class = "theme-dark" if data.dark_mode else "theme-light"
    report_generated_at = (generated_at or datetime.datetime.now()).strftime("%d %b %Y, %I:%M %p")
    report_date = data.date

    try: 
        date_compact = datetime.datetime.strptime(report_date, "%d%b%Y").strftime("%Y%m%d")
    except ValueError: 
        date_compact = report_date

    try: 
        current_date_obj = datetime.datetime.strptime(report_date, "%d%b%Y")
    except ValueError: 
        current_date_obj = datetime.datetime.now()

    weight_kg = float(data.profile["weight"] or 0) / LBS_TO_KG_RATIO
    logged_cals_consumed = float(data.logged_totals["cals"])
    try:
        unlogged_cals = float(data.profile["unlogged"] or 0)
        energy = reconcile_report_energy(logged_cals_consumed, unlogged_cals, data.base_tdee)
    except (ValueError, TypeError) as exc:
        raise InvalidReportEnergy(str(exc)) from exc
    total_cals_consumed = energy["intake"]
    energy_balance_signed = energy["balance"]

    return ReportContext(report_date, date_compact, current_date_obj,
        report_theme_class, report_generated_at, weight_kg, energy)


def _weight_trend_replacements(data, current_date_obj):
    client_name = data.client_name
    history = []
    for (d_str, p_name), dp in data.daily_profiles.items():
        if p_name == client_name and dp.get("weight_recorded", False):
            try: 
                dp_date = datetime.datetime.strptime(d_str, "%d%b%Y")
                dp_weight = float(dp.get("weight", 0)) / LBS_TO_KG_RATIO
                if dp_weight > 0: 
                    history.append((dp_date, dp_weight))
            except (ValueError, TypeError):
                continue

    history.sort(key=lambda x: x[0])
    weight_data = summarize_recorded_weight(history, current_date_obj)
    recent_n = weight_data["recent_count"]
    previous_n = weight_data["previous_count"]
    avg_7d = weight_data["recent_avg_kg"]
    weekly_delta = weight_data["weekly_delta_kg"]

    if avg_7d is None:
        recent_lbs, recent_kg = "—", "—"
        mov_desc = "No explicitly recorded weights in this 7-day window"
    else:
        recent_lbs = f"{avg_7d * LBS_TO_KG_RATIO:,.1f}"
        recent_kg = f"{avg_7d:,.1f}"
        mov_desc = f"Average of {recent_n} recorded reading(s)"
    mov_arrow, mov_class = "", "text-muted"
    trend_coverage = f"{recent_n} recent / {previous_n} prior"
    if weekly_delta is None:
        delta_lbs, delta_kg = "—", "—"
        wd_status = "Insufficient data: ≥2 readings in each 7-day window"
    else:
        delta_lbs = f"{weekly_delta * LBS_TO_KG_RATIO:+.2f}"
        delta_kg = f"{weekly_delta:+.2f}"
        wd_status = "Measured averages differ; fluctuations are normal"
    wd_class = "text-muted"
    if weekly_delta is None:
        trend_context = (f"{recent_n} current-week and {previous_n} prior-week reading(s) are available. "
                         "At least two readings in each 7-day window are needed for a comparison; "
                         "no weekly change is inferred from daily calorie estimates. "
                         "Copied profile weights and legacy snapshots without a measurement marker are excluded.")
    else:
        trend_context = (f"The recorded 7-day averages differ by {weekly_delta:+.2f} kg "
                         "(current window minus prior window). These are recorded weight "
                         "observations, not a direct measure of body fat or muscle.")
    return {
        '{{MOVING_AVG_WEIGHT_KG}}': recent_kg,
        '{{MOVING_AVG_WEIGHT_LBS}}': recent_lbs,
        '{{MOVING_AVG_CLASS}}': mov_class,
        '{{MOVING_AVG_ARROW}}': mov_arrow,
        '{{WEIGHT_TREND_DESCRIPTION}}': mov_desc,
        '{{WEEKLY_WEIGHT_DELTA}}': delta_kg,
        '{{WEEKLY_WEIGHT_DELTA_LBS}}': delta_lbs,
        '{{WEIGHT_DELTA_CLASS}}': wd_class,
        '{{WEIGHT_DELTA_STATUS}}': wd_status,
        '{{TREND_COVERAGE}}': trend_coverage,
        '{{NOTES_TREND_CONTEXT}}': trend_context,
    }


def _nutrition_note_replacements(data, energy_balance_signed):
    total_pro_consumed = float(data.logged_totals["pro"] or 0)
    pro_target = data.target_macros.get("pro", 0)
    pro_pct = (total_pro_consumed / pro_target * 100) if pro_target > 0 else 0

    if energy_balance_signed < -50:
        cals_summary = ("Estimated intake is below estimated TDEE for this day; "
                        "this does not establish a long-term energy balance.")
    elif energy_balance_signed > 50:
        cals_summary = ("Estimated intake is above estimated TDEE for this day; "
                        "this does not establish a long-term energy balance.")
    else:
        cals_summary = ("Estimated intake is close to estimated TDEE for this day; "
                        "the comparison is not a measured balance.")

    if pro_pct >= 100:
        pro_status = "Reference protein target reached"
        pro_sentence = (f"Logged protein is {total_pro_consumed:.1f} g against a selected adult "
                        f"exercise reference of {pro_target:.1f} g. Individual needs vary; "
                        "the number alone does not guarantee body-composition outcomes.")
    else:
        pro_status = "Below selected protein reference"
        pro_sentence = (f"Logged protein is {total_pro_consumed:.1f} g against a selected adult "
                        f"reference of {pro_target:.1f} g. It is a planning reference, "
                        "not a diagnosis of deficiency.")

    carb_pct = (float(data.logged_totals["carbs"]) / data.target_macros['carbs'] * 100
                if data.target_macros['carbs'] > 0 else 0)
    total_fat_consumed = float(data.logged_totals["fat"])
    def comparison(key, amount, percent):
        return macro_reference_status(key, percent, amount,
            cals_lower=data.cals_lower, cals_upper=data.cals_upper,
            fat_lower_limit=data.fat_lower_limit, fat_upper_limit=data.fat_upper_limit).split(" ", 1)[1]
    carb_status_text = comparison("carbs", float(data.logged_totals["carbs"]), carb_pct)
    fat_status_text = comparison("fat", total_fat_consumed, 0)

    carbs_fat_status = f"Carbohydrates are <em>{carb_status_text}</em> and Fats are <em>{fat_status_text}</em>"

    cf_rec = ("Carb and fat ranges use 45-65% and 20-35% of the goal-adjusted calorie target, "
              "respectively, rather than BMR, unadjusted TDEE, or current intake. "
              "These are general references, not strict upper or lower limits. "
              "Consider overall food quality, energy availability and individual needs; "
              "the program cannot diagnose nutrient deficiency from these totals.")

    fiber_pct = (float(data.logged_totals["fib"]) / data.target_macros['fib'] * 100
                 if data.target_macros['fib'] > 0 else 0)
    if fiber_pct >= 100:
        fiber_status = "Reference met"
        fib_rec = "A range of fiber-containing foods supports a varied, balanced dietary pattern."
    else:
        fiber_status = "Below reference"
        fib_rec = "Fiber is compared with an age/sex-based adequate intake; individual requirements may vary."

    pro_delta_text = "Sufficient"
    if pro_pct < 100:
        pro_delta_text = f"{abs(pro_target - total_pro_consumed):,.1f}g left"

    return {
        '{{NOTES_CALORIC_SUMMARY_TEXT}}': cals_summary,
        '{{NOTES_PROTEIN_STATUS_TEXT}}': pro_status,
        '{{NOTES_PROTEIN_SENTENCE}}': pro_sentence,
        '{{CARBS_FAT_STATUS_TEXT}}': carbs_fat_status,
        '{{NOTES_CARBS_FAT_RECOMMENDATION}}': cf_rec,
        '{{FIBER_STATUS_TEXT}}': fiber_status,
        '{{NOTES_FIBER_RECOMMENDATION}}': fib_rec,
        '{{PRO_STATUS_DELTA_TEXT}}': pro_delta_text,
    }


def _profile_replacements(data, context):
    client_name = data.client_name
    goal = data.profile["goal"].strip()
    report_date = context.report_date
    date_compact = context.date_compact
    report_theme_class = context.report_theme_class
    report_generated_at = context.report_generated_at
    weight_kg = context.weight_kg
    unlogged_cals = context.energy["unlogged"]
    total_cals_consumed = context.energy["intake"]
    energy_balance_signed = context.energy["balance"]
    bf_str = data.profile["bf"].strip()
    try:
        bf_val = float(bf_str)
    except ValueError:
        bf_val = 0.0

    bf_html = f'<div class="client-meta-item">Body Fat: <span>{bf_val}%</span></div>' if bf_val > 0 else ""

    esc = lambda value: html_lib.escape(str(value), quote=True)
    return {
        '{{DEVELOPER_CREDIT}}': esc(DEVELOPER_CREDIT),
        '{{REPORT_THEME_CLASS}}': report_theme_class,
        '{{REPORT_GENERATED_AT}}': esc(report_generated_at),
        '{{CLIENT_NAME}}': esc(client_name),
        '{{CLIENT_NAME_NOSPACES}}': esc(client_name.replace(' ', '_')),
        '{{REPORT_DATE}}': esc(report_date),
        '{{REPORT_DATE_UPPERCASE}}': esc(report_date.upper()),
        '{{REPORT_DATE_COMPACT}}': date_compact,
        '{{GENDER}}': esc(data.profile['gender']),
        '{{AGE}}': esc(data.profile['age']),
        '{{HEIGHT_CM}}': _format_value(data.profile['height'], 0),
        '{{WEIGHT_LBS}}': _format_value(data.profile['weight'], 1),
        '{{WEIGHT_KG}}': _format_value(weight_kg, 1),
        '{{ACTIVITY_LEVEL}}': esc(data.profile['activity'].split(' ')[0]),
        '{{CLIENT_GOAL}}': esc(goal or 'Maintain'),
        '{{UNLOGGED_CALORIES}}': _format_value(unlogged_cals, 0),
        '{{ESTIMATED_TOTAL_CALS}}': _format_value(total_cals_consumed, 0),
        '{{BODY_FAT_HTML}}': bf_html,
        '{{BMR_VALUE}}': _format_value(data.bmr, 0),
        '{{BMR_FORMULA_NAME}}': data.bmr_formula_name,
        '{{BMR_FORMULA_MATH}}': data.bmr_formula_math,
        '{{PROTEIN_TARGET_G}}': _format_value(data.target_macros['pro'], 1),
        '{{PROTEIN_RATIO}}': '1.8',
        '{{TOTAL_CALS}}': _format_value(data.logged_totals['cals'], 0),
        '{{CALS_TARGET}}': _format_value(data.target_macros.get('cals', 0), 0),
        '{{TOTAL_PRO}}': _format_value(data.logged_totals['pro'], 1),
        '{{TOTAL_CARBS}}': _format_value(data.logged_totals['carbs'], 1),
        '{{TOTAL_FAT}}': _format_value(data.logged_totals['fat'], 1),
        '{{TOTAL_FIBER}}': _format_value(data.logged_totals['fib'], 1),
        '{{TDEE_VALUE}}': _format_value(data.base_tdee, 0),
        '{{ENERGY_BALANCE_SIGNED}}': f'{energy_balance_signed:+,.0f}',
        '{{CALS_LOWER}}': _format_value(data.cals_lower, 0),
        '{{CALS_UPPER}}': _format_value(data.cals_upper, 0),
        '{{CARBS_MAX}}': _format_value(data.target_macros['carbs'], 0),
        '{{FAT_MAX}}': _format_value(data.target_macros['fat'], 0),
        '{{FIBER_MAX}}': _format_value(data.target_macros['fib'], 0),
    }


def _nutrient_card_replacements(data, total_cals_consumed):
    replacements = {}
    for nutrient in NUTRIENTS:
        macro_key = nutrient.key
        prefix = nutrient.report_prefix
        cons_val = (total_cals_consumed if macro_key == "cals"
                    else float(data.logged_totals[macro_key]))

        target = data.target_macros[macro_key]
        dynamic_pct = (cons_val / target * 100) if target > 0 else 0

        decimals = nutrient.percentage_decimals
        formatted_pct = _format_value(dynamic_pct, decimals)
        progress_width = f"{max(0, min(dynamic_pct, 100)):.0f}"

        status_text = macro_reference_status(macro_key, dynamic_pct, cons_val,
            cals_lower=data.cals_lower, cals_upper=data.cals_upper,
            fat_lower_limit=data.fat_lower_limit, fat_upper_limit=data.fat_upper_limit)

        if "✅" in status_text:
            status_class, bg_color = "card-green", "#27ae60"
        elif "⚠️" in status_text:
            status_class, bg_color = "card-yellow", "#f39c12"
        elif "❌" in status_text:
            status_class, bg_color = "card-red", "#e74c3c"
        else:
            status_class, bg_color = "card-info", "#087ea4"

        replacements[f"{{{{{prefix}_PERCENTAGE}}}}"] = formatted_pct
        replacements[f"{{{{{prefix}_PROGRESS_WIDTH}}}}"] = progress_width
        replacements[f"{{{{{prefix}_CARD_STATUS_CLASS}}}}"] = status_class
        replacements[f"{{{{{prefix}_PROGRESS_COLOR}}}}"] = bg_color
        replacements[f"{{{{{prefix}_BADGE_TEXT}}}}"] = status_text
        if macro_key in ("carbs", "fat"):
            replacements[f"{{{{{prefix}_RANGE}}}}"] = macro_range_text(macro_key, data.target_macros["cals"])

    return replacements


def _meal_rows_html(data, meal_name):
    rows = []
    for row in data.meals[meal_name]:
        food, amount = row["food"].strip(), row["amount"].strip()
        if food in ("", "--") or not amount:
            continue
        columns = [f'<tr><th scope="row" class="food-name">{html_lib.escape(food, quote=True)}</th>',
                   f'<td>{html_lib.escape(amount, quote=True)}{html_lib.escape(row["unit"], quote=True)}</td>']
        columns.extend(f'<td>{_format_value(row[nutrient.key], nutrient.report_decimals)}</td>'
                       for nutrient in NUTRIENTS)
        rows.append("".join(columns) + "</tr>\n")
    return "".join(rows) or '<tr><td colspan="7" class="empty-meal">No foods logged</td></tr>'


def _meal_total_replacements(data):
    return {f"{{{{{meal.upper()}_{nutrient.report_prefix}_TOTAL}}}}":
            _format_value(data.meal_totals[meal][nutrient.key], nutrient.report_decimals)
            for meal in data.meals for nutrient in NUTRIENTS}


def _body_fat_goal_result(data):
    return estimate_body_fat_goal(weight_lbs=data.profile["weight"],
        body_fat_percent=data.profile["bf"], target_body_fat=data.profile.get("target_bodyfat", ""),
        planned_deficit=data.base_tdee - data.target_macros["cals"], start_date=data.date)


def _body_fat_goal_html(data):
    result = _body_fat_goal_result(data)
    if result.status == "not_set":
        return ""
    labels = body_fat_goal_labels(result)
    current = f"{result.current:g}%" if result.current is not None else "--"
    target = f"{result.target:g}%" if result.target is not None else str(data.profile.get("target_bodyfat", ""))
    fields = [("Current → target body fat", f"{current} → {target}"),
              ("Estimated target weight", labels["weight"]), ("Estimated fat loss needed", labels["loss"]),
              ("Planned daily deficit", f"{result.deficit:,.0f} kcal/day" if result.deficit is not None else "--"),
              ("Days remaining", labels["days"]), ("Estimated goal date", labels["date"])]
    cells = ''.join(f'<div><dt>{html_lib.escape(title)}</dt><dd>{html_lib.escape(value)}</dd></div>'
                    for title, value in fields)
    message = (result.message + " " if result.message else "") + BODY_FAT_GOAL_ASSUMPTIONS
    return ('<aside class="body-fat-goal-panel" aria-labelledby="body-fat-goal-title">'
            '<h2 class="section-title" id="body-fat-goal-title">Body Fat Goal Estimate</h2>'
            f'<dl class="body-fat-goal-grid">{cells}</dl>'
            f'<p class="sc-sub">{html_lib.escape(message)}</p></aside>')


def _calculation_replacements(data):
    calculation_sections = calculation_breakdown_sections(
        weight_lbs=data.profile["weight"],
        height_cm=data.profile["height"],
        age=data.profile["age"],
        gender=data.profile["gender"],
        activity=data.profile["activity"].strip(),
        goal=data.profile["goal"].strip(),
        body_fat_percent=data.profile["bf"].strip(),
        logged_kcal=data.logged_totals["cals"],
        unlogged_kcal=data.profile["unlogged"],
    )
    calculation_sections.extend(body_fat_goal_breakdown(_body_fat_goal_result(data)))
    return {"{{CALCULATION_BREAKDOWN_HTML}}": render_calculation_breakdown_html(calculation_sections)}


def _substitute_report_template(template, replacements, meals):
    missing = set()
    pattern = r"<!-- LOOP: \{\{([A-Z0-9_]+)\}\} -->.*?<!-- END LOOP -->|\{\{([A-Z0-9_]+)\}\}"
    def replace(match):
        if match.group(1):
            key = match.group(1)
            if key in meals:
                return meals[key]
        else:
            key = match.group(0)
            if key in replacements:
                return str(replacements[key])
        missing.add(key)
        return match.group(0)
    html = re.sub(pattern, replace, template, flags=re.DOTALL)
    if missing:
        raise ValueError("The report template contains unresolved fields:\n" + ", ".join(sorted(missing)))
    return html


def render_html_report(data, *, generated_at=None):
    """Assemble independent report sections and substitute trusted template tokens once."""
    context = _report_context(data, generated_at)
    replacements = _profile_replacements(data, context)
    replacements["{{BODY_FAT_GOAL_HTML}}"] = _body_fat_goal_html(data)
    replacements.update(_calculation_replacements(data))
    replacements.update(_weight_trend_replacements(data, context.current_date_obj))
    replacements.update(_nutrition_note_replacements(data, context.energy["balance"]))
    replacements.update(_nutrient_card_replacements(data, context.energy["intake"]))
    replacements.update(_meal_total_replacements(data))
    meals = {f"{meal.upper()}_ITEMS": _meal_rows_html(data, meal) for meal in data.meals}
    return _substitute_report_template(REPORT_TEMPLATE, replacements, meals)

