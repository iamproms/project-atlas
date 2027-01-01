import uuid
from datetime import datetime, date
from typing import List, Optional
from sqlalchemy import String, ForeignKey, DateTime, Date, Boolean, UniqueConstraint, Text, Float, BigInteger
from sqlalchemy.orm import Mapped, mapped_column, relationship
from .database import Base

class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    username: Mapped[Optional[str]] = mapped_column(String(255), unique=True, index=True, nullable=True)
    hashed_password: Mapped[str] = mapped_column(String(255))
    full_name: Mapped[Optional[str]] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    habits: Mapped[List["Habit"]] = relationship(back_populates="owner", cascade="all, delete-orphan")
    projects: Mapped[List["Project"]] = relationship(back_populates="owner", cascade="all, delete-orphan")
    daily_notes: Mapped[List["DailyNote"]] = relationship(back_populates="owner", cascade="all, delete-orphan")
    habit_logs: Mapped[List["HabitLog"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    project_focuses: Mapped[List["ProjectFocus"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    expenses: Mapped[List["Expense"]] = relationship(back_populates="owner", cascade="all, delete-orphan")
    transactions: Mapped[List["Transaction"]] = relationship(back_populates="owner", cascade="all, delete-orphan")
    budgets: Mapped[List["Budget"]] = relationship(back_populates="owner", cascade="all, delete-orphan")
    todos: Mapped[List["Todo"]] = relationship(back_populates="owner", cascade="all, delete-orphan")
    learning_sessions: Mapped[List["LearningSession"]] = relationship(back_populates="owner", cascade="all, delete-orphan")
    resources: Mapped[List["Resource"]] = relationship(back_populates="owner", cascade="all, delete-orphan")
    workouts: Mapped[List["Workout"]] = relationship(back_populates="owner", cascade="all, delete-orphan")
    vision_items: Mapped[List["VisionItem"]] = relationship(back_populates="owner", cascade="all, delete-orphan")

class Habit(Base):
    __tablename__ = "habits"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    name: Mapped[str] = mapped_column(String(255))
    description: Mapped[Optional[str]] = mapped_column(Text)
    difficulty: Mapped[str] = mapped_column(String(50), default="medium")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    owner: Mapped["User"] = relationship(back_populates="habits")
    logs: Mapped[List["HabitLog"]] = relationship(back_populates="habit", cascade="all, delete-orphan")

class HabitLog(Base):
    __tablename__ = "habit_logs"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    habit_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("habits.id"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    date: Mapped[date] = mapped_column(Date, index=True)
    completed: Mapped[bool] = mapped_column(Boolean, default=False)

    habit: Mapped["Habit"] = relationship(back_populates="logs")
    user: Mapped["User"] = relationship(back_populates="habit_logs")

    __table_args__ = (
        UniqueConstraint("user_id", "habit_id", "date", name="uq_user_habit_date"),
    )

class Project(Base):
    __tablename__ = "projects"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    name: Mapped[str] = mapped_column(String(255))
    description: Mapped[Optional[str]] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    
    # New Fields
    status: Mapped[str] = mapped_column(String(50), default="idea") # idea, in_progress, on_hold, completed
    priority: Mapped[str] = mapped_column(String(20), default="medium") # low, medium, high
    deadline: Mapped[Optional[date]] = mapped_column(Date)
    tags: Mapped[Optional[str]] = mapped_column(Text) # Comma separated for now

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    owner: Mapped["User"] = relationship(back_populates="projects")
    focus_history: Mapped[List["ProjectFocus"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    todos: Mapped[List["Todo"]] = relationship(back_populates="project")

class ProjectFocus(Base):
    __tablename__ = "project_focus"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    date: Mapped[date] = mapped_column(Date, primary_key=True, index=True)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id"))

    user: Mapped["User"] = relationship(back_populates="project_focuses")
    project: Mapped["Project"] = relationship(back_populates="focus_history")

    __table_args__ = (
        UniqueConstraint("user_id", "date", name="uq_user_focus_date"),
    )

class DailyNote(Base):
    __tablename__ = "daily_notes"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    date: Mapped[date] = mapped_column(Date, index=True)
    content: Mapped[str] = mapped_column(Text)
    mood: Mapped[Optional[str]] = mapped_column(String(50))
    highlight: Mapped[Optional[str]] = mapped_column(String(255))
    lowlight: Mapped[Optional[str]] = mapped_column(String(255))
    tags: Mapped[Optional[str]] = mapped_column(Text) # JSON or comma-separated
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    owner: Mapped["User"] = relationship(back_populates="daily_notes")

    __table_args__ = (
        UniqueConstraint("user_id", "date", name="uq_user_note_date"),
    )

class Expense(Base):
    currency: Mapped[str] = mapped_column(String(3), default="NGN")
    __tablename__ = "expenses"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    date: Mapped[date] = mapped_column(Date, index=True)
    amount: Mapped[float] = mapped_column(Float)
    category: Mapped[str] = mapped_column(String(50))
    description: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    owner: Mapped["User"] = relationship(back_populates="expenses")

class Transaction(Base):
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id"))
    to_account_id: Mapped[Optional[uuid.UUID]] = mapped_column(ForeignKey("accounts.id"))
    __tablename__ = "transactions"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    
    date: Mapped[date] = mapped_column(Date, index=True)
    amount: Mapped[float] = mapped_column(Float)
    type: Mapped[str] = mapped_column(String(20), default="EXPENSE") # INCOME, EXPENSE, TRANSFER
    category: Mapped[str] = mapped_column(String(50), index=True)
    description: Mapped[str] = mapped_column(String(255))
    currency: Mapped[str] = mapped_column(String(3), default="NGN")
    is_recurring: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    owner: Mapped["User"] = relationship(back_populates="transactions")

class RecurringTransaction(Base):
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id"))
    __tablename__ = "recurring_transactions"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    
    amount: Mapped[float] = mapped_column(Float)
    type: Mapped[str] = mapped_column(String(20)) # INCOME, EXPENSE
    category: Mapped[str] = mapped_column(String(50))
    description: Mapped[str] = mapped_column(String(255))
    frequency: Mapped[str] = mapped_column(String(20)) # WEEKLY, MONTHLY, YEARLY
    next_date: Mapped[date] = mapped_column(Date)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

class Budget(Base):
    __tablename__ = "budgets"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    category: Mapped[str] = mapped_column(String(50), index=True)
    amount: Mapped[float] = mapped_column(Float)
    period: Mapped[str] = mapped_column(String(20), default="MONTHLY") # WEEKLY, MONTHLY
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    owner: Mapped["User"] = relationship(back_populates="budgets")

    __table_args__ = (
        UniqueConstraint("user_id", "category", "period", name="uq_user_category_budget_period"),
    )

class Todo(Base):
    __tablename__ = "todos"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    project_id: Mapped[Optional[uuid.UUID]] = mapped_column(ForeignKey("projects.id"), index=True, nullable=True)
    
    date: Mapped[date] = mapped_column(Date, index=True)
    content: Mapped[str] = mapped_column(String(255))
    priority: Mapped[str] = mapped_column(String(10), default="medium") # low, medium, high
    is_completed: Mapped[bool] = mapped_column(Boolean, default=False)
    is_carried_over: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    owner: Mapped["User"] = relationship(back_populates="todos")
    project: Mapped["Project"] = relationship(back_populates="todos")

class LearningSession(Base):
    __tablename__ = "learning_sessions"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    date: Mapped[date] = mapped_column(Date, index=True)
    subject: Mapped[str] = mapped_column(String(100), index=True)
    resource_type: Mapped[Optional[str]] = mapped_column(String(50)) # Book, Course, Podcast, etc.
    resource_name: Mapped[Optional[str]] = mapped_column(String(255))
    takeaways: Mapped[Optional[str]] = mapped_column(Text)
    duration_minutes: Mapped[int] = mapped_column()
    resources: Mapped[Optional[str]] = mapped_column(Text) # JSON or Comma-separated links
    notes: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    # Link to Resource
    resource_id: Mapped[Optional[uuid.UUID]] = mapped_column(ForeignKey("resources.id"), nullable=True)
    
    owner: Mapped["User"] = relationship(back_populates="learning_sessions")
    resource: Mapped["Resource"] = relationship(back_populates="sessions")

class Resource(Base):
    __tablename__ = "resources"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    
    title: Mapped[str] = mapped_column(String(255), index=True)
    type: Mapped[str] = mapped_column(String(50)) # Book, Course, Video, Article, Project
    status: Mapped[str] = mapped_column(String(50), default="backlog") # backlog, active, completed, dropped
    
    current_progress: Mapped[int] = mapped_column(default=0)
    total_progress: Mapped[int] = mapped_column(default=100)
    units: Mapped[str] = mapped_column(String(20), default="%") # pages, %, chapters, hours
    
    link: Mapped[Optional[str]] = mapped_column(String(500))
    cover_image: Mapped[Optional[str]] = mapped_column(String(500))
    notes: Mapped[Optional[str]] = mapped_column(Text)
    
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    owner: Mapped["User"] = relationship(back_populates="resources")
    sessions: Mapped[List["LearningSession"]] = relationship(back_populates="resource")

class Workout(Base):
    __tablename__ = "workouts"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    date: Mapped[date] = mapped_column(Date, index=True)
    type: Mapped[str] = mapped_column(String(100)) # e.g., "Leg Day", "Push"
    notes: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    owner: Mapped["User"] = relationship(back_populates="workouts")
    sets: Mapped[List["ExerciseSet"]] = relationship(back_populates="workout", cascade="all, delete-orphan")

class ExerciseSet(Base):
    __tablename__ = "exercise_sets"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workout_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workouts.id"), index=True)
    exercise_name: Mapped[str] = mapped_column(String(100), index=True)
    weight: Mapped[float] = mapped_column(Float)
    reps: Mapped[int] = mapped_column()
    order: Mapped[int] = mapped_column() # Order in the workout
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    workout: Mapped["Workout"] = relationship(back_populates="sets")

class VisionItem(Base):
    __tablename__ = "vision_items"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    
    type: Mapped[str] = mapped_column(String(50)) # IMAGE, TEXT, GOAL, ANTI_VISION
    content: Mapped[str] = mapped_column(Text) # Image URL or Text content
    section: Mapped[str] = mapped_column(String(50)) # NORTH_STAR, QUARTERLY, VISUAL_BOARD
    
    # Optional fields for goals
    target_date: Mapped[Optional[date]] = mapped_column(Date)
    is_achieved: Mapped[bool] = mapped_column(Boolean, default=False)
    
    # Metadata
    order: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    owner: Mapped["User"] = relationship(back_populates="vision_items")


from .foundation_schema import define

sessions, receipts, schedules, occurrences, accounts, ledger = define(Base.metadata)


class LegacyAccount(Base):
    __tablename__ = "accounts"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    type: Mapped[str] = mapped_column(String(50))
    balance: Mapped[float] = mapped_column(Float, default=0)
    currency: Mapped[str] = mapped_column(String(3), default="NGN")
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

# Keep the original Alembic foundation schema frozen.
from sqlalchemy import Column, Uuid
sessions.append_column(Column("device", String(32)))
sessions.append_column(Column("connected", DateTime(timezone=True)))
sessions.append_column(Column("expires", DateTime(timezone=True)))
sessions.append_column(Column("challenge", String(43)))

from .finance_schema import account_columns, transfers_table, changes_table
for column in account_columns():
    accounts.append_column(column)
transfers = transfers_table(Base.metadata)
ledger.append_column(Column("reversed_by", Uuid))
changes = changes_table(Base.metadata)

# A daily ordering preference applies until superseded, independently of schedule edits.
import sqlalchemy as sa
routine_orders = sa.Table("routine_orders", Base.metadata,
    sa.Column("owner", sa.Uuid, sa.ForeignKey("users.id"), primary_key=True),
    sa.Column("section", sa.String(16), primary_key=True),
    sa.Column("effective", sa.Date, primary_key=True),
    sa.Column("positions", sa.JSON, nullable=False))

routine_moves = sa.Table("routine_moves", Base.metadata,
    sa.Column("owner", sa.Uuid, primary_key=True),
    sa.Column("item_id", sa.Uuid, primary_key=True),
    sa.Column("revision", sa.Integer, primary_key=True),
    sa.Column("effective", sa.Date, primary_key=True),
    sa.Column("section", sa.String(16), nullable=False),
    sa.ForeignKeyConstraint(["owner", "item_id", "revision"],
        ["routine_schedules.owner", "routine_schedules.item_id", "routine_schedules.revision"]))
