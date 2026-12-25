# Tankobox

One box for your manga and your comics. Tankobox is a web app you run on your own computer or home server. It lists the comics and manga in your folders, and you browse, search and read them in a browser. It runs in Docker.

> **Status:** the first usable version. It scans, browses, searches and reads. It never changes your files. See [what it can't do yet](#what-it-cant-do-yet).

![A wall of comic covers, with a search box and choices for view, order and filter](docs/screenshots/library-grid-light.png)

## Why "Tankobox"?

The name joins two words for how each half of a collection is kept:

- **Tankōbon** (単行本): the Japanese term for a collected manga volume, such as *One Piece* vol. 3.
- **Longbox**: the long cardboard box American comic collectors store their issues in.

Put together, it means one box for both. It fits because Tankobox is mainly about storing and organizing a collection, with reading as one part of it.

## What it does

- Reads CBZ and ZIP, CBR and RAR, CB7 and 7Z, PDF, and folders of images.
- Keeps comics and manga in separate libraries. Manga opens right to left.
- Takes details from `ComicInfo.xml` files, and from file names where there are none.
- Shows covers, series, or a list with column headers that sort it, by one column or several, with search and filters.
- Marks each cover as unread, part read (with a ring that fills) or read (with how many times).
- Remembers where you stopped in each comic, and keeps the date of each time you finished it. Turning a page of a finished comic puts it back in progress.
- Works on a phone and with a keyboard, in a light or dark theme that follows your system.
- Notices a file that was moved or renamed within a library, and keeps its reading progress. A comic moved to another library starts unread there.

| A comic's page | Reading manga right to left |
|---|---|
| ![A comic's cover beside its series, issue, writer and other details, with a button to continue reading](docs/screenshots/comic-page.png) | ![Two manga pages side by side in the reader, with the controls at the bottom reversed](docs/screenshots/reader-right-to-left.png) |

<img src="docs/screenshots/reader-phone.png" width="260" alt="One comic page on a phone, with buttons for the previous and next page">

The comics in these pictures are made up.

## What it can't do yet

- **No ready-made image.** You build it on your own machine, as described below.
- **No cloud storage.** Comics must be in folders on the machine that runs Docker. A folder that a cloud service keeps a copy of may work, but this has not been tried. Start with one that is fully downloaded: reading a file that is only in the cloud may start downloading it.
- **No editing or organizing.** It can't change details, rename, move, delete or repack files.
- **No converting** to e-reader formats, **no Comic Vine** lookup, **no plugins**.
- **No smart lists**, and **no duplicate finder**.
- **One account.** No extra users, and no password change in the app (there is a command for it).
- **No built-in backup.** See [backing up](#back-up-and-restore).
- No phone or desktop app, no OPDS, no webtoon-style scrolling, no EPUB.
- English only.
- It has to be at the root of its address, such as `https://comics.example.com/`, not under a path such as `/comics/`.

## What you need

- Docker with Docker Compose: Docker Desktop on a Mac, or Docker Engine on Linux.
- A 64-bit Intel, AMD or ARM processor.
- Memory: it used about 205 MB when idle and up to about 1.8 GB while scanning very large pages. The example file allows 3 GB.
- Disk space: the image is about 660 MB. Covers are kept in `config`. One that no comic uses any more is removed after the next scan, or when its library is removed; a comic that is missing keeps its cover. Up to 2 GB of pages are also kept there, to open them faster.

## Install

Until the first release is on `main`, the code is on the `develop` branch.

```bash
git clone --branch develop https://github.com/rgoshen/tankobox.git
cd tankobox
cp compose.example.yml compose.yml
```

Open `compose.yml` and change two things:

1. **Your folders.** Replace `./comics` and `./manga` with where your files are, keeping the part after the colon. For example `/Volumes/Media/Comics:/libraries/comics:ro`. Delete the line for a folder you don't have.
2. **`PUID` and `PGID`.** Tankobox runs as this user and group. Run `id -u` and `id -g` in a terminal and use those numbers. `0` (root) is refused.

Then build and start it. The first build takes a few minutes.

```bash
docker compose up -d --build
```

Open <http://localhost:8080> on the same machine. It asks for a setup code, so that nobody else on your network can claim a new install. The code is in the log:

```bash
docker compose logs tankobox
```

Look for `Setup code:`. Each restart before you have made the account prints a new code, so use the last one. Choose a username and a password of at least 12 characters. Then add a library: pick the folder, and say whether it holds comics or manga.

## Sharing your folders

The example mounts your folders **read-only** (`:ro`). This version never changes your comics, and `:ro` makes Docker enforce it. If you mount a folder writable, adding a library and pressing **Scan now** each create and remove a temporary `.tankobox-probe-*` file, to test whether it can be written.

**The whole libraries folder** can be one library. Choose a folder instead if you share several: a library of the whole folder can't tell when one of them has gone away, so its comics may show as missing until it is back. Their reading progress is kept.

**On a Mac,** Docker Desktop can share folders under `/Users`, `/Volumes`, `/private`, `/tmp` and `/var/folders` without being asked. For a folder anywhere else, add it in Docker Desktop under Settings, Resources, File sharing.

**On Linux,** the user in `PUID` and `PGID` must be able to read the files and open the folders. `ls -ln /path/to/your/comics` shows who owns them.

**Don't mount folders that overlap:** one inside another, or the same one twice. Inside the container they look like two separate folders, so Tankobox can't tell. It would list the same comics twice.

**Keep a library folder's name.** A library of a folder under `/libraries` is tied to that folder's name: the folder's own name, or the part after the colon in `compose.yml`. Change it and the library goes offline. Put the old name back and everything returns, reading progress included. **Don't remove the library to fix it:** that loses the reading progress.

**Symbolic links are skipped,** both links to files and links to folders, for safety. The app does not list them; the log (`docker compose logs tankobox`) says how many were skipped.

## Where Tankobox keeps its data

Everything is in `/config`: the database with your account, libraries and reading progress, and the covers. In the example it is the `config` folder next to `compose.yml`.

**Keep `/config` on a disk inside the machine, not on a network share.** The database relies on file locking, which network shares often get wrong, and the database can be damaged.

## Removing a library

Removing a library forgets it, along with the reading progress of its comics. Your files are not deleted. Adding the folder again starts from nothing.

## Scanning

Tankobox scans every library when it starts and then every hour. It does not watch folders, so a new file appears after the next scan, or when you press **Scan now**.

If a drive or share is not there, the library is shown as offline and nothing is removed. If more than a fifth of a library (and at least 10 comics) disappears at once, it asks before marking them missing.

A folder of images counts as one comic when it holds at least three images, no comic files and no folders with images in them. Password-protected files can't be read. A 7z file is read only if it uses the usual compression methods (LZMA, LZMA2, BZip2 or none).

## Use it from other devices

The example only lets the machine itself connect. For other devices, put a reverse proxy with HTTPS in front. Without HTTPS, anyone on the network can read your password as it is sent.

For example, with [Caddy](https://caddyserver.com/) on the same machine and a name that points to it, the `Caddyfile` is:

```text
comics.example.com {
	reverse_proxy 127.0.0.1:8080
}
```

Caddy gets a certificate by itself only for a public name: one whose DNS points to your home, with ports 80 and 443 open to the internet and sent on to Caddy.

For a name that works only at home, such as one ending in `.home.arpa`, tell Caddy to sign the certificate itself:

```text
comics.home.arpa {
	tls internal
	reverse_proxy 127.0.0.1:8080
}
```

Each device then has to be told to trust Caddy's root certificate, or its browser warns you. [Caddy's notes on local HTTPS](https://caddyserver.com/docs/automatic-https#local-https) say where it is. This has not been tried here.

A different proxy must pass on the `Host` header and set `X-Forwarded-For` and `X-Forwarded-Proto`.

Then tell Tankobox to believe the proxy. This matters: without it, every attempt to sign in counts as coming from the proxy, so after five wrong passwords **nobody** can sign in for 15 minutes. The session cookie is also not marked as for HTTPS only.

1. Sign in once through the proxy.
2. Find the address Tankobox saw it come from:

   ```bash
   docker compose logs tankobox | grep "forwarded headers"
   ```

3. Put that address in `compose.yml`, in place of the commented-out line, for example `TANKOBOX_TRUSTED_PROXIES: "172.18.0.1"`.
4. Run `docker compose up -d`.

Trust only your proxy's address. Anything you trust can claim to be any visitor.

## Forgot the password

This sets a new one and signs out every browser:

```bash
docker compose exec tankobox tankobox reset-password
```

The sign-in page shows the same as `docker exec -it tankobox tankobox reset-password`, which works from any folder. It uses the name `compose.example.yml` gives the container: if yours is named differently, or your `compose.yml` is from before it was named, use its name or the command above. `docker ps` lists the names.

If you have already tried several wrong passwords, even the new one is refused for a while. Wait 15 minutes, or run `docker compose restart`.

## Update

The foot of the home page shows the version you are running. [CHANGELOG.md](CHANGELOG.md) says what changed in each version.

[Back up](#back-up-and-restore) first. A new version may upgrade the database when it starts, and an older version can't use it afterwards. Also write down exactly what you have, which this prints:

```bash
git rev-parse HEAD
```

Then update:

```bash
git pull
docker compose up -d --build
```

If `compose.example.yml` changed, compare it with your `compose.yml`.

If the new version is no good, go back with the backup you made just before. Put what `git rev-parse HEAD` printed in place of `COMMIT`:

```bash
docker compose down
mv config config.bad
tar -xzf tankobox-backup.tar.gz
git checkout COMMIT
docker compose up -d --build
```

What you did since the backup is lost. Before you next update, run `git switch develop`.

## Back up and restore

Stop Tankobox, so that the database is not being written, and copy `config`. The page cache is left out, as it is made again when needed.

```bash
docker compose stop
tar -czf tankobox-backup.tar.gz --exclude=config/cache config
docker compose start
```

To restore:

```bash
docker compose down
mv config config.old
tar -xzf tankobox-backup.tar.gz
docker compose up -d
```

If `PUID` is not your own user, you may need `sudo` for `tar`. Your comics are not in this backup.

**If you copy single files into `config` as another user,** with `sudo cp` say, give them back with `sudo chown -R 1000:1000 config`, using your own `PUID` and `PGID`. At each start Tankobox gives back any file or folder in `config` that has the wrong owner, except inside `thumbnails` and `cache`: it goes through those two only when the folder itself, or a folder that files are made in, has the wrong owner. It does not check every cover and cached page, to keep starting quick on slow disks.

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

## How fast it is

With 20,000 one-page comics made for testing, the covers on screen appeared in about a quarter of a second and a preloaded page turn took under 50 ms. The first scan took about half a minute.

That was on one fast Mac, with the browser on the same machine and tiny comics. Expect much longer scans with real comics, a slower server or a network drive. **It has not been tested on a Linux server or NAS, or with a real manga collection.**

## Run the tests

See [CONTRIBUTING.md](CONTRIBUTING.md).

## Licence

No licence has been chosen yet, so no rights to copy or reuse the code are granted.

## More

- [How it is built](ARCHITECTURE.md)
- [Design](docs/superpowers/specs/2026-12-22-tankobox-design.md)
- [First build plan](docs/superpowers/plans/2026-12-22-libraries-and-reader.md)
