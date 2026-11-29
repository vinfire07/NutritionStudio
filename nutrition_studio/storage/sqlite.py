"""SQLite transactions, migration, and backups without interface dependencies."""
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path
from copy import deepcopy
import datetime
import hashlib
import json
import os
import sqlite3
import tempfile
import uuid

from nutrition_studio.domain.calculations import MEALS, MACROS, nonnegative_number
from nutrition_studio.domain.profiles import normalize_birthday, profile_age
from nutrition_studio.domain.custom_food import is_custom_food, validate_custom_food
from nutrition_studio.storage.workbook import read_workbook, decode_log_rows, JournalData

SCHEMA_VERSION = 1
APPLICATION_ID = 0x4E535431
SCHEMA = """
CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE foods (name TEXT PRIMARY KEY, position INTEGER NOT NULL, origin_name TEXT,
    base_amount REAL NOT NULL CHECK(base_amount>0), unit TEXT NOT NULL,
    cals REAL NOT NULL CHECK(cals>=0), pro REAL NOT NULL CHECK(pro>=0),
    carbs REAL NOT NULL CHECK(carbs>=0), fat REAL NOT NULL CHECK(fat>=0), fib REAL NOT NULL CHECK(fib>=0),
    has_default INTEGER NOT NULL, is_hidden INTEGER NOT NULL, payload TEXT NOT NULL);
CREATE TABLE profiles (name TEXT PRIMARY KEY, position INTEGER NOT NULL, origin_name TEXT, payload TEXT NOT NULL);
CREATE TABLE meal_logs (date TEXT NOT NULL, profile TEXT NOT NULL, meal TEXT NOT NULL,
    position INTEGER NOT NULL, food TEXT NOT NULL, amount TEXT NOT NULL, unit TEXT NOT NULL,
    cals REAL, pro REAL, carbs REAL, fat REAL, fib REAL, payload TEXT NOT NULL,
    PRIMARY KEY(date,profile,meal,position));
CREATE INDEX meal_food ON meal_logs(food);
CREATE INDEX meal_profile_date ON meal_logs(profile,date);
CREATE TABLE daily_profiles (date TEXT NOT NULL, profile TEXT NOT NULL, weight_recorded INTEGER NOT NULL,
    payload TEXT NOT NULL, PRIMARY KEY(date,profile));
CREATE INDEX weight_readings ON daily_profiles(profile,date,weight_recorded);
CREATE TABLE workbook_archive (id INTEGER PRIMARY KEY CHECK(id=1), filename TEXT NOT NULL,
    sha256 TEXT NOT NULL, contents BLOB NOT NULL);
"""


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":"))


def _iso(date):
    return datetime.datetime.strptime(date, "%d%b%Y").date().isoformat()


def _display_date(date):
    return datetime.date.fromisoformat(date).strftime("%d%b%Y")


def _fingerprint(path):
    stat = Path(path).stat()
    return f"{stat.st_ino}:{stat.st_size}:{stat.st_mtime_ns}"


def _meta(connection, key):
    row = connection.execute("SELECT value FROM metadata WHERE key=?", (key,)).fetchone()
    if row is None:
        raise ValueError(f"Database metadata is missing: {key}")
    return json.loads(row[0])


def _put_meta(connection, key, value):
    connection.execute("INSERT INTO metadata VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                       (key, encode(value)))


def _token(connection, path):
    return f"{_meta(connection, 'database_id')}:{_meta(connection, 'revision')}:{_fingerprint(path)}"


def _open(path, writable=False):
    # URI modes prevent an incorrect path from silently creating an empty DB.
    connection = sqlite3.connect(Path(path).resolve().as_uri() + ("?mode=rw" if writable else "?mode=ro"),
                                 uri=True, isolation_level=None, timeout=.5)
    try:
        if connection.execute("PRAGMA application_id").fetchone()[0] != APPLICATION_ID:
            raise ValueError("This file is not a Nutrition Studio database.")
        if connection.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
            raise ValueError("Unsupported Nutrition Studio database version.")
        if connection.execute("PRAGMA journal_mode").fetchone()[0].lower() != "delete":
            raise ValueError("Use the application's DELETE journal mode before opening this database.")
    except Exception:
        connection.close()
        raise
    return connection


def database_revision(path):
    with closing(_open(path)) as connection:
        connection.execute("BEGIN")
        return _token(connection, path)


def commit_transaction(connection):
    """One publication point, also used to verify rollback on commit failure."""
    connection.commit()


@contextmanager
def transaction(path, revision):
    with closing(_open(path, writable=True)) as connection:
        connection.execute("BEGIN IMMEDIATE")
        try:
            if revision is None or _token(connection, path) != revision:
                raise ValueError("The database changed outside this window. Reload Database before saving to avoid overwriting other changes.")
            yield connection
            _put_meta(connection, "revision", _meta(connection, "revision") + 1)
            commit_transaction(connection)
        except Exception:
            connection.rollback()
            raise


def _food_values(name, food, position, origin=None):
    base = nonnegative_number(food["base_amount"], "reference amount", positive=True)
    macros = [nonnegative_number(food[key], key) for key in MACROS]
    if food["unit"] not in ("g", "ml"):
        raise ValueError(f"Unsupported serving unit for {name}: {food['unit']}")
    return (name, position, origin or name, base, food["unit"], *macros,
            int(bool(food.get("has_default"))), int(bool(food.get("is_hidden"))), encode(food))


def _write_day(connection, context, meals, profile):
    date, client = context
    iso = _iso(date)
    connection.execute("DELETE FROM meal_logs WHERE date=? AND profile=?", (iso, client))
    for meal in MEALS:
        for position, record in enumerate((meals or {}).get(meal, [])):
            nonnegative_number(record["amount"], "logged amount", positive=True)
            snapshot = record.get("snapshot") or {}
            if is_custom_food(snapshot):
                validate_custom_food(record["food"], str(record["amount"]), snapshot)
            unit = snapshot.get("unit")
            if not unit:
                definition = connection.execute("SELECT unit FROM foods WHERE name=?", (record["food"],)).fetchone()
                unit = definition[0] if definition else "g"
            values = [nonnegative_number(snapshot[key], key) if snapshot.get(key) not in (None, "", "--") else None
                      for key in MACROS]
            connection.execute("INSERT INTO meal_logs VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (iso, client, meal, position, record["food"], str(record["amount"]), unit,
                 *values, encode(record)))
    if profile is None:
        connection.execute("DELETE FROM daily_profiles WHERE date=? AND profile=?", (iso, client))
    else:
        connection.execute("INSERT INTO daily_profiles VALUES(?,?,?,?) ON CONFLICT(date,profile) DO UPDATE SET "
                           "weight_recorded=excluded.weight_recorded,payload=excluded.payload",
                           (iso, client, int(bool(profile.get("weight_recorded"))), encode(profile)))


@dataclass
class DatabaseData:
    foods: dict
    profiles: dict
    journal: JournalData
    revision: str


def read_database(path):
    with closing(_open(path)) as connection:
        connection.execute("BEGIN")
        if connection.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise ValueError("SQLite integrity check failed.")
        foods = {name: json.loads(data) for name, data in connection.execute("SELECT name,payload FROM foods ORDER BY position")}
        profiles = {name: json.loads(data) for name, data in connection.execute("SELECT name,payload FROM profiles ORDER BY position")}
        for profile in profiles.values():
            if profile.get("birthday"):
                profile["birthday"] = normalize_birthday(profile["birthday"])
                profile["age"] = profile_age(profile)
        logs, days = {}, {}
        for date, client, meal, data in connection.execute("SELECT date,profile,meal,payload FROM meal_logs ORDER BY date,profile,meal,position"):
            context = (_display_date(date), client)
            logs.setdefault(context, {meal: [] for meal in MEALS})[meal].append(json.loads(data))
        for date, client, data in connection.execute("SELECT date,profile,payload FROM daily_profiles"):
            days[(_display_date(date), client)] = json.loads(data)
        info = _meta(connection, "journal_info")
        journal = JournalData(logs, days, info.get("metadata", []), info.get("meta_profile"), info.get("last_profile"))
        return DatabaseData(foods, profiles, journal, _token(connection, path))


def save_database_data(path, *, revision, contexts, logs, profiles, profile_updates, date, profile, geometry, dark_mode):
    # Only changed days are replaced; unrelated rows and their SQLite rowids stay intact.
    with transaction(path, revision) as connection:
        identity = _meta(connection, "database_id")
        next_revision = _meta(connection, "revision") + 1
        for context in contexts:
            _write_day(connection, context, logs.get(context), profiles.get(context))
        for name, values in profile_updates.items():
            if not connection.execute("SELECT 1 FROM profiles WHERE name=?", (name,)).fetchone():
                raise ValueError(f"Profile no longer exists: {name}")
            connection.execute("UPDATE profiles SET payload=? WHERE name=?", (encode(values), name))
        _put_meta(connection, "journal_info", {"meta_profile": profile, "last_profile": profile, "last_date": date,
            "metadata": [{"geometry": geometry, "appearance": "dark" if dark_mode else "light"}]})
    # Use our committed version, not another writer's version observed after commit.
    return f"{identity}:{next_revision}:{_fingerprint(path)}"


def migrate_workbook(source, destination):
    """Publish a validated migration once; never overwrite an existing database."""
    source, destination = Path(source), Path(destination)
    if destination.exists():
        raise FileExistsError(f"Database already exists; it will not be replaced: {destination}")
    original = source.read_bytes()
    digest = hashlib.sha256(original).hexdigest()
    data = read_workbook(source)
    journal = decode_log_rows(data.log_rows, data.foods)
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".nutrition_migration_", suffix=".sqlite", dir=destination.parent)
    os.close(fd)
    try:
        with closing(sqlite3.connect(temporary)) as connection:
            connection.executescript(SCHEMA)
            connection.execute(f"PRAGMA application_id={APPLICATION_ID}")
            connection.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
            _put_meta(connection, "database_id", str(uuid.uuid4()))
            _put_meta(connection, "revision", 0)
            _put_meta(connection, "rename_history", {"foods": {}, "profiles": {}})
            _put_meta(connection, "journal_info", {"metadata": journal.metadata, "meta_profile": journal.meta_profile,
                                                    "last_profile": journal.last_profile})
            _put_meta(connection, "migration", {"source": source.name, "source_path": str(source.resolve()), "sha256": digest,
                "migrated_at": datetime.datetime.now().astimezone().isoformat()})
            connection.execute("INSERT INTO workbook_archive VALUES(1,?,?,?)", (source.name, digest, original))
            for position, (name, food) in enumerate(data.foods.items()):
                connection.execute("INSERT INTO foods VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)", _food_values(name, food, position))
            for position, (name, profile) in enumerate(data.profiles.items()):
                connection.execute("INSERT INTO profiles VALUES(?,?,?,?)", (name, position, name, encode(profile)))
            for context in set(journal.logs) | set(journal.profiles):
                _write_day(connection, context, journal.logs.get(context), journal.profiles.get(context))
            connection.commit()
            if connection.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ValueError("Migration integrity check failed.")
        verified = read_database(temporary)
        if (verified.foods != data.foods or verified.profiles != data.profiles
                or verified.journal.logs != journal.logs or verified.journal.profiles != journal.profiles):
            raise ValueError("Migration verification did not match the source workbook.")
        if source.read_bytes() != original:
            raise ValueError("The workbook changed during migration. Retry with a stable source file.")
        # Hard-link publication is atomic and refuses a destination created by another startup.
        os.link(temporary, destination)
    finally:
        Path(temporary).unlink(missing_ok=True)
    return {"database": str(destination), "source_sha256": digest, "foods": len(data.foods),
            "profiles": len(data.profiles), "meal_entries": sum(len(rows) for meals in journal.logs.values() for rows in meals.values()),
            "daily_profiles": len(journal.profiles),
            "recorded_weights": sum(bool(day.get("weight_recorded")) for day in journal.profiles.values())}


def ensure_database(path, workbook):
    if not Path(path).exists():
        try:
            migrate_workbook(workbook, path)
        except FileExistsError:
            pass  # Another process published a migration; validate it during read.


def backup_database(path, destination):
    destination = Path(destination)
    if Path(path).resolve() == destination.resolve():
        raise ValueError("Choose a backup filename different from the active database.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".nutrition_backup_", suffix=".sqlite", dir=destination.parent)
    os.close(fd)
    try:
        with closing(_open(path)) as source, closing(sqlite3.connect(temporary)) as target:
            source.backup(target)
        read_database(temporary)
        os.replace(temporary, destination)
    finally:
        Path(temporary).unlink(missing_ok=True)
    return destination


FOOD_HEADERS = ["Food Item", "Quantity", "Calories", "Protein", "Carbs", "Fat", "Fiber", "Has Default", "Hidden"]
PROFILE_HEADERS = ["Name", "Gender", "Age", "Height", "Weight", "Activity Level", "Goal", "BodyFat", "UnloggedCalories"]
PROFILE_KEYS = ["gender", "age", "height", "weight", "activity", "goal", "bodyfat", "unlogged"]


def editor_table(path, sheet):
    data = read_database(path)
    if sheet == "FoodItems":
        return [FOOD_HEADERS, *[[name, f"{food['base_amount']:g}{food['unit']}",
                *(f"{food[key]:g}" for key in MACROS), "Y" if food.get("has_default") else "", "Y" if food.get("is_hidden") else ""]
                               for name, food in data.foods.items()]]
    if sheet == "Profiles":
        return [[*PROFILE_HEADERS, "TargetBodyFat", "Birth date"], *[[name, *(profile_age(profile) if key == "age" else profile.get(key, "") for key in PROFILE_KEYS), profile.get("target_bodyfat", ""), profile.get("birthday", "")]
                                   for name, profile in data.profiles.items()]]
    raise ValueError(f"Unsupported editor table: {sheet}")


def save_editor_records(path, sheet, records, renames, revision):
    """Save definitions and rename historical references in one transaction."""
    from nutrition_studio.storage.workbook import parse_food_rows, parse_profile_rows
    headers = FOOD_HEADERS if sheet == "FoodItems" else PROFILE_HEADERS
    if sheet == "Profiles" and records and len(records[0]) > len(PROFILE_HEADERS):
        headers = [*PROFILE_HEADERS, *(["TargetBodyFat"] if len(records[0]) > len(PROFILE_HEADERS) + 1 else []), "Birth date"]
    if sheet not in ("FoodItems", "Profiles"):
        raise ValueError("Unsupported editor table")
    names = [str(row[0]).strip() for row in records]
    if not all(names) or len({name.casefold() for name in names}) != len(names):
        raise ValueError("Names must be nonempty and unique.")
    parsed = (parse_food_rows if sheet == "FoodItems" else parse_profile_rows)([headers, *records])
    if len(parsed) != len(records):
        raise ValueError("Not all records could be validated.")
    table = "foods" if sheet == "FoodItems" else "profiles"
    reverse = {new: old for old, new in renames.items()}
    with transaction(path, revision) as connection:
        old = {name: (origin, json.loads(payload)) for name, origin, payload in connection.execute(f"SELECT name,origin_name,payload FROM {table}")}
        connection.execute(f"DELETE FROM {table}")
        for position, (name, values) in enumerate(parsed.items()):
            original = old.get(reverse.get(name, name))
            origin = original[0] if original else name
            if table == "foods":
                connection.execute("INSERT INTO foods VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)", _food_values(name, values, position, origin))
            else:
                if original:
                    values = {**original[1], **values}
                if "TargetBodyFat" in headers and not str(records[position][headers.index("TargetBodyFat")] or "").strip():
                    values.pop("target_bodyfat", None)
                values["adjustment"] = original[1].get("adjustment", "0") if original else "0"
                connection.execute("INSERT INTO profiles VALUES(?,?,?,?)", (name, position, origin, encode(values)))
        # Resolve mappings from original values, so rename chains do not cascade.
        rows = connection.execute("SELECT date,profile,meal,position,food,payload FROM meal_logs").fetchall()
        for date, client, meal, position, food, payload in rows:
            replacement = renames.get(food if table == "foods" else client)
            if replacement is None:
                continue
            record = json.loads(payload)
            if table == "foods":
                if is_custom_food(record.get("snapshot")):
                    continue
                record["food"] = replacement
                if record.get("snapshot"):
                    record["snapshot"]["food"] = replacement
                connection.execute("UPDATE meal_logs SET food=?,payload=? WHERE date=? AND profile=? AND meal=? AND position=?",
                                   (replacement, encode(record), date, client, meal, position))
        if table == "profiles":
            temporary = {name: "__rename_" + str(uuid.uuid4()) for name in renames}
            for old_name, temp_name in temporary.items():
                for relation in ("meal_logs", "daily_profiles"):
                    connection.execute(f"UPDATE {relation} SET profile=? WHERE profile=?", (temp_name, old_name))
            for old_name, temp_name in temporary.items():
                for relation in ("meal_logs", "daily_profiles"):
                    connection.execute(f"UPDATE {relation} SET profile=? WHERE profile=?", (renames[old_name], temp_name))
            info = _meta(connection, "journal_info")
            for key in ("meta_profile", "last_profile"):
                if info.get(key) in renames:
                    info[key] = renames[info[key]]
            _put_meta(connection, "journal_info", info)
        history = _meta(connection, "rename_history")
        mapping = history[table]
        previous = dict(mapping)
        for original, current in previous.items():
            mapping[original] = renames.get(current, current)
        for old_name, new_name in renames.items():
            if old_name not in previous:
                mapping[old_name] = new_name
        _put_meta(connection, "rename_history", history)
