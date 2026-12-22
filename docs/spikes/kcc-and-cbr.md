# Spike: KCC and reading CBR files

## Result

| Question | Answer |
|---|---|
| Is `unar` usable for Task 7? | **Yes.** It read every page of 6 real CBRs with matching checksums on both processor types. No replacement is needed. |
| Is KCC v13.0.4 usable in the image? | **Yes, with work.** It made valid CBZ, EPUB, KEPUB and PDF files on both types, but only after adding a missing package. It cannot open CBR files with just `unar` and `7zip`. |

Both types means `linux/arm64` and `linux/amd64`. The Mac is arm64, so **every amd64 result here ran under emulation**. It shows the software works, not how fast a real Intel or AMD machine is, and it was not tried on real amd64 hardware.

## What to decide or change before Part B

1. **A partly copied CBR usually looks like a complete, shorter comic** (Task 7; Review Focus 2, pinned in Task 11). A real CBR cut at 10%, 50% or 90% opened with no error, even with `errors="strict"`, listing 4, 16 and 31 of 38 entries. The fingerprint comes from the index, so a scan would record a shorter comic for almost any partial copy. Recommendation: use the rule in [Detecting a cut CBR](#detecting-a-cut-cbr).
2. **Task 7's RAR test files can only partly be made as planned.** Small *stored* (uncompressed) RAR4 and RAR5 files of image pages can be written in plain Python; `rarfile`, `unar` and the stream method below read them. `rarfile` reads stored entries itself, so they do not test `unar` through it. Compressed and solid files need the proprietary `rar` program, and writing Blake2 files was not tried. The public test archives in `rarfile` hold text, not image pages with a matching CBZ, so Task 7's tests as written cannot use them. Options:
   - (a) generate stored files only: no new tools, but compressed, solid and Blake2 reading goes untested;
   - (b) also have Rick create compressed, solid and Blake2 files from test images once, with a licensed or trial `rar`: covers the plan's tests;
   - (c) add tests that only compare bytes and checksums, using the public archives (ISC licence): covers `unar`, but changes the planned tests.

   **Recommendation: (a) and (b).** If Rick prefers not to do (b), (a) and (c).
3. **Task 12 needs a way to unpack once.** `ComicReader` only has `read_page`. A full `unar` unpack to a folder writes the archive's own file names, which Task 7 forbids. `unar -q -o - -- file.cbr` instead streams every file's bytes, in archive order, to standard output; split them using the sizes in the index. This matched on all 6 real CBRs and 8 test archives (including solid ones) by CRC, and on the Blake2 archive by its BLAKE2sp hashes. Recommendation: add a "read all pages" method to `ComicReader` for every format, since CB7 files can be solid too (CB7 was not tested); for RAR, build it on this stream.

## Setup

- Image: `python:3.14-slim-trixie` (Python 3.14.11), `unar` 1.10.8, Debian `7zip` 25.01, KCC v13.0.4 (commit `42119da`) in its own environment. `rarfile` 4.5 and Pillow 13.0.0 ran the reading tests from a separate environment.
- Mac with M5 Max; Docker 29.10.2 with 18 processors and 15.6 GiB of memory. All times are **single runs**.
- Samples: 6 real CBRs (RAR4, 34-37 pages, 48-68 MiB, all JPEG pages) and 1 of 6 real CBZs for conversion, copied into a Docker volume under neutral names. The sample CBRs came from a separate folder; the iCloud library in the [cloud reading spike](cloud-reading.md) had none by extension.
- RAR5, solid, Blake2, encrypted and truncated cases used the public test archives in the `rarfile` 4.5 source package. They hold small text files, not images.
- `rarfile` was limited to `unar`; `unrar`, `bsdtar` and `7zz` were absent, and a recorder confirmed that `unar` was the only program it started.
- Code: `spikes/kcc-and-cbr/` on branch `spike/kcc-and-cbr`.

## Reading CBR files

**Terms:** *solid* means files are compressed as one stream, so reaching one file means unpacking those before it. A *CRC* is a checksum stored for each file. *Blake2* is a different checksum some RAR5 files use instead.

None of the 6 real CBRs is solid. (`lsar` prints "solid stream" fields for every entry, which looks like it, but each entry starts its own stream and no solid flag is set.)

### Real CBRs, range over the 6 files

| | arm64 | amd64 (emulated) |
|---|---|---|
| Pages that open, match their CRC and decode in Pillow | all 218 | all 218 |
| Open the archive and list pages | under 1 ms | under 2 ms |
| Fingerprint from the index, no unpacking | under 1 ms | under 2 ms |
| First page | 0.02-0.03 s | 0.18-0.19 s |
| All pages, one at a time (one `unar` run each) | 1.13-1.39 s | 6.33-7.04 s |
| Unpack everything once, to a folder | 0.51-0.72 s | 0.71-0.93 s |
| Unpack everything once, as a stream | 0.54-0.76 s | 0.74-0.98 s |

- Unpacking once is about 2 times faster than page by page on arm64 and 7.6-9.6 times faster under emulation. **Task 12's approach is right.**
- For solid archives `rarfile` gives `unar` the whole archive for every page, so page-by-page time should grow with the square of the page count. This comes from reading its code; no large solid comic was available to time.
- Every index held a CRC for every page. A fingerprint built from it equalled the fingerprint of a CBZ made from the same pages.
- **The archive's own file order was not page order in any of the 6.** Task 7's natural sort is required.

### Test archives

Results were the same on both types. 36 of 42 readable archives passed every check, including compressed RAR5, solid RAR4 and RAR5, and Blake2. The other 6:

| Archives | What happened |
|---|---|
| 2 very old (RAR 1.5 comments) | `rarfile` raised `BadRarFile` |
| 2 RAR5 with repeated files stored as references | Bytes read correctly, but the index gives a CRC of 0 for the repeats |
| 1 with a malicious symlink | `unar` reported failure on full unpack (the archive is a security test) |
| 1 self-extracting | `unar` did not recognise it on full unpack; `rarfile` read it |

For the RAR5 references, Task 7 should compute the CRC from the bytes; "no CRC" is not the only case. The stream leaves reference entries out (2,048 bytes sent of 18,432 listed in one archive), so splitting it must skip them and reuse the target's bytes.

### Encrypted and truncated

Nothing hung (60 s limit).

| Case | Behaviour |
|---|---|
| File contents encrypted | Lists entries; reading raises `PasswordRequired` |
| Contents and file list encrypted | No error, **lists 0 entries**; `needs_password()` is true |
| Cut in the middle of a file, RAR4 | The real CBR copy opened with no error, even with `errors="strict"`; only reading the cut file raised `BadRarFile` |
| Cut between entries, RAR4 | **No error at all**, in either mode |
| Cut copies of the RAR5 test archives | `errors="strict"` raised `BadRarFile` on opening, including at an entry boundary |

After opening, Task 7 should call `needs_password()` first, before any other check (a fingerprint would otherwise succeed for an encrypted comic). With the default `errors="stop"`, some cuts just return a shorter list.

### Detecting a cut CBR

Requiring RAR's end-of-archive marker on every file would reject good old comics: RAR 2.x does not write it, and 3 test archives lack it. Rule: open with `errors="strict"` (if that raises, the file is unreadable), call `needs_password()` first (if true, it is unreadable as encrypted), then treat it as unreadable if any of these is true:

1. it has no entries;
2. any block's data runs past the end of the file;
3. any entry needs RAR 2.9 or later (`extract_version >= 29`, true of all 6 real CBRs) **and** there is no end marker.

Check 1 was added in review: a RAR4 file cut before its first entry (run with 7 and 20 bytes left) lists 0 entries and passes the other checks. None of the 41 public test archives that open has no entries without needing a password. The table below was measured without check 1.

| Tested on | Result |
|---|---|
| 6 intact real CBRs and 42 intact test archives (RAR 1.5 to RAR5) | 0 rejected |
| 2 real CBRs, 58 cuts each (in files, in headers, between all entries) | 0 missed. `strict` alone missed 48 of each 58 |
| 4 RAR5 test archives, 44 cuts | 0 missed |
| 7 other RAR4 and older test archives | 1 between-entry cut missed in each of 2 (entries marked RAR 2.0 and 1.5) |

**Still not caught:** a cut between entries when every entry left says less than 2.9. That means RAR 1.5 and 2.x, but also some uncompressed entries from newer tools (two test archives say 2.0 yet have the marker). Damage inside a file's data is found only on reading. A copy pre-allocated at full size was not tried. The rule also rejects a copy missing only the 7-byte marker, though its pages are complete.

`rarfile` has no dedicated accessor for the marker, but no parsing is needed: `RarFile(info_callback=...)` passes every header to a callback, including the end marker (`h.type == rarfile.RAR_BLOCK_ENDARC`), for RAR4 and RAR5. That constant and the `data_offset`, `add_size` and `volume_file` fields used for check 2 are undocumented, so pin `rarfile` and test them.

### Other programs tried

| Program | Real CBRs | Test archives (9) | Note |
|---|---|---|---|
| `unar` | 6 of 6 | 9 of 9 | |
| Debian `7zip` (`7z`) | 0 of 6 | 2 of 9 | Debian removes the RAR code; only uncompressed files come out |
| `bsdtar` (libarchive) | 6 of 6 | 7 of 9 | Failed on both solid RAR4 archives; BSD licence; adds 2 MB |

If `unar` had to be replaced, `bsdtar` handles these common files but not solid RAR4.

## KCC

### What it took to run

- `requirements-docker.txt` does not list **PySide6**, which KCC imports at start, so `kcc-c2e` failed with `ModuleNotFoundError`. Adding `PySide6-Essentials` 6.12.1 fixed it.
- The same file leaves out `numpy` and PyMuPDF, which KCC's own Dockerfile adds separately. The spike used numpy 2.3.4 and `pymupdf-lite` 2.3 (the package KCC's `setup.py` names for Python 3.12 and later). KCC's Dockerfile instead builds full PyMuPDF 1.26.6, so `requirements-docker.txt` installs neither.
- **No compiler was needed**: every Python package installed from a ready-built file on both types.
- On Linux, KCC unpacks with `7z` and `bsdtar` (or `unrar`), **never `unar`**. Converting a real CBR failed with "Extraction failed" on both types. With `bsdtar` added, it worked.

### Conversions

Run as a non-root user with no network. Options: `-c 2 -r 0 -b 0`. Profile `KPW5` (Kindle Paperwhite 5), except KEPUB, which needs a Kobo profile (`KoL`). Source CBZ: 24.7 MiB, 18 pages, one a two-page spread, so 19 output pages are expected.

| Input → output | arm64 | amd64 (emulated) | Output | Pages |
|---|---|---|---|---|
| CBZ → CBZ | 1.6 s | 3.3 s | 6.8 MiB | 19 |
| CBZ → EPUB | 1.4 s | 3.4 s | 7.0 MiB | 19 |
| CBZ → KEPUB | 1.6 s | 3.3 s | 7.3 MiB | 19 |
| CBZ → PDF | 1.5 s | 3.3 s | 6.8 MiB | 19 |
| CBR → CBZ, without `bsdtar` | fails | fails | none | |
| CBR → CBZ, with `bsdtar` (37 pages, 62.4 MiB) | 1.9 s | 4.2 s | 20.4 MiB | 38 |

"Valid" means: the file opens, has the expected page count and its images decode (PDF pages render). For EPUB and KEPUB also: `mimetype` first and uncompressed, the package file lists only files that exist, and the XML parses. EPUBCheck was not run and nothing was tried on an e-reader. The KEPUB output had no `koboSpan` markup: it is a fixed-layout EPUB named `.kepub.epub`. A read-only container with a temporary `/tmp` also converted to EPUB (arm64).

### Memory

KCC starts one worker per processor, so memory grows with the machine. CBZ → CBZ, arm64, peak for the whole container (includes file cache):

| Limit | Peak | Time |
|---|---|---|
| none (18 processors) | 2,519 MiB | 1.6 s |
| 4 processors | 741 MiB | 1.6 s |
| 2 (`PYTHON_CPU_COUNT=2`) | 477 MiB | 2.2 s |
| 1 processor | 545 MiB | 3.6 s |

Under emulation with no limit the peak was 2,820-2,987 MiB. The converter should set `PYTHON_CPU_COUNT` to a small number.

## Image size

Uncompressed layer sizes from `docker history`:

| Part | arm64 | amd64 |
|---|---|---|
| Python base image | 161 MB | 136 MB |
| `unar` and its libraries | 217 MB | 209 MB |
| `7zip` | 8 MB | 8 MB |
| KCC source and environment | 458 MB | 463 MB |
| of which PySide6 | 249 MB | 246 MB |
| `rarfile` and Pillow environment (test only) | 39 MB | 38 MB |
| **Total** | **883 MB** | **854 MB** |
| Compressed (download) | 282 MB | 288 MB |

`unar` costs far more than its own program because it brings GNUstep and ICU libraries. KCC more than doubles the image.

## Licences

Taken from the files installed in the image. This is a summary of facts, **not legal advice**.

| Part | Licence, as stated in the image | Project page says |
|---|---|---|
| `unar` | `/usr/share/doc/unar/copyright`: `License: LGPL-2.1+` for the main code; a few files BSD, ISC or similar | [XADMaster](https://github.com/MacPaw/XADMaster): "distributed under the LGPL 2.1 license" |
| `7zip` (Debian) | `/usr/share/doc/7zip/copyright`: `LGPL-2.1+`; "RAR code is under the non-free "unRAR license restriction"" and those files are excluded | [7-zip.org](https://www.7-zip.org/license.txt): LGPL, with the unRAR restriction "for some code" |
| `pymupdf-lite` | package metadata: "Dual Licensed - GNU AFFERO GPL 3.0 or Artifex Commercial License" | [PyMuPDF](https://pymupdf.readthedocs.io/en/latest/about.html): "open-source AGPL and commercial license agreements" |
| KCC | `LICENSE.txt`: "ISC LICENSE" | |
| PySide6-Essentials | package metadata: `LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only` | |

Consequences of publishing an image:

- An image **distributes** these programs, so their licence terms apply to whoever publishes it, including keeping the licence texts and offering source where required.
- `unar` and `7zip` are LGPL and are run as separate programs.
- **PyMuPDF's AGPL is the strictest item**, and arrives only with KCC. Whether running KCC as a separate program affects Tankobox's own code is a legal question this spike does not answer. The repository has no licence yet. Settle both before publishing an image with KCC (plan 4). The first version does not include KCC, and its PDF reader (`pypdfium2`) is a different library.

## For later tasks

**Task 7**

- Keep `unar`. Force it: `rarfile.tool_setup(unrar=False, unar=True, bsdtar=False, sevenzip=False, sevenzip2=False, force=True)`, so `rarfile` never picks another program.
- Open with `errors="strict"`; check `needs_password()` first; then apply the [cut-CBR rule](#detecting-a-cut-cbr); sort pages naturally; compute CRCs for RAR5 references.
- `7zip` is no use for RAR. CB7 files are read by `py7zr`, so nothing in the first version needs `7zip`.

**Task 12**

- Unpack once, through the "read all pages" method, which for RAR uses the stream method (point 3). Read the stream in pieces and enforce `Limits` on bytes received (the spike held it all in memory).
- Check the total length against the sizes of non-reference entries, then each file by CRC-32, or, where the index has no CRC (Blake2, Review Focus 4), by `rarfile.Blake2SP` against `blake2sp_hash` (also undocumented). If a check fails, read page by page.

**Task 17**

- No compiler or `7zip` is needed for the first version. Expect about 0.2 GB for `unar` on top of the base image.

**Plan 4 (converter)**

- Add `PySide6-Essentials`, `numpy` and PyMuPDF on top of `requirements-docker.txt`; pin them.
- KCC needs `7z`. For CBR either add `bsdtar` or, better, let Tankobox unpack with `unar` and hand KCC a CBZ: no second RAR reader and no solid RAR4 gap.
- Limit KCC's processor count.

## Limits of this test

- amd64 was emulated. Real-hardware speed and behaviour are unknown.
- One fast machine and single runs. A home server will be slower.
- The real files are all RAR4, not solid, and JPEG. RAR5, solid and Blake2 were tested only with tiny non-image files; no RAR5 comic was made or timed.
- Files were in a Docker volume, not on a network share or cloud drive.
- Only one CBZ and one CBR were converted. Output quality was not judged.
- Multi-volume RARs were not properly tested.
