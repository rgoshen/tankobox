# Spike: reading iCloud Drive through rclone

## Result

| Question | Answer |
|---|---|
| Are range requests honoured? | **Yes.** All 218 range requests were answered `206` with a matching `Content-Range` and length, and every `ComicInfo.xml` and cover read passed its ZIP CRC check. |
| First scan of the whole library? | **Estimate: about 3 to 4 hours and 7-11 GiB of download** with 4 files at a time (11.5 to 15 hours one at a time). The higher time applies if checking each file's format costs one more request, which the spike did not do ([see below](#first-scan-estimate)). The library is 344 GiB. |
| Does the sign-in survive a container restart? | **Yes**, for one restart, minutes apart: listing and downloading worked with no new sign-in. The 30-day limit could not be tested. |
| Can both sign-ins be done in the browser? | **Unconfirmed for both.** iCloud: rclone's question-by-question flow works over its API as far as a refused password; the two-factor step was read in its source, not run. Google Drive: rclone's own redirect does not work when the browser is on another machine, and the two ways round it below are untested. No Google sign-in was tried. |

The plan's approach holds. Plan 2 does not need the synced-folder fallback on this evidence.

## What was run

- rclone 1.76.1 (`rcd --rc-serve`, password generated at run time, no published port) and Python 3.14.11, both `linux/arm64` under Docker 29.10.2 on one Mac, on one day.
- `rcd` ran with `--checkers 4`, `--transfers 4` and `--low-level-retries 3`. Listing times depend on the first; other values were not tested.
- A read-only client: only listing calls, statistics and HTTP GET/HEAD could be sent. `zipfile` read through a small seekable file object that turns reads into `Range` requests and caches blocks.
- The throwaway code is on `spike/cloud-reading` in `spikes/cloud-reading/`. It was first checked against made-up CBZs in a local folder.

## The library

| | |
|---|---|
| Files | 6,401 (the plan expected about 6,400) |
| CBZ | 6,357, 343.98 GiB, mean 55 MiB |
| Other files | 44 `.ico`, 6 MiB |
| CBR, CB7, PDF (by extension) | none |
| Folders | 801; 784 hold files, median 1 file, largest 823 |
| Zero-size or unknown-size files, dot files, `.icloud` placeholders | none |

## Listing

| Run | Recursive listing of 801 folders | rclone received |
|---|---|---|
| First | 264 s | 1.7 MiB |
| Second, straight after | 250 s | 1.7 MiB |
| After a container restart | 240 s | 1.7 MiB |

- There is no useful warm listing: repeating it costs the same.
- Every file came back with a size, a modified time (whole seconds) and an ID. All 6,401 IDs were unique.
- **No file had a hash.** rclone's source says iCloud exposes none.
- Across all three listings no path, size, modified time or ID changed. Renaming and moving were not tested, so it is unknown whether the ID follows a moved file. See the note on moves below.
- 3 paths had non-ASCII characters. All names came back in NFC form. No two paths differed only in case.

## Reading 50 comics

50 CBZs picked at random (fixed seed) from 32 folders. For each: the ZIP index, `ComicInfo.xml` and the first page in natural order, with 64 KiB blocks. All 50 succeeded, all 50 had `ComicInfo.xml`, no back-off was needed.

For Task 2: because all 50 had `ComicInfo.xml`, its matching test must hide the embedded metadata from the matcher. Whether these files hold Comic Vine IDs was not checked.

| Per comic | Median | Mean | 90th percentile | Largest |
|---|---|---|---|---|
| File size | 41 MiB | 73 MiB | 168 MiB | 761 MiB |
| Downloaded | 1.07 MiB | 1.32 MiB | 1.95 MiB | 7.98 MiB |
| Range requests | 3 | 3.1 | 3 | 4 |

The sample read 1.8% of the bytes of the files it opened. Nearly all of that is the cover itself.

| How | Files | Per file | Run time |
|---|---|---|---|
| One at a time | 25 | 6.5 s (4.2-10.1) | 162 s = 6.49 s per file |
| 4 in parallel | 25 | 6.3 s (3.1-10.1) | 42 s = **1.68 s per file** |

- Four at a time was 3.9 times faster, with no slower individual reads. The two halves are different files, and each was run once.
- The bytes rclone received from outside were 7-8% more than it handed to the client (this includes encryption overhead and its own lookups). rclone's `core/stats` counter matched the client's count, so it does not show that overhead.
- **Each request is slow, about 2 s.** rclone's source shows why (read, not observed): for every GET it lists the file's parent folder again, asks Apple for a download address, then fetches the bytes. Comics in large folders were slower. Mean seconds, with the number of comics:

| Files in the folder | 1-30 | 31-200 | over 200 |
|---|---|---|---|
| One at a time | 6.2 (7) | 5.9 (11) | 7.8 (7) |
| 4 in parallel | 5.4 (7) | 5.7 (7) | 7.4 (11) |

### Block size

Six comics, one run per block size, one at a time, smallest block first. They are cbz-01 to cbz-06 of the main sample, which read them again a few minutes later.

| Block | Downloaded | Requests | Run time |
|---|---|---|---|
| **64 KiB** | **12.3 MiB** | 18 | 38.6 s |
| 256 KiB | 13.6 MiB | 18 | 39.3 s |
| 1 MiB | 18.9 MiB | 15 | 40.0 s |
| 4 MiB | 38.9 MiB | 13 | 45.6 s |

**64 KiB is best here.** Bigger blocks saved few requests and cost more bytes. `zipfile` asks for a whole page in one read, so small blocks do not mean many requests.

## One whole comic

One median-size CBZ, 32.1 MiB, every CRC correct. **One run:**

- 15.1 s in all (2.1 MiB/s).
- 14.0 s of that passed before the first response. It was the first request after a restart, so it probably includes signing in again and finding the folder (inferred).
- The transfer itself took 1.1 s, about 29 MiB/s.

## First-scan estimate

| Step | Arithmetic | Time | Download |
|---|---|---|---|
| Listing | measured at `--checkers 4`, 240-264 s | 4-4.5 min | 1.7 MiB |
| Index, `ComicInfo.xml`, cover: download | 6,357 x 1.32 MiB = 8,391 MiB | | **8.2 GiB** (6.5-10.6) |
| Same, on the wire | x 1.07-1.08 | | about 7-11 GiB |
| Same: time, 4 at a time | 6,357 x 1.68 s = 10,680 s | **3.0 h** (2.5-3.2) | |
| Same: time, one at a time | 6,357 x 6.49 s = 41,257 s | 11.5 h | |
| **With one more request per comic:** 4 at a time | 6,357 x 2.23 s (1.68 x 4.1/3.1) | **3.9 h** | up to 0.4 GiB more |
| Same, one at a time | 6,357 x 8.6 s | 15 h | |
| Whole-file downloads for other formats | no CBR, CB7 or PDF by extension | 0 | 0 |

**The extra request.** Plan Task 7 detects the format from the file's first bytes; the spike opened each file as a ZIP without doing that. A local test (made-up CBZ, same reader, 64 KiB blocks) agrees with how the reader works: reading the first bytes costs no extra request when the first block is needed anyway (for example the first page or `ComicInfo.xml` is stored there), and one extra request otherwise. Where the real files store their first page was not recorded. The two "one more request" rows are scaled from the measurements, not measured.

**Other formats.** "None" rests on file names. All 50 sampled `.cbz` files were ZIPs, which still allows up to about 6% of them to be something else (95% bound).

The ranges are 95% intervals for the mean, resampled from the 50 comics (times are divided by 4). Dividing by 4 assumes four busy workers throughout, so the time interval centres on 2.8 h; the measured run was a little less efficient, giving 3.0 h. The ranges cover sampling spread only, **not** throttling: the longest run here was a few minutes and 25 files, so how Apple treats three hours of requests is unknown.

## Signing in from a web page

Made-up details only, in a separate throwaway rclone with an empty, in-memory config.

### iCloud

- **Run:** `config/create` with `nonInteractive` and `all` asks `service` (default `drive`), `apple_id`, then `password` (marked as a password). Each reply carries a `State` to send back with the answer, using `continue`.
- **Run:** with all three supplied and `obscure`, one attempt contacted Apple and returned **HTTP 500**, `authSRPComplete: sign in failed: incorrect username or password`. A sign-in failure is an HTTP error, not the `Error` field of a question.
- **Run:** the failed attempt **left a remote behind** in the config. Tankobox must delete it.
- **Read in rclone's v1.76.1 source, not run** (needs a real password): the next question is `config_2fa` (`State` `2fa_do`), answered with the code or `sms`. SMS may ask `config_2fa_phone` (pick a number), then `config_2fa_sms`. The half-finished session is kept in the config file, so the steps can be separate web requests.

### Google Drive

- **Run:** the first question is `config_is_local`.
  - `false` asks for `config_token`, which must come from `rclone authorize` on a computer that has rclone. That breaks "no terminal".
  - `true` waits on `127.0.0.1:53682` inside the container and sends the browser to Google with `redirect_uri=http://127.0.0.1:53682/`.
- **Run:** another container on the same network could not connect to port 53682. Publishing the port would not be expected to help, since it listens on loopback only (inferred).
- **Run:** one request to that port without a code ended the whole attempt.
- **Read, Google's docs:** loopback redirects are supported for "Desktop app" clients; the copy-a-code ("out of band") method is no longer supported. "Web application" clients need HTTPS, except for `localhost` addresses.
- **Read, Google's and rclone's docs:** while the user's Google project is in "Testing", sign-ins expire after 7 days, so the guide must have them publish it. rclone's shared client ID is being retired during 2026.

Options for plan 2 (none tested with a real Google account):

1. **Desktop client, paste the address back (suggested).** The browser fails to load `127.0.0.1:53682`; the user pastes that address into Tankobox, which shares the container with rclone and can call it for them. Works from any machine and matches spec 7.10.
2. **Web client, Tankobox's own redirect.** Smoother, but needs HTTPS or `localhost`, and Tankobox must exchange the code and hand rclone the token.

### Keeping sign-in details encrypted

- rclone's config file holds the Apple ID, the password (only obscured, which is reversible), the trust token and cookies (source).
- **Run:** setting `RCLONE_CONFIG_PASS` alone wrote a **new config in plain text**.
- **Run:** `rclone config encryption set --password-command ...` first gave an encrypted file, unreadable without the password. Spec 7.10 needs this step, and a test that the file starts `# Encrypted rclone configuration File`.

## What plan 2 and Tasks 7 and 10 should know

- **Task 10 can keep `Storage.source(disk_path)`.** A cloud source needs the file's size, and can get it from the first range read, from its own `walk()` or from the stored size. For the first: `Range: bytes=-65536` returned `206` with `Content-Range: bytes 38937300-39002835/39002836` (run against rclone 1.76.1 serving a local file, not iCloud).
- **Task 7 fits, with one adjustment for cloud files.** A seekable stream with a block cache is enough for `zipfile`; there is no `local_path`. Try the ZIP index first, but accept the file as a ZIP only if the lowest entry `header_offset` is 0; otherwise read the first bytes. The check is needed because Python's `zipfile` accepts data in front of a ZIP: a file starting with a RAR or PDF signature and ending in a ZIP opened as a ZIP (run on Python 3.14.11, lowest offset 507 and 509; a plain ZIP gave 0). That keeps the first scan near 3 hours instead of up to 4. Avoid anything that reads in many small separate passes.
- **Fingerprints come free for this library:** the ZIP index holds every page's size and CRC, so each CBZ can get its fingerprint at first scan. That also covers move detection for CBZ, given there are no checksums.
- **A moved or renamed file has a new path**, so it is read again (about 3 requests) before its fingerprint can match. Renaming an 800-comic folder means about 800 re-reads.
- **A CBR or PDF that was never downloaded has neither a fingerprint nor a checksum**, so design section 6's fallback for recognising its move does not work on iCloud. CB7 was not tested.
- **Unchanged files:** size plus modified time is available. Compare times to the second.
- **Scan 4 files at a time**, and show the library as soon as the listing is in (spec 7.10).
- **Hourly scans are a poor default for cloud libraries.** Each one lists all 801 folders: about 4 minutes of continuous requests at 4 folders at a time; other values were not tested. This needs a choice for plan 2.
- **Request names in NFC.** rclone's source converts the stored name to NFC but not the requested one, so a decomposed request would not match. Its matching also ignores case. Neither situation occurred here.
- **Opening a comic** should download the whole file to the cache, as spec 7.10 says, and allow for a long wait before the first byte.
- **rclone's error text can contain paths**, so map it to Tankobox's own messages and never log it raw.
- The 20 GB default cache holds about 5% of this library.

## Limits of this test

- One account, one library, one Mac, one network, one day. Each measurement was made once unless the table says otherwise.
- The 30-day sign-in expiry and what a scan sees when it happens are untested.
- No real throttling was seen, so back-off is untested. rclone's own retries are only visible in debug logs, which were kept off; "no 429 or 503" means none reached the client or the normal log.
- Not tested: a folder failing to list, renames and moves, names that are not NFC, other file formats, `amd64`, and whether Apple's Advanced Data Protection changes anything.
- The temporary Docker volume holding the sign-in is deleted after the spike.

## Sources

- rclone: [iCloud Drive](https://rclone.org/iclouddrive/), [remote control and `--rc-serve`](https://rclone.org/rc/), [`config create`](https://rclone.org/commands/rclone_config_create/), [Google Drive](https://rclone.org/drive/), [remote setup](https://rclone.org/remote_setup/)
- rclone v1.76.1 source: [`backend/iclouddrive`](https://github.com/rclone/rclone/tree/v1.76.1/backend/iclouddrive), [`lib/oauthutil`](https://github.com/rclone/rclone/blob/v1.76.1/lib/oauthutil/oauthutil.go), [`fs/rc/rcserver`](https://github.com/rclone/rclone/blob/v1.76.1/fs/rc/rcserver/rcserver.go), [`lib/http/serve`](https://github.com/rclone/rclone/blob/v1.76.1/lib/http/serve/serve.go)
- Google: [OAuth 2.0](https://developers.google.com/identity/protocols/oauth2), [desktop apps](https://developers.google.com/identity/protocols/oauth2/native-app), [web server apps](https://developers.google.com/identity/protocols/oauth2/web-server), [loopback migration](https://developers.google.com/identity/protocols/oauth2/resources/loopback-migration)
