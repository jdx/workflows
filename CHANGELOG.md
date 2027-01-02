# Changelog

---

## [1.10.0](https://github.com/jdx/workflows/compare/v1.9.0...v1.10.0) - 2027-01-02

### Added

- Run jobs on our own machines first ([#82](https://github.com/jdx/workflows/pull/82))

## [1.9.0](https://github.com/jdx/workflows/compare/v1.8.1...v1.9.0) - 2027-01-02

### Added

- Reuse pull request CI results on main ([#79](https://github.com/jdx/workflows/pull/79))

## [1.8.1](https://github.com/jdx/workflows/compare/v1.8.0...v1.8.1) - 2027-01-02

### Fixed

- Verify maintainer job names for hk and fnox ([#77](https://github.com/jdx/workflows/pull/77))

## [1.8.0](https://github.com/jdx/workflows/compare/v1.7.0...v1.8.0) - 2027-01-02

### Added

- Support Octroi for upgrade fixups and migrate updates to mise ([#73](https://github.com/jdx/workflows/pull/73))
- Verify fnox MSRV and no-default-features checks ([#75](https://github.com/jdx/workflows/pull/75))
- Verify hk macOS and Windows test evidence ([#72](https://github.com/jdx/workflows/pull/72))
- Verify trusted MSRV evidence for the hk pilot ([#71](https://github.com/jdx/workflows/pull/71))
- Replay trusted PR checks against completed main runs ([#69](https://github.com/jdx/workflows/pull/69))

## [1.7.0](https://github.com/jdx/workflows/compare/v1.6.0...v1.7.0) - 2027-01-01

### Added

- Handle every pull request of a merged stack ([#66](https://github.com/jdx/workflows/pull/66))

## [1.6.0](https://github.com/jdx/workflows/compare/v1.5.0...v1.6.0) - 2027-01-01

### Added

- Update the crates jdx releases every day ([#60](https://github.com/jdx/workflows/pull/60))
- Add shared rules for mise's update pull requests ([#58](https://github.com/jdx/workflows/pull/58))

### Fixed

- Install the mise version that the repository requires ([#61](https://github.com/jdx/workflows/pull/61))
- Update jdx/facteur again ([#59](https://github.com/jdx/workflows/pull/59))

## [1.5.0](https://github.com/jdx/workflows/compare/v1.4.0..v1.5.0) - 2026-12-27

### 🚀 Features

- add upgrade-fixup to regenerate files on mise's update pull requests (#54) by [@jdx](https://github.com/jdx) in [#54](https://github.com/jdx/workflows/pull/54)

### 📚 Documentation

- tell agents to end fix replies with a 👍 request (#48) by [@jdx](https://github.com/jdx) in [#48](https://github.com/jdx/workflows/pull/48)

### ⚙️ Miscellaneous Tasks

- restore the release label when updating a release PR (#50) by [@jdx](https://github.com/jdx) in [#50](https://github.com/jdx/workflows/pull/50)

---
## [1.4.0](https://github.com/jdx/workflows/compare/v1.3.2..v1.4.0) - 2026-12-23

### 🚀 Features

- ask for a 👍 instead of a write-up in fix comments (#46) by [@jdx](https://github.com/jdx) in [#46](https://github.com/jdx/workflows/pull/46)

---
## [1.3.2](https://github.com/jdx/workflows/compare/v1.3.1..v1.3.2) - 2026-12-08

### 🐛 Bug Fixes

- **(comment-release-fixes)** retry GitHub 5xx responses on reads (#42) by [@jdx](https://github.com/jdx) in [#42](https://github.com/jdx/workflows/pull/42)

### 📚 Documentation

- **(link-discussions)** call the workflow from push, not pull_request_target (#41) by [@jdx](https://github.com/jdx) in [#41](https://github.com/jdx/workflows/pull/41)

### ⚙️ Miscellaneous Tasks

- require mise 2026.12.0 with mise-action's min_version (#39) by [@jdx](https://github.com/jdx) in [#39](https://github.com/jdx/workflows/pull/39)

---
## [1.3.1](https://github.com/jdx/workflows/compare/v1.3.0..v1.3.1) - 2026-12-01

### ⚙️ Miscellaneous Tasks

- install new mise releases immediately so downloads retry GitHub's status 618 (#37) by [@jdx](https://github.com/jdx) in [#37](https://github.com/jdx/workflows/pull/37)

---
## [1.3.0](https://github.com/jdx/workflows/compare/v1.2.1..v1.3.0) - 2026-11-28

### 🚀 Features

- **(link-discussions)** close discussions that a merged pull request fixes (#34) by [@jdx](https://github.com/jdx) in [#34](https://github.com/jdx/workflows/pull/34)

### ⚙️ Miscellaneous Tasks

- run release notification tests on pull requests (#27) by [@jdx](https://github.com/jdx) in [#27](https://github.com/jdx/workflows/pull/27)
- add GitHub Actions workflow lockfile by [@claude](https://github.com/claude) in [79eade6](https://github.com/jdx/workflows/commit/79eade6f4b330dfc6c335500ecaa6b7a046b9b64)
- enable Entire checkpoints, graph, brain and search (#35) by [@jdx](https://github.com/jdx) in [#35](https://github.com/jdx/workflows/pull/35)

### New Contributors

* @claude made their first contribution

---
## [1.2.1](https://github.com/jdx/workflows/compare/v1.2.0..v1.2.1) - 2026-10-21

### 🐛 Bug Fixes

- **(retry)** enforce timeout_minutes without coreutils timeout (#18) by [@jdx](https://github.com/jdx) in [#18](https://github.com/jdx/workflows/pull/18)

---
## [1.2.0](https://github.com/jdx/workflows/compare/v1.1.2..v1.2.0) - 2026-10-21

### 🚀 Features

- add retry and gpg-import composite actions (#16) by [@jdx](https://github.com/jdx) in [#16](https://github.com/jdx/workflows/pull/16)

---
## [1.1.2](https://github.com/jdx/workflows/compare/v1.1.1..v1.1.2) - 2026-10-20

### 🐛 Bug Fixes

- **(comment-release-fixes)** pin shared script to the ancestry fix (#14) by [@jdx](https://github.com/jdx) in [#14](https://github.com/jdx/workflows/pull/14)

---
## [1.1.1](https://github.com/jdx/workflows/compare/v1.1.0..v1.1.1) - 2026-10-20

### 🐛 Bug Fixes

- **(comment-release-fixes)** skip release tags with no common ancestor (#12) by [@jdx](https://github.com/jdx) in [#12](https://github.com/jdx/workflows/pull/12)

---
## [1.1.0](https://github.com/jdx/workflows/compare/v1.0.0..v1.1.0) - 2026-10-08

### 🚀 Features

- add release fix notifications workflow (#4) by [@jdx](https://github.com/jdx) in [#4](https://github.com/jdx/workflows/pull/4)

### New Contributors

* @renovate[bot] made their first contribution in [#3](https://github.com/jdx/workflows/pull/3)

---
## [1.0.0] - 2026-09-29

### 🚀 Features

- add draft-limit reusable workflow by [@jdx](https://github.com/jdx) in [88329d3](https://github.com/jdx/workflows/commit/88329d39ee0ab0d45ba2b9401032af4b8fea2793)

### 📚 Documentation

- show the zizmor ignore in the draft-limit caller by [@jdx](https://github.com/jdx) in [6295c74](https://github.com/jdx/workflows/commit/6295c74eeb5f53223b6c76223ba575e7a58f47c2)

### ⚙️ Miscellaneous Tasks

- scaffold release-plz release flow by [@jdx](https://github.com/jdx) in [b756bc6](https://github.com/jdx/workflows/commit/b756bc61bbd479495cd517183ef6d70bbd3466b4)

### New Contributors

* @github-actions[bot] made their first contribution in [#1](https://github.com/jdx/workflows/pull/1)
* @jdx made their first contribution

<!-- generated by git-cliff -->
