# Contributing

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

- Branch from `develop`: `feature/`, `bugfix/` or `spike/`. Nothing is committed straight to `main` or `develop`.
- Write the failing test first. A bug gets a test that shows it before the fix.
- Keep commits and pull requests small. Use [Conventional Commits](https://www.conventionalcommits.org/), with no co-author or AI-generation lines.
- Add an entry at the top of `SUMMARY.md` with every commit.
- A database change is a new migration (`uv run alembic revision -m "..."`), with `infrastructure/tables.py` to match.
- Web dependencies must be at least a week old and run no install script.

## Never commit

The repository is public. Do not commit keys, passwords, comic files, or titles and paths from a real library. Test comics are generated (`tests/factories.py`).

## Licence

No licence has been chosen yet.

See [ARCHITECTURE.md](ARCHITECTURE.md) for how the code is laid out.
