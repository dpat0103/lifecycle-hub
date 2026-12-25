# Changelog

Changes that people who use or run Lifecycle Hub will notice. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [semantic versioning](https://semver.org/).

## [Unreleased]

## [0.2.0] - 2026-12-24

### Added

* A Power BI report with three pages: Overview, Discrepancies and Audit detail. Drill through from most charts to the people, changes and timestamps behind it.
* `scripts/demo-history.ps1`, which creates a year of simulated history for the report in its own database.
* Reporting views in the hub database, and a read-only login that can see only them.
* Written definitions for every number in the report (`docs/metrics.md`).

## [0.1.0] - 2026-12-09

The local system: automatic joiner, mover and leaver changes, reconciliation, an audit query, and web pages for HR, operators and the app.
