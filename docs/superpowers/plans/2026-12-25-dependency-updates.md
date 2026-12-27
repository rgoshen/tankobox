# Automatic Dependency Updates Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Minor and patch updates from Dependabot merge into `develop` by themselves, `main` follows, and a patch release goes out when people would notice.

**Architecture:** Two Python scripts decide and two workflows act. `rate_update.py` says whether one Dependabot pull request may merge; `decide_release.py` says once a day what `develop` needs. Jobs that hold the GitHub App's key only call `gh`: they never check out or run code from the repository.

**Tech Stack:** Dependabot, GitHub Actions, `gh`, Python (standard library only in `rate_update.py`), git-cliff, pytest.

**Spec:** `docs/superpowers/specs/2026-12-25-dependency-updates-design.md`

## Global Constraints

- No patch, minor or major version is proposed until it is 7 days old. Dependabot does not hold security fixes back, but a Python or web one less than a week old can't be locked until a person exempts it.
- A major update is always reviewed and merged by a person, a security fix included.
- Anything that can't be rated waits for a person. When in doubt, the answer is "wait".
- Actions are pinned to a commit with the version in a comment. Every workflow starts from `permissions: contents: read`.
- Values from a pull request reach a shell only through `env`, never through `${{ }}` inside `run`.
- Merge commits only. The nine CI jobs keep their names.
- Test first. A `SUMMARY.md` entry with every commit. Conventional Commits, no co-author or AI-generation lines.
- `CLAUDE.md` and `AGENTS.md` change together.
- Nothing is pushed, and no setting on GitHub changes, before Rick says so (Task 5).

## Review Focus

1. Someone adds a commit to a Dependabot branch: it no longer merges by itself, and auto-merge is turned off if it was on (Task 2).
2. A Docker tag changes and Dependabot gives no update type, as with `python` 3.12 to 3.15: it waits (Task 2).
3. One major update inside a group of minor ones: the whole pull request waits (Task 2).
4. The last release was merged but never published: nothing is prepared or brought level, as a push to `main` would publish it again (Task 3).
5. A package name with `@` or `/`: the title passes `check-title.sh` and notifies nobody (Task 2).

---

### Task 1: Dependabot's settings and its branches

**Files:**
- Create: `.github/dependabot.yml`, `tests/unit/test_dependabot_settings.py`
- Modify: `.github/scripts/check-branch-name.sh`, `tests/unit/test_branch_names.py`, `TODO.md` (the feature entry that `~/.claude/CLAUDE.md` asks for)

**Interfaces:**
- Produces: branches `dependabot/<ecosystem>/...` allowed into `develop`; groups `python`, `web`, `web-tools`, `actions`.

- [ ] **Step 1: Failing tests of the branch rule.** In `test_branch_names.py`, these pass: `("dependabot/uv/develop/python-1a2b3c4d5e", "develop")`, `("dependabot/npm_and_yarn/web/develop/types/node-26.0.0", "develop")`, `("dependabot/github_actions/develop/actions/checkout-8.0.0", "develop")`. These are refused: the first of them into `main`, `("dependabot/", "develop")`, `("dependabot/uv\nfeature/b", "develop")`.
- [ ] **Step 2: Failing tests of the settings**, read with regular expressions as in `test_compose_example.py`, as PyYAML is not installed and is not worth a dependency:
  - the ecosystems and directories are exactly `uv` `/`, `npm` `/web`, `docker` `/`, `github-actions` `/`
  - every entry has `target-branch: develop`, `schedule.interval: weekly`, `cooldown.default-days: 7`, no other cooldown key, and `commit-message` with `prefix: build` and `include: scope`
  - every group has `update-types: [minor, patch]`; `docker` has no group
  - `actions` excludes `actions/create-github-app-token` and `actions/checkout`
- [ ] **Step 3:** `uv run pytest tests/unit/test_branch_names.py tests/unit/test_dependabot_settings.py`. Expected: the new cases fail.
- [ ] **Step 4: Write both.** Groups: `python` (all), `web` (`dependency-type: production`), `web-tools` (`dependency-type: development`), `actions`. For `docker`, ignore minor and major updates of `python`, with a comment: the Python version is named in several files, and a newer one offered would hide new digests of 3.14. The branch pattern after `dependabot/` is `[A-Za-z0-9._/@-]+`.
- [ ] **Step 5:** The same command passes, and `shellcheck .github/scripts/check-branch-name.sh` is clean.
- [ ] **Step 6: Commit** `ci: let Dependabot propose updates that are a week old`.

### Task 2: Merge minor and patch updates

**Files:**
- Create: `.github/scripts/rate_update.py`, `.github/workflows/dependency-updates.yml`, `tests/unit/test_rate_update.py`

**Interfaces:**
- Produces: `rate_update.py BRANCH COMMITS FILES`, where the last two are files holding GitHub's JSON for `pulls/N/commits` and `pulls/N/files`. It prints exactly three lines for `$GITHUB_OUTPUT`: `merge=true|false`, `title=<title, or empty to leave it>`, `reason=<one line>`. It ends with 0 unless its input is not JSON.
- `HELD = {"node", "astral-sh/uv", "ghcr.io/astral-sh/uv", "pnpm", "actions/create-github-app-token", "actions/checkout"}`. `actions/checkout` is there because the `develop` job of `publish.yml` gives it the deploy key

**Rules.** The metadata is the block between `---` and `...` in the commit message: `dependency-name` (may be quoted), `dependency-version`, `dependency-type`, `update-type`.

- `merge` is true only if there is exactly one commit, its `author.login` is `dependabot[bot]`, `commit.verification.verified` is true, the metadata can be read, no name is in `HELD`, and every update is `version-update:semver-minor` or `version-update:semver-patch`.
- A missing `update-type` counts as a patch only on a `dependabot/docker/` branch where every changed line of every file differs from the one it replaces in nothing but `@sha256:<64 hex digits>`.
- `title` is empty if the commit is not Dependabot's or can't be read. Otherwise the type is `build(deps)` when every update is `direct:development` or the branch starts with `dependabot/github_actions/`, and `fix(deps)` in all other cases. Then:
  - one: ``fix(deps): update `fastapi` to 0.169.0``
  - two or three: ``fix(deps): update `fastapi`, `pillow` and `uvicorn` ``
  - more: the first three and `and 4 more`
  - only a digest: ``fix(deps): update the base image `python` ``
- A name must match `[A-Za-z0-9@/._-]+` and a version `[A-Za-z0-9._+-]+`; otherwise the metadata can't be read.

- [ ] **Step 1: Failing tests**, one for each rule above and each line of Review Focus 1, 2, 3 and 5. Real metadata to copy, where the first is a digest and the second a new version with no type:

```text
Bumps python from `e97b88e` to `65a65fc`.

---
updated-dependencies:
- dependency-name: python
  dependency-version: 3.14-slim-trixie
  dependency-type: direct:production
...
```

```text
Bumps python from 3.12-slim to 3.15-slim.

---
updated-dependencies:
- dependency-name: python
  dependency-version: 3.15-slim
  dependency-type: direct:production
...
```

  Every title the tests produce is also given to `check-title.sh`, which must accept it. One test reads the workflows and asserts that every action used in a job with an `environment` (`automation` or `develop`, each of which holds a key) is in `HELD`.
- [ ] **Step 2:** `uv run pytest tests/unit/test_rate_update.py`. Expected: FAIL, no such script.
- [ ] **Step 3: Write `rate_update.py`**, standard library only, for the runner's own Python 3.12.
- [ ] **Step 4:** The tests pass.
- [ ] **Step 5: Write `dependency-updates.yml`.** `on: pull_request_target`, types `opened, reopened, synchronize`, branches `[develop]`. Not `edited`, as it changes the title itself. Concurrency per pull request, cancelling the older run.
  - Job `rate`: only if `github.event.pull_request.user.login == 'dependabot[bot]'` and the head is in this repository. `contents: read`, `pull-requests: read`. It checks out the default branch, never the head, with `persist-credentials: false`, fetches both JSON files with `gh api --paginate`, and runs the script. The three lines are its outputs.
  - Job `merge`: needs `rate`, `environment: {name: automation, deployment: false}`, `permissions: {}`. Its only action is `actions/create-github-app-token` (v3.5.0, pinned), with `client-id: ${{ vars.AUTOMATION_CLIENT_ID }}`, `private-key: ${{ secrets.AUTOMATION_PRIVATE_KEY }}` and `contents`, `pull-requests` and `workflows` set to write. Then `gh pr edit --title` if there is a title; `gh pr merge --auto --merge --match-head-commit "$HEAD_SHA"` if `merge` is true; otherwise print the reason, and `gh pr merge --disable-auto` if `autoMergeRequest` is set.
- [ ] **Step 6:** `actionlint` is clean, and the whole of `tests/unit` passes.
- [ ] **Step 7: Commit** the script, then the workflow: `ci: rate the updates Dependabot proposes`, `ci: merge minor and patch updates that pass`.

### Task 3: Bring main level, and release

**Files:**
- Create: `.github/scripts/decide_release.py`, `tests/git_repo.py`, `tests/integration/test_decide_release.py`
- Modify: `.github/scripts/prepare_release.py`, `tests/integration/test_prepare_release.py`, `.github/workflows/prepare-release.yml`, `.github/workflows/publish.yml`

**Interfaces:**
- Produces: `decide_release.py [--closed-head SHA]`, run on `develop` with `origin/main` and all tags. It prints one word: `nothing`, `level`, `release` or `wait`.
- `prepare_release.last_release() -> str`: the two checks `main()` makes today (newest tag is in this branch; the current version is published), moved out unchanged and used by both.
- `tests/git_repo.py`: `git(repo, *arguments) -> str` and `merge(repo, number, title, *commits, branch=None) -> None`, moved from `test_prepare_release.py`. `branch` defaults to `feature/<number>`.

**Rules.** Read merge commits `Merge pull request #N from OWNER/BRANCH`, whose body starts with the title. *Noticed*: type `feat`, `fix` or `perf`, or a `!`. *Update*: the branch starts with `dependabot/`. *Own*: noticed and not an update, or a migration added since the last release.

| Since the last release | Answer |
|---|---|
| a noticed update, nothing own | `release` |
| a noticed update, and something own | `wait` |
| no noticed update, something own | `nothing` |
| neither, and an update in `origin/main..HEAD` | `level` |
| anything else | `nothing` |

With `--closed-head`, the answer is `nothing` unless an update that the commit does not contain would give it: a noticed one for `release` and `wait`, any one for `level`.

- [ ] **Step 1: Move the helpers and `last_release()`.** `uv run pytest tests/integration/test_prepare_release.py` passes with no assertion changed. Commit `refactor(release): share what both release scripts need`.
- [ ] **Step 2: Failing tests** in `test_decide_release.py`: each row of the table; a migration under a `chore:` title gives `wait` with an update and `nothing` without; a `build(deps)` update already in `origin/main` gives `nothing`; `--closed-head` with an update it contains and one it does not, merged while it was open; Review Focus 4 ends with an error and prints no answer.
- [ ] **Step 3:** Run them. Expected: FAIL, no such script.
- [ ] **Step 4: Write `decide_release.py`.** They pass. Commit `ci: decide each day whether updates need a release`.
- [ ] **Step 5: Change `prepare-release.yml`.** Add `schedule`, daily at `41 6 * * *`.
  - Job `prepare` keeps the built-in token to push the branch, and needs only `contents: write` and `pull-requests: read`. By hand it behaves as today and its answer is `wait`. On the schedule, an existing `release/*` branch ends it quietly, then a `hotfix/*` branch ends it with a warning, and otherwise it runs `decide_release.py` on the runner's own Python, with the head of the last closed, unmerged pull request from `release/*` to `main`, fetched from `refs/pull/N/head`. Only then is uv set up, and `git-cliff` alone installed (`uv sync --locked --only-group release`). For `level` it pushes `HEAD` as `release/<current version>` with no commit. Outputs: `answer`, `version`, `title`, `body`.
  - Job `open` runs unless the answer is `nothing`. It has the environment, permissions and token step of Task 2's `merge` job and no checkout. It opens the pull request to `main`, titled `chore: release X.Y.Z` or `chore: bring develop to main`, and for `release` and `level` runs `gh pr merge --auto --merge`.
  - The body no longer speaks of **Approve workflows to run**, as the App's pull requests start CI. For `wait` it says why it waits.
- [ ] **Step 6: Change `publish.yml`.** Job `develop` also runs when `check` says there is nothing new. Then, if `develop` can't be moved, it stops without opening a pull request, as nothing was released.
- [ ] **Step 7:** `actionlint` is clean, `uv run pytest` passes. Commit `ci(release): bring main level and release updates by themselves`.

### Task 4: Documents

**Files:** `CONTRIBUTING.md`, `CLAUDE.md`, `AGENTS.md`, `TODO.md`, the comment at the top of `prepare-release.yml` and of `image-scan.yml` (the default branch is now `develop`)

- [ ] **Step 1: `CONTRIBUTING.md`.** A section "Dependency updates": what merges by itself, what waits and why, how to raise Node, pnpm, uv and Python (every file each is named in), and what to do with a pull request that stays open. "Make a release": the daily run, that closing a release pull request and deleting its branch means "not now", and that **Approve workflows to run** is gone except for the one `publish.yml` opens. A section "Let updates merge by themselves" with the steps of Task 5. The branch table gets `dependabot/`.
- [ ] **Step 2: `CLAUDE.md` and `AGENTS.md`:** the rulesets, the default branch, the two scripts and `HELD`. `TODO.md`: remove the sentence that says there is no Dependabot.
- [ ] **Step 3:** `uv run pytest tests/unit` passes. Commit `docs: say how updates merge and are released`.

### Task 5: Turn it on, with Rick

Each step needs Rick's yes first.

Steps 1 to 5 and 7 were done on 2026-12-26. The App was made from a manifest, which gave its key to a script that passed it straight to `gh secret set`, so no key file was made. `develop` became the default branch before Step 6 could be done, so until then Dependabot may fail on those five packages.

- [x] **Step 1:** Push as stacked pull requests into `develop`, one for each task, with the design and this plan in the first. Nothing acts yet, as these workflows and settings count only from the default branch. Rick merges.
- [x] **Step 2: Rick makes the App** (browser): **Settings**, **Developer settings**, **GitHub Apps**, private, no webhook, with **Contents**, **Pull requests** and **Workflows** set to read and write. Install it on `rgoshen/tankobox` only and generate a private key. The key never goes in chat, files of the repository or logs.
- [x] **Step 3:** Make the environment `automation`, for `develop` only, with the variable `AUTOMATION_CLIENT_ID`. Rick adds the secret: `gh secret set AUTOMATION_PRIVATE_KEY --env automation < key.pem`, then deletes the file.
- [x] **Step 4:** Turn on **Allow auto-merge**. Add the nine CI checks to the ruleset "Develop takes pull requests" (30535938), and read it back: the bypass list still holds only deploy keys.
- [x] **Step 5:** Add the Actions policy that lets `dependency-updates.yml`, and only that file, run on `pull_request_target`, which GitHub blocks in public repositories by default. The settings and the request are in `CONTRIBUTING.md`, "Let updates merge by themselves". Read it back.
- [ ] **Step 6:** From 2026-12-29 15:22 UTC, remove `exclude-newer-package` from `pyproject.toml`, run `uv lock`, and merge that: the five packages it names are a week old by then, and can't be updated while it is there. If this task is done earlier, go on, and do this step once that time has passed.
- [x] **Step 7:** Make `develop` the default branch. This turns it all on.
- [ ] **Step 8: Watch the first of each to its end:** a minor update that merges, a major one that waits, the daily run, `main` brought level and `develop` moved to it, and the first release, with `gh attestation verify`. Its tag is the first one pushed with the deploy key, and no documentation says that a deploy key is exempt from GitHub's workflow rule: watch that the "release" job makes it, above all if a workflow change has reached `develop` meanwhile. Watch too that the policy of Step 5 lets "Dependency updates" start and stops nothing else: CI, the pull request checks, "Publish release" and the two scheduled workflows must still run. And watch that GitHub's comparison of the dependencies for a Dependabot head lists its lock changes: an update it lists none for waits, so that if it never lists them, every update waits. Until all have been seen, say which have not.
