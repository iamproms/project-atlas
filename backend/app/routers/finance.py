"""Owner-scoped postings. A transfer debits one ledger row and credits its linked destination."""
from collections import defaultdict
from datetime import date, datetime, timezone
from typing import Literal
from uuid import UUID, uuid5

from fastapi import APIRouter, HTTPException, Query
from fastapi.encoders import jsonable_encoder
from pydantic import AwareDatetime, Field, model_validator
from sqlalchemy import and_, select, exists

from ..models import accounts, ledger, transfers, changes
from .capture import DB, Owner, ZONE, Mutation, Account, expense_categories, income_categories, mutate, period, lock_owner, check_account

router = APIRouter(prefix="/v2/finance", tags=["finance"])
MAX_KOBO = 2**53 - 1
a, l, t = accounts.c, ledger.c, transfers.c
linked = ledger.outerjoin(transfers, and_(l.owner == t.owner, l.id == t.id))


class AccountSetup(Account):
    expected_revision: int = Field(ge=0, strict=True)
    classification: Literal["spending", "savings"]
    group_name: str | None = Field(None, min_length=1, max_length=100)
    opening_kobo: int | None = Field(None, strict=True, ge=0, le=MAX_KOBO)
    opening_day: date | None = None
    archived: bool = Field(False, strict=True)

    @model_validator(mode="after")
    def opening(self):
        if (self.opening_day is None) != (self.opening_kobo is None):
            raise ValueError("Set the opening amount and date together")
        if self.opening_day and self.opening_day > datetime.now(ZONE).date():
            raise ValueError("Opening date cannot be in the future")
        return self


class Entry(Mutation):
    id: UUID
    account_id: UUID
    type: Literal["income", "expense", "transfer"]
    amount_kobo: int = Field(strict=True, gt=0, le=MAX_KOBO)
    currency: Literal["NGN"] = "NGN"
    occurred_at: AwareDatetime
    description: str = Field("", max_length=255)
    category: str | None = Field(None, min_length=1, max_length=50)
    destination_id: UUID | None = None
    fee_kobo: int = Field(0, strict=True, ge=0, le=MAX_KOBO)

    @model_validator(mode="after")
    def legs(self):
        if self.type == "transfer":
            if self.category or not self.destination_id or self.account_id == self.destination_id:
                raise ValueError("Choose two different accounts and omit category")
            if self.amount_kobo + self.fee_kobo > MAX_KOBO:
                raise ValueError("Amount and fee exceed the supported range")
        elif not self.category or self.destination_id or self.fee_kobo:
            raise ValueError("Choose a category. Only transfers have a destination or fee")
        return self


async def position(db, owner, start, end):
    # One read snapshot for account metadata, debits and credits. Read history
    # in integer kobo so aggregating existing bigints never silently rounds.
    query = select(accounts, l.day, l.type, l.amount_kobo, t.destination_id).select_from(
        accounts.outerjoin(linked, and_(a.owner == l.owner, a.id == l.account_id, l.day <= end, l.reversed_by.is_(None)))
    ).where(a.owner == owner).order_by(a.name)
    profiles, changes = {}, defaultdict(int)
    income = spending = adjustments = brought_forward = openings = 0
    for row in (await db.execute(query)).mappings():
        key = row["id"]
        if key not in profiles:
            profiles[key] = {col.name: row[col] for col in accounts.c if col.name != "owner"}
            if row["opening_day"] and row["opening_day"] <= end:
                changes[key] += row["opening_kobo"]
                if row["opening_day"] < start:
                    brought_forward += row["opening_kobo"]
                else:
                    openings += row["opening_kobo"]
        if row["day"] is None:
            continue
        amount = row["amount_kobo"]
        kind = row["type"]
        delta = amount if kind in ("income", "credit") else -amount
        changes[key] += delta
        if kind == "transfer":
            if not row["destination_id"]:
                raise HTTPException(409, "Incomplete transfer")
            changes[row["destination_id"]] += amount
        elif row["day"] < start:
            brought_forward += delta
        elif kind == "income":
            income += amount
        elif kind == "expense":
            spending += amount
        else:
            adjustments += delta
    totals = dict(spending=0, savings=0)
    complete = True
    for key, profile in profiles.items():
        if profile["opening_day"] is None:
            profile["balance_kobo"] = None
            complete = False
        else:
            profile["balance_kobo"] = changes[key]
            totals[profile["classification"]] += changes[key]
    return dict(accounts=list(profiles.values()), currency="NGN", complete=complete,
                adjustments_kobo=adjustments, as_of=end, income_kobo=income, spending_kobo=spending, net_kobo=income-spending,
                prior_kobo=brought_forward if complete else None, openings_kobo=openings,
                total_kobo=sum(totals.values()) if complete else None,
                available_kobo=totals["spending"] if complete else None,
                savings_kobo=totals["savings"] if complete else None)


@router.get("/summary")
async def summary(start_date: date, end_date: date, db: DB, user: Owner):
    end = period(start_date, end_date)
    if start_date > end:
        raise HTTPException(422, "Choose a period beginning today or earlier")
    result = await position(db, user.id, start_date, end)
    result["income_categories"] = list((await income_categories(db, user.id)).values())
    return result


@router.post("/accounts")
async def setup(body: AccountSetup, db: DB, user: Owner):
    owner = user.id

    async def apply():
        await lock_owner(db, owner)
        where = and_(a.owner == owner, a.id == body.id)
        current = (await db.execute(select(accounts).where(where))).first()
        if (current.revision if current else 0) != body.expected_revision:
            raise HTTPException(409, "Account changed. Refresh and try again")
        values = body.model_dump(exclude={"operation_id", "expected_revision", "id"})
        values["revision"] = body.expected_revision + 1
        if current:
            if current.opening_day and (body.opening_day, body.opening_kobo) != (current.opening_day, current.opening_kobo):
                raise HTTPException(409, "Use reconciliation to change a confirmed balance")
            if body.opening_day and await db.scalar(select(exists().where(
                    l.owner == owner, l.reversed_by.is_(None), l.day < body.opening_day,
                    (l.account_id == body.id) | l.id.in_(select(t.id).where(
                        t.owner == owner, t.destination_id == body.id))))):
                raise HTTPException(409, "Opening date must precede or match the earliest entry")
            if body.archived and not current.archived:
                today = datetime.now(ZONE).date()
                snapshot = await position(db, owner, today, date.max)
                if next(r for r in snapshot["accounts"] if r["id"] == body.id)["balance_kobo"] != 0:
                    raise HTTPException(409, "Confirm a zero balance before archiving")
            await db.execute(accounts.update().where(where).values(**values))
        elif body.archived:
            raise HTTPException(422, "New account must be active")
        else:
            await db.execute(accounts.insert().values(owner=owner, id=body.id, **values))
        return jsonable_encoder(dict(values, id=body.id))

    return await mutate(db, owner, body, "finance-account", apply)


async def insert_entry(db, owner, body):
    day = body.occurred_at.astimezone(ZONE).date()
    if day > datetime.now(ZONE).date():
        raise HTTPException(422, "Choose today or an earlier date")
    for key in (body.account_id, body.destination_id):
        if key:
            await check_account(db, owner, key, day)
    category = "Transfer"
    if body.category:
        names = await (income_categories if body.type == "income" else expense_categories)(db, owner)
        category = names.get(body.category.casefold(), body.category)
    common = dict(owner=owner, account_id=body.account_id, day=day, revision=1,
                  currency="NGN", occurred_at=body.occurred_at.astimezone(timezone.utc).isoformat())
    await db.execute(ledger.insert().values(**common, id=body.id, type=body.type,
        category=category, description=body.description or category, amount_kobo=body.amount_kobo))
    fee_id = None
    if body.destination_id:
        if body.fee_kobo:
            fee_id = uuid5(body.id, "atlas-transfer-fee")
            await db.execute(ledger.insert().values(**common, id=fee_id, type="expense",
                category="Bank charges", description="Transfer fee", amount_kobo=body.fee_kobo))
        await db.execute(transfers.insert().values(owner=owner, id=body.id,
            destination_id=body.destination_id, fee_id=fee_id))
    return jsonable_encoder(dict(id=body.id, account_id=body.account_id, day=day,
        type=body.type, category=category, fee_id=fee_id, revision=1))


@router.post("/transactions")
async def post(body: Entry, db: DB, user: Owner):
    owner = user.id

    async def apply():
        await lock_owner(db, owner)
        return await insert_entry(db, owner, body)

    return await mutate(db, owner, body, "finance-transaction", apply)


@router.get("/transactions")
async def history(start_date: date, end_date: date, db: DB, user: Owner,
                  limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0)):
    end = period(start_date, end_date)
    fees = ledger.alias("fees")
    query = select(ledger, t.destination_id, t.fee_id, fees.c.amount_kobo.label("fee_kobo")).select_from(
        linked.outerjoin(fees, and_(fees.c.owner == t.owner, fees.c.id == t.fee_id))
    ).where(l.owner == user.id, l.reversed_by.is_(None), l.day.between(start_date, end),
            ~exists().where(t.owner == user.id, t.fee_id == l.id).correlate(ledger)
    ).order_by(l.occurred_at.desc(), l.id).limit(limit).offset(offset)
    return [{k: v for k, v in row.items() if k != "owner"} for row in (await db.execute(query)).mappings()]


class Reconciliation(Mutation):
    id: UUID
    account_id: UUID
    expected_kobo: int = Field(strict=True)
    actual_kobo: int = Field(strict=True, ge=-MAX_KOBO, le=MAX_KOBO)
    reason: str = Field(min_length=1, max_length=255)


@router.post("/reconcile")
async def reconcile(body: Reconciliation, db: DB, user: Owner):
    owner = user.id

    async def apply():
        await lock_owner(db, owner)
        now = datetime.now(timezone.utc)
        day = now.astimezone(ZONE).date()
        await check_account(db, owner, body.account_id, day)
        snapshot = await position(db, owner, day, day)
        balance = next(r["balance_kobo"] for r in snapshot["accounts"] if r["id"] == body.account_id)
        if balance is None or balance != body.expected_kobo:
            raise HTTPException(409, "Check the latest recorded balance before reconciling")
        delta = body.actual_kobo - balance
        if not 0 < abs(delta) <= MAX_KOBO:
            raise HTTPException(422, "Choose a different balance within range")
        await db.execute(ledger.insert().values(owner=owner, id=body.id, day=day, revision=1,
            occurred_at=now.isoformat(), currency="NGN", account_id=body.account_id,
            type="credit" if delta > 0 else "debit", amount_kobo=abs(delta),
            description=body.reason, category="Balance adjustment"))
        return dict(id=str(body.id), adjustment_kobo=delta, balance_kobo=body.actual_kobo)

    return await mutate(db, owner, body, "reconcile", apply)


class Correction(Mutation):
    id: UUID
    expected_revision: int = Field(strict=True, gt=0)
    reason: str = Field(min_length=1, max_length=255)
    replacement: Entry | None = None


@router.post("/correct")
async def correct(body: Correction, db: DB, user: Owner):
    owner = user.id

    async def apply():
        await lock_owner(db, owner)
        row = (await db.execute(select(ledger, t.destination_id, t.fee_id).select_from(linked)
                                .where(l.owner == owner, l.id == body.id))).first()
        if not row:
            raise HTTPException(404, "Unknown transaction")
        if row.reversed_by or row.revision != body.expected_revision:
            raise HTTPException(409, "Transaction changed. Refresh and try again")
        if await db.scalar(select(t.id).where(t.owner == owner, t.fee_id == row.id)):
            raise HTTPException(409, "Correct the original transfer including its fee")
        for key in (row.account_id, row.destination_id):
            if key:
                await check_account(db, owner, key, row.day)
        ids = [row.id] + ([row.fee_id] if row.fee_id else [])
        await db.execute(ledger.update().where(l.owner == owner, l.id.in_(ids))
                         .values(reversed_by=body.operation_id, revision=l.revision + 1))
        replacement = body.replacement
        if replacement:
            await insert_entry(db, owner, replacement)
        await db.execute(changes.insert().values(owner=owner, id=body.operation_id,
            entry_id=row.id, replacement_id=replacement.id if replacement else None,
            reason=body.reason, changed_at=datetime.now(timezone.utc).isoformat()))
        return dict(reversed=str(row.id), replacement=str(replacement.id) if replacement else None)

    return await mutate(db, owner, body, "correct", apply)
