# Release Notes — RME Alpha AI

## 0. Rev. v1.0.6-alpha

- Makes the repository self-contained: the certified Agente RME engine
  (`core`, `rme_rendering`) plus its runtime data (`assets`, `data`, `config`,
  `templates`, `projects`) is now vendored at the repository root.
- Adds the missing `rme_alpha/` package and the build/release scripts that were
  absent from previous publications, so a clean clone can build and run.
- Rewrites `rme_workspace.spec` to be portable: no hard-coded user paths, the
  engine is resolved from the repository root, and optional data such as the
  Planner knowledge database is skipped when absent.
- Ships the updated main window with the House Builder floating-HUD fix and no
  longer registers the `QDialog` as a `QDockWidget`.
- Documents the required software, Python version, client asset setup and build
  commands in an English `README.md`.
- Keeps the full 130 MB Planner knowledge database out of Git (GitHub's 100 MB
  per-file limit) while bundling the reference corpus and experience seed; the
  Planner falls back to direct experience mode when the database is missing.

---

## 0. Rev. v1.0.1-alpha

- Bundles the certified Agente RME engine inside the executable so the frozen
  build starts with the correct core.
- Includes runtime resources (masters, materials, ground corpus, RME data
  tables, Canary `items.xml` and Planner knowledge) under `_internal`.
- Fixes main-window startup by keeping House Builder as a floating `QDialog`.
- Keeps progressive core initialization off the Qt thread and validates assets
  at startup.

---

Previous release history is available in [`CHANGELOG.md`](CHANGELOG.md).
