from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import routes_admin, routes_auth, routes_cohorts, routes_data
from app.config import settings
from app.db.session import init_db

DESCRIPTION = """
Query interface to a de-identified neuro-oncology tissue bank.

Every record here has been through a one-way de-identification: names, medical
record numbers, and pathology accessions are dropped at load time and never
stored, dates of birth survive only as an age capped at 90, and every calendar
date is expressed as a whole number of days from the subject's own diagnosis.
Aggregate counts below the configured cell size are suppressed.

Authenticate with `Authorization: Bearer <your API key>`. Keys are issued from
the portal under Account, and every query is logged against the key that made it.
"""

app = FastAPI(
    title=settings.app_name,
    description=DESCRIPTION,
    version="0.1.0",
    docs_url="/docs",
    openapi_url="/openapi.json",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(routes_auth.router, prefix="/api/v1")
app.include_router(routes_data.router, prefix="/api/v1")
app.include_router(routes_cohorts.router, prefix="/api/v1")
app.include_router(routes_admin.router, prefix="/api/v1")


@app.on_event("startup")
def startup() -> None:
    init_db()


@app.get("/health", tags=["ops"])
def health() -> dict:
    return {"status": "ok", "service": settings.app_name}
