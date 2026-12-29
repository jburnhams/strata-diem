"""The application server: `./diem serve` starts the FastAPI backend and serves the built React app.

    ./diem serve [--host 127.0.0.1] [--port 8383]

From strata-python: health, settings, system, docs, the error answers and the web app's pages. This app's own routes:

    GET /api/entries?month=YYYY-MM          the month's entries, each with its sources and status
    GET|PUT|DELETE /api/entries/{id}        one entry
    POST /api/entries                       add one
    PUT /api/entries/{id}/confirmation      say it happened, or take that back
    POST /api/entries/{id}/evidence         attach a source
    DELETE /api/entries/{id}/evidence/{e}   detach one
    GET /api/inbox?month=YYYY-MM            what the sources said, and the entry each went into
    POST /api/inbox/import                  read the sources for some days and propose entries
    GET /api/review?queue=sure|check        proposals to look at (review.py)
    POST /api/review/approve|reject         say yes or no to many at once

The routes are typed (response models from `diary`), so `./diem openapi` writes `web/openapi.json`."""

import os
from collections.abc import Sequence

from fastapi import FastAPI
from pydantic import BaseModel
from sqlalchemy.orm import Session
from strata_python import web
from strata_python.db.web import DbSession, add_database

from strata_diem import __version__, db, diary, inbox, review, settings, system

HERE = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(HERE, "static")
LANDING = os.path.join(HERE, "landing.html")
COMMIT = web.source_commit(__file__)  # None when installed from a wheel


class Confirmation(BaseModel):
    confirmed: bool


def create_app() -> FastAPI:
    app = web.base_app("strata-diem", __version__, settings.SETTINGS, commit=COMMIT)
    # A refusal is a ValueError (400) and a missing entry a KeyError (404): no try/except in the routes.
    web.add_error_handlers(app)
    # Opened and migrated on the first request that needs it, so a server nobody records on makes no database.
    records = add_database(app, db.PROJECT, default=db.default_url)

    # Annotated with its model, so the schema's StrataDiemSystemInfo lists these fields and the web types have them.
    def numbers() -> system.AppNumbers:
        with Session(records.engine()) as s:
            n = diary.count(s)
        return system.AppNumbers(entries=n, home_bytes=system.folder_bytes(settings.SETTINGS.home()))

    web.add_system(app, __version__, commit=COMMIT, folders={"home": settings.SETTINGS.home}, extra=numbers)

    @app.get("/api/entries")
    def get_entries(month: str, s: DbSession) -> list[diary.EntryOut]:
        return diary.month(s, month)

    @app.post("/api/entries")
    def post_entry(b: diary.EntryIn, s: DbSession) -> diary.EntryOut:
        return diary.save(s, b)

    @app.get("/api/entries/{entry_id}")
    def get_entry(entry_id: int, s: DbSession) -> diary.EntryOut:
        return diary.get(s, entry_id)

    @app.put("/api/entries/{entry_id}")
    def put_entry(entry_id: int, b: diary.EntryIn, s: DbSession) -> diary.EntryOut:
        return diary.save(s, b, entry_id)

    @app.delete("/api/entries/{entry_id}")
    def delete_entry(entry_id: int, s: DbSession) -> diary.EntryOut:
        return diary.remove(s, entry_id)

    @app.put("/api/entries/{entry_id}/confirmation")
    def put_confirmation(entry_id: int, b: Confirmation, s: DbSession) -> diary.EntryOut:
        return diary.confirm(s, entry_id, b.confirmed)

    @app.post("/api/entries/{entry_id}/evidence")
    def post_evidence(entry_id: int, b: diary.EvidenceIn, s: DbSession) -> diary.EntryOut:
        return diary.add_evidence(s, entry_id, b)

    @app.delete("/api/entries/{entry_id}/evidence/{evidence_id}")
    def delete_evidence(entry_id: int, evidence_id: int, s: DbSession) -> diary.EntryOut:
        return diary.remove_evidence(s, entry_id, evidence_id)

    @app.get("/api/inbox")
    def get_inbox(month: str, s: DbSession) -> list[inbox.InboxItem]:
        return inbox.listing(s, month)

    @app.post("/api/inbox/import")
    def post_import(b: inbox.Range, s: DbSession) -> inbox.Imported:
        return inbox.run(s, b)

    @app.get("/api/review")
    def get_review(
        s: DbSession, queue: review.Queue = "sure", year: int | None = None, offset: int = 0, limit: int = 50
    ) -> review.Queued:
        return review.queue(s, queue, year, max(offset, 0), min(max(limit, 1), 200))

    @app.post("/api/review/approve")
    def post_approve(b: review.Chosen, s: DbSession) -> review.Done:
        return review.approve(s, b.ids)

    @app.post("/api/review/reject")
    def post_reject(b: review.Chosen, s: DbSession) -> review.Done:
        return review.reject(s, b.ids)

    web.add_web(app, STATIC, LANDING)  # last: its catch-all serves the web app at every other path
    return app


def main(argv: Sequence[str] | None = None) -> None:
    web.serve(create_app(), argv, default_port=8383, banner=f"settings and records: {settings.SETTINGS.home()}")
