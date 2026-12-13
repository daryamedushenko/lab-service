import os
from contextvars import ContextVar
from datetime import date, datetime, timezone
from sqlalchemy import JSON, Column, ForeignKey, String, Table, Text, UniqueConstraint, event, insert, inspect
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship

url = os.getenv("DATABASE_URL", "sqlite+aiosqlite:///./dev.db")
url = url.replace("postgres://", "postgresql://", 1).replace("postgresql://", "postgresql+asyncpg://", 1)
engine = create_async_engine(url)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)
actor: ContextVar = ContextVar("actor", default=(None, ""))

def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)

class Base(DeclarativeBase):
    id: Mapped[int] = mapped_column(primary_key=True)
    deleted: Mapped[bool] = mapped_column(default=False)

def link(name, left):
    return Table(name, Base.metadata, Column("owner_id", ForeignKey(f"{left}.id"), primary_key=True),
                 Column("skill_id", ForeignKey("skills.id"), primary_key=True))

student_skills, vacancy_skills = link("student_skills", "students"), link("vacancy_skills", "vacancies")

def one(**kw):
    return relationship(lazy="selectin", **kw)

class User(Base):
    __tablename__ = "users"
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str] = mapped_column(String(200))
    full_name: Mapped[str] = mapped_column(String(150))
    role: Mapped[str] = mapped_column(String(10))
    blocked: Mapped[bool] = mapped_column(default=False)
    block_reason: Mapped[str] = mapped_column(Text, default="")
    consent_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(default=now)
    def __str__(self):
        return self.email

class Skill(Base):
    __tablename__ = "skills"
    name: Mapped[str] = mapped_column(String(100), unique=True)
    kind: Mapped[str] = mapped_column(String(10), default="skill")  # skill | tag | direction
    def __str__(self):
        return f"{self.name} ({self.kind})"

class Student(Base):
    __tablename__ = "students"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), unique=True)
    experience: Mapped[str] = mapped_column(Text, default="")
    preferred_format: Mapped[str] = mapped_column(String(6), default="")
    resume_url: Mapped[str] = mapped_column(String(500), default="")
    github_url: Mapped[str] = mapped_column(String(500), default="")
    scholar_url: Mapped[str] = mapped_column(String(500), default="")
    embedding: Mapped[list | None] = mapped_column(JSON)
    user: Mapped[User] = one()
    skills: Mapped[list[Skill]] = one(secondary=student_skills)

class Lab(Base):
    __tablename__ = "labs"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), unique=True)
    name: Mapped[str] = mapped_column(String(200), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    directions: Mapped[str] = mapped_column(String(500), default="")
    contact_email: Mapped[str] = mapped_column(String(254), default="")
    website: Mapped[str] = mapped_column(String(500), default="")
    user: Mapped[User] = one()
    def __str__(self):
        return self.name or f"Лаборатория {self.id}"

class Vacancy(Base):
    __tablename__ = "vacancies"
    lab_id: Mapped[int] = mapped_column(ForeignKey("labs.id"))
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)
    direction: Mapped[str] = mapped_column(String(100))
    work_format: Mapped[str] = mapped_column(String(6))
    places: Mapped[int] = mapped_column(default=1)
    deadline: Mapped[date | None]
    status: Mapped[str] = mapped_column(String(10), default="draft")
    reject_reason: Mapped[str] = mapped_column(Text, default="")
    embedding: Mapped[list | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(default=now)
    lab: Mapped[Lab] = one()
    skills: Mapped[list[Skill]] = one(secondary=vacancy_skills)
    def __str__(self):
        return self.title

class Application(Base):
    __tablename__ = "applications"
    __table_args__ = (UniqueConstraint("vacancy_id", "student_id"),)
    vacancy_id: Mapped[int] = mapped_column(ForeignKey("vacancies.id"))
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id"))
    cover_letter: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(10), default="new")
    match_score: Mapped[int] = mapped_column(default=0)
    ai_summary: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(default=now)
    vacancy: Mapped[Vacancy] = one()
    student: Mapped[Student] = one()

class AuditLog(Base):
    __tablename__ = "audit_log"
    entity: Mapped[str] = mapped_column(String(50))
    entity_id: Mapped[int]
    old: Mapped[dict] = mapped_column(JSON)
    new: Mapped[dict] = mapped_column(JSON)
    user_id: Mapped[int | None]
    ip: Mapped[str] = mapped_column(String(45))
    created_at: Mapped[datetime] = mapped_column(default=now)

@event.listens_for(Session, "after_flush")
def audit(session, _):
    for obj in list(session.new) + list(session.dirty):
        if isinstance(obj, AuditLog):
            continue
        state, old, new = inspect(obj), {}, {}
        for a in state.mapper.column_attrs:
            h = state.attrs[a.key].history
            if h.has_changes() and a.key not in ("password_hash", "embedding"):
                old[a.key], new[a.key] = str(h.deleted[0]) if h.deleted else None, str(h.added[0]) if h.added else None
        if new:
            session.connection().execute(insert(AuditLog).values(entity=obj.__tablename__, entity_id=obj.id,
                                                                old=old, new=new, user_id=actor.get()[0], ip=actor.get()[1]))
