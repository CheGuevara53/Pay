from datetime import datetime, timezone

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db import get_db
from app.models import AuthSession, Merchant, Staff, Trader
from app.security import hash_token

Subject = Staff | Merchant | Trader


async def get_current_subject(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> tuple[str, Subject]:
    token = request.cookies.get(settings.session_cookie_name)
    if not token:
        raise HTTPException(status_code=401, detail="not_authenticated")

    sess = (
        await db.execute(
            select(AuthSession).where(
                AuthSession.token_hash == hash_token(token),
                AuthSession.revoked_at.is_(None),
                AuthSession.expires_at > datetime.now(timezone.utc),
            )
        )
    ).scalar_one_or_none()
    if not sess:
        raise HTTPException(status_code=401, detail="invalid_session")

    model = {"staff": Staff, "merchant": Merchant, "trader": Trader}[sess.subject_type]
    subject = (
        await db.execute(select(model).where(model.id == sess.subject_id))
    ).scalar_one_or_none()
    if not subject:
        raise HTTPException(status_code=401, detail="subject_missing")
    if subject.status != "active":
        raise HTTPException(status_code=403, detail="subject_blocked")
    return sess.subject_type, subject


async def get_current_staff(
    subj: tuple[str, Subject] = Depends(get_current_subject),
) -> Staff:
    type_, subject = subj
    if type_ != "staff":
        raise HTTPException(status_code=403, detail="not_staff")
    return subject  # type: ignore


async def get_current_merchant(
    subj: tuple[str, Subject] = Depends(get_current_subject),
) -> Merchant:
    type_, subject = subj
    if type_ != "merchant":
        raise HTTPException(status_code=403, detail="not_merchant")
    return subject  # type: ignore


async def get_current_trader(
    subj: tuple[str, Subject] = Depends(get_current_subject),
) -> Trader:
    type_, subject = subj
    if type_ != "trader":
        raise HTTPException(status_code=403, detail="not_trader")
    return subject  # type: ignore


def require_permission(perm: str):
    async def dep(staff: Staff = Depends(get_current_staff)) -> Staff:
        if perm not in (staff.permissions or []):
            raise HTTPException(status_code=403, detail=f"missing_permission:{perm}")
        return staff
    return dep
