# Spike: ComicTagger

## Result

| Question | Answer |
|---|---|
| Does it run without Qt? | **Yes**, 1.5.5 and 1.6 beta, on Python 3.14. But both declare `pyicu`, which has to be excluded or compiled. |
| Can it be stopped from using its built-in key? | **Only by overriding it.** As shipped, an empty or missing key silently becomes the built-in one. |
| Does it enforce 200 per hour and 10 per 10 seconds? | **1.6: yes, but per resource and only in memory. 1.5.5: no limit at all.** |
| Did it match real comics? | **12 of 12 correct**, 0 wrong, 0 unsure, from filenames. All 12 were easy cases from 4 series runs. |
| Which score is "clear"? | Proposed: cover distance **8 or less**, next candidate at least 8 worse, and series, number and year agree. |
| Adapt it or write our own? | **Recommendation: write a small client** and take a few ideas from ComicTagger. |

## Before plan 5

1. **ComicTagger 1.6 depends on a GPL-3.0-only package** (`comicfn2dict`, its filename parser) and loads it as soon as it is imported. Whether that affects Tankobox is a legal question this spike does not answer. 1.5.5 does not use it.
2. **It can put the key in logs and errors.** 1.6 logs every request URL, key included, at DEBUG. A failed connection puts the key in the exception message (1.6) or an INFO log line (1.5.5). `urllib3` also logs the URL at DEBUG, for any client, so Tankobox must keep that logger above DEBUG.
3. **Spec section 10.4 needs "10 in 10 seconds" defined.** ComicTagger applies it to each resource separately, so 40 requests can leave in 10 seconds. Recommendation: apply it to all requests together.

## Setup

- ComicTagger **1.5.5** (latest stable) and **1.6.0b11.dev0** from PyPI, in separate environments, Python 3.14.11, macOS arm64. The b11.dev0 code equals the `1.6.0-beta.10` tag in all but one generated file.
- 12 comics (6 CBZ, 6 CBR), 4 series runs, comics libraries only. The plan asked for 30. No manga.
- Each comic was copied as a new CBZ holding its first 3 pages and no `ComicInfo.xml`. The matcher got series, number and year from Tankobox's `parse_filename`, and nothing else.
- A harness allowed requests only to Comic Vine's API and images, only with a personal key, spaced them 1.1 s apart, capped each resource at 150 per hour and cached answers. A test with the network blocked showed which key each version would send before any real request.
- **Real requests in total: 63 to the API** (`issues` 48, `search` 9, `volume` 6) **and 33 images.** No block, no rate-limit answer.
- Limits, blocks and key leaks were tested against a local fake server with a made-up key.

## Versions

| | 1.5.5 | 1.6 beta |
|---|---|---|
| Released | 2022-11-26 | beta.10 on GitHub 2025-12-07; PyPI has 1.6.0b9 (2025-12-01) and 1.6.0b11.dev0 (2025-12-07), no "b10" |
| Python declared / run in its CI | 3.9 or later / 3.9 | 3.10 or later / 3.10 and 3.13 |
| Licence | Apache-2.0 | Apache-2.0 |
| Packages installed without `gui` and `pyicu` | 19 | 26 |
| Installed size (MiB, of which Pillow 12) | 44 (country data 21) | 45 (language data 22) |
| Copyleft dependencies | `pycountry` (LGPL-2.1) | `comicfn2dict` (GPL-3.0-only), `chardet`, `isocodes` (LGPL) |
| Known vulnerabilities (`pip-audit`) | Pillow 13.0.0, CVE-2026-137940 | the same |

The last commit on `develop` was 2026-09-06, 58 commits after beta.10. The repository was not archived. The one vulnerability is the advisory Tankobox's own audit already ignores (GHSA-rr9w-vmjp-9cg9). `pyicu` was not audited.

**Qt and ICU.** Nothing needed Qt: its imports are optional. A plain install failed, on macOS and in `python:3.14-slim-trixie`, because `pyicu` 2.17 is published as source only and needs ICU. Both versions treat ICU as optional in the code, so excluding it works (`uv pip install --override` with `pyicu ; sys_platform == 'never'`, or `pip --no-deps` with the other packages listed). The 1.6 beta then imported in the Linux image; matching ran on macOS only. Building `pyicu` in the image was not tried.

**Interfaces.** They are not compatible, so code written for one must be rewritten for the other.

| | 1.5.5 | 1.6 beta |
|---|---|---|
| Talker | `comictaggerlib.comicvinetalker.ComicVineTalker()`; key and URL are class attributes | `comictalker.talkers.comicvine.ComicVineTalker(version, cache_folder)`, a plugin configured by `parse_settings()` |
| Identifier | `IssueIdentifier(archive, settings).search()`; creates its own talker | `IssueIdentifier(options, on_rate_limit).identify(archive, metadata)`; talker passed in |
| Result | list of dicts and a number code | `(Result, list[IssueResult])` |
| Alternate covers | **scrapes comicvine.com web pages**, outside the API | API field `associated_images` |

Both take a `ComicArchive` object, not image bytes, so using the identifier as is means ComicTagger opens the comic file itself, past Tankobox's limits on untrusted archives.

## The built-in key

Both versions contain a key registered to ComicTagger. What was sent, with the network blocked:

| Key given | 1.5.5 | 1.6 as shipped | 1.6 with `default_api_key` and `api_key` set to `""` first |
|---|---|---|---|
| ours | ours | ours | ours |
| empty, `None` or not set | **built-in** | **built-in** | empty |
| rejected | the rejected key; no fallback | the same | the same |

1.6's "check key" function also sends the built-in key when given an empty one.

- 1.6: the override works, but relies on an internal attribute. As shipped, a talker used without `parse_settings` also sends the built-in key.
- 1.5.5: the fallback is written inside the constructor, and the identifier builds its own talker. The only dependable guard is never to call it without a key.
- In both cases Tankobox should also refuse to start a job when the key is empty.

## Limits

| | 1.5.5 | 1.6 |
|---|---|---|
| Limit with a personal key | none (50 requests in 0.03 s) | 10 per 10 s and 200 per hour, **for each of** `search`, `issues`, `volume`, `issue` |
| With the built-in key | none | 1 per 10 s and 100 per hour, one shared counter |
| Survives a restart | n/a | **No.** A new process sent 10 at once |
| When its own limit is full | n/a | sleeps inside the call (up to 3,400 s in the test, on a simulated clock) |

On the 11th request to one resource it waited 10 s; 30 requests to three other resources then left in 0.02 s. All ids of one resource share a counter.

| Server answers | 1.5.5 | 1.6 |
|---|---|---|
| HTTP 429 or 420 | fails after 1 request | 4 tries, sleeping 10 s after each, then fails |
| HTTP 200 with Comic Vine code 107 (rate limit) | fails; with "wait and retry" on, 8 requests over 23 minutes | fails at once |
| HTTP 403 | fails | fails |
| HTTP 503 | fails | 4 tries with no pause |
| HTML instead of JSON | fails | fails |

The waits block the calling thread, so a job cannot be put back in the queue and resumed later. How Comic Vine itself answers when it blocks was **not** tested.

## Matching

### How answers were checked

None of the 12 embedded files holds a Comic Vine id. Each match was compared with the filename's series, number and year and with the embedded number, and each matched cover was viewed beside the comic's own. All 12 agree. For 6 the file is a later edition with another publisher's logo, matched to the record of the original printing; covers cannot tell editions apart.

### 1.6 beta, default settings, empty ComicTagger cache for each comic

Score is the number of differing bits between two 64-bit image hashes: lower is better.

| Comic | Verdict | Best | Runner-up | Candidates | API requests | Images |
|---|---|---|---|---|---|---|
| 1 | correct | 5 | none | 1 | 3 | 1 |
| 2 | correct | 4 | 43 | 2 | 4 | 2 |
| 3 | correct | 3 | none | 1 | 3 | 1 |
| 4 | correct | **15** | none | 1 | 3 | 1 |
| 5 | correct | 5 | none | 1 | 3 | 1 |
| 6 | correct | 1 | none | 1 | 3 | 1 |
| 7 | correct | 0 | none | 1 | 3 | 1 |
| 8 | correct | 0 | none | 1 | 3 | 1 |
| 9 | correct | 0 | none | 1 | 3 | 1 |
| 10 | correct | 0 | none | 1 | 3 | 1 |
| 11 | correct | 2 | none | 1 | 3 | 1 |
| 12 | correct | 1 | none | 1 | 3 | 1 |

1.5.5 chose the same 12 issues, scoring 5, 4, 4, 15, 5, 2, 0, 0, 0, 0, 2, 1.

### Settings

| Change | Effect |
|---|---|
| No year | Same results and scores |
| One cache for the whole batch | Same results; 21 API requests instead of 37 |
| Story-arc subtitle removed from the series (the 6 comics that have one) | **All 6 found only a different series**, scoring 30-34, reported as a bad cover match |
| The same, series filter loosened from 91 to 70 (3 comics) | No change |
| The same, filter 50 (3 comics) | 1 became correct (2 against 33); 2 still wrong (28, 33) |

The publisher filter (off by default) and border cropping (default 10%) were not varied.

So the filename decides what can be found. Covers then rejected every wrong series, but could not find the right one. Manual search is needed, as the spec has it.

### Clear or needs review

| Scores | Range |
|---|---|
| Right issue (12) | 0-5 for 11, 15 for 1 |
| Wrong series actually proposed (the runs above) | 28-43 |
| Each cover against every other Comic Vine image downloaded (240 wrong pairs) | 17 and up, median 31 |

- ComicTagger itself calls a single candidate good below **16**, and drops others more than 4 worse than the best. Here that calls all 12 clear with none wrong, but the worst right answer (15) and the closest wrong pair (17) are only 2 apart.
- **Proposed: clear when the best score is 8 or less, the next candidate is at least 8 worse, and series name, number and year agree.** Everything else goes to review. Here: 11 clear, 1 to review, 0 wrong called clear.
- **12 comics cannot fix this number.** They are 4 series runs, so nearer 4 independent cases than 12. Only one had a second candidate, so the runner-up gap is barely tested. With no errors in 4 independent cases, the true error rate could still be about half (95% bound). Treat 8 as a cautious starting value, keep it configurable, and measure it again on a larger and harder set: reprints and variant covers above all.

## Requests per comic

| Case | API requests | Comics per hour (binding resource) |
|---|---|---|
| 1.6, one comic alone | 1 `search`, 1 `issues`, 1 `volume` per candidate series | about 185 (`volume`: 13 requests for 12 comics) |
| 1.6, batch with its cache | 4 `search`, 12 `issues`, 5 `volume` for 12 comics | 200 (`issues`) |
| 1.5.5, one comic alone | 1 `search`, 1 `issues` | 200 |

- These are good cases: at most 2 candidate series. 1.6 asks for each candidate's details one at a time, so a common title with 40 candidates would need 40 `volume` requests, about 5 such comics per hour. That figure is calculated, not measured.
- **Remembering a series:** fetching all its issues cost 1 `volume` and 1 `issues` request (series of 2 to 26 issues), then nothing on repeat. Each further comic of that series needs only its cover image. By Comic Vine's page size, expect one more request per further 100 issues (not tested). ComicTagger's identifier cannot be given a series id, so this has to be written either way.
- Images were not counted against any limit here. Whether Comic Vine counts them is unknown.

## Recommendation

**Write a small Comic Vine client behind the plugin interface**, with cover matching of our own. The spec says to adapt ComicTagger, or write a small client if it doesn't fit. This spike says its matching fits and the rest does not. Rick decides when plan 5 is written.

| | Adapt ComicTagger | Write our own |
|---|---|---|
| Pros | Matching worked 12 of 12 out of the box. Title filtering, cover handling and result mapping are done. Upstream follows Comic Vine's changes. | Key, logging, limits, cache and backoff are Tankobox's from the start. No `pyicu`, no GPL dependency, roughly 30 MiB and some 20 packages fewer. Takes image bytes, so archives stay behind Tankobox's readers. |
| Cons | Must override the built-in key, redact logs and errors, replace the limiter and the blocking waits, and set cache ages (1.6 keeps searches 7 days, series and issues a year). Stable release is 4 years old; the newer line is a beta with a different interface. GPL question. | More code and tests to write. Matching quirks ComicTagger has learned have to be relearned. |

Worth taking (Apache-2.0; keep the notices if code is copied):

- the average hash and bit-distance comparison, a few lines on Pillow;
- also hashing the right half of a wide cover, and a copy with a black border cropped;
- the second pass over pages 2-3 and alternate covers when the cover scores badly;
- title cleaning and fuzzy series matching, and dropping series that start after the comic's year;
- the query shape: one `search`, then one `issues` request filtered by all candidate series, number and year (1.5.5's way, with no `volume` requests);
- counting requests per resource.

Effect on plan 5:

- **Own client:** add tasks for the client, a limiter and cache stored in SQLite, cover hashing and ranking, and fake-server tests. No new heavy dependencies.
- **Adapt:** pin a beta (or 1.5.5, with its page scraping switched off and a limiter of our own), add the dependency override to `pyproject.toml` and the image, wrap the talker to guard the key and redact, run it where blocking waits are acceptable, and settle the GPL question.

## Limits of this test

- 12 comics, 4 series runs, all English, all with well-formed names that include the year. No manga, annuals, collections, one-shots, reprints as separate records or damaged covers.
- No comic had many candidate series, so costs and ranking for common titles are unmeasured.
- Matching ran on macOS arm64 only.
- A rejected key and Comic Vine's real block behaviour were tested only against the fake server.
- Comic Vine's terms of use were not re-read in this spike.
