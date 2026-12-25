# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## Unreleased

## 0.14.0 - 2026-12-25
### Changed
- Minimum supported Python is now 3.11 (was 3.10, which reached end of
  life in October 2026).

### Fixed
- A task with a blank `name` now shows its `id` as the name in the built
  schedule, as documented. Previously the name was left empty.

## 0.13.0 - 2026-08-10
### Added
- Optional `emails` column on `resources.csv` (and `emails` key on JSON
  resources) so a resource — a person or a team — carries one or more
  contact addresses, separated by `,` or `;`. Intended for the execution
  phase (e.g. `our-planner`); not used by scheduling itself.

## 0.12.0 - 2026-07-28
### Added
- Phase 7: guaranteed single termination point (synthetic `FINISH`
  milestone) plus milestone task support.

## 0.11.0 - 2026-07-28
### Added
- Phase 5: per-task resource quantity / pooled resources — allocations
  below or above 1 unit of a resource's daily capacity (`id:qty` in CSV,
  `{"id": qty}` in JSON).

## 0.10.1 - 2026-07-23
### Added
- Property-based tests (hypothesis), a 100-task large-network test, and
  pytest-cov coverage tooling.
- prek/ruff pre-commit hook.

## 0.10.0 - 2026-07-17
### Added
- Calendar-aware deadline horizon and a named infeasibility diagnostic.
- Comprehensive documentation site, FAQ, examples, and GitHub Pages
  workflow.

## 0.9.0 - 2026-07-17
### Added
- Selectable buffer-sizing methods: `cap` (new default), `hchain`, `rsem`.

## 0.8.0 - 2026-07-15
### Added
- `graph`: resource names with spaces; any chain label gets a color.

## 0.7.0 - 2026-07-13
### Added
- `schedule.csv` carries `realistic_duration`; `graph` resource filter;
  Gantt chart polish.

## 0.6.0 - 2026-07-13
### Added
- `graph --tasks`: show realistic estimates in tooltip and inspector.

## 0.5.0 - 2026-07-13
### Added
- `graph` subcommand: standalone interactive network-graph HTML.

## 0.4.0 - 2026-07-13
### Added
- GitHub Action to publish packages to PyPI.

## 0.3.1 - 2026-07-12
### Fixed
- Clarified `E_FRACTIONAL_ALLOCATION` wording for whole allocations > 1.

## 0.3.0 - 2026-07-12
### Added
- `ccpm-scheduler` CLI, designed for both humans and AI agents.

## 0.2.0 - 2026-07-12
### Added
- Typed model, coded validation, JSON exchange format, and library API
  (Phase 1b).

## 0.1.0 - 2026-07-12
### Added
- Initial release: CCPM scheduler extracted into a package, guarded by
  golden tests.
