# User guide

How to run Tankobox day to day. For what it is and how to install it, start with the [README](../README.md).

- [Share your folders](#share-your-folders)
- [Scanning](#scanning)
- [Remove a library](#remove-a-library)
- [Use it from other devices](#use-it-from-other-devices)
- [Forgot the password](#forgot-the-password)
- [Where the data is kept](#where-the-data-is-kept)
- [Back up and restore](#back-up-and-restore)
- [Update, and go back](#update-and-go-back)
- [Check where the image came from](#check-where-the-image-came-from)
- [Build the image yourself](#build-the-image-yourself)
- [How fast it is](#how-fast-it-is)

Run the commands in the folder that holds your `compose.yml`.

## Share your folders

The example mounts your folders **read-only** (`:ro`). This version never changes your comics, and `:ro` makes Docker enforce it. If you mount a folder writable, adding a library, pressing **Scan now** and changing a library's folder each create and remove a temporary `.tankobox-probe-*` file, to test whether it can be written.

**The whole libraries folder** can be one library. Choose a folder instead if you share several: a library of the whole folder can't tell when one of them has gone away, so its comics may show as missing until it is back. Their reading progress is kept.

**On a Mac,** Docker Desktop can share folders under `/Users`, `/Volumes`, `/private`, `/tmp` and `/var/folders` without being asked. For a folder anywhere else, add it in Docker Desktop under Settings, Resources, File sharing.

**On Linux,** the user in `PUID` and `PGID` must be able to read the files and open the folders. `ls -ln /path/to/your/comics` shows who owns them.

**Don't mount folders that overlap:** one inside another, or the same one twice. Inside the container they look like two separate folders, so Tankobox can't tell. It would list the same comics twice.

**If a library's folder moves**, the library goes offline until it is told where the folder is now. On the offline card, press **Has its folder moved?** — or, from **Edit**, **Change folder…** — and pick the new folder. Tankobox checks it quickly and tells you how many comics it found there, how many it could not (they keep their progress and show as missing), and how many files there are that are no known comic. The check looks for each comic at the same place and size it had, so renaming or rearranging files during the move shows them as not found. When some comics are not found — or none are — **Look inside the files** is offered: a slower check, run in the background, that opens only the files the quick check could not match and compares them by what is in them, so comics renamed during the move are found too. It can take a while, and you can close the window meanwhile: the result is kept with the library and is there the next time you open **Change folder…**. A comic that has never been read has nothing to compare by, so only the quick check can find it. If the numbers look right — or the deeper check found them all — press **Use this folder**: the library moves there and a scan follows, which follows comics that were renamed or moved, by what is in them. A folder where none of the comics are, also by their pages, is refused. Whether the folder was moved or copied, its comics can be read again from where they are, reading progress included. Putting the old folder back also brings the library back, everything as it was. **Don't remove the library to fix it:** that loses the reading progress.

**Symbolic links are skipped,** both links to files and links to folders, for safety. The app does not list them; the log (`docker compose logs tankobox`) says how many were skipped.

## Scanning

Tankobox scans every library when it starts and then every hour. It does not watch folders, so a new file appears after the next scan, or when you press **Scan now**.

If a drive or share is not there, the library is shown as offline and nothing is removed. If more than a fifth of a library (and at least 10 comics) disappears at once, it asks before marking them missing.

A folder of images counts as one comic when it holds at least three images, no comic files and no folders with images in them. Password-protected files can't be read. A 7z file is read only if it uses the usual compression methods (LZMA, LZMA2, BZip2 or none).

## Remove a library

Removing a library forgets it, along with the reading progress of its comics. Your files are not deleted. Adding the folder again starts from nothing.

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

## Where the data is kept

Everything is in `/config`: the database with your account, libraries and reading progress, and the covers. In the example it is the `config` folder next to `compose.yml`.

A cover that no comic uses any more is removed after the next scan, or when its library is removed. A comic that is missing keeps its cover. Up to 2 GB of pages are kept too, to open them faster.

**Keep `/config` on a disk inside the machine, not on a network share.** The database relies on file locking, which network shares often get wrong, and the database can be damaged.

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

**If Tankobox can't write to a folder in `config`,** the log says so at each start: how many such folders there are, one of them by name, and what puts it right. Where they belong to another user, that is `chown`: it can happen if you start Tankobox with `--user` (`user:` in `compose.yml`), when it can't give files back, or where the container may not change owners. Where their permissions forbid writing, after a restore say, it is `chmod`, as Tankobox does not change permissions. Where both are wrong, the log gives both commands.

**Don't make `config/cache` or `config/cache/pages` a link.** Tankobox does not use a linked page cache, so that clearing it out can't delete anything outside `config`: pages are still served, but open more slowly, and the log says so. To keep the cache on another disk, mount an empty folder of its own at `/config/cache` instead.

A `config/thumbnails` that is a link works, but Tankobox never removes anything there, so half-written and unused covers stay, and the log says that it is a link.

## Update, and go back

The foot of the home page shows the version you are running. The [changelog](../CHANGELOG.md) says what changed in each version.

[Back up](#back-up-and-restore) first. A new version may upgrade the database when it starts, and an older version can't use it afterwards.

Then change the version at the end of the `image` line in `compose.yml`, for example from `:0.1.0` to `:0.2.0`, and run:

```bash
docker compose up -d
```

Docker downloads the new image and restarts Tankobox with it. If `compose.example.yml` changed in the new version, compare it with your `compose.yml`.

Each version has its own tag, which never changes. `:0.1` follows the fixes to 0.1, and `:latest` follows every release. With one of those, get the newest with `docker compose pull` before `docker compose up -d`. A full version number is the safer choice, as you decide when the database is upgraded.

If the new version is no good, go back with the backup you made just before. Put the old version back on the `image` line, then run:

```bash
docker compose down
mv config config.bad
tar -xzf tankobox-backup.tar.gz
docker compose up -d
```

What you did since the backup is lost.

## Check where the image came from

Each release is built from its tag by GitHub Actions, tested, and signed there. With the [GitHub CLI](https://cli.github.com/), signed in to a GitHub account, you can check that an image is one of them:

```bash
gh attestation verify oci://ghcr.io/rgoshen/tankobox:0.1.0 --repo rgoshen/tankobox
```

## Build the image yourself

You need Git, and a few minutes for the first build.

```bash
git clone https://github.com/rgoshen/tankobox.git
cd tankobox
docker build -t tankobox:local .
```

Then put `image: tankobox:local` in your `compose.yml` in place of the published image, and run `docker compose up -d`. To update, [back up](#back-up-and-restore), run `git pull`, build again, and run `docker compose up -d`.

## How fast it is

With 20,000 one-page comics made for testing, the covers on screen appeared in about a quarter of a second and a preloaded page turn took under 50 ms. The first scan took about half a minute.

That was on one fast Mac, with the browser on the same machine and tiny comics. Expect much longer scans with real comics, a slower server or a network drive. **It has not been tested on a Linux server or NAS, or with a real manga collection.**
