# Tankobox

[![CI](https://github.com/rgoshen/tankobox/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/rgoshen/tankobox/actions/workflows/ci.yml)
[![Latest release](https://img.shields.io/github/v/release/rgoshen/tankobox)](https://github.com/rgoshen/tankobox/releases/latest)
[![Licence: AGPL-3.0](https://img.shields.io/badge/licence-AGPL--3.0-blue)](LICENSE)
[![Container image](https://img.shields.io/badge/image-ghcr.io-blue)](https://github.com/rgoshen/tankobox/pkgs/container/tankobox)

One box for your manga and your comics. Tankobox is a web app you run on your own computer or home server. It lists the comics and manga in your folders, and you browse, search and read them in a browser. It runs in Docker, and it never changes your files.

You need Docker with Docker Compose, and a folder of comics or manga. Everything else is in one image, so there is nothing to build and no database to set up. [Install it](#install) in five steps.

![A wall of comic covers, with a search box and choices for view, order and filter](docs/screenshots/library-grid-light.png)

## Why "Tankobox"?

The name joins two words for how each half of a collection is kept:

- **Tankōbon** (単行本): the Japanese term for a collected manga volume, such as *One Piece* vol. 3.
- **Longbox**: the long cardboard box American comic collectors store their issues in.

Put together, it means one box for both. It fits because Tankobox is mainly about storing and organizing a collection, with reading as one part of it.

## Contents

- [Features](#features)
- [Screenshots](#screenshots)
- [Install](#install)
- [Settings](#settings)
- [Update](#update)
- [Limits](#limits)
- [Roadmap](#roadmap)
- [Documentation](#documentation)
- [Contributing](#contributing)
- [Security](#security)
- [Licence](#licence)

## Features

**Your collection**

- Reads CBZ and ZIP, CBR and RAR, CB7 and 7Z, PDF, and folders of images.
- Keeps comics and manga in separate libraries. Manga opens right to left.
- Takes details from `ComicInfo.xml` files, and from file names where there are none.
- Scans when it starts, every hour, and when you ask.
- Notices a file that was moved or renamed within a library, and keeps its reading progress. A comic moved to another library starts unread there.

**Browsing**

- Shows covers, series, or a list with column headers that sort it, by one column or several, with search and filters.
- Marks each cover as unread, part read (with a ring that fills) or read (with how many times).

**Reading**

- Remembers where you stopped in each comic, and keeps the date of each time you finished it. Turning a page of a finished comic puts it back in progress.
- One page or two at a time.
- Works on a phone and with a keyboard, in a light or dark theme that follows your system.

**Private and careful**

- Needs no cloud account and sends nothing out. The browser loads nothing from other sites.
- Your folders can be mounted read-only. If a drive goes away, its comics are kept, not removed.
- Runs as an ordinary user, with a read-only file system in the example.

## Screenshots

| A comic's page | Reading manga right to left |
|---|---|
| ![A comic's cover beside its series, issue, writer and other details, with a button to continue reading](docs/screenshots/comic-page.png) | ![Two manga pages side by side in the reader, with the controls at the bottom reversed](docs/screenshots/reader-right-to-left.png) |

| The list, in the light theme | On a phone |
|---|---|
| ![A list of comics with column headers for title, series and other details](docs/screenshots/library-list.png) | <img src="docs/screenshots/reader-phone.png" width="260" alt="One comic page on a phone, with buttons for the previous and next page"> |

The comics in these pictures are made up.

## Install

You need:

- Docker with Docker Compose: Docker Desktop on a Mac, or Docker Engine on Linux.
- A 64-bit Intel, AMD or ARM processor.
- Memory: it used about 205 MB when idle and up to about 1.8 GB while scanning very large pages. The example file allows 3 GB.
- Disk space: about 660 MB for the image, plus the covers, and up to 2 GB of pages kept to open them faster.

**Where will it run?** Only the machine that runs Docker can connect at first.

- **On the computer you are using:** go on with step 1.
- **On a server or NAS:** do steps 1 to 3 there. Then open a tunnel from the computer you are using, with your own user and server name, and leave it open for steps 4 and 5:

  ```bash
  ssh -N -L 8080:127.0.0.1:8080 you@your-server
  ```

  The server must allow SSH and its port forwarding. Tankobox itself [has not been tested on a server or NAS yet](#limits).

**1. Get the example file.** In a new, empty folder:

```bash
curl -fsSL -o compose.yml https://raw.githubusercontent.com/rgoshen/tankobox/main/compose.example.yml
```

**2. Open `compose.yml`.** Change the first two of these, and leave the third:

- **Your folders.** Replace `./comics` and `./manga` with where your files are, keeping the part after the colon. For example `/Volumes/Media/Comics:/libraries/comics:ro`. Delete the line for a folder you don't have.
- **`PUID` and `PGID`.** Tankobox runs as this user and group, so they must be able to read your files. On the machine that runs Docker, as a user who can read them, run `id -u` and `id -g`, and use those numbers. `0` (root) is refused.
- **`./config:/config`.** It makes a `config` folder beside `compose.yml`, with your account, libraries, reading progress and covers. Keep it when you update, and [back it up](docs/user-guide.md#back-up-and-restore) yourself: there is no built-in backup yet. **It must be on a disk inside the machine, not on a network share,** where the database can be damaged.

**3. Start it:**

```bash
docker compose up -d
```

**4. Make your account.** Open <http://localhost:8080>. It asks for a setup code, so that nobody else on your network can claim a new install. The code is in the log, on the machine that runs Docker, after `Setup code:`. Each restart before you have made the account prints a new one, so use the last.

```bash
docker compose logs tankobox
```

Choose a username and a password of at least 12 characters.

**5. Add a library.** Pick the folder, and say whether it holds comics or manga. Folders have the name you gave them after the colon: `/Volumes/Media/Comics:/libraries/comics:ro` is `comics` in Tankobox. The files stay where they are, and `:ro` means that Tankobox can only read them.

To read on a phone or another computer, see [Use it from other devices](docs/user-guide.md#use-it-from-other-devices).

## Settings

Set these under `environment` in `compose.yml`, then run `docker compose up -d`.

| Setting | Default | What it does |
|---|---|---|
| `PUID`, `PGID` | `1000` | The user and group Tankobox runs as. |
| `TZ` | UTC | The container's time zone. The log is in UTC whatever it is. |
| `TANKOBOX_TRUSTED_PROXIES` | none | Addresses or networks of your reverse proxy, separated by commas. |
| `TANKOBOX_SCAN_INTERVAL_MINUTES` | `60` | How often every library is scanned. |
| `TANKOBOX_PORT` | `8080` | The port inside the container. Change the `ports` line to match. |
| `TANKOBOX_CONFIG_DIR` | `/config` | Where the data is kept. Leave it. |
| `TANKOBOX_LIBRARIES_DIR` | `/libraries` | The folder libraries are chosen from. Leave it. |
| `TANKOBOX_OUTPUT_DIR` | `/output` | For converted files. Not used yet. |
| `TANKOBOX_WEB_DIR` | set in the image | The built web app. Leave it. |

Everything Tankobox stores is in `/config`. Step 2 of [Install](#install) says where to keep it, and to back it up.

## Update

[Back up](docs/user-guide.md#back-up-and-restore), then change the version on the `image` line of `compose.yml` and run `docker compose up -d`. The [changelog](CHANGELOG.md) says what is new. An older version can't use a database that a newer one has upgraded, so [going back](docs/user-guide.md#update-and-go-back) needs the backup.

## Limits

This is a first version. What it does not do yet:

- **No editing or organizing.** It can't change details, rename, move, delete or repack files.
- **No cloud storage.** Comics must be in folders on the machine that runs Docker. A folder that a cloud service keeps a copy of may work, but this has not been tried. Start with one that is fully downloaded: reading a file that is only in the cloud may start downloading it.
- **No converting** to e-reader formats, **no Comic Vine** lookup, **no plugins**, **no smart lists** and **no duplicate finder**.
- **One account.** No extra users, and no password change in the app (there is [a command](docs/user-guide.md#forgot-the-password) for it).
- No phone or desktop app, no OPDS, no webtoon-style scrolling, no EPUB.
- English only.
- It has to be at the root of its address, such as `https://comics.example.com/`, not under a path such as `/comics/`.

It has been tested with made-up comics and a small real collection on one Mac. **It has not been tested on a Linux server or NAS, or with a real manga collection.** If you try one, please [say how it went](https://github.com/rgoshen/tankobox/issues).

## Roadmap

In the order planned. There are no dates, and plans can change. Each link lists the work in it.

| Stage | What it brings | Status |
|---|---|---|
| [First version](https://github.com/rgoshen/tankobox/issues/118) | Libraries, scanning, browsing and reading | 0.1.0 |
| [Real collections and devices](https://github.com/rgoshen/tankobox/issues/119) | Trials with real manga, phones, Linux servers and screen readers | Next |
| [Better browsing and reading](https://github.com/rgoshen/tankobox/issues/120) | Fixes for the covers, the list, search and the reader | Next |
| [More dependable libraries](https://github.com/rgoshen/tankobox/issues/121) | Perhaps more comic formats | Next |
| [Cloud storage](https://github.com/rgoshen/tankobox/issues/122) | Read comics kept in iCloud Drive and Google Drive | Planned |
| [Back up, edit and organize](https://github.com/rgoshen/tankobox/issues/123) | Backup in the app, editing details, and renaming, moving and repacking files, with undo | Planned |
| [Plugins, converting and Comic Vine](https://github.com/rgoshen/tankobox/issues/124) | A plugin system, conversion for e-readers, and details from Comic Vine | Planned |
| [Smart lists and duplicates](https://github.com/rgoshen/tankobox/issues/125) | Lists that fill themselves, and a duplicate finder | Planned |
| [AI assistance](https://github.com/rgoshen/tankobox/issues/126) | Optional help with cataloging and finding comics, off by default | Idea |
| [Ebook libraries](https://github.com/rgoshen/tankobox/issues/132) | Ebooks beside your comics and manga | Idea |

An idea is not designed yet and may not be built. To suggest something, [open an issue](https://github.com/rgoshen/tankobox/issues).

## Documentation

- [User guide](docs/user-guide.md): sharing folders, other devices, backups, updates and the password
- [Changelog](CHANGELOG.md): what changed in each version
- [Architecture](ARCHITECTURE.md): how it is built, and why, with its [decision records](docs/adr/)
- [Design](docs/superpowers/specs/2026-12-22-tankobox-design.md): what the finished app should do

It is built with Python and FastAPI, React and TypeScript, and SQLite.

## Contributing

Bug reports, ideas and pull requests are welcome. [CONTRIBUTING.md](CONTRIBUTING.md) says how to set up, test and send a change. The repository is public, so please leave out titles, paths and files from your own collection.

## Security

Please don't report a security problem in a public issue. [Report it privately](https://github.com/rgoshen/tankobox/security/advisories/new) instead. [SECURITY.md](SECURITY.md) says what to include.

## Licence

Tankobox is free software under the [GNU Affero General Public License, version 3](LICENSE) (`AGPL-3.0-only`). Copyright (C) 2026 Richard Goshen.

In short: you may use, study, change and share it, and charge for it. If you share it, changed or not, or let others use a changed version over a network, you must offer them its source under the same licence. It comes with no warranty. The licence is what counts, not this summary.

The image also holds other people's software, such as Python, `unar` and libjxl, each under its own licence. Most of it comes unchanged from Debian, which publishes [its source](https://sources.debian.org/). The web app's are listed at `/licenses/bundled.md` on your own Tankobox.
