"""The app's records, migrated by Alembic (`migrations/`, declared in `strata-db.toml`). See docs/data-model.md.

  entries    one thing that happened, or is planned: a type, a time, a place, a title.
  evidence   each thing that says so (a calendar event, a booking email, a photo, a stay from strata-places), with a
             link and the clues it carries. An entry has many; its status is worked out from them (`diary.status`),
             never stored, as "future" changes by itself. `(source, ref)` is unique, so an importer can run again.

Portable types only, so the same code runs on the SQLite fallback and on the shared Postgres."""

import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Text,
    UniqueConstraint,
    false,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, MappedAsDataclass, mapped_column, relationship
from strata_python.db import NAMING_CONVENTION


class Base(MappedAsDataclass, DeclarativeBase):  # written out: ty refuses a function's result as a base class
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class Evidence(Base):
    __tablename__ = "evidence"
    __table_args__ = (UniqueConstraint("source", "ref"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, init=False)
    entry_id: Mapped[int | None] = mapped_column(
        ForeignKey("entries.id", ondelete="CASCADE"), index=True, init=False
    )  # None: still in the inbox
    source: Mapped[str] = mapped_column(String(32))
    title: Mapped[str] = mapped_column(String(300))
    created: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True))
    ref: Mapped[str | None] = mapped_column(String(300), default=None)  # the source's own stable id
    link: Mapped[str | None] = mapped_column(Text, default=None)
    start_at: Mapped[datetime.datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    end_at: Mapped[datetime.datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    place: Mapped[str | None] = mapped_column(String(200), default=None)
    lat: Mapped[float | None] = mapped_column(Float, default=None)
    lon: Mapped[float | None] = mapped_column(Float, default=None)
    people: Mapped[list[str] | None] = mapped_column(JSON, default=None)
    kind: Mapped[str | None] = mapped_column(String(16), default=None)  # set by the importer; None: typed by hand
    all_day: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    ignored: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())  # you said: not this
    details: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)  # everything else the source says


class Entry(Base):
    __tablename__ = "entries"
    __table_args__ = {"sqlite_autoincrement": True}  # noqa: RUF012 - ids are never reused, so an old link never opens another entry

    id: Mapped[int] = mapped_column(Integer, primary_key=True, init=False)
    title: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(16))
    start_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), index=True)
    created: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True))
    updated: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True))
    end_at: Mapped[datetime.datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    all_day: Mapped[bool] = mapped_column(Boolean, default=False)
    place: Mapped[str | None] = mapped_column(String(200), default=None)
    lat: Mapped[float | None] = mapped_column(Float, default=None)
    lon: Mapped[float | None] = mapped_column(Float, default=None)
    notes: Mapped[str | None] = mapped_column(Text, default=None)
    confirmed_by_hand: Mapped[bool] = mapped_column(Boolean, default=False)
    proposed: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())  # grouped, not yet touched
    day: Mapped[datetime.date | None] = mapped_column(Date, default=None, index=True)  # when not the start's own date
    offset_minutes: Mapped[int | None] = mapped_column(
        Integer, default=None
    )  # local zone there, when not the setting's
    mail_key: Mapped[str | None] = mapped_column(String(64), default=None)  # what mail was last looked for, `mail.py`
    evidence: Mapped[list[Evidence]] = relationship(
        cascade="all", order_by=Evidence.id, lazy="selectin", default_factory=list
    )


class GoogleCalendar(Base):
    """A calendar read live, and where its next fetch carries on from."""

    __tablename__ = "google_calendars"

    account: Mapped[str] = mapped_column(String(32), primary_key=True)
    calendar: Mapped[str] = mapped_column(String(300), primary_key=True)
    name: Mapped[str] = mapped_column(String(300), default="")
    sync_token: Mapped[str | None] = mapped_column(Text, default=None)


class GoogleEvent(Base):
    __tablename__ = "google_events"

    account: Mapped[str] = mapped_column(String(32), primary_key=True)
    calendar: Mapped[str] = mapped_column(String(300), primary_key=True)
    event_id: Mapped[str] = mapped_column(String(300), primary_key=True)
    uid: Mapped[str] = mapped_column(String(300))
    start_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), index=True)
    first_at: Mapped[datetime.datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    end_at: Mapped[datetime.datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    all_day: Mapped[bool] = mapped_column(Boolean, default=False)
    summary: Mapped[str] = mapped_column(String(300), default="")
    location: Mapped[str | None] = mapped_column(String(200), default=None)
    event_type: Mapped[str] = mapped_column(String(32), default="default")
    link: Mapped[str | None] = mapped_column(Text, default=None)
    cancelled: Mapped[bool] = mapped_column(Boolean, default=False)
    raw: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)  # the whole event, as Google sent it


class MailRead(Base):
    """What a model made of one mail or thread (`discover.py`), so nothing is read twice."""

    __tablename__ = "mail_reads"

    key: Mapped[str] = mapped_column(String(100), primary_key=True)  # account, m or t, Gmail's id
    kind: Mapped[str] = mapped_column(String(8))  # booking | reply
    at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True))
    fingerprint: Mapped[str] = mapped_column(String(64))  # what was read, and with which rules
    subject: Mapped[str] = mapped_column(String(300), default="")
    sender: Mapped[str] = mapped_column(String(300), default="")
    link: Mapped[str | None] = mapped_column(Text, default=None)
    events: Mapped[list[dict[str, str]]] = mapped_column(JSON, default_factory=list)
