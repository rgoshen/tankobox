# TODO

## [2026-12-22] Feature: Part A spikes

**Objective:**
Prove the risky parts of Tankobox before building it (plan Tasks 1-4).

**Approach:**
Throwaway code on `spike/<name>` branches that are never merged. Only the findings in `docs/spikes/` are committed to `develop`.

- Task 1, repository and cover-grid spike: done, passed, awaiting checkpoint approval (`docs/spikes/cover-grid.md`: overscan 4, 300x450 thumbnails)
- Task 2, ComicTagger spike: blocked, waiting on a Comic Vine key; no manga samples available, so the plan's 15 manga volumes need changing
- Task 3, KCC and CBR spike: done, awaiting checkpoint approval (`docs/spikes/kcc-and-cbr.md`: `unar` usable; KCC needs PySide6 added and `bsdtar` or a pre-unpacked CBZ for CBR)
- Task 4, cloud reading spike: done, awaiting checkpoint approval (`docs/spikes/cloud-reading.md`: range reads work; first scan about 3 to 4 hours; Google sign-in needs a pasted address or its own redirect handling)

**Tests:**
None. Spikes are throwaway; each one ends with measured results in its findings document.

**Risks & Tradeoffs:**
Measurements on one development machine don't show how a slower server or client behaves. Task 4 needs the account owner to sign in.

## [2026-12-22] Feature: Part B first usable version

**Objective:**
A Docker web app that scans comic and manga libraries, lets you browse and search them, and reads them (plan Tasks 5-18).

**Approach:**
Test-first on `feature/libraries-and-reader`, following the plan. Blocked on the checkpoint after Part A.

**Tests:**
As listed in each plan task, with at least 80% coverage on changed code.

**Risks & Tradeoffs:**
Spike results may change later tasks, such as thumbnail size. The RAR tool is settled: `unar` is confirmed.
