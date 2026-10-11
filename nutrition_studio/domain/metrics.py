"""Nutrient names, units, display precision, and workbook/report mappings."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Nutrient:
    key: str
    label: str
    unit: str
    reference_label: str
    snapshot_label: str
    table_heading: str
    food_header: str
    food_aliases: tuple[str, ...]
    log_header: str
    report_prefix: str
    report_decimals: int = 1
    percentage_decimals: int = 0
    reference_decimals: int = 0
    decimals: int = 1


NUTRIENTS = (
    Nutrient("cals", "Calories", "kcal", "Est. intake (kcal)", "Energy (kcal)", "kcal",
             "Calories", ("calories", "calorieskcal", "calorie", "kcal", "cal"),
             "Log Calories", "CALS", report_decimals=0),
    Nutrient("pro", "Protein", "g", "Protein (g)", "Protein (g)", "Protein (g)",
             "Protein", ("protein", "proteing", "pro"), "Log Protein", "PRO",
             percentage_decimals=1, reference_decimals=1),
    Nutrient("carbs", "Carbs", "g", "Carbs (g)", "Carbs (g)", "Carbs (g)",
             "Carbs", ("carbs", "carbsg", "carbohydrates", "carbohydratesg", "carb"),
             "Log Carbs", "CARBS"),
    Nutrient("fat", "Fat", "g", "Fat (g)", "Fat (g)", "Fat (g)",
             "Fat", ("fat", "fatg"), "Log Fat", "FAT"),
    Nutrient("fib", "Fiber", "g", "Fiber (g)", "Fiber (g)", "Fiber (g)",
             "Fiber", ("fiber", "fiberg", "fibre", "fibreg", "fib"), "Log Fiber", "FIBER"),
)
NUTRIENT_BY_KEY = {nutrient.key: nutrient for nutrient in NUTRIENTS}
# Existing tools accept a list in this stable order.
MACROS = [nutrient.key for nutrient in NUTRIENTS]
