"""Portal schema.

Two disjoint groups of tables live here:

  * the de-identified research tables (Subject, Event) -- populated only by
    app.etl, and holding no direct identifier, no free text, and no calendar
    date finer than a year;
  * the portal's own operational tables (User, ApiKey, Cohort, QueryLog).

The research tables are deliberately generic. What each project actually
records lives in the `attrs` JSON columns, described by config/project.yml.
Adding a clinical variable is a mapping change, not a migration.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    JSON,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

# --------------------------------------------------------------------------
# De-identified research tables
# --------------------------------------------------------------------------


class Subject(Base):
    """One consented patient.

    The columns here are the ones that mean the same thing in any clinical
    registry: an id, a site, the year of the index event, and a survival
    endpoint. Everything project-specific -- diagnosis, molecular status,
    whatever this study happens to record -- lives in `attrs`, keyed by the
    portal names declared in config/project.yml.

    That split is what lets the same code serve a different REDCap project:
    the schema does not know what a glioma is.
    """

    __tablename__ = "subjects"

    id: Mapped[int] = mapped_column(primary_key=True)
    subject_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    # Parsed out of the record number so reformatting it does not lose the site.
    site: Mapped[str | None] = mapped_column(String(32), index=True)
    # Safe Harbor allows the year alone; the full index date is never stored.
    index_year: Mapped[int | None] = mapped_column(Integer, index=True)

    # Survival endpoint, built per the `outcome` block of the mapping.
    survival_days: Mapped[int | None] = mapped_column(Integer, index=True)
    survival_event: Mapped[int] = mapped_column(Integer, default=0, index=True)

    attrs: Mapped[dict] = mapped_column(JSON, default=dict)

    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )

    events: Mapped[list[Event]] = relationship(
        back_populates="subject",
        cascade="all, delete-orphan",
        order_by="Event.start_day",
    )


class Event(Base):
    """Anything that happened to a subject on a known day.

    One table rather than three, because "surgery", "drug course" and
    "radiation course" are the same shape: a kind, an order, a start, an
    optional end, and a bag of attributes. A project with biopsies and
    infusions instead gets the same table with different `kind` values --
    declared under `instruments` in the mapping, never in code.
    """

    __tablename__ = "events"
    __table_args__ = (
        UniqueConstraint("subject_pk", "kind", "seq", name="uq_event_seq"),
        Index("ix_event_kind_day", "kind", "start_day"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    subject_pk: Mapped[int] = mapped_column(
        ForeignKey("subjects.id", ondelete="CASCADE"), index=True
    )
    event_id: Mapped[str] = mapped_column(String(80), unique=True, index=True)

    # matches an `instruments` key in config/project.yml
    kind: Mapped[str] = mapped_column(String(32), index=True)
    seq: Mapped[int] = mapped_column(Integer)

    # Days from the subject's own index date. Never a calendar date.
    start_day: Mapped[int | None] = mapped_column(Integer, index=True)
    end_day: Mapped[int | None] = mapped_column(Integer)

    attrs: Mapped[dict] = mapped_column(JSON, default=dict)

    subject: Mapped[Subject] = relationship(back_populates="events")


# --------------------------------------------------------------------------
# Operational tables
# --------------------------------------------------------------------------


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(160))
    institution: Mapped[str] = mapped_column(String(160))
    # why they want access -- shown to the approver, kept for the audit trail
    purpose: Mapped[str] = mapped_column(Text, default="")
    role: Mapped[str] = mapped_column(String(16), default="researcher")
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    approved_at: Mapped[datetime | None] = mapped_column(DateTime)
    approved_by: Mapped[str | None] = mapped_column(String(255))

    api_keys: Mapped[list[ApiKey]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    cohorts: Mapped[list[Cohort]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class ApiKey(Base):
    """Only the hash is stored; the plaintext key is shown once at creation."""

    __tablename__ = "api_keys"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(120), default="default")
    prefix: Mapped[str] = mapped_column(String(24), index=True)
    key_hash: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime)

    user: Mapped[User] = relationship(back_populates="api_keys")


class Cohort(Base):
    __tablename__ = "cohorts"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(160))
    description: Mapped[str] = mapped_column(Text, default="")
    query_json: Mapped[str] = mapped_column(Text)
    subject_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )

    user: Mapped[User] = relationship(back_populates="cohorts")


class LoadRun(Base):
    """One ETL run: requested, in progress, or finished.

    The web process cannot pull from REDCap -- it holds no token, by design.
    An admin asking for a reload therefore queues a row here, and the worker
    (which does hold the token, and can live on another host entirely) picks
    it up. The same table records scheduled runs, so history is unified.
    """

    __tablename__ = "load_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(16), default="live")
    trigger: Mapped[str] = mapped_column(String(16), default="manual")  # manual|scheduled
    status: Mapped[str] = mapped_column(String(16), default="queued", index=True)
    requested_by: Mapped[str | None] = mapped_column(String(255))
    requested_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)
    subjects_loaded: Mapped[int | None] = mapped_column(Integer)
    subjects_removed: Mapped[int | None] = mapped_column(Integer)
    message: Mapped[str] = mapped_column(Text, default="")


class QueryLog(Base):
    """Who asked what. Retained so access can be reconstructed on request."""

    __tablename__ = "query_log"
    __table_args__ = (Index("ix_querylog_user_time", "user_id", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    api_key_id: Mapped[int | None] = mapped_column(ForeignKey("api_keys.id"))
    endpoint: Mapped[str] = mapped_column(String(160))
    query_json: Mapped[str] = mapped_column(Text, default="")
    result_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), index=True
    )
