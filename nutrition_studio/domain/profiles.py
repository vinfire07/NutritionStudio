"""Birthdates and date-specific ages, independent of storage and widgets."""
import datetime
import re


def normalize_birthday(value, today=None):
    """Accept ISO dates or Excel date cells; reject invalid and future birthdays."""
    if isinstance(value, datetime.datetime):
        birthday = value.date()
    elif isinstance(value, datetime.date):
        birthday = value
    else:
        text = str(value or "").strip().lstrip("'")
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
            raise ValueError("Enter Birth date as YYYY-MM-DD.")
        try:
            birthday = datetime.date.fromisoformat(text)
        except ValueError as error:
            raise ValueError("Enter a valid calendar birthday as YYYY-MM-DD.") from error
    if birthday > (today or datetime.date.today()):
        raise ValueError("Birth date cannot be in the future.")
    return birthday.isoformat()


def age_on_date(birthday, date):
    """Completed years; leap-day birthdays advance on March 1 in other years."""
    birth = datetime.date.fromisoformat(birthday)
    if date < birth:
        return ""
    return str(date.year - birth.year - ((date.month, date.day) < (birth.month, birth.day)))


def profile_age(profile, date=None):
    """Retain legacy ages when the person's actual birthday is not yet known."""
    birthday = profile.get("birthday")
    return age_on_date(birthday, date or datetime.date.today()) if birthday else profile.get("age", "")
