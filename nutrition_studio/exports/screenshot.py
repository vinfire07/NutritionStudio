"""Render a phone-friendly JPG nutrition snapshot."""
import math
import os
import re
import tempfile
from decimal import Decimal, localcontext
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

SCREENSHOT_WIDTH = 1440
# Extra breathing room for phone viewers that overlay controls at image edges.
SNAPSHOT_VERTICAL_PADDING = 240


def daily_food_totals(meals):
    """Sum captured meal amounts by food and unit without changing the journal."""
    grouped = {}
    for items in meals.values():
        for item in items:
            match = re.fullmatch(r"\s*(.+?)\s*(g|ml)\s*", item["amount"], re.IGNORECASE)
            if match is None:
                raise ValueError(f"Unsupported food amount: {item['amount']}")
            amount = Decimal(match[1])
            if not amount.is_finite() or amount <= 0:
                raise ValueError("Food amounts must be finite and positive")
            key = (item["food"], match[2].lower())
            grouped.setdefault(key, []).append(amount)

    totals = []
    for (food, unit), amounts in sorted(grouped.items(),
                                      key=lambda pair: (pair[0][0].casefold(), pair[0])):
        # Retain entered decimal precision, even for very different magnitudes.
        smallest_exponent = min(0, *(amount.as_tuple().exponent for amount in amounts))
        integer_digits = max(len(amount.as_tuple().digits) + amount.as_tuple().exponent
                             for amount in amounts)
        with localcontext() as context:
            context.prec = max(28, integer_digits - smallest_exponent + len(str(len(amounts))) + 2)
            total = format(sum(amounts, Decimal(0)), "f")
        if "." in total:
            total = total.rstrip("0").rstrip(".")
        totals.append({"food": food, "amount": f"{total}{unit}"})
    return totals


def screenshot_font(size, bold=False):
    candidates = (
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf" if bold else
        "/System/Library/Fonts/Supplemental/Arial.ttf",
        "C:/Windows/Fonts/segoeuib.ttf" if bold else "C:/Windows/Fonts/segoeui.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    )
    for candidate in candidates:
        try:
            return ImageFont.truetype(candidate, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def wrap_screenshot_text(text, font, width):
    """Wrap words and long unbroken names to measured pixel widths."""
    lines, line = [], ""
    for word in str(text).split():
        trial = f"{line} {word}" if line else word
        if font.getlength(trial) <= width:
            line = trial
            continue
        if line:
            lines.append(line)
            line = ""
        while font.getlength(word) > width:
            low, high = 1, len(word)
            while low < high:
                middle = (low + high + 1) // 2
                if font.getlength(word[:middle]) <= width:
                    low = middle
                else:
                    high = middle - 1
            lines.append(word[:low])
            word = word[low:]
        line = word
    if line:
        lines.append(line)
    return lines or [""]


def screenshot_layout(data, width=SCREENSHOT_WIDTH):
    """Measure the entire snapshot before allocating its image canvas."""
    if not 720 <= width <= SCREENSHOT_WIDTH:
        raise ValueError("Snapshot width must be between 720 and 1440 pixels")
    scale = width / SCREENSHOT_WIDTH
    margin = round(80 * scale)
    vertical_padding = round(SNAPSHOT_VERTICAL_PADDING * scale)
    content_width = width - 2 * margin
    ink, muted = "#18222B", "#526170"
    blue = "#245477"
    fonts, operations = {}, []
    y = margin + vertical_padding

    def font(size, bold=False):
        key = (max(12, round(size * scale)), bold)
        if key not in fonts:
            fonts[key] = screenshot_font(*key)
        return fonts[key]

    def text(value, size=44, bold=False, align="left", color=ink, gap=14):
        nonlocal y
        face = font(size, bold)
        for line in wrap_screenshot_text(value, face, content_width):
            length = face.getlength(line)
            x = margin if align == "left" else (width - length) / 2
            operations.append(("text", (x, y), line, face, color))
            y += round(size * 1.35 * scale)
        y += round(gap * scale)

    def rule():
        nonlocal y
        y += round(14 * scale)
        operations.append(("rule", (margin, y, width - margin, y), None, None, "#D4DDE5"))
        y += round(32 * scale)

    def columns(values, edges, size=42, bold=False, right=(), bold_columns=(), color=ink):
        nonlocal y
        faces = [font(size, bold or column in bold_columns) for column in range(len(values))]
        lines = [wrap_screenshot_text(value, face, end - start)
                 for value, face, (start, end) in zip(values, faces, edges)]
        line_height = round(size * 1.35 * scale)
        for column, ((start, end), wrapped, face) in enumerate(zip(edges, lines, faces)):
            for offset, line in enumerate(wrapped):
                x = end - face.getlength(line) if column in right else start
                operations.append(("text", (x, y + offset * line_height), line, face, color))
        y += max(map(len, lines)) * line_height + round(18 * scale)

    text("NUTRITION STUDIO", 66, True, "center")
    text("DAILY NUTRITION SNAPSHOT", 34, align="center", color=muted)
    text(data["date"], 40, align="center")
    rule()
    text(data["client"], 50, True)
    for line in data["profile"]:
        text(line, 38, color=muted, gap=10)
    rule()

    quantity_width, gutter = round(230 * scale), round(40 * scale)
    food_edges = ((margin, width - margin - quantity_width - gutter),
                  (width - margin - quantity_width, width - margin))
    for number, (meal, items) in enumerate(data["meals"].items(), start=1):
        text(f"{number:02d} {meal.upper()}", 48, True, color=blue)
        columns(("Food Item", "Amount"), food_edges, 36, True, right=(1,))
        if not items:
            text("No foods logged", 40, color=muted)
        for item in items:
            columns((item["food"], item["amount"]), food_edges, right=(1,))
        if number < len(data["meals"]):
            rule()

    y += round(36 * scale)
    operations.append(("rule", (margin, y, width - margin, y), round(6 * scale), None, blue))
    y += round(40 * scale)
    padding = round(24 * scale)
    y += padding
    text("DAILY FOOD TOTALS — ALL MEALS", 48, True, color=blue)
    total_amount_width = max(quantity_width,
                             math.ceil(font(36, True).getlength("Total Amount")) + round(24 * scale))
    total_edges = ((margin, width - margin - total_amount_width - gutter),
                   (width - margin - total_amount_width, width - margin))
    columns(("Food Item", "Total Amount"), total_edges, 36, True, right=(1,), color=blue)
    totals = daily_food_totals(data["meals"])
    if not totals:
        text("No foods logged", 40, color=muted)
    for item in totals:
        columns((item["food"], item["amount"]), total_edges, right=(1,), bold_columns=(1,), color=blue)
    y += padding
    y += round(16 * scale)
    rule()

    text("NUTRITION REFERENCES", 48, True)
    for label, value in data["energy"]:
        columns((label, value), ((margin, margin + round(620 * scale)),
                                (margin + round(660 * scale), width - margin)), 40, right=(1,))
    rule()
    # Progress uses gram targets; range details stay in the UI and HTML report.
    nutrient_width = round(360 * scale)
    numeric_width = (content_width - nutrient_width - 3 * gutter) / 3
    reference_edges = [(margin, margin + nutrient_width)]
    column_start = margin + nutrient_width + gutter
    for _ in range(3):
        reference_edges.append((round(column_start), round(column_start + numeric_width)))
        column_start += numeric_width + gutter
    columns(("Nutrient", "Intake", "Target", "% Target"), reference_edges, 36, True, right=(1, 2, 3))
    for row in data["references"]:
        columns(row, reference_edges, 40, right=(1, 2, 3))
    rule()
    text("Generated by Nutrition Studio App", 32, align="center", color=muted)
    text(data["credit"], 32, align="center", color=muted)
    height = math.ceil(y + margin + vertical_padding)
    if height > 65000:
        raise ValueError("This snapshot is too tall for a single JPG image")
    return (width, height), operations


def save_screenshot_jpg(data, destination, width=SCREENSHOT_WIDTH):
    """Write an RGB JPG atomically so a failed export preserves the previous file."""
    dimensions, operations = screenshot_layout(data, width)
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    image = Image.new("RGB", dimensions, "white")
    temporary = None
    try:
        drawing = ImageDraw.Draw(image)
        for kind, coordinates, value, font, color in operations:
            if kind == "text":
                drawing.text(coordinates, value, font=font, fill=color, anchor="lt")
            else:
                drawing.line(coordinates, fill=color,
                             width=value or max(1, round(2 * width / SCREENSHOT_WIDTH)))
        descriptor, temporary = tempfile.mkstemp(prefix=".screenshot_", suffix=".jpg", dir=destination.parent)
        os.close(descriptor)
        image.save(temporary, format="JPEG", quality=95, optimize=True, progressive=True)
        os.replace(temporary, destination)
        temporary = None
    finally:
        image.close()
        if temporary is not None:
            Path(temporary).unlink(missing_ok=True)
    return destination
