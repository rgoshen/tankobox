# Contributing

Thank you for helping. Bug reports, ideas and pull requests are all welcome.

- [Report a bug or suggest something](#report-a-bug-or-suggest-something)
- [What you need](#what-you-need)
- [Set up](#set-up)
- [Run it without Docker](#run-it-without-docker)
- [Checks](#checks)
- [Browser tests](#browser-tests)
- [How to work](#how-to-work)
- [Send a pull request](#send-a-pull-request)
- [Dependency updates](#dependency-updates)
- [Make a release](#make-a-release)
- [Never commit](#never-commit)
- [Licence](#licence)

[ARCHITECTURE.md](ARCHITECTURE.md) says how the code is laid out, and the [roadmap](README.md#roadmap) what is planned.

## Report a bug or suggest something

[Open an issue](https://github.com/rgoshen/tankobox/issues). Look for one about the same thing first. For a bug, say:

- what you did, what you expected and what happened,
- the version, from the foot of the home page,
- what it runs on: the computer or NAS, its processor, and the browser,
- the lines from `docker compose logs tankobox` around that time.

Issues are public. The log can hold the names of your folders and files, and the setup code of an install that has no account yet, so read it before you paste it.

**A security problem** goes in a private report, not an issue: see [SECURITY.md](SECURITY.md).

## What you need

- [uv](https://docs.astral.sh/uv/). It installs the Python version the project uses.
- Node, the version in `web/.node-version`, and pnpm, the version in `web/package.json`.
- Docker, for the container test and the browser tests.
- `unar` and libjxl (`djxl` and `jxlinfo`). Without them the RAR and JPEG XL tests are skipped on your machine; CI runs them.

## Set up

```bash
uv sync --locked
pnpm --dir web install --frozen-lockfile
```

## Run it without Docker

Build the web app, then start the server with folders of your own in place of `/config` and `/libraries`:

```bash
pnpm --dir web build
mkdir -p /tmp/tankobox/config /tmp/tankobox/libraries
TANKOBOX_CONFIG_DIR=/tmp/tankobox/config TANKOBOX_LIBRARIES_DIR=/tmp/tankobox/libraries uv run tankobox serve
```

It listens on port 8080, on every network address of your computer, and prints a setup code. Set `TANKOBOX_PORT` for another port. `pnpm --dir web dev` serves the web app with live reload and passes `/api` to port 8080, whatever `TANKOBOX_PORT` says, so run the server on 8080 for this.

## Checks

These are the checks CI runs.

```bash
uv run ruff check
uv run ruff format --check
uv run mypy --strict src tests/memory_uow.py
uv run pytest --cov=tankobox --cov-fail-under=80

pnpm --dir web check:api
pnpm --dir web lint
pnpm --dir web typecheck
pnpm --dir web test --run
pnpm --dir web build
pnpm --dir web audit

bash tests/e2e/test_container.sh
```

CI runs the container test, each browser's tests and the timings side by side, as six checks. All six report a result on every pull request. For pull requests into `develop`, they skip Docker and browser tests when the only changes are Markdown under `docs/`, PNGs under `docs/screenshots/` or the root documents listed in `.github/workflows/ci.yml`. The lint job builds the Python wheel because its metadata includes `README.md`.

Pushes, pull requests into other branches and all `release/` and `hotfix/` branches run the full checks. So do changes where Git cannot compare the files or `README.md` is missing or a symbolic link. A `docs/` or `chore/` branch name alone never skips a test.

A new push to a pull request cancels the checks still running on its older commit. Runs on `develop` and `main` always finish.

The Python dependency audit:

```bash
uv export --locked --all-groups --no-emit-project --format requirements-txt -o /tmp/reqs.txt
uv run pip-audit --require-hashes --disable-pip -r /tmp/reqs.txt --ignore-vuln GHSA-rr9w-vmjp-9cg9
```

After changing the API, run `pnpm --dir web gen:api`. After changing the scanner, also run `uv run pytest tests/integration/test_scan_fuzz.py`.

## Browser tests

The tests in `tests/e2e/` drive the real container with Playwright in Chromium, Firefox and WebKit. Install the browsers once, then run them:

```bash
pnpm --dir web exec playwright install chromium firefox webkit
pnpm --dir web e2e
```

On Linux, add `--with-deps` to the first command.

- The run builds the image. To reuse one you already have, set `TANKOBOX_IMAGE` to its name.
- Each test starts its own container, named `tankobox-e2e-…`, on a free port of this machine only, and removes it afterwards. All comics are generated.
- The timing test makes 20,000 comics, times the cover grid, searches and page turns, and runs in Chromium only. Leave it out with `--grep-invert @scale`.
- A failed test leaves a screenshot and a trace in `web/test-results/`.
- On one Mac, Firefox would not start from the terminal it was run in ("Could not find profile folder"). Running with `CFFIXED_USER_HOME` set to an empty folder fixed it. The cause was not found.

## How to work

- Nothing is committed straight to `main` or `develop`. Branch from `develop`, and name the branch by what it is for. GitHub refuses a pull request from a branch with any other name:

  | Branch | For | Goes to |
  |---|---|---|
  | `feature/short-name` | a new feature | `develop` |
  | `docs/short-name` | documentation changes | `develop` |
  | `chore/short-name` | routine maintenance | `develop` |
  | `bugfix/short-name` | a fix that waits for the next release | `develop` |
  | `release/X.Y.Z` | a [release](#make-a-release) | `main` |
  | `hotfix/X.Y.Z` | an urgent fix to a release | `main` |
  | `dependabot/…` | an update that Dependabot proposes, named by it | `develop` |

  A short name is lower-case letters, digits, hyphens and dots. A `spike/` branch is for trying something out, and is never merged.
- Write the failing test first. A bug gets a test that shows it before the fix.
- Keep commits and pull requests small. Use [Conventional Commits](https://www.conventionalcommits.org/), with no co-author or AI-generation lines.
- Add an entry at the top of `SUMMARY.md` with every commit.
- The title of a pull request is a Conventional Commit too, and GitHub refuses any other. `feat:`, `perf:` and `fix:` titles become the lines of the changelog, so write them for people who run Tankobox. They also decide the next version. Add `!`, as in `feat!:`, when people must act on the change. A fix to something that is not released yet is a `chore:` or `refactor:`. Don't edit `CHANGELOG.md` yourself.
- Merge with **Create a merge commit**. The changelog is read from merge commits, so the rulesets of `main` and `develop` allow nothing else.
- To take back a merged pull request, revert it on a `bugfix/` branch of your own, as the names that GitHub's **Revert** button gives are refused. If it was not released yet, take its line out of the changelog in the release pull request.
- A database change is a new migration (`uv run alembic revision -m "..."`), with `infrastructure/tables.py` to match.
- Dependencies, indirect ones too, must be at least a week old (`exclude-newer` in `pyproject.toml`, `minimumReleaseAge` in `web/pnpm-workspace.yaml`), and web ones run no install script. To let a security fix in sooner, see [Security fixes less than a week old](#security-fixes-less-than-a-week-old).

## Send a pull request

For anything larger than a small fix, open an issue first, so that we agree on it before you do the work.

1. Fork the repository, and branch from `develop`.
2. Make the change, with its tests and documents, as [above](#how-to-work).
3. Run the [checks](#checks).
4. Open the pull request to `develop`. Say what changes, why, and what could go wrong. Add a picture if it changes how something looks.

CI must pass, and the maintainer reviews and merges it.

## Dependency updates

Dependabot checks for new versions every week. It proposes a version only seven days after it came out. Dependabot does not make a security fix wait, but [uv and pnpm do](#security-fixes-less-than-a-week-old), and it follows the rules below. Each proposal is a pull request to `develop`. Those that wait for a maintainer stay open, so each of the four kinds in `.github/dependabot.yml` may have 20 open at once, not Dependabot's usual five.

### What merges by itself

A Dependabot pull request merges by itself, once its required checks pass, when all of these hold:

- It has one commit, which Dependabot wrote and GitHub signed, and no one has added to it.
- Each package it names gets a minor or patch update, or it is a new digest of the same image tag with nothing else changed in that file.
- No package in `uv.lock` or `web/pnpm-lock.yaml`, indirect ones included, gets a major version it did not have, and no package there is new.
- None of its packages is in the list below.

It is merged with **Create a merge commit**. Its title is `fix(deps)`, or `build(deps)` for development packages and actions, which is what the changelog and the next version are worked out from.

### What waits for a maintainer

These pull requests stay open. The log of the **Dependency updates** run says why, except for a failed check (see [Checks that fail](#checks-that-fail)).

- **A major update**, a security fix included. A group with a major update in it waits as a whole.
- **A new major version in a lock file.** Dependabot names only what it raised, not what had to move with it, so the rating also reads GitHub's comparison of the pull request's dependencies. A package that gets a major version it did not have waits, and so does a new package. So does a lock file that changed and that the comparison lists nothing for.
- **Node, pnpm and uv**, under any name Dependabot gives them (`node`, `pnpm`, `astral-sh/uv`, `ghcr.io/astral-sh/uv`), and the actions `actions/checkout` and `actions/create-github-app-token`, which run in jobs that hold a key. A new digest alone of the `node` or `uv` image waits too.
- **`py7zr` and `rarfile`**, pinned because the code uses parts of them that are not documented (`sevenzip_header.py` and `rar.py` say which), and **`git-cliff` and `astral-sh/setup-uv`**, which run where releases are prepared. Dependabot proposes each of the four on its own.
- **An update Dependabot gives no size for.** It gives the size of most updates, but not of most indirect dependencies, nor of some new Docker tags. So most indirect dependencies wait, and with them many security fixes. A new digest of an image tag is the exception.
- **A new Python or Node for the image.** `.github/dependabot.yml` tells Dependabot not to propose a new minor or major Python, nor a new major of Node or of `@types/node`, so no pull request comes for these. Raise them by hand, as below. No pull request comes for TypeScript either, as Dependabot leaves out packages installed under another name.
- **An update that someone has changed.** Once a commit is added to its branch, it is that person's own work: it no longer merges by itself, auto-merge is turned off if it was on, and a release does not go out for it by itself.
- **Anything that cannot be rated.** When in doubt, it waits.

### What to do with one that waits

To take one that waits, review it as any pull request and read the release notes Dependabot links to, then merge it with **Create a merge commit**. A merged major update titled `fix(deps)` (a package the app ships, or an image) makes the next daily run release a patch if nothing else waits. One titled `build(deps)` (a development tool or an action) is only brought to `main`. To leave it out, close it. If it came from one of the groups in `.github/dependabot.yml`, even with one package in it, closing it ignores nothing: add an `ignore` entry there for what to leave out, or comment `@dependabot ignore NAME` on it, which closes it and leaves out every later update of that package too.

A new `node` or `uv` image changes only the `Dockerfile`, and it does not merge alone, even when it is only a new digest. Merge it as it is only if it is just a new digest. If it has a new version, don't merge it alone: raise the version by hand in every file that names it, as below, then close Dependabot's pull request. Adding those files to its branch makes it your own work.

To revert a merged update, make a `bugfix/` branch. The title that GitHub's **Revert** button gives is refused by the title check, so title the revert yourself, by the title of the update:

- **A `fix(deps)` update:** `fix:`. It makes the next release wait for you; a `chore:` title would let it go out by itself. If the update was not released yet, take both lines out of the changelog in that release's pull request. If they are the release's only lines, close that pull request and delete its branch instead: there is nothing to release, and CI refuses a version with no lines (`tests/unit/test_version.py`). If the update was released, keep the revert's line and prepare the release by hand.
- **A `build(deps)` update:** `chore:`, and nothing else is needed for the release. Nothing of such an update is in the changelog, and a `fix:` title would stop the releases that go out by themselves.

What Dependabot and the rating read is on `main`, so the entry below, or a new name in `HELD`, counts only once it is there. Until then Dependabot may propose the version again and merge it by itself, so [bring `main` level](#bring-main-level-by-hand) right after the revert merges.

The same pull request must also tell Dependabot to leave the version out, or Dependabot proposes it again: reverting a merged pull request tells it nothing. Add an `ignore` entry to the entry of `.github/dependabot.yml` that the update came from, one item for each package you revert, to its `ignore` list if it has one:

```yaml
    ignore:
      # Reverted: say why, and when this can go.
      - dependency-name: fastapi
        versions: ["1.0.0"]
```

A new digest of a base image has no version to name: give only its `dependency-name`, which leaves out every update of that image, and take the item out when you want a newer one. An `ignore` entry can hold back security updates too. GitHub's reference says that it does not where an entry sets `target-branch`, as every entry here does; that has not been tried here, so look at the repository's security alerts for a package while you ignore it.

### Checks that fail

A minor or patch update whose checks fail does not merge, and the log of **Dependency updates** gives no reason. Look at the failed check on the pull request. A version less than a week old is refused: see below. A fix you push to the branch makes it your own work, so you merge it yourself.

If the **merge it, or leave it** job of **Dependency updates** fails, auto-merge that was already on may stay on. Turn it off on that pull request with **Disable auto-merge**, or re-run the failed jobs once the cause is fixed, which merges it if it should.

### Security fixes

Dependabot opens a security fix against the default branch, `main`, whatever `target-branch` says. **Dependency updates** moves it to `develop`, titles it and leaves it for you, a minor or patch one too, as its checks ran against `main`. To take it:

1. Run `gh pr update-branch NUMBER`, so that the checks run against `develop`. If `develop` has nothing that `main` lacks, there is nothing to update.
2. Merge it with **Create a merge commit** once they pass.

Bringing it up to date like this does not count as work of yours to the daily run, unless you had to resolve a conflict. A fix like this never merges by itself, as its branch does not name `develop`. It is not yet known whether Dependabot keeps working with a pull request that was moved.

### Security fixes less than a week old

uv and pnpm take no package less than a week old, so a Python or web security fix that new can't be locked until you let it through. You can wait until it is a week old, then re-run the checks of Dependabot's pull request, or ask for it again. Or let it through, in a pull request of your own:

- **Python:** under `[tool.uv]` in `pyproject.toml`, add `NAME = false` to `exclude-newer-package` (`exclude-newer-package = { NAME = false }` if there is none). Then run `uv lock --upgrade-package NAME`, after changing its pin in `pyproject.toml` if it has one.
- **Web:** in `web/pnpm-workspace.yaml`, list the exact version under `minimumReleaseAgeExclude` (`- NAME@VERSION`). Then run `pnpm --dir web update NAME@VERSION` for a package that `web/package.json` names, or `pnpm --dir web update NAME` for an indirect one.

If uv or pnpm then refuses another young version that the fix needs, let that one through the same way. Take the exemptions out once the versions are a week old: until then, both tools refuse the lock file without them.

### Raising Node, pnpm, uv or Python

Dependabot does not raise these in all their files, so raise one by hand, in a pull request to `develop`, in every file that names its version:

- **Node** (`24.24.0`): `web/.node-version`, which CI reads for `setup-node`; `engines.node` in `web/package.json`; and the `node` image of the `web` stage in `Dockerfile`, with its digest.
- **pnpm** (`12.30.1`): `packageManager` and `engines.pnpm` in `web/package.json`, which CI's pnpm setup reads; `npm install --global pnpm@…` in `Dockerfile`; and `web/pnpm-lock.yaml`, which names pnpm under `packageManagerDependencies`. Run `pnpm --dir web install` to rewrite it.
- **uv** (`0.14.0`): `UV_VERSION` in `.github/workflows/ci.yml`; the `version` of `setup-uv` in `.github/workflows/prepare-release.yml`; and the `uv` image in `Dockerfile`, with its digest.
- **Python** (`3.14`): `requires-python` and mypy's `python_version` in `pyproject.toml`; `PYTHON_VERSION` in `.github/workflows/ci.yml`; the `python-version` of `setup-uv` in `.github/workflows/prepare-release.yml`; the `python` image in `Dockerfile`, with its digest; `requires-python` in `uv.lock`, which `uv lock` rewrites; and the comment in `.github/dependabot.yml` that names 3.14.
- **TypeScript** (`7.1.2`, and `6.0.2` of its compatibility package): both in `web/package.json`; run `pnpm --dir web install` to rewrite `web/pnpm-lock.yaml`. TypeScript 7 has no JavaScript API of the old kind, which `typescript-eslint` and `openapi-typescript` need. So `@typescript/native` is TypeScript 7, whose `tsc` checks the types, and `typescript` is `@typescript/typescript6`, which gives those two the API of 6.0. Once both work with 7, make `typescript` the real package again and remove the other.

### Let updates merge by themselves

Nothing acts until these steps are done, in this order. The App's private key never goes into chat, into a file of the repository or into a log.

1. **Make the App.** In your account's **Settings**, **Developer settings**, **GitHub Apps**, make one that is private, with no webhook, and with **Contents**, **Pull requests** and **Workflows** set to read and write. Install it on `rgoshen/tankobox` only, and generate a private key.
2. **Make the environment `automation`**, in the repository's **Settings**, **Environments**. Under **Deployment branches and tags**, choose **Selected branches and tags** and add only `main`. Add the App's client ID as the variable `AUTOMATION_CLIENT_ID`. Add the key as the secret `AUTOMATION_PRIVATE_KEY` with `gh secret set AUTOMATION_PRIVATE_KEY --env automation < key.pem`, then delete `key.pem`.
3. **Allow auto-merge**, in **Settings**, **General**, **Pull Requests**.
4. **Require the thirteen CI checks on `develop`**, in the ruleset **Develop takes pull requests** (30535938). They are the checks `main` requires, which are the job names in `ci.yml`: `ruff check`, `ruff format`, `mypy`, `pytest`, `pip-audit`, `web app`, `pnpm audit`, `container (amd64)`, `container (arm64)`, `browser tests (chromium)`, `browser tests (firefox)`, `browser tests (webkit)` and `timings (20,000 comics)`. A ruleset can require a check only once its branch has the job, or pull requests wait for a result that never comes. Until they are required, auto-merge would not wait for CI. Then read the ruleset back: its bypass list still holds only deploy keys.
5. **Let `dependency-updates.yml` run.** GitHub blocks `pull_request_target`, the event it runs on, in public repositories unless an Actions policy of the repository allows it. Without this step no update is ever rated or merged. A policy's event rule lists what is allowed, so make this one for that file only: a rule for all workflows would block `push`, `pull_request` and `schedule`. In **Settings**, **Actions**, **Policies**, make a policy that is **Active**, targets only the workflow `.github/workflows/dependency-updates.yml`, and restricts events to `pull_request_target`. Or make it from a terminal:

   ```bash
   gh api repos/rgoshen/tankobox/actions/policies --method POST --input - <<'JSON'
   {
     "name": "Dependency updates run on pull_request_target",
     "enforcement": "active",
     "conditions": {
       "workflow_path": {
         "include": [".github/workflows/dependency-updates.yml"],
         "exclude": []
       }
     },
     "rules": [
       {
         "type": "restrict_action_events",
         "parameters": { "allowed_events": ["pull_request_target"] }
       }
     ]
   }
   JSON
   ```

   Read it back with `gh api repos/rgoshen/tankobox/actions/policies/ID`, with the `id` that was returned: it must name that one file. Then check that the other workflows still run: CI and the pull request checks on the next pull request, and after a push.
6. **Keep `main` the default branch**, in **Settings**, **General**. A workflow that runs on a schedule or on `pull_request_target`, and Dependabot's settings, are read from the default branch, so a change to one of them counts once it is in `main`. Adding the settings there by other means than a merge seems to start no first check by itself: press **Check for updates** for each file under **Insights**, **Dependency graph**, **Dependabot**, or merge a change to `.github/dependabot.yml`, or wait for the weekly run.

## Make a release

The version is one number, `MAJOR.MINOR.PATCH`. It is worked out from the titles of the pull requests merged since the last release:

- **MAJOR:** people must act, for example change a setting or move folders by hand (`!`). Before 1.0.0, such a release raises MINOR instead.
- **MINOR:** there are new things (`feat:`).
- **PATCH:** there are only fixes (`fix:` or `perf:`).

Only the pull request for a `bugfix/merge-X.Y.Z` branch, which **Publish release** may open with the built-in token, needs **Settings**, **Actions**, **General**, **Allow GitHub Actions to create and approve pull requests** to be on. The other workflows open their pull requests with the App's key, set up in [Let updates merge by themselves](#let-updates-merge-by-themselves).

Every day at 06:41 UTC, **Prepare release** looks at the updates merged to `develop` since the last release, and at what `main` has that `develop` lacks. Then:

- If a Dependabot update titled `fix(deps)` was merged, which people will notice, and nothing of your own is waiting, it opens a release that merges by itself once its checks pass. **Publish release** then publishes it, as a patch. Other changes in it (`docs:`, `ci:`, `build(deps)` updates) do not stop it.
- If a `fix(deps)` update was merged and something of your own is waiting, it opens a release that waits for you.
- If only `build(deps)` updates were merged, which nobody will notice, and nothing of your own is waiting, it brings `main` to `develop` by a pull request that merges by itself. No version is raised and nothing is published.
- Otherwise it does nothing. Your own work without a `fix(deps)` update is not released by the daily run: prepare that release by hand.

What is waiting for you: a `feat:`, `fix:` or `perf:` pull request that you made, or any breaking change (`!`), an update's included; a pull request from a `dependabot/` branch that someone changed (merging `develop` into it without a conflict is no change); a title that does not say what it is; a new database migration; a commit that no pull request made; a fix that is in `main` but not in `develop`.

While a `hotfix/` branch is on GitHub, the daily run prepares nothing and says so in a warning, as a release then would take the hotfix's version. A release by hand does not look, so don't prepare one then. While a release pull request is open, the daily run does nothing, unless one that should merge by itself is not set to, or is more than six hours old. Then it fails, as it does for the other cases listed in [If the daily run fails](#if-the-daily-run-fails).

The release check does not look at the known security faults that `TODO.md` lists under "Check again before a release". The image scan in **Publish release** still runs.

To stop a release that merges by itself, close its pull request and delete its branch, because a run by hand fails while the branch exists. After a closed release, another opens only for a `fix(deps)` update that the closed one did not have, and it waits for you if your own work is waiting. An update merged while the closed one was open counts, so the next daily run may open one at once. After a closed level pull request, any update that it did not have does: a `build(deps)` one brings `main` level if nothing of yours waits, and a `fix(deps)` one opens a release. The daily run reads what the closed one had from the last release pull request that was closed. If the daily run got stuck on a release, close it and fix the cause; the next release then comes as described here.

By hand, **Prepare release** always opens a release that waits for you, and it needs the App and the `automation` environment too. It stops with "Nothing to release" when nothing that people would notice was merged since the last release, unless you give a version. Running it by hand works only for a release, never to bring `main` level:

1. On GitHub, open **Actions**, **Prepare release**, and press **Run workflow**. Leave the version empty, or give one to choose it yourself, as for 1.0.0. From a terminal:

   ```bash
   gh workflow run prepare-release.yml
   ```

   It sets the version everywhere, writes the changelog, and opens a pull request to `main` from `release/X.Y.Z`. To take in something merged later, close that pull request, delete its branch and run the workflow again.

2. Its checks start by themselves, as the workflow opens it with a key of the App. Read the changelog and change it on that branch if it should say more. Look again at the known security faults that `TODO.md` lists under "Check again before a release", and at the status column of the [roadmap](README.md#roadmap).
3. Merge it with **Create a merge commit**. That starts **Publish release**, which:

   - builds the image for Intel/AMD and ARM, and tests and scans both
   - publishes them as `ghcr.io/rgoshen/tankobox`, signed, with the tags `X.Y.Z`, `X.Y` and `latest`
   - tags the commit and publishes the release on GitHub, with its part of the changelog
   - moves `develop` to the release, so that the two branches are the same. If `develop` has newer work, or can't be moved, it opens a pull request that brings the release back instead

4. If it opened a `bugfix/merge-X.Y.Z` pull request, press **Approve workflows to run** on it, as GitHub does not start CI for a pull request that the built-in token opened. Then merge it with a merge commit. The next release can't be prepared without it, and until it is merged the daily run fails. GitHub then shows `develop` as ahead of `main` until the next release. If `SUMMARY.md` conflicts, keep both sides, with the newest on top.

### Bring `main` level by hand

For a change that must reach `main` before the next release, such as one to Dependabot's settings or to a workflow. It publishes nothing, as the version has its tag. It brings all that `develop` has.

```bash
git fetch origin
git push origin origin/develop:refs/heads/release/X.Y.Z   # X.Y.Z is the version there now
gh pr create --base main --head release/X.Y.Z --title "chore: bring develop to main" --body ""
```

Merge it with **Create a merge commit** once its checks pass, and delete the branch.

### If the daily run fails

The daily run fails, with the reason in its log, in these cases:

- **`release/X.Y.Z` has no open pull request to `main`.** Delete the branch, or open a pull request to `main` from it. This is also what an **open the pull request** job leaves behind if it fails after making the branch. If it fails before that, there is no branch, and the run fails in that job. In both cases check that the App is installed, that its key is the secret `AUTOMATION_PRIVATE_KEY`, and that the `automation` environment has the variable `AUTOMATION_CLIENT_ID`. Then delete the branch: the next daily run prepares the release again.
- **The pull request of `release/X.Y.Z` is not set to merge by itself.** Press **Enable auto-merge** on it, or close it and delete its branch.
- **The pull request has not merged in six hours.** It should merge by itself. Look at it for a failed check or a conflict. If it can't merge, close it and delete its branch.
- **`X.Y.Z` is not published yet.** `main` has that version but no tag: see [If publishing fails](#if-publishing-fails).
- **`X.Y.Z` is not in this branch.** `develop` lacks the last release. Look first at the last **Publish release** run: if its "release" job failed, run its failed jobs again (**Re-run failed jobs**), which makes the release on GitHub and brings it back to `develop` too (see [If publishing fails](#if-publishing-fails)). Otherwise merge the `bugfix/merge-X.Y.Z` pull request, as in step 4 above. If there is none, push `main` to a branch of that name (`git push origin origin/main:refs/heads/bugfix/merge-X.Y.Z`, after `git fetch`) and open the pull request to `develop` yourself, with the title `chore: merge release X.Y.Z back to develop`.

Running **Prepare release** by hand also fails while a `release/` branch exists: merge its pull request, or close it and delete the branch.

GitHub turns off the scheduled workflows of a public repository after 60 days without activity, **Image scan** too. Then nothing runs, so nothing fails to tell you. Turn each on again on the **Actions** page, by picking the workflow and pressing **Enable workflow**, or from a terminal with `gh workflow enable prepare-release.yml`, and the same for `image-scan.yml`.

### Let a release move develop

`develop` takes only pull requests, so the workflow needs a key that may push to it. Without the key, every release opens the pull request instead.

The same key pushes the release's tag and the `bugfix/merge-X.Y.Z` branch. GitHub does not let the built-in token make a tag, a branch or a release for a commit whose workflows differ from those on `main`, the default branch, as when a later release is merged while this one is being published. Without the key, they are pushed with the built-in token, which works only while the workflows are the same.

To set it up, once:

1. Outside the repository, make a key pair with no passphrase: `ssh-keygen -t ed25519 -N "" -C "tankobox: move develop" -f develop-key`.
2. In **Settings**, **Deploy keys**, add `develop-key.pub` with **Allow write access**.
3. In **Settings**, **Environments**, make one named `develop`. Under **Deployment branches and tags**, choose **Selected branches and tags** and add only `main`. Add the content of `develop-key` as an environment secret named `DEVELOP_DEPLOY_KEY`.
4. Delete both files.
5. In **Settings**, **Rules**, **Rulesets**, keep two rulesets for `develop`. One refuses deletions and force pushes, with nobody on its bypass list. The other asks for a pull request and its checks, with **Deploy keys** on its bypass list. The key can then add to `develop`, but not rewrite or delete it.

Every deploy key with write access gets past the second ruleset, so don't add another one. Leave the bypass list of `main` empty.

### If publishing fails

- **Something that passes, such as a lost connection:** run only the failed jobs again (**Re-run failed jobs**). Don't run all of them again: that builds a different image, and the workflow refuses to replace a version that is already published.
- **A fault that the tests or the scan found:** nothing was published, so the version is still free. Fix it on `hotfix/X.Y.Z` with the **same** version, from `main`, without running the script, and add a line to that version in `CHANGELOG.md`. Merging it to `main` publishes it.
- **Only the "release" job:** the image is published, and the tag or the release on GitHub is missing. Read the job's log, fix the cause and run the failed jobs again, not all of them: unless the tag is already there, a run of all of them builds a different image, which is refused. If the tag is there, such a run only makes what is missing on GitHub. It does not open the `bugfix/merge-X.Y.Z` pull request, so if `develop` has newer work, open that yourself, as in [If the daily run fails](#if-the-daily-run-fails). A tag that GitHub refused because of the workflows means that the deploy key of [Let a release move develop](#let-a-release-move-develop) is not set up. If the job still can't, make the release by hand, with `gh release create vX.Y.Z --target` and the commit that was published, and its part of `CHANGELOG.md` as the notes. Your sign-in needs the `workflow` scope for that if the workflows have changed since (`gh auth refresh -s workflow`).

Never move a tag.

### Check a published image

It can be pulled, and it is signed:

```bash
docker pull ghcr.io/rgoshen/tankobox:X.Y.Z
```

```bash
gh attestation verify oci://ghcr.io/rgoshen/tankobox:X.Y.Z --repo rgoshen/tankobox
```

### An urgent fix to a release

Branch from `main` as `hotfix/X.Y.Z`, with the next PATCH, and push the branch at once: the daily run can see only a branch that is on GitHub, and would otherwise release updates under the same version. Delete the branch once it is merged, or if you give the fix up, as the daily run prepares nothing while it is there. Make the fix, then set the version:

```bash
uv run python .github/scripts/prepare_release.py X.Y.Z
```

It leaves a section for the fix in `CHANGELOG.md`. Write its lines there, as CI fails while it is empty, then open a pull request to `main`. From step 3 on, it is like any release. If a release pull request is open at the time, close it and delete its branch, and prepare it again by hand once the fix is back in `develop`, as the daily run does not open it again for the same updates.

A fix that reached `main` with a new version is moved to `develop` by **Publish release**, or a `bugfix/merge-X.Y.Z` pull request brings it there. Until that is merged, the daily run fails. A fix that reached `main` without a new version, while `develop` has newer work, is not published, and no pull request brings it back: bring `main` into `develop` by a pull request of your own. Until then it is not in the changelog of the next release, and that release waits for you.

## Never commit

The repository is public. Do not commit keys, passwords, comic files, or titles and paths from a real library. Test comics are generated (`tests/factories.py`).

## Licence

Tankobox is under the [GNU Affero General Public License, version 3](LICENSE) (`AGPL-3.0-only`). By sending a pull request you agree that your change is under it too, and say that you have the right to give it.

A new dependency's licence must be compatible with that one: MIT, BSD, ISC, Apache-2.0, LGPL and GPL-3.0 are. Don't copy code from a project whose licence you don't know.
