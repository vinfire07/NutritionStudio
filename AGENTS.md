# Shared project instructions

<!-- Shared project policy: synchronized copies. -->

- Before changing a project, read its repository-local
  [PROJECT_STANDARDS.md](PROJECT_STANDARDS.md), `PROJECT_INSTRUCTIONS.md` when
  present, `CONTRIBUTING.md`, and relevant documentation/code. The project does
  not depend on instruction files outside its repository.
- When the user says **apply standards**, **standardize this project**, or asks
  for consistency across projects, assess every applicable shared standard in
  the requested scope. Application changes stay within the authorized projects.
- Keep the user's latest instructions first. Preserve project-specific features,
  data, validation, calculations, public launchers, credentials, and unrelated
  changes. Project-specific rules stay in `PROJECT_INSTRUCTIONS.md` and are not
  replaced when shared policies are synchronized.
- Keep NutritionStudio, ArboleafGenerator, Billwise, and future projects
  independently runnable. Shared policies/tools must not create runtime imports
  between applications.
- When introducing or changing a reusable standard in one project, add it to
  that project's `PROJECT_STANDARDS.md`, update its version/date, and synchronize
  the shared policies across the projects in the same change. Shared `AGENTS.md`
  and the sync tool must also stay identical across repositories.
- Before editing shared policies, run
  `python3 -B tools/sync_project_standards.py --check` and inspect any divergent
  copies. Reconcile their useful changes before selecting the authoritative
  source. After editing, run `python3 -B tools/sync_project_standards.py`, then
  rerun `--check`. Use `--source-project` if synchronizing from another project.
  Missing sibling checkouts are not created; synchronize them when available.
  Report any blocked or unavailable copies instead of claiming full sync.
- Update affected built-in guides and maintenance documentation. For internal
  changes, verify guide accuracy without adding developer details to user steps.
- Tests use temporary/synthetic data and dummy credentials. Never test writes
  against real databases, workbooks, CSVs, preferences, or OS credentials.
- Read standards from disk rather than relying on earlier chat context. Keep
  these shared files committed with each repository; synchronization does not
  stage, commit, push, or upload files automatically.
