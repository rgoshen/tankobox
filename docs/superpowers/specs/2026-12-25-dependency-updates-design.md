# Automatic dependency updates: design

Status: approved by Rick, 2026-12-25. Items marked **(call)** are the author's choices, not Rick's.

## Why

Nothing raises Tankobox's dependencies or base images today. Rick wants minor and patch updates to merge into `develop` by themselves, `main` to follow, and a release to go out when one is needed.

**Goals:** no clicks for a routine update, from Dependabot's pull request to the published image. Nothing merges with a failing check.

**Not goals:** merging major updates; releasing Rick's own features without Rick; changing how a release is built, tested and published.

**It has failed if** an update ships unreleased features or a database upgrade that Rick did not release, or if a pull request's code can reach the key that merges.

## What happens

1. **Dependabot opens pull requests to `develop`**, weekly, for Python, the web app, the Dockerfile and GitHub Actions. Minor and patch updates are grouped, and a major one comes alone **(call)**. No patch, minor or major version is proposed until it is 7 days old (Rick, 2026-12-25), as `web/pnpm-workspace.yaml` already asks. uv asks the same in `pyproject.toml` (`exclude-newer`), so that the week covers indirect Python packages too. Dependabot does not hold security fixes back, and Rick chose the default branch so that they arrive without the wait. But a Python or web one less than a week old can't be locked until a person exempts it (see "Limits and risks").
2. **Minor and patch updates merge** when all nine CI checks and the two pull request checks pass. A failing one stays open. A major one is always reviewed and merged by a person, a security fix included (Rick, 2026-12-25). So is one that Dependabot can't rate, except a new digest of the same image tag, which counts as a patch **(call)**. So is one whose changed `uv.lock` or `web/pnpm-lock.yaml` gives a package a major version it did not have, a new package included, as Dependabot names only what it raised and not what had to move with it (Rick, 2026-12-26). A major version is the number before the first dot.
3. **Once a day, a workflow looks at what was merged** since the last release:

   | Merged since the last release | What it does |
   |---|---|
   | Nothing new | Nothing |
   | Only development tools and Actions | Brings `main` level with `develop`. No version, nothing published |
   | Runtime packages or base images, and nothing else that people would notice | Prepares a patch release and merges it when its checks pass. "Publish release" does the rest |
   | Also a `feat`, `fix` or `perf` of Rick's, a breaking change or a database migration | With a runtime update: opens the release pull request and leaves it for Rick. Otherwise nothing |

4. A release pull request that Rick closes stays closed until a runtime update that was not in it is merged **(call)**. That is read from its last commit, not from the time it was closed, as an update merged while it was open is not in it either.
5. A hotfix goes first: while a `hotfix/*` branch is on GitHub, the daily run prepares nothing and warns, as a release then would take the hotfix's version.

Whether a release is needed is read from titles, as now: Dependabot names runtime updates `fix(deps):` and the rest `build(deps):`. `cliff.toml` does not change.

## What changes

- **`.github/dependabot.yml`**, new.
- **A workflow for Dependabot's pull requests**, new. It runs from `develop`, never checks out or runs the pull request's code, and confirms that Dependabot wrote and signed the commits. It asks GitHub what the dependencies are at the two ends of the pull request (the dependency review API, which needs only to read the contents), and leaves it for a person for the lock files as step 2 says, or if it lists no change of a lock file that changed. It puts package names such as `@types/node` in backticks, as they fail the title check and would notify strangers from the release notes. Then it turns on auto-merge.
- **A daily workflow**, new, for step 3. It uses `prepare_release.py`. What to do is decided by a script with tests. Its job may push and says what is merged, so it runs nothing that updates itself unread: the script runs on the runner's own Python before anything is installed, and only `git-cliff`, from a dependency group of its own, is installed to prepare a release.
- **`check-branch-name.sh`** allows `dependabot/...` into `develop`, never into `main`.
- **`publish.yml`** also moves `develop` to `main` when nothing was published, so that neither branch is shown as ahead. It pushes the tag and the merge branch with the deploy key, as the built-in token may not make a ref where the workflows differ from the default branch's.
- **`CONTRIBUTING.md`, `CLAUDE.md`, `AGENTS.md`** and the note in `TODO.md` that says there is no Dependabot.

## Settings on GitHub

- `develop` becomes the default branch (Rick, 2026-12-25; replaced on 2026-12-27, see `2026-12-27-main-default-branch-design.md`). Dependabot opens security fixes only against that one.
- `develop` requires the nine CI checks too. Auto-merge waits only for required checks. Rick's own pull requests to `develop` then need them as well.
- **Allow auto-merge** is turned on.
- An Actions policy lets the workflow for Dependabot's pull requests run on `pull_request_target`, which GitHub blocks in public repositories by default. It covers that one file, as the events of a policy are the only ones allowed: one for all workflows would block the rest.
- A private GitHub App, installed on this repository only, may write contents, pull requests and workflows. Rick makes it in the browser. Its key is in an environment that only runs on `develop` can use. It is on no bypass list, so it must pass the same checks as Rick.

## Approaches

- **A GitHub App (chosen).** Short-lived tokens, for this repository only. Costs a one-time setup by Rick.
- **The built-in token.** No setup. But CI of a release pull request waits for a click, and merging it does not start "Publish release", so it can't be automatic.
- **A personal access token.** Quicker to make. But it acts as Rick, lasts until it expires, and stops everything when it does.

What to do when `develop` has unreleased work of Rick's: wait for Rick (chosen, 2026-12-25), or always release.

## Limits and risks

- A bad version that passes every test after a week in public is published with nobody looking. The tests, the image scan and the week are the protection. To stop it all, uninstall the App.
- An Actions update can change a step that publishes, or one that holds a key. Actions used beside the App's key, or beside the deploy key that moves `develop`, therefore wait for Rick **(call)**.
- `py7zr` and `rarfile` are pinned because the code uses parts of them that are not documented. `git-cliff` and `astral-sh/setup-uv` run where releases are prepared. Updates of these four wait for Rick **(call)**.
- Node, pnpm and uv are each named in several files, and Dependabot would not change them all. Those updates wait for Rick **(call)**. Making each one number is later work. A new Python (3.15) is named in even more places and is not proposed for the image at all, as it would hide the new digests of 3.14 **(call)**.
- A Python or web security fix that is less than a week old can't be locked, by uv's rule or pnpm's, until a person exempts it: `exclude-newer-package = { NAME = false }` in `pyproject.toml`, or the package or its exact version under `minimumReleaseAgeExclude` in `web/pnpm-workspace.yaml`. It does not merge before then.
- Before 1.0.0, a minor version of a package may break things. Only the tests guard against it.

## Tests

- The branch rule, the title change and the daily decision, one case for each row of the table and for step 4.
- `dependabot.yml`: every ecosystem, the week, the target and the titles.
- For real: the first Dependabot pull requests, then one bringing of `main` level, then one release, each watched to its end.
