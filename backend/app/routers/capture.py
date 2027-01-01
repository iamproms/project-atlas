"""Bounded reads and retry-safe writes for native capture clients."""
from datetime import date, datetime, timezone, timedelta
from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import ZoneInfo
import os

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, AwareDatetime
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import get_current_user
from ..database import get_db
from ..models import User, receipts, schedules, routine_orders, routine_moves, occurrences, accounts, ledger, transfers, changes

router = APIRouter(prefix="/v2", tags=["capture"])
DB = Annotated[AsyncSession, Depends(get_db)]
Owner = Annotated[User, Depends(get_current_user)]
ZONE = ZoneInfo(os.getenv("ATLAS_TIMEZONE", "Africa/Lagos"))


class Mutation(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    operation_id: UUID


Section = Literal["morning", "afternoon", "evening", "anytime"]
SECTIONS = ("morning", "afternoon", "evening", "anytime")


class Reorder(Mutation):
    section: Section
    expected: list[UUID] = Field(min_length=1)
    positions: list[UUID] = Field(min_length=1)


class Move(Mutation):
    item_id: UUID
    revision: int = Field(ge=1, strict=True)
    source: Section
    destination: Section
    expected: list[UUID]
    index: int = Field(ge=0, strict=True)


class Schedule(Mutation):
    item_id: UUID
    expected_revision: int = Field(ge=0, strict=True)
    name: str = Field(min_length=1, max_length=255)
    effective: date
    weekdays: set[Annotated[int, Field(strict=True, ge=1, le=7)]] = Field(min_length=1)
    section: Section
    due: str | None = Field(None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    order: int = 0
    retired: bool = False


class Change(Mutation):
    expected_revision: int = Field(ge=0, strict=True)
    state: Literal["completed", "missed", "unrecorded"]
    completed_at: AwareDatetime | None = None


class Account(Mutation):
    id: UUID
    name: str = Field(min_length=1, max_length=100)


class Expense(Mutation):
    id: UUID
    account_id: UUID
    amount_kobo: int = Field(strict=True, gt=0, le=9223372036854775807)
    currency: Literal["NGN"] = "NGN"
    type: Literal["expense"] = "expense"
    category: str = Field(min_length=1, max_length=50)
    description: str = Field("", max_length=255)
    occurred_at: AwareDatetime


async def mutate(db, owner, body, target, apply):
    request = dict(target=target, body=body.model_dump(mode="json"))
    lookup = select(receipts).where(receipts.c.owner == owner, receipts.c.id == body.operation_id)
    # A concurrent insert may win after the initial read. Re-read the receipt
    # and canonical state in a fresh transaction before reporting a conflict.
    for attempt in range(2):
        prior = (await db.execute(lookup)).first()
        if prior:
            if prior.request != request:
                raise HTTPException(409, "Operation ID already used for different input")
            return prior.result
        try:
            await db.execute(receipts.insert().values(owner=owner, id=body.operation_id,
                                                     request=request, result={}))
            result = await apply()
            await db.execute(receipts.update().where(
                receipts.c.owner == owner, receipts.c.id == body.operation_id
            ).values(result=result))
            await db.commit()
            return result
        except IntegrityError:
            await db.rollback()
            if attempt:
                raise HTTPException(409, "Conflicting record")


async def rules(db, owner, day=None):
    query = select(schedules).where(schedules.c.owner == owner)
    if day is not None:
        query = query.where(schedules.c.effective <= day)
    rows = await db.execute(query.order_by(schedules.c.revision))
    result = {row.item_id: row.rule for row in rows}
    # A later schedule revision supersedes the move, even if planned in advance.
    moves = await db.execute(select(routine_moves).where(
        routine_moves.c.owner == owner, routine_moves.c.effective <= (day or datetime.now(ZONE).date())
    ).order_by(routine_moves.c.effective))
    for move in moves:
        rule = result.get(move.item_id)
        if rule and rule["revision"] == move.revision:
            result[move.item_id] = dict(rule, section=move.section)
    return result


async def ordered_rules(db, owner, day, include_future=False):
    active = await rules(db, owner, day)
    if include_future:
        latest = await rules(db, owner)
        # Show the current section and order, but always edit the latest revision.
        active = {key: dict(active.get(key, rule), latest=rule) for key, rule in latest.items()}
    rows = await db.execute(select(routine_orders).where(
        routine_orders.c.owner == owner, routine_orders.c.effective <= day
    ).order_by(routine_orders.c.effective))
    ranks = {row.section: {key: i for i, key in enumerate(row.positions)} for row in rows}

    def ordering(rule):
        section = rule["section"]
        rank = ranks.get(section, {})
        return (SECTIONS.index(section), rank.get(rule["item_id"], len(rank)),
                rule["due"] or "24:00", rule["order"], rule["item_id"])

    return sorted(active.values(), key=ordering)


@router.get("/routine-items")
async def items(db: DB, user: Owner, layout: bool = False):
    if layout:
        return await ordered_rules(db, user.id, datetime.now(ZONE).date(), include_future=True)
    return list((await rules(db, user.id)).values())


async def save_order(db, owner, section, day, positions):
    key = dict(owner=owner, section=section, effective=day)
    await db.execute(routine_orders.delete().filter_by(**key))
    await db.execute(routine_orders.insert().values(**key, positions=positions))


@router.post("/routine-move")
async def move_routine(body: Move, db: DB, user: Owner):
    owner = user.id

    async def apply():
        await lock_owner(db, owner)
        day = datetime.now(ZONE).date()
        rows = await ordered_rules(db, owner, day, include_future=True)
        active = [r for r in rows if not r["retired"]]
        item = next((r for r in active if r["item_id"] == str(body.item_id)), None)
        positions = [r["item_id"] for r in active if r["section"] == body.destination]
        if body.source == body.destination or body.index > len(body.expected):
            raise HTTPException(422, "Choose a different section and a valid position.")
        if (not item or item["section"] != body.source or item["revision"] != body.revision
                or positions != list(map(str, body.expected))):
            raise HTTPException(409, "Routine schedule changed. Refresh and try again.")
        key = dict(owner=owner, item_id=body.item_id, revision=body.revision, effective=day)
        await db.execute(routine_moves.delete().filter_by(**key))
        await db.execute(routine_moves.insert().values(**key, section=body.destination))
        positions.insert(body.index, item["item_id"])
        await save_order(db, owner, body.destination, day, positions)
        await save_order(db, owner, body.source, day, [
            r["item_id"] for r in active if r["section"] == body.source and r != item])
        return {"section": body.destination, "positions": positions}

    return await mutate(db, owner, body, "routine-move", apply)


@router.post("/routine-order")
async def reorder(body: Reorder, db: DB, user: Owner):
    owner = user.id

    async def apply():
        await lock_owner(db, owner)
        day = datetime.now(ZONE).date()
        rows = await ordered_rules(db, owner, day, include_future=True)
        current = [r["item_id"] for r in rows if r["section"] == body.section and not r["retired"]]
        positions = list(map(str, body.positions))
        if current != list(map(str, body.expected)):
            raise HTTPException(409, "Routine order changed. Refresh and try again.")
        if sorted(current) != sorted(positions):
            raise HTTPException(422, "Move routines within the same section.")
        await save_order(db, owner, body.section, day, positions)
        return {"positions": positions}

    return await mutate(db, owner, body, "routine-order", apply)


@router.post("/routine-items")
async def schedule(body: Schedule, db: DB, user: Owner):
    owner = user.id

    async def apply():
        await lock_owner(db, owner)
        current = (await rules(db, owner)).get(body.item_id)
        if body.expected_revision != (current["revision"] if current else 0):
            raise HTTPException(409, current or {"revision": 0})
        if body.effective < datetime.now(ZONE).date() or (
            current and body.effective.isoformat() <= current["effective"]
        ):
            raise HTTPException(422, "Use a new effective date from today onward")
        rule = body.model_dump(mode="json", exclude={"operation_id", "expected_revision"})
        rule["revision"] = body.expected_revision + 1
        await db.execute(schedules.insert().values(owner=owner, item_id=body.item_id,
                         revision=rule["revision"], effective=body.effective, rule=rule))
        return rule

    return await mutate(db, owner, body, "schedule", apply)


def scheduled(rule, day):
    return rule and not rule["retired"] and day.isoweekday() in rule["weekdays"]


def status(row):
    if not row:
        return {"revision": 0, "state": "unrecorded"}
    return dict(revision=row.revision, state=row.state, recorded_at=row.recorded_at,
                completed_at=row.completed_at)


@router.get("/routines")
async def today(db: DB, user: Owner, day: date = Query(alias="date")):
    active = await ordered_rules(db, user.id, day)
    rows = await db.execute(select(occurrences).where(
        occurrences.c.owner == user.id, occurrences.c.day == day))
    logs = {str(row.item_id): row for row in rows}
    result = [dict(schedule=rule, **status(logs.get(rule["item_id"]))) for rule in active
              if scheduled(rule, day)]
    return dict(date=day, timezone=ZONE.key, items=result)


@router.put("/routine-occurrences/{item_id}/{day}")
async def record(item_id: UUID, day: date, body: Change, db: DB, user: Owner):
    owner = user.id
    key = dict(owner=owner, item_id=item_id, day=day)
    lookup = select(occurrences).filter_by(**key)

    async def apply():
        if not scheduled((await rules(db, owner, day)).get(item_id), day):
            raise HTTPException(404, "No scheduled occurrence")
        now = datetime.now(timezone.utc)
        stamp = body.completed_at
        if day > now.astimezone(ZONE).date() or (stamp and (
            body.state != "completed" or stamp > now or stamp.astimezone(ZONE).date() != day
        )):
            raise HTTPException(422, "Invalid occurrence date or completion time")
        values = dict(state=body.state, recorded_at=now.isoformat(),
                      completed_at=stamp.astimezone(timezone.utc).isoformat() if stamp else None,
                      revision=body.expected_revision + 1)
        if body.expected_revision == 0 and not (await db.execute(lookup)).first():
            await db.execute(occurrences.insert().values(**key, **values))
        else:
            changed = await db.execute(occurrences.update().filter_by(
                **key, revision=body.expected_revision).values(**values))
            if not changed.rowcount:
                raise HTTPException(409, status((await db.execute(lookup)).first()))
        return values

    return await mutate(db, owner, body, f"{item_id}/{day}", apply)


@router.get("/accounts")
async def list_accounts(db: DB, user: Owner):
    return (await db.execute(select(accounts.c.id, accounts.c.name)
                             .where(accounts.c.owner == user.id, accounts.c.archived.is_(False)))).mappings().all()


@router.post("/accounts")
async def add_account(body: Account, db: DB, user: Owner):
    owner = user.id

    async def apply():
        await db.execute(accounts.insert().values(owner=owner, id=body.id, name=body.name))
        return {"id": str(body.id), "name": body.name}

    return await mutate(db, owner, body, "account", apply)


DEFAULT_CATEGORIES = (
    "Food", "Groceries", "Transport", "Fuel", "Airtime", "Internet", "Utilities",
    "Rent", "Personal Upkeep", "Health", "Shopping", "Education", "Entertainment",
    "Subscriptions", "Gifts", "Other",
)


INCOME = ("Salary", "Freelance", "Gifts", "Business", "Interest", "Other")


async def income_categories(db, owner):
    names = {name.casefold(): name for name in INCOME}
    for name in await db.scalars(select(ledger.c.category).where(
            ledger.c.owner == owner, ledger.c.type == "income").distinct().order_by(ledger.c.category)):
        names.setdefault(name.casefold(), name)
    return names


async def expense_categories(db, owner):
    names = {name.casefold(): name for name in DEFAULT_CATEGORIES}
    used = await db.scalars(select(ledger.c.category).where(
        ledger.c.owner == owner, ledger.c.type == "expense"
    ).distinct().order_by(ledger.c.category))
    for name in used:
        names.setdefault(name.casefold(), name)
    return names


async def lock_owner(db, owner):
    # Serialize account setup with postings, including uploads from old clients.
    await db.scalar(select(User.id).where(User.id == owner).with_for_update())


async def check_account(db, owner, key, day):
    account = (await db.execute(select(accounts).filter_by(owner=owner, id=key))).first()
    if not account:
        raise HTTPException(404, "Unknown payment account")
    if account.archived:
        raise HTTPException(409, "Restore the archived account and retry")
    if account.opening_day and day < account.opening_day:
        raise HTTPException(409, "Transaction predates account opening")


@router.post("/transactions")
async def purchase(body: Expense, db: DB, user: Owner):
    owner = user.id

    async def apply():
        await lock_owner(db, owner)
        await check_account(db, owner, body.account_id, body.occurred_at.astimezone(ZONE).date())
        values = body.model_dump(exclude={"operation_id"})
        names = await expense_categories(db, owner)
        values["category"] = names.get(body.category.casefold(), body.category)
        values.update(day=body.occurred_at.astimezone(ZONE).date(), revision=1,
                      description=body.description or values["category"],
                      occurred_at=body.occurred_at.astimezone(timezone.utc).isoformat())
        existing = (await db.execute(select(ledger).filter_by(owner=owner, id=body.id))).first()
        if existing:
            if any(existing._mapping[k] != v for k, v in values.items()):
                raise HTTPException(409, "Transaction ID already used")
        else:
            await db.execute(ledger.insert().values(owner=owner, **values))
        return {k: str(v) if isinstance(v, (date, UUID)) else v for k, v in values.items()}

    return await mutate(db, owner, body, "expense", apply)


@router.get("/transactions")
async def history(start_date: date, end_date: date, db: DB, user: Owner,
                  limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0)):
    if not 0 <= (end_date - start_date).days <= 365:
        raise HTTPException(422, "Choose up to 366 days")
    rows = await db.execute(select(ledger).where(
        ledger.c.owner == user.id, ledger.c.reversed_by.is_(None), ledger.c.type == "expense", ledger.c.day.between(start_date, end_date)
    ).order_by(ledger.c.occurred_at.desc(), ledger.c.id).limit(limit).offset(offset))
    return [{k: v for k, v in row.items() if k not in ("owner", "reversed_by")} for row in rows.mappings()]


def period(start, end):
    if not 0 <= (end - start).days <= 365:
        raise HTTPException(422, "Choose up to 366 days")
    return min(end, datetime.now(ZONE).date())


@router.get("/reports/habits")
async def habit_report(start_date: date, end_date: date, db: DB, user: Owner):
    end = period(start_date, end_date)
    revisions = iter((await db.execute(select(schedules).where(
        schedules.c.owner == user.id, schedules.c.effective <= end
    ).order_by(schedules.c.effective, schedules.c.item_id))).all())
    logs = await db.execute(select(occurrences).where(
        occurrences.c.owner == user.id, occurrences.c.day.between(start_date, end)))
    states = {(row.item_id, row.day): row.state for row in logs}
    totals = dict(scheduled=0, completed=0, missed=0, unrecorded=0)
    active, days = {}, []
    revision = next(revisions, None)
    for offset in range((end - start_date).days + 1):
        day = start_date + timedelta(days=offset)
        while revision and revision.effective <= day:
            active[revision.item_id] = revision.rule
            revision = next(revisions, None)
        items = []
        for key, rule in active.items():
            if scheduled(rule, day):
                state = states.get((key, day), "unrecorded")
                items.append(dict(item_id=key, name=rule["name"], state=state))
                totals["scheduled"] += 1
                totals[state] += 1
        days.append(dict(date=day, items=items))
    return dict(timezone=ZONE.key, totals=totals, days=days)


@router.get("/reports/finance")
async def spending(start_date: date, end_date: date, db: DB, user: Owner):
    end = period(start_date, end_date)
    rows = await db.execute(select(ledger.c.category, ledger.c.amount_kobo).where(
        ledger.c.owner == user.id, ledger.c.day.between(start_date, end),
        ledger.c.reversed_by.is_(None), ledger.c.type == "expense", ledger.c.currency == "NGN"))
    counts = {}
    count = 0
    for category, amount in rows:
        count += 1
        counts[category] = counts.get(category, 0) + amount
    return dict(currency="NGN", count=count, total_kobo=sum(counts.values()), by_category_kobo=counts)


@router.get("/export")
async def export_capture(db: DB, user: Owner):
    """Export v2 capture data only. Session and operation data stay private."""
    result = dict(format="atlas-capture-v2", timezone=ZONE.key,
                  exported_at=datetime.now(timezone.utc))
    for table in (schedules, routine_orders, routine_moves, occurrences, accounts, ledger, transfers, changes):
        rows = await db.execute(select(table).where(table.c.owner == user.id))
        result[table.name] = [{k: v for k, v in row.items() if k != "owner"}
                              for row in rows.mappings()]
    return result


@router.get("/calendar")
async def calendar(user: Owner, db: DB):
    now = datetime.now(ZONE)
    midnight = datetime.combine(now.date() + timedelta(days=1), datetime.min.time(), ZONE)
    return {"timezone": ZONE.key, "today": now.date(),
            "income_categories": list((await income_categories(db, user.id)).values()),
            "categories": list((await expense_categories(db, user.id)).values()),
            "rollover_ms": int((midnight.timestamp() - now.timestamp()) * 1000) + 1000}
