from datetime import datetime, timedelta, timezone

import pyotp
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select, or_
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db import get_db
from app.deps import get_current_subject, Subject
from app.models import AuthSession, AuditLog, Merchant, Staff, Trader, CurrencyPair, BaseRate, UserMarkup
from app.schemas import LoginRequest
from app.security import generate_session_token, hash_token, verify_password

router = APIRouter(prefix="/auth", tags=["auth"])

REDIRECT_BY_TYPE = {
    "staff": "/admin",
    "merchant": "/merchant",
    "trader": "/trader",
}


@router.post("/login")
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    email = payload.email.lower().strip()
    ip = request.client.host if request.client else None
    ua = (request.headers.get("user-agent") or "")[:500]

    subject_type: str | None = None
    subject: Staff | Merchant | Trader | None = None

    for model, type_name in (
        (Staff, "staff"), (Merchant, "merchant"), (Trader, "trader"),
    ):
        row = (
            await db.execute(select(model).where(model.email == email))
        ).scalar_one_or_none()
        if row and verify_password(payload.password, row.password_hash):
            subject_type, subject = type_name, row
            break

    if subject is None:
        db.add(AuditLog(
            actor_id=None, actor_role=None, action="auth.login_failed",
            entity_type=None, after={"email": email}, ip=ip, user_agent=ua,
        ))
        await db.commit()
        raise HTTPException(status_code=401, detail="invalid_credentials")

    if subject.status != "active":
        raise HTTPException(status_code=403, detail="subject_blocked")

    # 2FA — только для staff
    if subject_type == "staff" and isinstance(subject, Staff) and subject.totp_secret:
        if not payload.totp:
            raise HTTPException(status_code=401, detail="totp_required")
        if not pyotp.TOTP(subject.totp_secret).verify(payload.totp, valid_window=1):
            raise HTTPException(status_code=401, detail="invalid_totp")

    token = generate_session_token()
    now = datetime.now(timezone.utc)
    db.add(AuthSession(
        subject_type=subject_type,
        subject_id=subject.id,
        token_hash=hash_token(token),
        ip=ip, user_agent=ua,
        expires_at=now + timedelta(minutes=settings.session_ttl_minutes),
    ))
    if isinstance(subject, Staff):
        subject.last_login_at = now

    db.add(AuditLog(
        actor_id=subject.id if subject_type == "staff" else None,
        actor_role=subject_type,
        action="auth.login",
        entity_type=subject_type,
        entity_id=subject.id,
        ip=ip, user_agent=ua,
    ))
    await db.commit()

    response.set_cookie(
        settings.session_cookie_name, token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        max_age=settings.session_ttl_minutes * 60,
        path="/",
    )
    return {
        "ok": True,
        "redirect": REDIRECT_BY_TYPE[subject_type],
        "subject": {
            "type": subject_type,
            "id": subject.id,
            "email": subject.email,
            "name": getattr(subject, "name", None) or getattr(subject, "email", None),
            "role": getattr(subject, "role", subject_type),
        },
    }


@router.post("/logout")
async def logout(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    token = request.cookies.get(settings.session_cookie_name)
    if token:
        sess = (
            await db.execute(
                select(AuthSession).where(AuthSession.token_hash == hash_token(token))
            )
        ).scalar_one_or_none()
        if sess:
            sess.revoked_at = datetime.now(timezone.utc)
            db.add(AuditLog(
                actor_id=sess.subject_id if sess.subject_type == "staff" else None,
                actor_role=sess.subject_type,
                action="auth.logout",
                entity_type=sess.subject_type,
                entity_id=sess.subject_id,
            ))
            await db.commit()
    response.delete_cookie(settings.session_cookie_name, path="/")
    return {"ok": True}


@router.post("/stop-impersonate")
async def stop_impersonate(
    request: Request,
    response: Response,
):
    backup_token = request.cookies.get("pg_admin_impersonate_token")
    if not backup_token:
        raise HTTPException(400, "not_impersonating")

    # Возвращаем куку админа
    response.set_cookie(
        settings.session_cookie_name, backup_token,
        httponly=True, secure=settings.cookie_secure, samesite="lax",
        max_age=settings.session_ttl_minutes * 60, path="/",
    )
    # Удаляем куку возврата
    response.delete_cookie("pg_admin_impersonate_token", path="/")

    return {"ok": True, "redirect": "/admin"}


@router.get("/is-impersonating")
async def is_impersonating(request: Request):
    backup = request.cookies.get("pg_admin_impersonate_token")
    return {"impersonating": bool(backup)}




@router.get("/my-rate")
async def my_rate(
    subj: tuple[str, Subject] = Depends(get_current_subject),
    db: AsyncSession = Depends(get_db),
):
    user_type, user = subj
    
    pairs = (await db.execute(select(CurrencyPair).where(CurrencyPair.enabled == True))).scalars().all()
    base_rates = {br.pair_id: br for br in (await db.execute(select(BaseRate))).scalars().all()}
    
    result = []
    for pair in pairs:
        base = base_rates.get(pair.id)
        if not base:
            continue
            
        rate = float(base.rate)
        base_val = float(base.rate)
        markup_pct = 0.0
        
        if user_type in ('merchant', 'trader'):
            markup = (await db.execute(
                select(UserMarkup).where(
                    UserMarkup.user_id == user.id,
                    UserMarkup.user_type == user_type,
                    UserMarkup.pair_id == pair.id,
                    or_(
                        UserMarkup.valid_until.is_(None),
                        UserMarkup.valid_until > datetime.now(timezone.utc)
                    )
                ).order_by(UserMarkup.valid_from.desc())
            )).scalars().first()
            
            if markup:
                markup_pct = markup.markup_bps / 100.0
                # Единая логика: + = курс выше, − = курс ниже (для всех)
                rate = rate * (1 + markup.markup_bps / 10000.0)
                    
        result.append({
            "pair": f"{pair.base}/{pair.quote}",
            "rate": round(rate, 4),
            "base_rate": round(base_val, 4),
            "markup_pct": markup_pct,
            "fetched_at": base.fetched_at.isoformat() if base.fetched_at else None,
            "is_stale": base.is_stale,
            "is_staff": user_type == 'staff'
        })
        
    return result



@router.post("/request-deposit")
async def request_deposit(
    request: Request,
    subj: tuple[str, Subject] = Depends(get_current_subject),
    db: AsyncSession = Depends(get_db),
):
    from app.models import DepositRequest
    user_type, user = subj
    data = await request.json()
    amount = float(data.get("amount", 0))
    tx_hash = data.get("tx_hash", "").strip()

    if amount <= 0 or not tx_hash:
        raise HTTPException(400, "Укажите сумму и хэш транзакции")

    req = DepositRequest(
        user_id=user.id, user_type=user_type, amount_usdt=amount, tx_hash=tx_hash
    )
    db.add(req)
    await db.commit()
    return {"ok": True}


@router.post("/request-withdraw")
async def request_withdraw(
    request: Request,
    subj: tuple[str, Subject] = Depends(get_current_subject),
    db: AsyncSession = Depends(get_db),
):
    from app.models import WithdrawalRequest
    user_type, user = subj
    data = await request.json()
    amount = float(data.get("amount", 0))
    address = data.get("address", "").strip()

    if amount <= 0 or not address:
        raise HTTPException(400, "Укажите сумму и адрес кошелька")

    balance = (getattr(user, "balance_minor", 0) or 0) / 100.0
    if amount > balance:
        raise HTTPException(400, "Недостаточно средств")

    user.balance_minor -= int(amount * 100)
    
    req = WithdrawalRequest(
        user_id=user.id, user_type=user_type, amount_usdt=amount, wallet_address=address
    )
    db.add(req)
    await db.commit()
    return {"ok": True}

@router.get("/my-finance")
async def my_finance(
    subj: tuple[str, Subject] = Depends(get_current_subject),
    db: AsyncSession = Depends(get_db),
):
    user_type, user = subj
    is_finance_user = user_type in ("merchant", "trader")
    
    # Предполагаем, что в базе хранятся минорные единицы (центы), 
    # поэтому делим на 100 для получения USDT.
    balance = (getattr(user, "balance_minor", 0) or 0) / 100.0 if is_finance_user else 0
    frozen = (getattr(user, "frozen_balance_minor", 0) or 0) / 100.0 if is_finance_user else 0
    turnover_total = 0.0
    turnover_today = 0.0
    
    # Данные для графика — пока плоская линия, потому что нет реальных транзакций
    chart_data = [0, 0, 0, 0, 0, 0, 0]
    return {
        "balance_usdt": balance,
        "frozen_usdt": frozen,
        "turnover_total_usdt": turnover_total,
        "turnover_today_usdt": turnover_today,
        "currency": "USDT",
        "show_balance": is_finance_user,
        "chart_data": chart_data,
        "chart_labels": ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]
    }


@router.get("/wallets")
async def get_public_wallets(
    subj: tuple[str, Subject] = Depends(get_current_subject),
    db: AsyncSession = Depends(get_db),
):
    """Возвращает список активных кошельков для пополнения.
    Доступно любому авторизованному юзеру (merchant/trader/staff).
    """
    from app.models import SystemWallet
    wallets = (await db.execute(
        select(SystemWallet).where(SystemWallet.enabled.is_(True)).order_by(SystemWallet.id)
    )).scalars().all()
    return [
        {"id": w.id, "currency": w.currency, "network": w.network, "address": w.address}
        for w in wallets
    ]

@router.get("/me")
async def me(subj: tuple[str, Subject] = Depends(get_current_subject)):
    type_, subject = subj
    return {
        "type": type_,
        "id": subject.id,
        "email": subject.email,
        "name": getattr(subject, "name", None) or subject.email,
        "role": getattr(subject, "role", type_),
    }