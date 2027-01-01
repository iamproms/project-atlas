# Atlas 2.1 — Personal finance technical implementation specification

This extends the Atlas 2.0 capture contract. It describes the target release. A checked-in specification does not mean a production migration has run.

## 1. Product contract

Answer four questions quickly. What came in? What went out? Where is the money now? How did the position change? Keep routine tracking, privacy, offline queues, authentication, the existing expense shortcut and manual entry. Target under ten seconds for a repeat expense and under a minute to understand the current position. Measure on the phone and panel before release.

Use NGN and Africa/Lagos. No bank credentials, automatic bank imports, recurring transfers, investments valuation, debt schedules, envelope budgeting or automatic salary distribution in this release. Display recorded cash and savings, not a claim about net worth or a bank-verified balance.

### Suggested setup, never seeded automatically

| Account or plan | Classification | Use |
|---|---|---|
| Kuda | Spending | Salary and incoming funds |
| OPay | Spending | Daily purchases |
| Cash | Spending | Notes and coins |
| Wema | Savings | Emergency reserve |
| Rent, Education | Savings, grouped under PiggyVest | Distinct plan balances |

Each row representing money is an independently addressable account. Group labels are display subtotals only. If the PiggyVest wallet holds additional unallocated cash, create a Wallet account in the same group for that amount alone. Never enter a combined PiggyVest total as an additional balance. A movement between two plans is a transfer. An alternative is one PiggyVest account without plan detail. Do not mix both models.

## 2. Posting rules

Use strict integer kobo. Parse decimal input without floating point, accept at most two fractional digits and reject malformed values, zero purchases and overflow. Money entering the system is income, money leaving it is spending. The owner selects the correct type.

| Action | Account effects | Income | Spending |
|---|---|---:|---:|
| Dated opening | Establish a starting amount, including zero | 0 | 0 |
| Gift, salary, freelance payment or credited interest | Credit receiving account | Principal | 0 |
| Purchase, rent or cash fee | Debit paying account | 0 | Principal |
| Transfer including cash withdrawal | Debit source and credit destination equally | 0 | 0 |
| Optional fee | Debit source once as Bank charges | 0 | Fee |
| Reconcile | Apply signed difference to one account with a reason | 0 | 0 |

One transfer is one user action. Require different accounts, both owned and active. Persist all effects, fee and retry receipt in one database transaction. Never infer income from another account's debit. Category can be selected or created inline. Separate income and expense lists. Remember choices per type. Notes are optional for regular entries. No manual date required for quick capture. Store UTC instants and derive local reporting days on the server.

**Example.** Start all accounts at ₦0. Receive ₦7,000 as Gift into Kuda. Move ₦3,000 to OPay with a ₦10 fee and buy ₦2,000 of food using OPay. Kuda holds ₦3,990 and OPay holds ₦1,000. Total ₦4,990 equals ₦7,000 income less ₦2,010 spending. If ₦1,000 moves into Wema, spending funds fall to ₦3,990 and savings increase to ₦1,000. Total remains ₦4,990.

## 3. Balances and corrections

Opening is a dated baseline before the first recorded movement. Existing accounts start unconfirmed. Never infer an opening from today's balance or from historical spending. Prompt once to confirm the amount before the earliest entry. Offer a preselected year-start date where valid. Show unconfirmed accounts and incomplete totals explicitly. Allow capture even if unconfirmed or negative. Negative recorded balances merit review, not discarded offline writes.

At a cutoff, sum the opening, income, incoming principal and signed adjustments less expenses, outgoing principal and fees. Group once by classification. Period net flow equals income less spending. Show openings and adjustments separately in the bridge from prior closing to new closing. Transfers change individual balances and can move money between classifications. They cancel globally. Preserve archived history. Require a zero confirmed balance before archiving. Allow restoration. Never silently discard a queued write to an archived account.

Reconcile from the web after syncing all devices. Show recorded, actual and difference. Offer to record a missing transaction first. Require confirmation and a reason for an adjustment. Recheck expected balance transactionally and reject stale submissions. Future arriving offline items retain their original date and may require another review. A discrepancy alone is neither a gift nor a purchase.

Corrections require an expected revision and an audit trail with before/after values, time, owner and reason. Reversing removes the original effects from active reports while preserving evidence. Correct a transfer and its fee together. Corrections restate affected dates and later balances. Never delete operation receipts or reissue original writes after correction.

## 4. Storage and contract

Retain FastAPI, SQLAlchemy, Alembic and the existing payment_accounts, ledger_entries and mutation_receipts. Ignore legacy floating-point tables in every 2.1 total. Extend account metadata with classification, optional group, archival flag, opening day and kobo, revision. Extend the canonical ledger with typed movements. Track transfer destinations and linked fee references with owner-scoped foreign keys. Keep an audit trail separate from active entries. Avoid a mutable cached bank balance as a second source of truth.

All routes require the same authenticated owner. Scope every query, unique identifier, relationship and export by owner. Deny direct public access to new tables on Supabase. Old /v2/accounts and /v2/transactions writes must replay their original receipts unchanged. Preserve the old expense projection, including fees, for existing widgets. Keep /v2/reports/finance expenditure-only. Version new capabilities under /v2/finance and return income categories independently. Use inclusive local dates and bounded paginated history. Compute balances over all prior history even when the screen only shows a month.

| Interface | Use |
|---|---|
| GET /v2/finance/summary | Classification totals, account balances, inflows, spending, fees, adjustments, coverage and period bridge |
| POST /v2/finance/accounts | Create or update account configuration with revision protection |
| POST /v2/finance/transactions | Capture expense, income or transfer with optional fee |
| GET /v2/finance/transactions | Filtered chronological ledger including linked account names |
| POST /v2/finance/reconcile | Confirm signed difference against expected balance |
| POST /v2/finance/correct | Revise or reverse a transaction with history |
| GET /v2/export | Include new metadata, links and audit records alongside existing records |

Payloads use operation_id for idempotency, stable client id for each new record, account_id, type, amount_kobo, occurred_at, optional description, category for income or expense, destination_id and fee_kobo for transfers. Return canonical server data. Reject reused operation IDs with different payloads, stale revisions and foreign accounts. Serialize related mutations per owner. Ensure rollback leaves no receipt, fee or partial transfer. Do not log financial payloads or credentials.

## 5. Interaction and synchronization

**Web.** Today retains routine completion, quick add and a compact daily summary. Finance shows total, spending funds, savings, completeness, grouped accounts, period flow and history. Keep setup, reconciliation, archive, edit and reversal here. Support explicit as-of dates. Highlight incomplete coverage and separate adjustment effects from net flow.

**Android and Plasma.** Keep one + Add action. Open on Expense with amount focused, last viable account and category. Income changes category suggestions and prompts for receiving account. Transfer replaces category with From and To and optional fee. No balance on home widgets by default. Keep the spending display expenditure-only. Keep the offline queue durable and commit entry plus pending badge atomically. Store both transfer sides in one queued operation. Cache active accounts and category lists. No server connection required after initial sync. After retry, replace optimistic effects by ID, including fees. Surface conflicts for action without clearing unrelated changes.

Older clients can continue saving expenses. Upgrade backend before new clients. Reconcile via existing periodic/manual sync and foreground refresh. An offline client cannot know about edits on other devices. Mark cached data accordingly.

## 6. Release gates and rollback

1. Rehearse migration from device_link on isolated SQLite and PostgreSQL with populated accounts, expenses, receipts and sessions. Check all values, constraints, per-owner totals, pending retries, RLS and exports. Include a transfer failure after the first write.
2. Exercise zero, unknown and nonzero openings, ₦0.01, fees, day boundaries, concurrent retries, duplicate IDs, stale edits, archives, owner isolation and savings subtotals. Test the example in section 2. Verify routines and authentication remain unchanged.
3. Test web entry and reporting. On both native clients test offline creation, process death, reconnect, duplicate delivery, conflicting changes and upgrades without resetting data. Reconcile the same totals across all three surfaces.
4. Before live changes, sync devices and review pending operations. Take an encrypted restorable database backup including receipts, verify a restore separately, record the previous deployment IDs and capture baseline totals. A personal JSON export alone cannot restore the database.
5. Obtain approval for the production migration and release. Pause writers during cutover. Apply the reviewed revision once, compare baseline values and verify access restrictions. Release the API, web, then signed APK and Plasma upgrade. Confirm owner data before enabling new transaction types. Never push unreviewed code to the branch tracked by both production projects.
6. On failure stop new writes. Before new movements, revert application builds and leave compatible additive schema in place. After any 2.1 writes, retain the ledger and receipts, export the post-cutover delta and repair forward or restore into a separate database and reconcile before switching. Never silently drop transfers or replay acknowledged expenses.

## 7. Delivery stages

First deliver storage, safe migration, posting rules and tests. Next expose account setup and quick capture in the web app. Follow with offline widgets, then historical reports, corrections and reconciliation. Release only after the applicable gates pass. Keep production data, keys and the existing KDE sign-in work separate from development fixtures.
