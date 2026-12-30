# SmartSlot database setup

## 1. Local or public synthetic demonstration

The app defaults to SQLite (`data/smartslot.sqlite3`) and **anonymous demo mode**.
All database users in this demo are the same unverified "demo" actor. Local
SQLite can be lost on a hosted app restart/redeployment; never rely on it for
permanent operational records. Do not upload confidential company data.

Open Data and Validation, load the 5,000-SKU synthetic warehouse, then open
Warehouse Database, confirm and initialize the recorded warehouse. The app saves
5,000 product records, 5,280 pick faces, 14,400 picking lines and 5,000 assignments
as version 1. Reopen and choose Load recorded warehouse layout to resume.

The previous `data/scenarios.sqlite3` legacy database is not modified. Use the
previous app version to export any old scenario JSON; import the data in the new
version and save a new draft. Review events are not transferred or treated as approvals.

## 2. Hosted PostgreSQL

Provision a PostgreSQL database using an authorized provider/account or your
organization's database team. Use a dedicated database/schema and least-privilege
credentials with permission to create the SmartSlot tables for first startup
and read/write them afterward. Use an encrypted connection; prefer certificate
verification (`sslmode=verify-full` and provider CA) where supported.
The app does not provision a database server itself.

In the private Streamlit deployment secrets, or locally in environment variables,
set the following (replace all illustrative placeholders). Never commit real
credentials to GitHub or send them in chat.

```toml
SMARTSLOT_DATABASE_URL = "postgresql://DB_USER:DB_PASSWORD@DB_HOST:5432/DB_NAME?sslmode=require"
SMARTSLOT_ADMIN_USERNAME = "warehouse_admin"
SMARTSLOT_ADMIN_PASSWORD = "REPLACE_WITH_A_UNIQUE_LONG_PASSWORD"
```

Percent-encode special characters in the database URL. The password must be at
least 12 characters. The URL enables authenticated mode automatically. The app
creates its tables and initializes the first administrator only when no account
exists. Remove the bootstrap password from deployment secrets after successful
initialization. Signing in again uses the stored password hash. If the connection
fails, the app stops instead of silently falling back to SQLite.

For local SQLite with authentication, set `SMARTSLOT_REQUIRE_LOGIN=true` and the
same bootstrap credentials; optional `SMARTSLOT_SQLITE_PATH` controls its local file.

The initial administrator creates individual accounts on Warehouse Database:

| Role | Database permissions |
| --- | --- |
| viewer | Read master, recommendations and recorded movement history |
| qa | Viewer + save drafts, mark reviewed or reject |
| manager | QA + approve reviewed proposals, record approved revision, audit |
| admin | Manager + initialize master, manage accounts |

Authentication is basic app-level login with salted PBKDF2 hashes, a one-hour
session and session-level login backoff. This is not enterprise SSO, MFA,
network-wide rate limiting, security certification or a production access review.
Deploy in a controlled environment with proper identity, TLS, backups, monitoring
and an independent security review before handling real warehouse data.

## 3. Record a new product

1. Sign in and load the recorded warehouse layout. If no master exists, the
   administrator initializes a validated baseline from synthetic or authorized data.
2. Open Place a New Product and enter verified case attributes and constraints.
3. Choose a recommendation and use it as a draft.
4. In QA Review and Move Plan, save the draft; it is bound to the loaded revision.
5. QA records a review, then an authorized manager/admin approves the scenario.
6. After verifying the approved plan and confirming that the recorded layout is
   accurate, the manager/admin explicitly records the approved layout in the database.
7. The transaction updates the recorded product/location masters and assignments,
   increments the revision, and logs the move-plan steps and publication event.
   No physical relocation or WMS action is performed.

Standalone scenarios (created from demo/imported data without a recorded
revision) can be saved/reviewed but cannot overwrite the recorded master.
If another manager has published a new revision, an older proposal cannot
replace it: reload the current layout and generate a fresh recommendation.
The recorded master is not a live inventory feed. Physical moves and WMS records
remain subject to separate approved site processes.

## 4. Tables

All tables use a `smartslot_` prefix and are created automatically:

- master: revision and route configuration
- products and locations: keyed item and pick-face records with case attributes
- slot_assignments: one SKU per recorded pick face enforced by database uniqueness
- picking_history: individual assignment lines
- recommendations: immutable scenario payloads and review/publication status
- qa_approvals: append-only review events with actor, time and notes
- relocation_history: recorded proposed movement steps for each published revision
- users: account, role, enabled status and salted password hash
- audit_logs: actor, action, timestamp and details
- setup: singleton guard for administrator bootstrap

The app records current planning masters transactionally, retains immutable
scenario snapshots for approved changes and records audit events. It is not a
full inventory ledger, database-level tamper-proof audit system or enterprise
WMS integration. Set up provider backups and schema migrations before production.

## 5. Tests

```powershell
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
```

SQLite tests always run. PostgreSQL tests run against a disposable test instance
when `SMARTSLOT_TEST_DATABASE_URL` is supplied; tests create and remove their own
unique schemas. Do not point tests at a real warehouse database. The GitHub CI
workflow includes a temporary PostgreSQL service for integration testing.
