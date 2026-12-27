# `main` as the default branch: implementation plan

**Goal:** `main` is the default branch; version updates still go to `develop`.

**Spec:** `docs/superpowers/specs/2026-12-27-main-default-branch-design.md`

**Execution:** in this session, then one reviewer on the most capable model.

## Global constraints

- A job with a key uses only actions that a person updates, and checks out and runs nothing of the repository.
- `CLAUDE.md` and `AGENTS.md` change together.

## Review focus

- A security pull request that must not merge by itself: auto-merge is never turned on for a base of `main`.
- A release commit that GitHub rebuilds differently from the local one: the run fails.
- A release branch that is already there: the run fails, and nothing is overwritten.
- A call that fails part way: no branch and no pull request.

## Task 1: the release commit reaches GitHub without a push

**Files:** `.github/workflows/prepare-release.yml`, `tests/unit/test_release_workflows.py`

- [ ] Tests first. The `prepare` step, with a `gh` stand-in that builds the blobs, tree and commit in the test's origin: `release` sends `git/blobs`, `git/trees`, `git/commits` and pushes no branch; a tree that differs from the local one fails the step; `level` sends nothing and gives develop's commit. The `open` step: it first calls `api repos/$GH_REPO/git/refs -f ref=refs/heads/release/0.2.0 -f sha=abc123`, and if that fails opens no pull request.
- [ ] Run them, see them fail.
- [ ] Rename the step to "Describe the release's pull request, and send its commit". The checkout keeps no sign-in. `sha` is the commit GitHub returned, or develop's for `level`.
- [ ] Run them, see them pass. Commit.

## Task 2: security fixes move to `develop`

**Files:** `.github/workflows/dependency-updates.yml`, `tests/unit/test_rate_update.py`

- [ ] Tests first. `branches: [develop, main]`. The merge step with `BASE=main` and `MERGE=true`: calls are the auto-merge check, `pr edit 7 --base develop`, then the title; never `pr merge 7 --auto`; the output says to run `gh pr update-branch`. With `BASE=develop` the calls are as before.
- [ ] Run them, see them fail.
- [ ] Add `BASE` to the step.
- [ ] Run them, see them pass. Commit.

## Task 3: documents

**Files:** `CONTRIBUTING.md`, `CLAUDE.md`, `AGENTS.md`, the comments of `image-scan.yml`, `publish.yml`, the design and `TODO.md`, `SUMMARY.md`

- [ ] `automation` accepts `main`; `main` is the default branch; what happens to a security fix; how a change to a workflow reaches its runs.
- [ ] `uv run pytest`, `uv run ruff check`, `uv run ruff format --check`, `uv run mypy --strict src tests/memory_uow.py`. Commit.

## Task 4: switch

- [ ] Review, pull request to `develop`, merge after the checks.
- [ ] Bring `main` level (`release/0.1.0`, "chore: bring develop to main").
- [ ] Add `main` to `automation`, make `main` the default, check that no "Dependency updates" or "Prepare release" run is queued or running, then remove `develop` from `automation`. Read all three back.
