# Atlas 2.0 foundation

Baseline commit `dbbfc896d599aacd8dd64b43ce92b859adbd125b`. Development branch
`atlas-2-foundation`. No live service, real database or device data was used.

## M0 verification

The original React build and in-memory API health check passed. No tracked
automated tests were present. A fresh SQLite upgrade stopped in
`phase_17_finance` because SQLite cannot alter the budget constraint directly.
Batch mode now handles the constraint. The previous Alembic head was
`update_projects_todos`. The new head is `atlas_foundation`.

The deployment helper now refuses to stamp unversioned tables. Persistent
databases require an explicit migration before startup. The new migration adds
missing resource, learning and vision schema elements where needed. Tests compare
column names and fixture values, not every type, index or production constraint.

## Local development

From backend, create a virtual environment and install requirements.txt.
Use a fresh local database. Set DATABASE_URL to an absolute SQLite URL such
as `sqlite+aiosqlite:////tmp/atlas-dev.db`. Generate a private SECRET_KEY with
`openssl rand -hex 32`. Set WEB_ORIGINS to the comma-separated web origins
without spaces. The default is http://localhost:5173. ATLAS_TIMEZONE defaults
to Africa/Lagos. Keep it stable for the dataset.

```sh
python -m unittest discover -s tests
python fix_migration.py
uvicorn app.main:app --reload
```

Tests use disposable SQLite and uvloop on Linux. The original sandbox event
loop stalled on aiosqlite. The web client builds with `npm ci` and
`npm run build` in frontend. Use `npm run dev` for local review.

For a new local owner only, set OWNER_EMAIL and a separate random
OWNER_SETUP_KEY in the API environment. Use the local /docs registration
operation with the setup-key header and matching email, full_name and password.
Unset both provisioning values and restart. Existing owners sign in again.
Old tokens have no session ID. Refresh rotates the token and logout revokes the
device session when online. Password reset revokes sessions. Configure Resend
and verify delivery before relying on recovery. Public registration and file
uploads are disabled. Browser tokens still use browser storage.

## M1 capture contract

Use /docs for request schemas. Bearer authentication is required. Create an
account with POST /v2/accounts. Create a routine using POST /v2/routine-items,
an item UUID, ISO weekdays 1 through 7 and expected_revision 0. Submit the same
item with the latest revision and a later effective date to change or retire it.
No historical schedule backfill is inferred. GET /v2/routines?date=YYYY-MM-DD
returns eligible items. PUT /v2/routine-occurrences/{item_id}/{day} takes an
explicit state and expected_revision. Undo sets unrecorded. A stale write
returns 409 with current state. Retry the same operation UUID and payload after
timeouts. Use a new operation for a deliberate correction.

POST /v2/transactions takes a stable record UUID, account UUID, integer
amount_kobo, category and offset-aware occurred_at. NGN expenses only.
Range reads and reports accept start_date and end_date up to 366 inclusive days.
The capture export contains v2 records only. Legacy expense, transaction and
habit tables remain separate pending reconciliation. Do not log a purchase in
both systems. The original dashboard at /legacy continues to read legacy endpoints.

## Before rollout

M0 and M1 remain in progress. Confirm the actual provider, backup retention,
HTTPS endpoint, owner, device versions and session preferences. Plasma 6.8.4
was installed locally. Samsung device testing remains outstanding.
The [Plasma preview](../desktop/kde/README.md) now includes a native widget
and durable SQLite outbox. The owner cross-device trial remains open.
The Plasma preview ran ahead of Android because this workstation has Plasma
6.8.4 and initially had no Android SDK or Gradle installation.

## M2 Android preview

The [Android project](../android/README.md) targets Android 15 with a minimum
of Android 9. The debug build has Glance routine and spending widgets, Compose
Today and quick entry, a Room cache and outbox, Android Keystore token storage,
and WorkManager retry. Each local write and its pending operation commit in one
Room transaction. The API remains authoritative for conflicts. Debug builds
allow the local preview via USB port forwarding. Release traffic requires HTTPS.

Use web setup for schedules and accounts, and web Review for reports and export.
Native widgets, Samsung launcher sizing, offline restart, wallet and keystore
behaviour and real device timing need verification on the owner's hardware.

## M3 desktop preview

The widget uses Plasma's session D-Bus QML module to call a per-user Python
service. The UI receives local results after SQLite commit. Only the worker
contacts FastAPI. Operation IDs persist until acknowledgment. Transactions
merge by record ID and conflicting occurrence edits require a user decision.
Secret Service holds credentials separately from the owner-bound cache.

Five local tests cover queue persistence, pending changes during a refresh,
conflict decisions, input validation and owner binding. A separate round trip
against a migrated temporary API database tested token refresh, restart,
a lost purchase response and a conflicting edit. The wallet was mocked.
The packaged widget installed in a private offscreen Plasma profile and the
QML controls completed a routine and recorded an expense. Qt emitted expected
headless platform warnings. Live Wayland, keyring unlock, systemd login startup,
panel sizing, keyboard interaction and capture latency remain unverified.

Before any production change, take an encrypted provider snapshot and restore
it to a separate database. Verify revision history, row counts, IDs, dates,
currencies, account links and amounts before and after the rehearsal. Review
ambiguous floats and missing historical schedules with the owner. Test login,
export and recovery. Obtain approval before rollout. Keep writes paused during
cutover until checks pass. On failure switch back to the old code and untouched
snapshot. Preserve and reconcile any later writes before restoring service.
The foundation downgrade intentionally refuses to drop records.

## Web capture follow-up

The signed-in home now reads the v2 API. Routines supports weekday schedules,
future changes and retirement. Today supports dated corrections. Finance
records a purchase at the current time, even when viewing an earlier reporting
window. Review shows totals from the start of the selected day, Monday-based
week, month or year through the chosen date. Download records exports all v2
dates. The original dashboard and its separate data remain at /legacy.

The web client requires connectivity for writes. An unconfirmed expense can
be retried with the same identifiers while the form is open. Reloading closes
that form, so check history before re-entering a purchase. No durable browser
outbox is implemented.

Run the following from the repository root with backend dependencies activated
and frontend dependencies installed.

```sh
node --test frontend/tests/capture.test.mjs
bash frontend/tests/browser.sh
```

The optional browser check requires Node 22+, Playwright available to Node,
Chromium or CHROME_PATH pointing to Chrome, and local ports 8013 and 5176.
It creates a temporary SQLite database, runs the migration chain, uses a
synthetic owner and checks the JSON download. Its temporary path is printed
for inspection. The test stops both local servers on exit.
