from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import SESSION_COOKIE, Principal, current_principal
from app.config import settings
from app.db import models
from app.db.session import get_db
from app.schemas.auth import (
    ApiKeyCreated,
    ApiKeyOut,
    LoginRequest,
    RegisterRequest,
    UserOut,
)
from app.services import security

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=UserOut, status_code=201)
def register(payload: RegisterRequest, db: Session = Depends(get_db)):
    existing = db.scalar(
        select(models.User).where(models.User.email == payload.email.lower())
    )
    if existing:
        raise HTTPException(status.HTTP_409_CONFLICT, "That email already has an account.")

    # The first account bootstraps the portal; everyone after waits for review.
    first_user = db.scalar(select(models.User).limit(1)) is None

    user = models.User(
        email=payload.email.lower(),
        name=payload.name,
        institution=payload.institution,
        purpose=payload.purpose,
        password_hash=security.hash_password(payload.password),
        role="admin" if first_user else "researcher",
        status="approved" if first_user else "pending",
        approved_at=datetime.utcnow() if first_user else None,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@router.post("/login", response_model=UserOut)
def login(payload: LoginRequest, response: Response, db: Session = Depends(get_db)):
    user = db.scalar(select(models.User).where(models.User.email == payload.email.lower()))
    if user is None or not security.verify_password(payload.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Email or password is incorrect.")
    if user.status == "pending":
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "This account is awaiting approval. You'll get an email when it's ready.",
        )
    if user.status == "suspended":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This account has been suspended.")

    response.set_cookie(
        SESSION_COOKIE,
        security.issue_session(user.id),
        httponly=True,
        samesite="lax",
        max_age=settings.session_ttl_hours * 3600,
    )
    return user


@router.post("/logout", status_code=204)
def logout(response: Response):
    response.delete_cookie(SESSION_COOKIE)


@router.get("/me", response_model=UserOut)
def me(principal: Principal = Depends(current_principal)):
    return principal.user


@router.get("/keys", response_model=list[ApiKeyOut])
def list_keys(
    principal: Principal = Depends(current_principal), db: Session = Depends(get_db)
):
    return db.scalars(
        select(models.ApiKey)
        .where(models.ApiKey.user_id == principal.user.id)
        .order_by(models.ApiKey.created_at.desc())
    ).all()


@router.post("/keys", response_model=ApiKeyCreated, status_code=201)
def create_key(
    name: str = "default",
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
):
    plaintext, prefix, key_hash = security.generate_api_key()
    key = models.ApiKey(
        user_id=principal.user.id, name=name, prefix=prefix, key_hash=key_hash
    )
    db.add(key)
    db.commit()
    db.refresh(key)
    return ApiKeyCreated(
        id=key.id,
        name=key.name,
        prefix=key.prefix,
        created_at=key.created_at,
        last_used_at=None,
        revoked_at=None,
        key=plaintext,
    )


@router.delete("/keys/{key_id}", status_code=204)
def revoke_key(
    key_id: int,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
):
    key = db.get(models.ApiKey, key_id)
    if key is None or key.user_id != principal.user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such key.")
    key.revoked_at = datetime.utcnow()
    db.commit()
