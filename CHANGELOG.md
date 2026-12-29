# Changelog

What changed in Tankobox, for people who run it. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and version numbers follow [Semantic Versioning](https://semver.org/). Before 1.0.0, a new minor version may need you to do something when you update, and it says so here.

## [0.2.0] - 2026-12-29

This version upgrades the database when it first starts. Back up `/config` before you update, as an older version can't open it afterwards.

### Added

- Change a library's folder without losing reading progress ([#188](https://github.com/rgoshen/tankobox/pull/188)).
- Find comics that were also renamed when a library's folder changes ([#193](https://github.com/rgoshen/tankobox/pull/193)).

## [0.1.1] - 2026-12-28

This version upgrades the database when it first starts. Back up `/config` before you update, as an older version can't open it afterwards.

### Fixed

- Update `@tanstack/react-query` and `@tanstack/react-virtual` ([#174](https://github.com/rgoshen/tankobox/pull/174)).
- Update `node` to 24.24.0-trixie-slim ([#173](https://github.com/rgoshen/tankobox/pull/173)).
- Remove half-written covers, name folders that can’t be written to, and never follow links when clearing the cache ([#184](https://github.com/rgoshen/tankobox/pull/184)).
- Keep the volume and number in view under covers with long names ([#182](https://github.com/rgoshen/tankobox/pull/182)).
- Keep the number in series names like “Kaiju No. 8” when a volume follows ([#183](https://github.com/rgoshen/tankobox/pull/183)).

## [0.1.0] - 2026-12-25

The first version. It scans, browses, searches and reads. The image is `ghcr.io/rgoshen/tankobox:0.1.0`, for Intel, AMD and ARM, and the [README](https://github.com/rgoshen/tankobox#install) says how to install it.

### Added

- Reading of CBZ and ZIP, CBR and RAR, CB7 and 7Z, PDF, and folders of images.
- Separate libraries for comics and manga. Manga opens right to left.
- Details from `ComicInfo.xml` files, and from file names where there are none.
- Covers, series, or a list that you can sort by its column headers, with search and filters.
- Marks on each cover for unread, part read and read, with how many times.
- Your place in each comic is remembered, and so is the date of each time you finished it.
- A file that you move or rename within a library keeps its reading progress.
- A scan when Tankobox starts, then every hour, and when you press **Scan now**.
- A library whose folder is gone is shown as offline and nothing is removed. Tankobox asks before it marks many comics as missing.
- Your comics are never changed.
- One account, made with a setup code from the log, and a command to reset a forgotten password.
- Use on a phone and with a keyboard, in a light or dark theme that follows your system.
- Free software, under the GNU Affero General Public License, version 3.
