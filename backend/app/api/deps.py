"""Request authentication and the access log.

Two credentials are accepted: a browser session cookie, and an
`Authorization: Bearer <key>` API key. Both resolve to the same User, so
every route is written once and the audit trail records which one was used.
"""
from __future__ import annotations

import json
from datetime import datetime

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import models
from app.db.session import get_db
from app.services import security

SESSION_COOKIE = "cohort_session"


class Principal:
    """The authenticated caller, plus how they authenticated."""

    def __init__(self, user: models.User, api_key: models.ApiKey | None = None):
        self.user = user
        self.api_key = api_key

    @property
    def is_admin(self) -> bool:
        return self.user.role == "admin"


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, detail)


def current_principal(
    request: Request, db: Session = Depends(get_db)
) -> Principal:
    header = request.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        plaintext = header[7:].strip()
        prefix = security.key_prefix(plaintext)
        if not prefix:
            raise _unauthorized("Malformed API key.")
        key = db.scalar(
            select(models.ApiKey).where(
                models.ApiKey.prefix == prefix, models.ApiKey.revoked_at.is_(None)
            )
        )
        if key is None or key.key_hash != security.hash_api_key(plaintext):
            raise _unauthorized("That API key is not valid.")
        key.last_used_at = datetime.utcnow()
        db.commit()
        user = db.get(models.User, key.user_id)
        if user is None or user.status != "approved":
            raise HTTPException(status.HTTP_403_FORBIDDEN, "This account is not approved.")
        return Principal(user, key)

    token = request.cookies.get(SESSION_COOKIE)
    if token:
        user_id = security.read_session(token)
        if user_id:
            user = db.get(models.User, user_id)
            if user and user.status == "approved":
                return Principal(user)
            if user and user.status == "pending":
                raise HTTPException(
                    status.HTTP_403_FORBIDDEN,
                    "This account is awaiting approval. You'll get an email when it's ready.",
                )

    raise _unauthorized("Sign in or supply an API key to query the portal.")


def require_admin(principal: Principal = Depends(current_principal)) -> Principal:
    if not principal.is_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Administrator access required.")
    return principal


def log_query(
    db: Session,
    principal: Principal,
    endpoint: str,
    query: dict | None,
    result_count: int,
) -> None:
    db.add(
        models.QueryLog(
            user_id=principal.user.id,
            api_key_id=principal.api_key.id if principal.api_key else None,
            endpoint=endpoint,
            query_json=json.dumps(query or {}, default=str)[:8000],
            result_count=result_count,
        )
    )
    db.commit()
