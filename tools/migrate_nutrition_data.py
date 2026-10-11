"""One-time, non-destructive Excel-to-SQLite migration command."""
import sys
from pathlib import Path

# Allow direct execution as well as python3 -m tools.<name>.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import argparse
import json
from nutrition_studio.settings import WORKBOOK_PATH, DATABASE_PATH
from nutrition_studio.storage.sqlite import migrate_workbook


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workbook", default=WORKBOOK_PATH)
    parser.add_argument("--database", default=DATABASE_PATH)
    args = parser.parse_args()
    print(json.dumps(migrate_workbook(args.workbook, args.database), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
