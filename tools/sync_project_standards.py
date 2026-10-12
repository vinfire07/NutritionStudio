"""Synchronize repository-local policies; --check detects drift without writing."""
import argparse
import os
from pathlib import Path
import tempfile

MARKER = "<!-- Shared project policy: synchronized copies. -->"
PROJECT_NAMES = ("NutritionStudio", "ArboleafGenerator", "Billwise")
SHARED_FILES = ("AGENTS.md", "PROJECT_STANDARDS.md", "tools/sync_project_standards.py")


def managed_policy(path):
    return path.is_file() and MARKER in path.read_text(encoding="utf-8")


def synchronization_plan(source, projects_root):
    """Capture all inputs before publication; never touch project-specific rules."""
    source, projects_root = source.resolve(), projects_root.resolve()
    for name in SHARED_FILES[:2]:
        if not managed_policy(source / name):
            raise ValueError(f"Not a managed shared policy: {source / name}")
    payloads = {name: (source / name).read_bytes() for name in SHARED_FILES}
    projects = {source}
    for child in projects_root.iterdir():
        if child.is_dir() and (child.name in PROJECT_NAMES or managed_policy(child / "PROJECT_STANDARDS.md")):
            projects.add(child.resolve())
    targets = [(project, SHARED_FILES) for project in sorted(projects)]
    # Optional workspace copies are updated only when already marked as managed.
    # A standalone checkout never creates instructions in an unrelated parent.
    if all(managed_policy(projects_root / name) for name in SHARED_FILES[:2]):
        targets.append((projects_root, SHARED_FILES[:2]))
    changes = []
    for target, names in targets:
        for name in names:
            destination = target / name
            if destination.is_symlink() or not destination.resolve().is_relative_to(target):
                raise ValueError(f"Refusing a policy destination outside its project: {destination}")
            previous = destination.read_bytes() if destination.exists() else None
            if previous != payloads[name]:
                changes.append((destination, previous, payloads[name]))
    return projects, changes


def publish(destination, previous, content):
    """Replace one completed file atomically, detecting edits during this run."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=".project_standards_", suffix=".tmp",
                                             dir=destination.parent)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            os.chmod(temporary, destination.stat().st_mode & 0o777 if destination.exists() else 0o644)
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        current = destination.read_bytes() if destination.exists() else None
        if current != previous:
            raise ValueError(f"Policy changed during synchronization; reconcile it first: {destination}")
        os.replace(temporary, destination)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-project", type=Path, default=Path(__file__).resolve().parents[1],
                        help="Project containing the reviewed, authoritative shared files")
    parser.add_argument("--projects-root", type=Path,
                        help="Parent of sibling projects; defaults to the source project's parent")
    parser.add_argument("--check", action="store_true", help="Report differences without changing files")
    args = parser.parse_args(argv)
    try:
        projects, changes = synchronization_plan(args.source_project,
                                                 args.projects_root or args.source_project.resolve().parent)
        missing = sorted(set(PROJECT_NAMES) - {project.name for project in projects})
        if missing:
            print("Unavailable sibling checkouts (not created): " + ", ".join(missing))
        if args.check:
            for destination, previous, content in changes:
                print(f"{'MISSING' if previous is None else 'DIFF'} {destination}")
            if changes:
                return 1
            print(f"Shared policies and sync tools match across {len(projects)} project(s).")
            return 0
        for destination, previous, content in changes:
            publish(destination, previous, content)
            print(f"Updated {destination}")
        print(f"Synchronized {len(changes)} file(s) across {len(projects)} project(s).")
        return 0
    except (OSError, ValueError) as error:
        parser.exit(2, f"Synchronization failed: {error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
