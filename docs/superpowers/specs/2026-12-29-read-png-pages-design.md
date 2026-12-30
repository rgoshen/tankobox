# Read PNG pages in full when identifying a comic: design

**Revised 2026-12-29:** gaps G1 to G12 of the audit closed. Each fix is marked, and listed at the end.

**Issue:** 98. **Status:** approved by Rick on 2026-12-29, with the recommended answers. Rick decided on 2026-12-27 that PNG pages are read in full. Points marked **(call)** are the author's choices.

## What changes for the person who runs Tankobox

- Two comics that differ in one PNG page are no longer taken for each other. Neither gets the other's cover or progress.
- **After the upgrade, the next scan of each library takes longer, once.** It looks into every comic, and reads those with PNG pages in full. It says how far it is, and lets the scans of other libraries go in between [G5]. The comics can be read meanwhile, and progress, history, edits and comic ids stay as they are.
- A first scan of PNG comics is slower from then on. Comics without PNG pages scan as fast as now.
- The covers of PNG comics are drawn again, and their pages unpacked again when next opened.

**It would be a failure if** the upgrade lost progress, gave it to another comic, or made a comic unreadable that opens today.

## Why PNG is weak

A fingerprint is a hash of each page's size and CRC-32, from the archive's index. A PNG holds the CRC-32 of each of its own parts, worked out the same way as the archive's. The two partly cancel out: when one part of the PNG differs, the archive's checksum has 16 bits that can vary, not 32.

So **the issue's 1 in 65,000 is right for a PNG with its picture in one part**, or with a change in one part only. Tested: 2,000 such images of one size gave 28 pairs with the same checksum, where 30 are expected, and two different comics made from a pair have the same fingerprint today. When two parts differ it is 31 bits, and with three, 32. Pillow, for one, splits a page every 64 KB, so for larger pages from such programs the odds are far lower than the issue says. The two files must also be exactly the same size. Pages with no checksums inside, such as JPEG, vary in all 32.

## The new fingerprint

Each comic has two:

- **The index fingerprint** is today's `v1:`, unchanged. It never needs a page read, except in folders.
- **The full fingerprint**, `v2:`, exists only if the comic has PNG pages. It hashes the same list, with the SHA-256 of the page's bytes added for each PNG page.

**The exact recipe [G3].** One line for each page in reading order, each ending in a line feed, and the SHA-256 of all of it as UTF-8:

- In both: `<size>:<crc>`, the CRC-32 as 8 lower-case hex digits, as now.
- In `v2:`, for a PNG page: `<size>:<crc>:<sha256>`, the last as 64 lower-case hex digits.

A test holds it to fixed values, so that nobody changes it by accident. Two pages, `1.jpg` holding `a` and `2.PNG` holding `b`, give:

```
v1:ea069ab7477c65108ede10586530b2d50d1b90a68e1898de78a3677d6c186f84
v2:ede1fa2a66976b9be145f828606efde7a5ba39d45ba36a48457fbe3b4d33e970
```

| Format | What is read |
|---|---|
| CBZ | The PNG pages |
| CBR, CB7 | Everything, in one pass, if there is a PNG page. Nothing more if not |
| Folder | All pages, as today, in the same pass |
| PDF | No change: it is a SHA-256 of the whole file already |

- **Comics without PNG pages keep the fingerprint they have**, and so their covers, cached pages and addresses.
- A page is PNG if its name ends in `.png`, in capitals or not **(call)**. Looking at the first bytes of each page took 6.8 ms a comic instead of 1.5 ms, and in a solid CBR or CB7 means unpacking it all. A PNG named `.jpg` keeps today's odds.
- If a PNG page is **damaged**, the comic keeps only its index fingerprint **(call)**. It stays readable with a placeholder for that page, as today.
- If it **takes too long to unpack, or a program is missing**, the comic counts as not looked at yet, and is tried again at the next scan, after all others [G6]. A slow moment must not leave it with the weaker fingerprint for good.
- Reading in full takes longer, so a file can change meanwhile. The ordinary part of a scan therefore checks size and time again after it, as the last part does. A file that changed is treated as a copy still arriving [G7].

## Comics already scanned

**The database can't tell which comics hold PNG pages.** It has the format, the number of pages and the fingerprint, but no page names. Each archive must be opened once.

One new column, `comic.index_fingerprint`, is empty for every comic but PDFs after the migration (15 ms for 20,000 rows). Empty means "not looked at yet". `fingerprint` keeps its old value until then, and afterwards holds the full one, or the index one if there is no full one.

**Progress, history and edits belong to the comic's id, not its fingerprint**, so none of them moves. The scan does all it does today, up to and including marking comics missing. Only then, as a new last part, it takes each comic not looked at whose file has the size and time on record, and:

1. Reads the index fingerprint. If it is not the one on record, nothing changes.
2. Reads the PNG pages in full, then checks the file's size and time again.
3. Draws the new cover, then writes both fingerprints, only if the record still has the same path, size, time and old fingerprint. If the cover can't be drawn, the fingerprints are written all the same, and the comic has a placeholder, as today [G9].

**It works for 10 minutes at most (call) [G5].** Then it finishes the comic it is at. If any are left and it got at least one done, it queues another scan of the library, behind those already waiting. The job says "Looking into comics: 412 of 3,000". So 1 TB at 110 MB/s is about 15 turns, and no other library waits for hours.

**If the storage goes away [G8],** the part ends, and nothing more is written. Before each write it makes sure that the library's folder is still the one the scan began with, as the ordinary part does (`_same_root`).

This part never marks a comic damaged or missing and never moves one. A file it can't read is left for the next scan. New, changed, missing and unreadable files get both fingerprints when the ordinary part reads them.

### Which comic is which

Two comics, or a comic and a file, **may be the same** if their index fingerprints are equal and their full ones are not both known and different.

**This is not one test for everything [G1].** A comic known only by its index fingerprint may be the same as two others that differ from each other. So the test can't be used to put comics into groups. The rule is: **the index fingerprint alone where a "maybe" only makes the scan wait, read or ask; the test where something is decided.**

| Comparison in the scanner | Goes by |
|---|---|
| Is this file still its own record's comic? (`_sort`, `_left`) | The test |
| Is this the comic a held-back file already has? (`_defer`) | The test |
| Which comic is now at which path (`match_moves`), also when looking inside for a folder change | The test, and the added rule |
| Must the file wait, as it may be a comic that moved? (`candidates`) | Index only |
| What belongs to one chain of renames (`_defer`) | Index only |
| Has the comic an older missing copy? (`_still_wanted`) | Index only |
| What to fold for the search before the last write (`_prepare`) | Index only. A wrong guess costs time only |

**The added rule:** where either side is known only by its index fingerprint, there is no match if two comics or files with that index fingerprint are known to have different pages. It looks at the **whole library**: new files, comics that left, missing ones, and those in their place (Rick's choice, 2026-12-29) [G2]. Without the last, a file could be given to an old record although a comic that stands elsewhere shows that the index can't tell them apart.

### Where the fingerprint is used

| Use | After the change |
|---|---|
| Covers and page cache | By `fingerprint`, as now. The old cover shows until the new one is written. Neither is carried over, as it may be the other comic's |
| Opening a comic, and the cover job | The index fingerprint, size and time must match the record. Only if size or time differ, or for a folder, is it read in full. Otherwise page 1 would wait for every page |
| `v` in addresses | Both are accepted, and the answer names the one asked for, as the reader compares them. Only the current one is kept by browsers for good |
| Reading saves | Both are accepted, by the server and by the reader. The comic's answer names both; for a comic not looked at yet, the index one is the one on record [G4]. The reader compares files in three places, `useProgress.ts:327` and `routes/reader.tsx:284` and `:310`, and all three use one function. Without that, a comic finished during the upgrade would not be marked as read, as the reader drops an end that belongs to "another file" |
| Moves, what a scan holds back, and looking inside for a folder change | As in the table above. Looking inside gets slower for PNG comics |

## When things go wrong during the upgrade

| Case | What happens |
|---|---|
| Missing | Keeps its old fingerprint. When its pages turn up it is matched as today, at today's odds, and then gets the new one |
| Library offline | The scan ends before anything changes. The next one that works does the rest |
| Damaged or unreadable | Keeps everything. It is already read again at every scan |
| Moved or renamed before it was looked at | The new file has both fingerprints, and the old record is matched by the index one, by today's rule: one file, one comic |
| Replaced before it was looked at | As today: the scan sees a new size or time and compares the pages |
| Scan stopped halfway | What is written stays, one comic at a time, and the next scan goes on. A half-upgraded library is a normal state |
| Folder changed meanwhile (#93) | The switch cancels the scan, which checks for that before each write. The check stays valid, as its stamp does not use fingerprints. The scan after the switch goes on with the upgrade |

**A tab left open across the upgrade [G12]** runs the old web app, which knows one fingerprint. If a comic is looked at while it is being finished there, that one "finished" can be lost. The place is kept, and loading the page again puts it right.

**What stays open:** until a comic has been looked at, today's odds hold for it. For one that is missing, that lasts until its file is back.

## What it costs

Measured on 2026-12-29 on an Apple M5 Max with its own SSD, files dropped from memory before each run, best of two. Generated comics of 20 pages, 700 by 1050: about 38 MB as PNG and 13 MB as JPEG. 24 of each kind, 8 for CB7.

| A first scan, ms per comic | PNG now | PNG in full | JPEG now | JPEG after |
|---|---|---|---|---|
| CBZ | 9 | 18 | 6 | 7 |
| CBZ, compressed | 9 | 41 | 7 | 6 |
| CBR, not compressed | 8 | 25 | 6 | 6 |
| CB7, solid | 21 | 224 | 14 | 14 |
| Folder | 15 | 17 | 10 | 10 |

The fingerprints of all the JPEG comics were the same before and after.

- **The disk will matter more than the processor.** For a 40 MB CBZ the scan now reads 2 KB for the fingerprint, and would read 40 MB. At 110 MB/s, a good home network, 1,000 such comics take about 6 minutes, and 1 TB about 2.5 hours. This is worked out, not measured.
- **The one-time look into comics without PNG:** 1.1 ms for a CBZ of 180 pages, so about 25 seconds for 20,000 on this machine. A NAS will be slower.
- **Cloud storage** is not built yet. A JPEG comic there needs only its index. A PNG comic would have to be downloaded whole. See the second decision.

## Approaches

| | For | Against |
|---|---|---|
| **A. Both fingerprints kept, old comics looked at in the next scan (recommended)** | Every record keeps the key it was made with, so a half-done upgrade is safe. JPEG comics are untouched | A second column, and two values to compare |
| B. One new fingerprint, worked out for all in the upgrade itself | One value | Tankobox can't start until every file is read. Missing and offline comics are left with a key nothing can match, and lose their progress when they return |
| C. The old fingerprint stays the key. PNG pages are compared only when two comics clash | No upgrade, and no slower scan | The first comic may be gone when the second appears, so there is nothing to compare. Covers can still clash. Not what Rick decided |

## What changes in the code

- **Database:** one migration, with the next free number. **Readers** (`archives/base.py`) give both fingerprints, or the index one alone.
- **`domain/scan_plan.py`:** the test and the added rule. **`scanning.py`, `scan_reading.py`:** the test in every comparison, the last part, and a check for stopping between pages, as one comic can now take minutes.
- **`folder_change.py`, `images.py`, `cover_job.py`, `catalog.py`, `web/routes/images.py`:** as in the table of uses.
- **Web app:** the index fingerprint in the comic's answer, and one function for "is this the same file" in `useProgress.ts` and `reader.tsx` [G4].
- **Documents:** the main design, the user guide, and `CLAUDE.md` with `AGENTS.md`, in three places [G10]: marking comics missing is a scan's very last step (it stays the last that decides anything); what a fingerprint is, and which comparison goes by which; and "never serve a page before the opened file's fingerprint has matched", which becomes the index fingerprint with size and time.

**Two pull requests (call):** first the test and the rule, with nothing read in full and no new column, so nobody notices. Then the rest. The column comes with the second: filled by the first, it would mark comics as looked at that were not.

## Tests

A prototype outside the repository, with the scanner, the folder check and the last part of the scan (without drawing covers), was run through the random scans:

| Random scans | Today's code | Prototype |
|---|---|---|
| Some or all comics put back to the old fingerprint between rounds (about 14,600 times) | – | 850 trials, none failed |
| 12 pairs of comics with the same index fingerprint | 179 of 250 trials failed | 850 trials, none failed |

It found one mistake, now in the rules above: what a scan holds back must use the same test as moves. With the index fingerprint alone, a comic lost its place in 1 of 60 trials. The trials with pairs **and** old fingerprints do fail, as today: nothing on record tells such comics apart.

**With the added rule for the whole library [G2]:** run again on 2026-12-29, 270 trials of each row, about 4,800 comics put back. None failed. The prototype hashed the parts of the recipe in another order, which makes no difference to matching. The recipe above has its own test.

- **Rules, with no disk:** each pair of known and unknown fingerprints, in every order; three comics of which one is known only by its index; a comic in its place that shows the index can't be trusted. The fixed values of the recipe.
- **Random scans:** both rows above, kept in `test_scan_fuzz.py`, with faults and stops in the last part too. Run with many more trials.
- **With real files:** every row of "When things go wrong". Progress, history, edits and ids are compared before and after. A CBZ and a CBR with the same pages have the same fingerprints. A damaged PNG page leaves the comic readable. One that is too slow once has its full fingerprint after the next scan. The part stops after its time and goes on, with another library's scan in between. The storage goes away in the middle. A cover that can't be drawn.
- **In the browser:** finish a comic while its fingerprint changes. **Time:** page 1 of a large PNG comic is no slower than now.

## Issues 96 and 106

- **#96 (progress lost when a file stays unreadable)** is built at the same time, merged first, and changes the same code. It stores no fingerprints: scan numbers, sizes, and which comic was kept apart from which. Its rule asks whether a file has "other pages", and that becomes the test above. A PNG comic with its old fingerprint on record is then the same comic, so an unreadable file beside it can't make it a new one.
- **#106 (backup)** needs nothing from this. A restored older backup is upgraded and looked at again. This is merged after its backup before each upgrade, although the old fingerprints are kept, so this change can be undone by hand.
- **#107 (safe file changes)** must still compare the pages themselves before it replaces a file, as its issue says. For a comic not looked at, or with a damaged page, the fingerprint is only as good as today's [G11].

## Decisions for Rick

All three were decided by Rick on 2026-12-29, as recommended.

**1. When are comics already scanned looked at?**

| | For | Against |
|---|---|---|
| **In the next scan, by itself (recommended)** | The gap closes for everyone, with nothing to do | Long scans once, in turns of 10 minutes with other libraries in between |
| Only when a file is new or changes | No cost at the upgrade | Most comics keep the gap for good |
| With a button | The person picks the time | Few will press it, and it must be built and explained |

**2. PNG comics in cloud storage, once it is built?**

| | For | Against |
|---|---|---|
| **Index fingerprint until the comic is downloaded to be read (recommended)** | A scan stays quick and cheap. It is the "not looked at yet" state, so nothing new is needed | Today's odds until then |
| Download every PNG comic in the first scan | No gap | Hours, and possibly a bill, for a large library |

This can wait for the cloud plan.

**3. What is built first?**

| | For | Against |
|---|---|---|
| **#106's backup before an upgrade, then #96, then this (recommended)** | A way back exists first. #96 loses progress with no bad luck needed, and its tests then guard this change | More libraries exist by the time this changes them |
| This first | The fewest libraries to upgrade | It changes how every comic is known with no backup, and #96 must then be built on it |

The three are built at the same time, each in its own worktree. The order is that of the merges (Rick, 2026-12-29).

## Risks

- **A large PNG library on a slow disk** takes hours, once, in turns of 10 minutes. One very large comic can make a turn longer, as it is finished first.
- **Not checked:** a NAS or hard disk, a slow processor, a compressed CBR with PNG pages (there is no `rar` here to make one), and how common PNG comics are. The prototype did not include serving pages, the cover job, or the web app.

## Revision changelog

| Gap | Summary | Where closed |
|---|---|---|
| G1 | Each comparison and what it goes by, as tested | Which comic is which |
| G2 | The added rule looks at the whole library | Which comic is which; Tests |
| G3 | The exact recipe, with fixed values | The new fingerprint |
| G4 | All three checks in the reader, and what the API sends | Where the fingerprint is used; What changes in the code |
| G5 | Turns of 10 minutes, with other scans in between, and how far it is | Comics already scanned |
| G6 | A timeout is tried again, not settled | The new fingerprint |
| G7 | Size and time are checked again after a full read | The new fingerprint |
| G8 | The storage goes away in the last part | Comics already scanned |
| G9 | A cover that can't be drawn | Comics already scanned |
| G10 | Three rules in `CLAUDE.md` change, not one | What changes in the code |
| G11 | #107 must still compare pages | Issues 96 and 106 |
| G12 | A tab left open across the upgrade | When things go wrong during the upgrade |
