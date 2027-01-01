import os
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional, Union, Any
from jose import jwt
from passlib.context import CryptContext
from dotenv import load_dotenv
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from . import models, schemas, database

load_dotenv()

SECRET_KEY = os.getenv("SECRET_KEY")
if not SECRET_KEY or len(SECRET_KEY.strip()) < 32:
    raise RuntimeError("Configure SECRET_KEY with at least 32 random characters")
ALGORITHM = os.getenv("ALGORITHM", "HS256")
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "30"))

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)

def get_password_hash(password: str) -> str:
    return pwd_context.hash(password)

def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.now(timezone.utc) + expires_delta
    else:
        expire = datetime.now(timezone.utc) + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode.setdefault("type", "access")
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt

def refresh_expiry():
    return datetime.now(timezone.utc) + timedelta(days=int(os.getenv("REFRESH_TOKEN_EXPIRE_DAYS", "7")))


def create_refresh_token(data: dict) -> str:
    # Refresh token typically has a longer expiration
    expire = refresh_expiry()
    to_encode = data.copy()
    to_encode.update({"exp": expire, "type": "refresh"})
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt

def decode(token, purpose):
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM],
                             options={"require_exp": True, "require_sub": True})
        if payload.get("type") != purpose:
            raise ValueError
        owner, sid = uuid.UUID(payload["sub"]), uuid.UUID(payload["sid"])
        if purpose == "refresh":
            return owner, sid, uuid.UUID(payload["jti"])
        return owner, sid
    except (jwt.JWTError, KeyError, TypeError, ValueError, AttributeError):
        raise HTTPException(401, "Invalid or expired credentials")


def tokens(owner, sid, nonce):
    claims = {"sub": str(owner), "sid": str(sid)}
    return {"access_token": create_access_token(claims),
            "refresh_token": create_refresh_token(dict(claims, jti=str(nonce))),
            "token_type": "bearer"}


async def get_current_user(db: AsyncSession = Depends(database.get_db),
                           token: str = Depends(oauth2_scheme)):
    owner, sid = decode(token, "access")
    sessions = models.sessions
    user = await db.scalar(select(models.User).join(sessions, sessions.c.owner == models.User.id)
                           .where(sessions.c.owner == owner, sessions.c.id == sid))
    if user is None:
        raise HTTPException(401, "Session expired")
    return user
