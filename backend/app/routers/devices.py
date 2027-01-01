"""KDE uses a short-lived authorization code bound to a local S256 verifier."""
import base64
from datetime import datetime, timedelta, timezone
import hashlib
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import select, or_

from .. import auth
from ..models import sessions as table
from .capture import DB, Owner

router = APIRouter(prefix="/v2/devices")
s = table.c


class Approval(BaseModel):
    challenge: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")


class Exchange(BaseModel):
    code: UUID
    verifier: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")


@router.post("/approve")
async def approve(body: Approval, user: Owner, db: DB, response: Response):
    now = datetime.now(timezone.utc)
    code = uuid4()
    await db.execute(table.delete().where(s.owner == user.id, s.challenge.is_not(None), s.expires <= now))
    await db.execute(table.insert().values(owner=user.id, id=code, nonce=uuid4(),
        device="KDE Desktop", challenge=body.challenge, expires=now + timedelta(seconds=90)))
    await db.commit()
    response.headers["Cache-Control"] = "no-store"
    return {"code": code}


@router.post("/exchange")
async def exchange(body: Exchange, db: DB, response: Response):
    digest = hashlib.sha256(body.verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).decode().rstrip("=")
    now = datetime.now(timezone.utc)
    sid, nonce = uuid4(), uuid4()
    # Consume once, even with competing requests. Never use the code as the session ID.
    owner = await db.scalar(table.update().where(
        s.id == body.code, s.challenge == challenge, s.expires > now
    ).values(id=sid, nonce=nonce, challenge=None, connected=now,
             expires=auth.refresh_expiry()).returning(s.owner))
    if owner is None:
        raise HTTPException(400, "Link expired or invalid")
    await db.commit()
    response.headers["Cache-Control"] = "no-store"
    return dict(auth.tokens(owner, sid, nonce), owner=owner)


@router.get("")
async def devices(user: Owner, db: DB, token: str = Depends(auth.oauth2_scheme)):
    _, current = auth.decode(token, "access")
    rows = await db.execute(select(s.id, s.device, s.connected).where(
        s.owner == user.id, s.challenge.is_(None), or_(s.device.is_(None), s.device != "reset"),
        or_(s.expires.is_(None), s.expires > datetime.now(timezone.utc))
    ).order_by(s.connected.desc().nullslast()))
    return [dict(id=row.id, device=row.device or "Earlier session", connected=row.connected,
                 current=row.id == current) for row in rows]


@router.delete("/{sid}")
async def revoke(sid: UUID, user: Owner, db: DB, token: str = Depends(auth.oauth2_scheme)):
    if sid == auth.decode(token, "access")[1]:
        raise HTTPException(400, "Use Log out on this device")
    await db.execute(table.delete().where(s.owner == user.id, s.id == sid, s.challenge.is_(None)))
    await db.commit()
    return {"revoked": True}
