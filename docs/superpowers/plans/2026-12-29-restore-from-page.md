# Restoring from the Page Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A backup can be restored from the Backups page, which waits while Tankobox is away and then says how it went.

**Architecture:** A route writes the same request as `tankobox restore`, and `tankobox serve` does the rest as in part 3. `GET /api/backups` also says whether a restore is under way and how the last one ended. The page asks for it every 2 s until the result with its number is there.

**Tech Stack:** Python 3.14, FastAPI, React 19 with TanStack Query 5 and Router, Vitest, Playwright. No new dependency.

**Spec:** `docs/superpowers/specs/2026-12-29-database-backups-design.md`, "What people see", "The routes", and "Building it", pull request 4.

**Issue:** 106, part 4 of 4: this finishes it. **Branch:** `feature/restore-from-page`. It starts from the branch of part 3, in the same worktree, without waiting for that to be merged. Its pull request goes to that branch, and to `develop` once part 3 is merged.

**Pull request title:** `feat: restore a backup from the Backups page`

**Needs:** parts 1 to 3 built. Names from `docs/superpowers/plans/2026-12-29-daily-backups-page.md` and `docs/superpowers/plans/2026-12-29-restore-at-start.md` are used here.

## Global Constraints

- No migration, no new setting, no new dependency. The web process writes the request and nothing else: it never touches `tankobox.db`.
- A route takes a name, matches it against the pattern and the listing, and never takes a path.
- The page asks every 2 s. After 5 minutes it says so, and goes on asking.
- No Restore button for a backup made by a newer version.
- Whether a backup is damaged is found when Restore is pressed, not in the list.
- UI text only in `web/src/strings.ts`, with ’ and … as there. WCAG 2.1 AA. Everything by keyboard. Call the server only through `api()`.
- After an API change: `pnpm --dir web gen:api`, and commit `api-types.ts`.
- `TODO.md` gets its entry before Task 1. Every commit has its `SUMMARY.md` entry first, and no co-author or AI lines. `CLAUDE.md` and `AGENTS.md` change together.

## Review Focus

Not named by the design, and likely to bite. Each has a test in the task given.

1. **A reverse proxy answers 502 or 504 while Tankobox is away.** That is "still away", not a failure (Task 2).
2. **The page is reloaded, or opened in another tab, during a restore.** It shows that one is under way, not a list with buttons (Task 2).
3. **A place in a comic was still waiting to be saved.** It must not be written over the restored progress (Task 2).
4. **The restore was so fast that the page never saw Tankobox away.** The result is still shown (Task 2).
5. **An old result.** One from last month must not greet everyone who opens the page (Task 1).

## Decisions made here

- **The last result is given for a day** after it was written, then no longer.
- **Two numbers that don't match.** If the list has neither a restore under way nor the result this page waits for, the page says that it did not finish and that the log says why. That happens only if the result could not be written.
- **After a restore every stored answer is dropped,** as after signing in, so that no page shows progress or libraries from before.
- **A failed restore is a result, not an error of the page:** it says why and that nothing has changed.
- **Other open tabs** keep what they show until they next ask. Events reconnect by themselves, as after any restart.

**Checked for this plan:** in TanStack Query 5, `refetchInterval` may be a function of the query and goes on after an error (its documentation). Waiting through a real restart was not tried before; Task 3 does it in three browsers.

## Files

| File | For |
|---|---|
| `src/tankobox/web/routes/backups.py` | The route, and what the list also says |
| `web/src/components/RestoreDialog.tsx` (new) | The question |
| `web/src/restore.ts` (new) | Asking, waiting, and what it came to |
| `web/src/routes/backups.tsx` | The button, the waiting, the result |
| `tests/e2e/restore.spec.ts` (new) | The whole of it, by keyboard |

---

### Task 1: The route

**Files:**
- Modify: `src/tankobox/web/routes/backups.py`, `src/tankobox/web/app.py`, `src/tankobox/application/restoring.py`, `web/src/api-types.ts` (generated)
- Test: `tests/integration/test_backups_api.py`, `tests/unit/test_restoring.py`

**Interfaces:**
- Consumes: `Restoring.ask`, `restoring_for`, `RestoreNotes`, `Outcome`, `Result`, `AlreadyAsked`, `RestoreError`, `NoRoom`.
- Produces: `app.state.restoring: Restoring`, and

```python
# application/restoring.py, in Restoring
    def under_way(self) -> str | None: ...      # the number of the request
    def last(self) -> Result | None: ...        # not one older than a day

# web/routes/backups.py
class RestoreAsked(BaseModel):
    id: str

class RestoreResult(BaseModel):
    id: str
    made_at: datetime | None    # when the backup was made, from its name
    outcome: Outcome
    signed_out: bool

# BackupList gets:
    restoring: str | None
    last_restore: RestoreResult | None
```

| Route | Function | Answers |
|---|---|---|
| `POST /api/backups/{name}/restore` | `restore_backup` | 202 `RestoreAsked`; 404 `backup_not_found`; 409 `restore_running`, `backup_damaged`, `backup_newer`; 507 `disk_full`; 503 `shutting_down` |

- [ ] **Step 1: Write the failing tests**

| Test | Asserts |
|---|---|
| `test_a_visitor_cannot_restore` | 401, and 403 for the admin without `X-Tankobox`, as other routes answer; no request is written |
| `test_a_restore_is_asked_for` | 202; `restore.json` has that number and name; the list's `restoring` is the number |
| `test_a_second_restore_is_refused` | 409 `restore_running`; the first request is unchanged |
| `test_each_reason_not_to_restore_has_its_code` | Unknown name, `..%2Ftankobox.db`, a link: 404. Noise, version `9999`, no room: `backup_damaged`, `backup_newer`, `disk_full`. No request is written |
| `test_the_last_result_is_told_for_a_day` | `last_restore` with the backup's time and outcome; at 25 hours old it is null |
| `test_a_broken_result_is_no_result` | `restore-result.json` is `{`: 200 and null |
| `test_the_worker_and_the_server_are_not_asked_to_do_anything` | No job is queued, and `tankobox.db` has the same rows |

- [ ] **Step 2: Run them:** `uv run pytest tests/integration/test_backups_api.py tests/unit/test_restoring.py -q`. Expected: the new ones FAIL.
- [ ] **Step 3: Implement.** A plain `def` route. `should_stop` is `lambda: app.state.events.stopping`, as in part 2, since the full check may take a second. `RestoreError` and `AlreadyAsked` get exception handlers in `create_app`.
- [ ] **Step 4: Run** the same, mypy, ruff, `pnpm --dir web gen:api` and `check:api`. Expected: all pass.
- [ ] **Step 5: Commit:** `feat(api): ask for a backup to be restored`

---

### Task 2: The question, the waiting and the result

**Files:**
- Create: `web/src/components/RestoreDialog.tsx`, `web/src/restore.ts`
- Modify: `web/src/routes/backups.tsx`, `web/src/queries.ts`, `web/src/strings.ts`, `web/src/test/server.ts`
- Test: `web/src/restore.test.tsx` (new)

**Interfaces:**
- Consumes: `Dialog`, `backupsQuery`, `BackupList`, `dropSavers` of `reader/useProgress.ts`, `ApiError`.
- Produces: `RestoreDialog({ backup, onClose, onAsked })`, where `onAsked` is given the request's number; `useRestore(list: BackupList | undefined): { waiting: boolean, slow: boolean, unfinished: boolean, wait: (id: string) => void }`.

| Where | Words |
|---|---|
| Button | Restore…, then hidden from view: "the backup of {time}" |
| Title | Restore the backup of {time}? |
| Text | Reading progress, edits and libraries go back to how they were then. What you did since is lost, but the present state is backed up first. Your comic files are not changed. Tankobox will be away for a moment. |
| Buttons | Restore · Cancel |
| Waiting | Restoring… This page comes back by itself. |
| After 5 minutes | Tankobox is not back yet. Its log says why. |
| `restored` | Restored the backup of {time}. |
| and `signed_out` | Everyone was signed out, because the account could not be kept. |
| Any other outcome | The backup of {time} was not restored, and nothing has changed. {reason} |
| `backup_missing` | The backup is no longer there. |
| `backup_damaged` | This backup is damaged and can’t be used. |
| `backup_newer` | Made by a newer Tankobox. Update Tankobox to use it. |
| `disk_full` | There is not enough room for a backup. Free some space on the disk that holds “config”. |
| `still_running`, `still_open` | Something else was still using the database. Restart Tankobox and try again. |
| `gave_up` | It was tried three times. The log says why it did not work. |
| `failed` | The log says why. |
| `restore_running` (refusal) | A backup is being restored already. |
| `backup_not_found` (refusal) | The backup is no longer there. |
| No result with this number | The restore did not finish. The log says why. |

- [ ] **Step 1: Write the failing tests** in `restore.test.tsx`, with fake timers where 2 s or 5 minutes pass:

| Test | Asserts |
|---|---|
| `restoring asks first` | The dialog's title and text; Cancel and Escape send nothing and put the focus back on that Restore button |
| `a backup made by a newer version has no Restore button` | Only Download |
| `a refusal is said in the dialog` | 409 `backup_damaged`, 409 `restore_running`, 507: an `alert` with the words above; the dialog stays; Restore can be pressed again |
| `a second press while it waits does nothing` | One POST |
| `it waits, and says how it went` | 202: the dialog closes, "Restoring…" has the focus, no buttons or list. Then unreachable, then 502, then 503, then a list with the result: "Restored the backup of …" has the focus, and the list is back |
| `a restore that was over at once is shown` | The first answer after the 202 already has the result |
| `a restore that failed says why and that nothing changed` | One case for each outcome |
| `another restore's result is not taken for this one` | A result with another number while `restoring` is ours: still waiting |
| `one that left no result is said to be unfinished` | Neither `restoring` nor our number: the words above, and the list |
| `after five minutes it says so and goes on` | The words; then a result: shown as usual |
| `a page opened during a restore waits too` | The first answer has `restoring`: "Restoring…" at once, then its result |
| `nothing from before is kept` | A place that could not be saved before: no PUT after the 202. After the result, the home page asks for the libraries again |
| `signed out by the restore` | 401 while waiting: the sign-in page; after signing in, the Backups page with the result and the line on signing out |

  Each view ends with `expectNoViolations()`.

- [ ] **Step 2: Run them:** `pnpm --dir web test --run restore`. Expected: FAIL, there is no Restore button.
- [ ] **Step 3: Implement.** On the 202: `dropSavers()`, close the dialog, wait. While waiting, `backupsQuery` gets `refetchInterval: 2000`, also in the background, and any error but a 401 counts as still away; the page looks at `restoring` and `last_restore` before it looks at `isError`. Focus moves only when this page started the restore or was waiting. At the end `queryClient.removeQueries()` for all but `['backups']` and `['me']`. "Restoring…" is a `role="status"` with `tabIndex={-1}`.
- [ ] **Step 4: Run** `pnpm --dir web test --run`, `lint`, `typecheck`, `build`. Expected: all pass.
- [ ] **Step 5: Commit:** `feat(web): restore a backup from the page`

---

### Task 3: In real browsers, and the documents

**Files:**
- Create: `tests/e2e/restore.spec.ts`
- Modify: `tests/e2e/accessibility.spec.ts`, `docs/user-guide.md`, `README.md`, `ARCHITECTURE.md`, `CLAUDE.md`, `AGENTS.md`, `docs/superpowers/specs/2026-12-22-tankobox-design.md` (section 7.9)

- [ ] **Step 1: The browser,** by keyboard only, `a backup is restored by keyboard`: a library with comics; "Back up now"; read a comic two pages further and wait until it is saved; back on the Backups page, Enter on that backup's "Restore…"; the dialog has no accessibility faults; Tab to Restore, Enter; "Restoring…" has the focus and no faults; then "Restored the backup of …" has the focus. The user is still signed in, the comic is unread again, and the list has a "Before a restore". The container's `StartedAt` is the same (`docker('inspect', …)`), and it is healthy.
- [ ] **Step 2: Sizes.** The dialog, the waiting and each kind of result at 320 px and at 200% zoom: nothing is cut (`cut` of `web/e2e/measure.ts`), and nothing scrolls sideways. Add the dialog to `accessibility.spec.ts` as `restore a backup`, light and dark.
- [ ] **Step 3: Run** `pnpm --dir web e2e --grep-invert @scale restore backups accessibility`. Expected: passes in all three browsers.
- [ ] **Step 4: The documents.** Guide: restoring from the page comes first, the command is for when Tankobox does not start. README: "Backup in the app" leaves its row of the table of stages, as it is built. `ARCHITECTURE.md`: how the page waits. Section 7.9: built, with a pointer to the design. `CLAUDE.md` and `AGENTS.md`: the web process only writes the request; a new outcome needs its words in `strings.ts`; while waiting, every error but a 401 means "away"; "Status" names backups among what there is.
- [ ] **Step 5: Run** `uv run pytest tests/unit -q`. Expected: all pass.
- [ ] **Step 6: Commit:** `test(e2e): restore a backup by keyboard`, then `docs: say how to restore from the page`

---

### Task 4: Before the pull request, and the end of issue 106

- [ ] **Step 1: Run as CI does:** `uv run pytest --cov=tankobox --cov-fail-under=80`; mypy and ruff; `pnpm --dir web test --run`, `lint`, `typecheck`, `check:api`, `build`; `bash tests/e2e/test_container.sh`; `pnpm --dir web e2e`. Changed code has at least 80% coverage.
- [ ] **Step 2: One reviewer (Opus) on the whole branch,** with this plan and the design. Fixes go into the same pull request.
- [ ] **Step 3: Open the pull request,** with pictures of the dialog, the waiting and the result, in light and dark and at 320 px. Its text says that it finishes issue 106.
- [ ] **Step 4: After all four parts are merged,** link the pull request to issue 106 and close the issue, as GitHub does not do that for `develop`. Check that it is Done on project 6.

## Not covered here

- Uploading a backup, a schedule to set, and restoring one library or comic: left out by the design.
