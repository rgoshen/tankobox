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
- A pull request that changes something for people who run Tankobox adds a line under **Unreleased** in `CHANGELOG.md`, in words for them.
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

The version is one number, `MAJOR.MINOR.PATCH`. Tankobox is an app, so choose by what a release asks of the people who run it:

- **MAJOR:** they must act, for example change a setting or move folders by hand.
- **MINOR:** there are new things.
- **PATCH:** there are only fixes.

Before 1.0.0, a MINOR release may also need action, and the changelog says so. A release that upgrades the database says so in the changelog, as there is no way back without a backup.

In the commands below, put the new number in place of `X.Y.Z`.

**The first release, 0.1.0, differs in three ways:**

- The number is already in place, so leave out steps 2 and 3.
- In step 4, move anything under **Unreleased** into the section for 0.1.0, and replace the word after that section's heading with the date.
- After step 7, make the published image public, as that step says.

**An urgent fix to a release** starts from `main` instead of `develop`. In step 1, use `main` in place of `develop` and `hotfix/X.Y.Z` in place of `release/X.Y.Z`, and make the fix there, with its line under **Unreleased** in `CHANGELOG.md`. Then follow the other steps with that branch name.

1. Branch from `develop`:

   ```bash
   git switch develop
   ```

   ```bash
   git pull --ff-only
   ```

   ```bash
   git switch -c release/X.Y.Z
   ```

2. Set the version in `pyproject.toml` and `uv.lock`:

   ```bash
   uv version X.Y.Z --no-sync
   ```

3. Set the same number in two more places: the default of `ARG VERSION` in the `Dockerfile`, and the `image` line of `compose.example.yml`.
4. In `CHANGELOG.md`, rename **Unreleased** to `## [X.Y.Z] - YYYY-MM-DD`, with today's date, and add an empty `## [Unreleased]` above it.
5. Run the [checks](#checks). Look again at the known security faults that `TODO.md` lists under "Check again before a release", and update what it says. Bring the status column of the [roadmap](README.md#roadmap) up to date. Then add the entry to `SUMMARY.md`.
6. Commit, push and open a pull request to `main`:

   ```bash
   git commit -am "chore: release X.Y.Z"
   ```

   ```bash
   git push -u origin release/X.Y.Z
   ```

   ```bash
   gh pr create --base main --title "chore: release X.Y.Z" --body "Release X.Y.Z. See CHANGELOG.md."
   ```

7. Merge it with **Create a merge commit**, not by squashing or rebasing, or `main` and `develop` no longer share their history. Before you tag it, scan the image for known faults, as a version that fails the scan later is used up:

   ```bash
   gh workflow run image-scan.yml --ref main
   ```

   When that run has passed (`gh run list --workflow image-scan.yml`), tag the merge on `main`:

   ```bash
   git switch main
   ```

   ```bash
   git pull --ff-only
   ```

   ```bash
   git tag -a vX.Y.Z -m "Tankobox X.Y.Z"
   ```

   ```bash
   git push origin vX.Y.Z
   ```

   The tag starts the **Publish image** workflow. It builds the image for Intel/AMD and ARM, tests and scans both, and only then publishes them as `ghcr.io/rgoshen/tankobox`, with the tags `X.Y.Z`, `X.Y` and `latest`. Wait for it to pass. If the command finds no run yet, try it again after a few seconds:

   ```bash
   gh run watch --exit-status "$(gh run list --workflow publish.yml --branch vX.Y.Z --limit 1 --json databaseId --jq '.[0].databaseId')"
   ```

   If it fails because of something that passes, such as a lost connection, or while signing, run only the failed jobs again. `gh run list --workflow publish.yml` shows the run's ID, a long number:

   ```bash
   gh run rerun RUN_ID --failed
   ```

   Don't run all of its jobs again: that builds a different image, and the workflow refuses to replace a version that is already published. For a fault in the code, raise PATCH and make a new release. Never move a tag that has been pushed, and don't run an old release's jobs once a newer one is out, as `latest` would go back.

   **After the first release only,** make the image public, or nobody else can pull it: GitHub makes every new package private. Open [the package](https://github.com/users/rgoshen/packages/container/package/tankobox), then **Package settings**, **Change visibility**, **Public**. It can't be made private again.

   Check that it can be pulled without signing in, and that it is signed:

   ```bash
   docker logout ghcr.io
   ```

   ```bash
   docker pull ghcr.io/rgoshen/tankobox:X.Y.Z
   ```

   ```bash
   gh attestation verify oci://ghcr.io/rgoshen/tankobox:X.Y.Z --repo rgoshen/tankobox
   ```

8. Publish the release on GitHub, with that version's part of the changelog as its notes:

   ```bash
   awk '/^## /{found = index($0, "## [X.Y.Z]") == 1; next} found' CHANGELOG.md > /tmp/tankobox-notes.md
   ```

   ```bash
   gh release create vX.Y.Z --verify-tag --title "X.Y.Z" --notes-file /tmp/tankobox-notes.md
   ```

9. Bring `main` back into `develop`, from a branch of its own, as `SUMMARY.md` and `CHANGELOG.md` may conflict with newer work:

   ```bash
   git switch develop
   ```

   ```bash
   git pull --ff-only
   ```

   ```bash
   git switch -c bugfix/merge-X.Y.Z
   ```

   ```bash
   git merge --no-ff main
   ```

   If it stops at a conflict, keep both sides, with the newest on top, and run `git commit -a`. Even if it doesn't, open `CHANGELOG.md`: Git can put a line that was added to `develop` since step 1 under the released version. Move any such line back under **Unreleased**, and commit that. Push the branch, open a pull request to `develop`, and merge that with a merge commit too:

   ```bash
   git push -u origin bugfix/merge-X.Y.Z
   ```

   ```bash
   gh pr create --base develop --title "chore: merge release X.Y.Z back to develop" --body "Brings the release back to develop."
   ```

## Never commit

The repository is public. Do not commit keys, passwords, comic files, or titles and paths from a real library. Test comics are generated (`tests/factories.py`).

## Licence

Tankobox is under the [GNU Affero General Public License, version 3](LICENSE) (`AGPL-3.0-only`). By sending a pull request you agree that your change is under it too, and say that you have the right to give it.

A new dependency's licence must be compatible with that one: MIT, BSD, ISC, Apache-2.0, LGPL and GPL-3.0 are. Don't copy code from a project whose licence you don't know.
