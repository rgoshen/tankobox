# `main` as the default branch

Date: 2026-12-27. Status: approved by Rick, 2026-12-27.

## Intent

`tankobox` is set up like `task-tracker` (Rick, 2026-12-27): `main` is the default branch, and Dependabot's version updates still go to `develop`. GitHub's front page then shows what was released. This replaces the choice of 2026-12-25 to make `develop` the default.

## Goals

- `main` is the default branch, and `target-branch: develop` stays.
- Updates still merge and releases still come out as described in `2026-12-25-dependency-updates-design.md`, apart from security fixes (below).
- Nothing with a key runs code it did not run before.

## Not in this change

- Changing which updates merge by themselves, or the week they wait.
- Changes to `task-tracker`.

## Approaches for security fixes

Dependabot opens security fixes against the default branch only.

1. **Move them to `develop`** (picked by Rick). One path for every change, and `main` only gets releases. More to build.
2. Let `dependabot/` branches into `main`. Simplest, but merging one publishes nothing until a release is made, and `develop` lacks the fix until then.
3. Keep `develop` as default. Nothing to build, but not what Rick wants.

## Changes

1. **Environment `automation`** accepts `main` in place of `develop`. Scheduled and `pull_request_target` runs are now runs of `main`, so `develop` needs no access to the App's key.
2. **Prepare release** can no longer push `release/X.Y.Z` with the built-in token once `develop` has a changed workflow. The preparing job sends the release's commit to GitHub through its API, on no branch, and the job that holds the App's key makes the branch for it **(call)**. That job still checks out nothing and runs nothing of the repository. The deploy key is not used here: it can push to `develop` past its rules, and this workflow installs a tool.
3. **Dependency updates** also runs for Dependabot's pull requests to `main`, moves them to `develop` with the App's token, and leaves them for a person **(call)**. Their checks ran against `main`, and it is not known whether Dependabot keeps working with a moved pull request. So the person runs `gh pr update-branch` to run the checks against `develop`, then merges. The Actions policy stays as it is, as this is the same file.
4. **Documents and comments** that call `develop` the default: `CONTRIBUTING.md`, `CLAUDE.md`, `AGENTS.md`, `image-scan.yml`, `publish.yml`, `prepare-release.yml`, the earlier design. Image scan then builds `main`, the released code, not `develop` **(call)**.

## Order

1. Merge the changes to `develop`, then bring `main` level, so that `main` has the new workflows.
2. Add `main` to the environment, make `main` the default, then remove `develop` from the environment.
3. Check with the next update and the next daily run. To undo, make `develop` the default again and put it back in the environment.

## Limits

- Until one is seen, a minor or patch security fix no longer merges by itself.
- A workflow changed on `develop` takes effect only once it reaches `main`.

## Left to the builder

The API calls of change 2, and how the release's files pass between its jobs.
