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
- The timing test makes 20,000 comics and runs in Chromium only. Leave it out with `--grep-invert @scale`.
- A failed test leaves a screenshot and a trace in `web/test-results/`.
- On one Mac, Firefox would not start from the terminal it was run in ("Could not find profile folder"). Running with `CFFIXED_USER_HOME` set to an empty folder fixed it. The cause was not found.

## How to work

- Nothing is committed straight to `main` or `develop`. Branch from `develop`, and name the branch by what it is for. GitHub refuses a pull request from a branch with any other name:

  | Branch | For | Goes to |
  |---|---|---|
  | `feature/short-name` | something new, documents and upkeep included | `develop` |
  | `bugfix/short-name` | a fix that waits for the next release | `develop` |
  | `release/X.Y.Z` | a [release](#make-a-release) | `main` |
  | `hotfix/X.Y.Z` | an urgent fix to a release | `main` |

  A short name is lower-case letters, digits, hyphens and dots. A `spike/` branch is for trying something out, and is never merged.
- Write the failing test first. A bug gets a test that shows it before the fix.
- Keep commits and pull requests small. Use [Conventional Commits](https://www.conventionalcommits.org/), with no co-author or AI-generation lines.
- Add an entry at the top of `SUMMARY.md` with every commit.
- The title of a pull request is a Conventional Commit too, and GitHub refuses any other. `feat:`, `perf:` and `fix:` titles become the lines of the changelog, so write them for people who run Tankobox. They also decide the next version. Add `!`, as in `feat!:`, when people must act on the change. A fix to something that is not released yet is a `chore:` or `refactor:`. Don't edit `CHANGELOG.md` yourself.
- Merge with **Create a merge commit**. The changelog is read from merge commits, so the rulesets of `main` and `develop` allow nothing else.
- To take back a merged pull request, revert it on a `bugfix/` branch of your own, as the names that GitHub's **Revert** button gives are refused. If it was not released yet, take its line out of the changelog in the release pull request.
- A database change is a new migration (`uv run alembic revision -m "..."`), with `infrastructure/tables.py` to match.
- Web dependencies must be at least a week old and run no install script.

## Send a pull request

For anything larger than a small fix, open an issue first, so that we agree on it before you do the work.

1. Fork the repository, and branch from `develop`.
2. Make the change, with its tests and documents, as [above](#how-to-work).
3. Run the [checks](#checks).
4. Open the pull request to `develop`. Say what changes, why, and what could go wrong. Add a picture if it changes how something looks.

CI must pass, and the maintainer reviews and merges it.

## Make a release

The version is one number, `MAJOR.MINOR.PATCH`. It is worked out from the titles of the pull requests merged since the last release:

- **MAJOR:** people must act, for example change a setting or move folders by hand (`!`). Before 1.0.0, such a release raises MINOR instead.
- **MINOR:** there are new things (`feat:`).
- **PATCH:** there are only fixes (`fix:` or `perf:`).

The workflows can open their pull requests only while **Settings**, **Actions**, **General**, **Allow GitHub Actions to create and approve pull requests** is on.

1. On GitHub, open **Actions**, **Prepare release**, and press **Run workflow**. Leave the version empty, or give one to choose it yourself, as for 1.0.0. From a terminal:

   ```bash
   gh workflow run prepare-release.yml
   ```

   It sets the version everywhere, writes the changelog, and opens a pull request to `main` from `release/X.Y.Z`. To take in something merged later, close that pull request, delete its branch and run the workflow again.

2. In that pull request, press **Approve workflows to run**, as GitHub doesn't start CI by itself for a pull request that a workflow opened. Read the changelog and change it on that branch if it should say more. Look again at the known security faults that `TODO.md` lists under "Check again before a release", and at the status column of the [roadmap](README.md#roadmap).
3. Merge it with **Create a merge commit**. That starts **Publish release**, which:

   - builds the image for Intel/AMD and ARM, and tests and scans both
   - publishes them as `ghcr.io/rgoshen/tankobox`, signed, with the tags `X.Y.Z`, `X.Y` and `latest`
   - tags the commit and publishes the release on GitHub, with its part of the changelog
   - moves `develop` to the release, so that the two branches are the same. If `develop` has newer work, or can't be moved, it opens a pull request that brings the release back instead

4. If it opened that last pull request, merge it too, with a merge commit. The next release can't be prepared without it. GitHub then shows `develop` as ahead of `main` until the next release. If `SUMMARY.md` conflicts, keep both sides, with the newest on top.

### Let a release move develop

`develop` takes only pull requests, so the workflow needs a key that may push to it. Without the key, every release opens the pull request instead. To set it up, once:

1. Outside the repository, make a key pair with no passphrase: `ssh-keygen -t ed25519 -N "" -C "tankobox: move develop" -f develop-key`.
2. In **Settings**, **Deploy keys**, add `develop-key.pub` with **Allow write access**.
3. In **Settings**, **Environments**, make one named `develop`. Under **Deployment branches and tags**, choose **Selected branches and tags** and add only `main`. Add the content of `develop-key` as an environment secret named `DEVELOP_DEPLOY_KEY`.
4. Delete both files.
5. In **Settings**, **Rules**, **Rulesets**, keep two rulesets for `develop`. One refuses deletions and force pushes, with nobody on its bypass list. The other asks for a pull request and its checks, with **Deploy keys** on its bypass list. The key can then add to `develop`, but not rewrite or delete it.

Every deploy key with write access gets past the second ruleset, so don't add another one. Leave the bypass list of `main` empty.

### If publishing fails

- **Something that passes, such as a lost connection:** run only the failed jobs again (**Re-run failed jobs**). Don't run all of them again: that builds a different image, and the workflow refuses to replace a version that is already published.
- **A fault that the tests or the scan found:** nothing was published, so the version is still free. Fix it on `hotfix/X.Y.Z` with the **same** version, from `main`, without running the script, and add a line to that version in `CHANGELOG.md`. Merging it to `main` publishes it.
- **Only the "release" job, after `main` has moved on:** GitHub may refuse to let the workflow make the tag. Make the release by hand, with `gh release create vX.Y.Z --target` and the commit that was published.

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

Branch from `main` as `hotfix/X.Y.Z`, with the next PATCH, and make the fix. Then set the version:

```bash
uv run python .github/scripts/prepare_release.py X.Y.Z
```

It leaves a section for the fix in `CHANGELOG.md`. Write its lines there, as CI fails while it is empty, then open a pull request to `main`. From step 3 on, it is like any release. If a release pull request is open at the time, close it and delete its branch, and prepare it again once the fix is back in `develop`.

## Never commit

The repository is public. Do not commit keys, passwords, comic files, or titles and paths from a real library. Test comics are generated (`tests/factories.py`).

## Licence

Tankobox is under the [GNU Affero General Public License, version 3](LICENSE) (`AGPL-3.0-only`). By sending a pull request you agree that your change is under it too, and say that you have the right to give it.

A new dependency's licence must be compatible with that one: MIT, BSD, ISC, Apache-2.0, LGPL and GPL-3.0 are. Don't copy code from a project whose licence you don't know.
