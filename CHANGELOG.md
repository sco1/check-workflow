# Changelog

Versions follow [Semantic Versioning](https://semver.org/spec/v2.0.0.html) (`<major>`.`<minor>`.`<patch>`)

## `[v1.6.0]`

### Added

* #43 Workflow file modifications now trigger a CLI message if actions.lock is present to remind the user to relock

### Changed

* #44 Local workflow resolution will also attempt to treat the provided root as the project root before failing

## `[v1.5.1]`

### Changed

* #40 Remove schema validation when instantiating the GQL client

## `[v1.5.0]`

### Added

* Add `checkworkflow swap_sha` CLI helper for converting version-pinned dependencies to SHA pins

## `[v1.4.2]`

### Changed

* #35 Printed specifier now reflects what is defined by the source workflow rather than a specifier set

## `[v1.4.1]`

### Changed

* #33 Fix missing updates when full version is specified

## `[v1.4.0]`

### Added

* #25 Add `bump` subcommand to automatically bump outdated dependencies
* Add dependency cooldown support to all subcommands

### Changed

* #31 Swap to `logging` from `print` statements for internal messaging; add `-v/--verbose` flag to CLI entry

## `[v1.3.0]`

### Added

* #15 Add support for SHA pinning

### Changed

* Explicitly ignore local & docker action dependencies.

## `[v1.2.1]`

### Added

* #17 Provide feedback in the terminal if no workflows are discovered at the given root

### Fixed

* #18 Sort results of release query by version number instead of release date

## `[v1.2.0]`

### Changed

* (Internal) Moved network related functionality to asynchronous calls

### Added

* Add support for specifying API key in `.env`

## `[v1.1.0]`

### Changed

* #5 CLI execution has been split into `local` and `remote` subcommands; `CheckWorkflow remote <...>` now provides the previous functionality

### Added

* #5 Add parsing of local project workflows using `CheckWorkflow local <...>`

## `[v1.0.0]`

Initial release 🎉
