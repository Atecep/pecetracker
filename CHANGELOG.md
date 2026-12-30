# Changelog

All notable changes to Pecetracker (formerly Steam Library Tracker) are
documented in this file. The format is based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project
adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

Entries up to 1.6.0 are backfilled from published GitHub Releases and git history.

## [1.7.0] — 2026-12-30

### Added

- Compact List View with genres, Steam review scores, HowLongToBeat estimates, playtime and status controls.
- Portable Linux AppImage and single-file Windows executable.
- Automated cross-platform release builds with SHA-256 checksums.

### Changed

- Redesigned the library with a Steam-inspired dark theme and improved status visualization.
- Improved library responsiveness by reducing the page size to 150 games.
- Improved Steam review rotation, diagnostics and retry policies, including longer cooldowns for unavailable games.
- Independent Steam details and reviews acquisition budgets.

### Fixed

- JSON backups now include every game in the current library, including default statuses.
- Improved recovery from transient metadata failures while preserving valid progress and cached data.
- Hardened untrusted HTML and URL handling.
- Fixed SQLite cleanup, Windows Bash execution and version-dependent regression tests.
- Fixed Linux browser launching by isolating bundled libraries from external system processes.

## [1.6.0] — 2026-10-23

### Changed

- **Rebranded the application to Pecetracker.** Existing users can upgrade
  directly: settings, game statuses, notes, and manually assigned
  HowLongToBeat IDs are preserved, and the on-disk data directory keeps its
  historical `SteamLibraryTracker` name.
- Migrated Steam reviews to Valve's new `IUserReviewsService` API with safe
  anonymous batching.

### Fixed

- Fixed database concurrency issues, including serialized SQLite migrations
  and native instance locks with process-ownership verification.
- Fixed background metadata worker recovery and cache provenance; manual
  HowLongToBeat matches are preserved.
- Fixed potential loss of notes and configuration data.
- Improved search, error handling, and cross-platform compatibility.

## [1.5.0] — 2026-10-09

### Added

- **On-demand ProtonDB analysis (Linux only).** View compatibility ratings
  (Platinum, Gold, Silver, Bronze, Borked) and community launch options
  ranked by frequency, weighted toward recent successful reports, with
  GPU-aware filtering. Launch options are shown for reference only and are
  never applied or executed automatically.

### Improved

- Dedicated ProtonDB analysis dialog with colour-coded rating badges and
  improved navigation back to game details.
- Launch-option extraction, normalisation, grouping, and error handling.

## [1.4.0] — 2026-10-07

### Added

- **Global metadata bootstrap.** On first setup, the app can download a
  global catalogue of Steam Store and HowLongToBeat metadata and import only
  the entries for games in the user's library. Existing local metadata is
  never overwritten and manual HowLongToBeat overrides remain authoritative.
- Checksum verification and Zstandard support for global metadata downloads;
  failed bootstrap attempts fall back to the normal background workers.

## [1.3.1] — 2026-09-27

### Fixed

- Steam settings remain accessible when the Steam Web API key becomes invalid.
- Starting a newer version now closes an older running instance before
  launching.
- Fixed a crash when a search returned no games while status filters were
  active.

## [1.3.0] — 2026-09-26

### Added

- **HowLongToBeat integration:** background caching, improved Steam ↔ HLTB
  title matching, manual HLTB ID override, duration sorting, Smart Picker
  duration filters, and "Games Without HLTB Metadata" views.

### Improved

- Metadata caching and background refresh behaviour, Smart Picker metadata
  handling, and the game details modal.

## [1.2.0] — 2026-09-25

### Added

- **SLT Review Score** — a review-based sorting option using the 95% Wilson
  confidence score, so games with a handful of reviews are not ranked above
  games with large, highly positive review samples.
- Regional metadata fallback: retry once against the US Store catalogue when
  metadata is unavailable in the current region (general metadata only).
- Manual `Check for metadata updates` in the "Games without metadata" view.

### Improved

- "Never played" sorting defaults to Name / Ascending when only that status
  is selected.
- Background metadata worker no longer restarts unnecessarily during
  Streamlit reruns.

## [1.1.0] — 2026-09-24

### Added

- **Much faster Smart Picker:** uses the full eligible game pool (no longer
  limited to a random sample of 30) and primarily local cached metadata.
- **Background metadata updates:** missing and outdated Steam metadata is
  refreshed gradually, throttled, with automatic retries and a 90-day
  refresh interval.
- "Metadata unavailable" handling for games whose Store metadata Steam does
  not return, with automatic retry.
- 198 games per page, pagination at the top and bottom, a "Games without
  metadata" view, and a **Play / Install** action in the game modal.

### Fixed

- Saving status or notes no longer closes the game modal.

## [1.0.0] — 2026-09-23

First public release.

- Import a Steam library and playtime.
- Track games as Never played, Backlog, Playing, or Finished, with personal
  notes.
- Filter, search, sort, and browse the library; Smart Pick suggestions.
- Steam Store metadata with local caching and persistent storage.
- Standalone Windows and Linux builds, single-instance launcher with
  automatic recovery, and built-in update notifications.

[1.7.0]: https://github.com/Atecep/pecetracker/compare/v1.6.0...v1.7.0
[1.6.0]: https://github.com/Atecep/pecetracker/releases/tag/v1.6.0
[1.5.0]: https://github.com/Atecep/pecetracker/releases/tag/v1.5.0
[1.4.0]: https://github.com/Atecep/pecetracker/releases/tag/v1.4.0
[1.3.1]: https://github.com/Atecep/pecetracker/releases/tag/v1.3.1
[1.3.0]: https://github.com/Atecep/pecetracker/releases/tag/v1.3.0
[1.2.0]: https://github.com/Atecep/pecetracker/releases/tag/v1.2.0
[1.1.0]: https://github.com/Atecep/pecetracker/releases/tag/v1.1.0
[1.0.0]: https://github.com/Atecep/pecetracker/releases/tag/v1.0.0
