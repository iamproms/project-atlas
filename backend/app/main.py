import uuid
import secrets
import os
import resend
from fastapi import FastAPI, Depends, HTTPException, status, Form, Header
from fastapi.middleware.cors import CORSMiddleware

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func

from . import models, schemas, auth, database
from .routers import capture, devices, finance
from .routers import habits, projects, daily_notes, expenses, search, budgets, todos, learning, workouts, user_data, ai, resources, vision
from datetime import timedelta, datetime, timezone


app = FastAPI(title="Atlas API")

@app.on_event("startup")
async def startup():
    # Persistent databases must be upgraded explicitly through Alembic.
    if database.engine.dialect.name != "sqlite" or database.engine.url.database != ":memory:":
        return
    async with database.engine.begin() as conn:
        await conn.run_sync(models.Base.metadata.create_all)
    
    print("✅ Database tables initialized.")

app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv("WEB_ORIGINS", "http://localhost:5173").split(","),
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.post("/auth/register", response_model=schemas.User, status_code=status.HTTP_201_CREATED)
async def register(user_in: schemas.UserCreate, setup_key: str = Header(""), db: AsyncSession = Depends(database.get_db)):
    expected = os.getenv("OWNER_SETUP_KEY")
    if not expected or not secrets.compare_digest(setup_key.encode(), expected.encode()):
        raise HTTPException(403, "Registration closed")
    if user_in.email.lower() != os.getenv("OWNER_EMAIL", "").strip().lower():
        raise HTTPException(403, "Registration closed")
    email_lower = user_in.email.lower().strip()
    from sqlalchemy import func
    result = await db.execute(select(models.User).where(func.lower(models.User.email) == email_lower))
    if result.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email already registered"
        )
    
    hashed_password = auth.get_password_hash(user_in.password)
    db_user = models.User(
        email=email_lower,
        hashed_password=hashed_password,
        full_name=user_in.full_name
    )
    db.add(db_user)
    await db.commit()
    await db.refresh(db_user)
    return db_user

app.include_router(capture.router)
app.include_router(devices.router)
app.include_router(finance.router)
app.include_router(habits.router)
app.include_router(projects.router)
app.include_router(daily_notes.router)
app.include_router(expenses.router)
app.include_router(search.router)
app.include_router(budgets.router)
app.include_router(todos.router)
app.include_router(learning.router)
app.include_router(workouts.router)
app.include_router(user_data.router)
app.include_router(ai.router)
app.include_router(resources.router)
app.include_router(vision.router)


def device_label(agent):
    if agent.startswith("Atlas-Plasma/"):
        return "KDE Desktop"
    if "Dalvik/" in agent:
        return "Android"
    return "Web browser" if "Mozilla/" in agent else "Atlas client"


@app.post("/auth/login", response_model=schemas.Token)
async def login(
    agent: str = Header("", alias="User-Agent"),
    username: str = Form(...), # This 'username' field from OAuth2 form will hold either email or username
    password: str = Form(...),
    db: AsyncSession = Depends(database.get_db)
):
    from sqlalchemy import or_, func
    
    # Check if 'username' is an email (contains @) or a username
    identifier = username.lower().strip()
    
    result = await db.execute(
        select(models.User).where(
            or_(
                func.lower(models.User.email) == identifier,
                func.lower(models.User.username) == identifier
            )
        )
    )
    user = result.scalar_one_or_none()
    
    if not user or not auth.verify_password(password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    sid, nonce = uuid.uuid4(), uuid.uuid4()
    device = device_label(agent)
    await db.execute(models.sessions.insert().values(owner=user.id, id=sid, nonce=nonce,
        device=device, connected=datetime.now(timezone.utc), expires=auth.refresh_expiry()))
    await db.commit()
    return auth.tokens(user.id, sid, nonce)


@app.post("/auth/logout")
async def logout(token: str = Depends(auth.oauth2_scheme), db: AsyncSession = Depends(database.get_db)):
    owner, sid = auth.decode(token, "access")
    sessions = models.sessions
    await db.execute(sessions.delete().where(sessions.c.owner == owner, sessions.c.id == sid))
    await db.commit()
    return {"revoked": True}


from pydantic import BaseModel
class RefreshTokenRequest(BaseModel):
    refresh_token: str

@app.post("/auth/refresh", response_model=schemas.Token)
async def refresh_token(
    refresh_req: RefreshTokenRequest,
    agent: str = Header("", alias="User-Agent"),
    db: AsyncSession = Depends(database.get_db)
):
    owner, sid, old = auth.decode(refresh_req.refresh_token, "refresh")
    nonce = uuid.uuid4()
    sessions = models.sessions
    result = await db.execute(sessions.update().where(
        sessions.c.owner == owner, sessions.c.id == sid, sessions.c.nonce == old
    ).values(nonce=nonce, expires=auth.refresh_expiry(), device=func.coalesce(sessions.c.device, device_label(agent))))
    if result.rowcount != 1:
        raise HTTPException(401, "Session expired")
    await db.commit()
    return auth.tokens(owner, sid, nonce)


@app.post("/auth/forgot-password")
async def forgot_password(
    request: schemas.ForgotPasswordRequest,
    db: AsyncSession = Depends(database.get_db)
):
    from sqlalchemy import func
    email_lower = request.email.lower().strip()
    result = await db.execute(select(models.User).where(func.lower(models.User.email) == email_lower))
    user = result.scalar_one_or_none()
    
    if not user:
        return {"message": "If an account exists with that email, a reset link has been sent."}
    
    # Create a reset token (JWT) valid for 15 minutes
    reset_id = uuid.uuid4()
    await db.execute(models.sessions.insert().values(owner=user.id, id=reset_id, nonce=uuid.uuid4(), device="reset"))
    await db.commit()
    reset_token = auth.create_access_token(
        data={"sub": str(user.id), "type": "password_reset", "sid": str(reset_id)},
        expires_delta=timedelta(minutes=15)
    )
    
    # Send Email via Resend
    resend.api_key = os.getenv("RESEND_API_KEY")
    try:
        resend.Emails.send({
            "from": "Atlas <onboarding@resend.dev>",
            "to": [user.email],
            "subject": "Reset your Atlas Password",
            "html": f"""
                <div style="font-family: sans-serif; max-width: 600px; margin: auto; padding: 20px; border: 1px solid #eee; border-radius: 12px;">
                    <h2 style="color: #2eaadc; margin-bottom: 20px;">Reset your password</h2>
                    <p>You requested a password reset for your Atlas account. Copy the token below and paste it into the reset page:</p>
                    <div style="background: #f9f9f9; padding: 15px; border-radius: 8px; font-family: monospace; font-size: 14px; word-break: break-all; border: 1px solid #ddd; margin: 20px 0;">
                        {reset_token}
                    </div>
                    <p style="color: #666; font-size: 12px; line-height: 1.5;">
                        This token will expire in <strong>15 minutes</strong>.<br/>
                        If you didn't request this, you can safely ignore this email.
                    </p>
                    <hr style="border: none; border-top: 1px solid #eee; margin: 20px 0;" />
                    <p style="text-align: center; color: #aaa; font-size: 10px;">Atlas System • Automated Message</p>
                </div>
            """
        })
    except Exception:
        print("Password reset mail delivery failed")

    return {"message": "If an account exists with that email, a reset link has been sent."}

@app.post("/auth/reset-password")
async def reset_password(
    request: schemas.ResetPasswordRequest,
    db: AsyncSession = Depends(database.get_db)
):
    user_id, reset_id = auth.decode(request.token, "password_reset")
    sessions = models.sessions
    consumed = await db.execute(sessions.delete().where(
        sessions.c.owner == user_id, sessions.c.id == reset_id))
    if consumed.rowcount != 1:
        raise HTTPException(400, "Reset link is no longer valid")

    result = await db.execute(select(models.User).where(models.User.id == user_id))
    user = result.scalar_one_or_none()
    
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    
    await db.execute(models.sessions.delete().where(models.sessions.c.owner == user.id))
    user.hashed_password = auth.get_password_hash(request.new_password)
    await db.commit()
    
    return {"message": "Password has been successfully reset."}

@app.get("/health")
async def health_check():
    return {"status": "ok", "message": "Atlas API is online"}

@app.get("/")
async def root():
    return {"message": "Welcome to Atlas API"}
