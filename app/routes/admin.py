from datetime import datetime, time, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.deps import require_permission
from app.models import AuditLog, Merchant, Staff, Trader, TraderMerchant, SystemWallet, DepositRequest, WithdrawalRequest
from app.schemas import CreateMerchantRequest, CreateTraderRequest
from app.security import generate_password, hash_password

router = APIRouter(prefix="/admin/api", tags=["admin"])


# ─────────────────────────── helpers ───────────────────────────

async def _email_taken(db: AsyncSession, email: str) -> bool:
    for model in (Staff, Merchant, Trader):
        exists = (
            await db.execute(select(model.id).where(model.email == email))
        ).scalar_one_or_none()
        if exists:
            return True
    return False


def _serialize_merchant(m: Merchant) -> dict:
    return {
        "id": m.id, "email": m.email, "name": m.name,
        "company_name": m.company_name, "status": m.status,
        "kyc_status": m.kyc_status,
        "created_by": m.created_by,
        "created_at": m.created_at.isoformat() if m.created_at else None,
    }


def _serialize_trader(t: Trader) -> dict:
    return {
        "id": t.id, "email": t.email, "name": t.name,
        "status": t.status, "kyc_status": t.kyc_status,
        "created_by": t.created_by,
        "created_at": t.created_at.isoformat() if t.created_at else None,
    }


# ─────────────────────────── dashboard ─────────────────────────


@router.get("/wallets")
async def get_wallets(db: AsyncSession = Depends(get_db), _staff: Staff = Depends(require_permission("settings.read"))):
    wallets = (await db.execute(select(SystemWallet).order_by(SystemWallet.id))).scalars().all()
    return [{"id": w.id, "currency": w.currency, "network": w.network, "address": w.address, "enabled": w.enabled} for w in wallets]

@router.post("/wallets")
async def create_wallet(request: Request, db: AsyncSession = Depends(get_db), staff: Staff = Depends(require_permission("settings.write"))):
    data = await request.json()
    w = SystemWallet(currency=data.get("currency", "USDT"), network=data.get("network", "TRC20"), address=data["address"], enabled=True)
    db.add(w)
    await db.commit()
    return {"ok": True, "id": w.id}

@router.patch("/wallets/{wallet_id}")
async def update_wallet(wallet_id: int, request: Request, db: AsyncSession = Depends(get_db), staff: Staff = Depends(require_permission("settings.write"))):
    w = (await db.execute(select(SystemWallet).where(SystemWallet.id == wallet_id))).scalar_one_or_none()
    if not w: raise HTTPException(404)
    data = await request.json()
    if "address" in data: w.address = data["address"]
    if "enabled" in data: w.enabled = data["enabled"]
    await db.commit()
    return {"ok": True}



@router.delete("/wallets/{wallet_id}")
async def delete_wallet(
    wallet_id: int,
    db: AsyncSession = Depends(get_db),
    staff: Staff = Depends(require_permission("settings.write")),
):
    wallet = (await db.execute(select(SystemWallet).where(SystemWallet.id == wallet_id))).scalar_one_or_none()
    if not wallet:
        raise HTTPException(404, "wallet_not_found")
    
    db.add(AuditLog(
        actor_id=staff.id, actor_role=staff.role,
        action="wallet.delete",
        entity_type="system_wallet", entity_id=wallet.id,
        before={"address": wallet.address, "network": wallet.network},
    ))
    await db.delete(wallet)
    await db.commit()
    return {"ok": True}


@router.get("/finance-requests")
async def get_finance_requests(
    db: AsyncSession = Depends(get_db),
    _staff: Staff = Depends(require_permission("finance.ledger")),
):
    # Берём последние 100 заявок каждого типа (все статусы)
    deposits = (await db.execute(
        select(DepositRequest).order_by(DepositRequest.created_at.desc()).limit(100)
    )).scalars().all()
    withdrawals = (await db.execute(
        select(WithdrawalRequest).order_by(WithdrawalRequest.created_at.desc()).limit(100)
    )).scalars().all()

    merchants = {m.id: m.email for m in (await db.execute(select(Merchant))).scalars().all()}
    traders = {t.id: t.email for t in (await db.execute(select(Trader))).scalars().all()}

    def get_email(utype, uid):
        return merchants.get(uid, "Unknown") if utype == "merchant" else traders.get(uid, "Unknown")

    return {
        "deposits": [{
            "id": d.id, "type": "deposit",
            "user": get_email(d.user_type, d.user_id),
            "amount": float(d.amount_usdt),
            "detail": d.tx_hash,
            "status": d.status,
            "created_at": d.created_at.isoformat()
        } for d in deposits],
        "withdrawals": [{
            "id": w.id, "type": "withdrawal",
            "user": get_email(w.user_type, w.user_id),
            "amount": float(w.amount_usdt),
            "detail": w.wallet_address,
            "status": w.status,
            "created_at": w.created_at.isoformat()
        } for w in withdrawals]
    }

@router.post("/finance-requests/{req_type}/{req_id}/approve")
async def approve_request(
    req_type: str, req_id: int,
    db: AsyncSession = Depends(get_db),
    staff: Staff = Depends(require_permission("finance.ledger")),
):
    from app.models import DepositRequest, WithdrawalRequest
    
    if req_type == "deposit":
        req = (await db.execute(select(DepositRequest).where(DepositRequest.id == req_id))).scalar_one_or_none()
        if not req or req.status != "pending": raise HTTPException(400, "Not found or processed")
        
        model = Merchant if req.user_type == "merchant" else Trader
        user = (await db.execute(select(model).where(model.id == req.user_id))).scalar_one_or_none()
        if user:
            user.balance_minor += int(float(req.amount_usdt) * 100)
        req.status = "approved"
        
    elif req_type == "withdrawal":
        req = (await db.execute(select(WithdrawalRequest).where(WithdrawalRequest.id == req_id))).scalar_one_or_none()
        if not req or req.status != "pending": raise HTTPException(400, "Not found or processed")
        req.status = "approved"

    db.add(AuditLog(actor_id=staff.id, actor_role=staff.role, action=f"finance.approve_{req_type}", entity_type=req_type, entity_id=req_id))
    await db.commit()
    return {"ok": True}


@router.post("/finance-requests/{req_type}/{req_id}/reject")
async def reject_request(
    req_type: str, req_id: int,
    db: AsyncSession = Depends(get_db),
    staff: Staff = Depends(require_permission("finance.ledger")),
):
    from app.models import DepositRequest, WithdrawalRequest
    
    if req_type == "deposit":
        req = (await db.execute(select(DepositRequest).where(DepositRequest.id == req_id))).scalar_one_or_none()
        if req: req.status = "rejected"
        
    elif req_type == "withdrawal":
        req = (await db.execute(select(WithdrawalRequest).where(WithdrawalRequest.id == req_id))).scalar_one_or_none()
        if req and req.status == "pending":
            model = Merchant if req.user_type == "merchant" else Trader
            user = (await db.execute(select(model).where(model.id == req.user_id))).scalar_one_or_none()
            if user:
                user.balance_minor += int(float(req.amount_usdt) * 100)
            req.status = "rejected"

    db.add(AuditLog(actor_id=staff.id, actor_role=staff.role, action=f"finance.reject_{req_type}", entity_type=req_type, entity_id=req_id))
    await db.commit()
    return {"ok": True}

@router.get("/finance/stats")
async def admin_finance_stats(
    db: AsyncSession = Depends(get_db),
    _staff: Staff = Depends(require_permission("finance.ledger")),
):
    from datetime import datetime, timezone, timedelta
    from app.models import DepositRequest

    def safe_float(v):
        try:
            return float(v) if v is not None else 0.0
        except (TypeError, ValueError):
            return 0.0

    # Оборот за всё время
    try:
        r = await db.execute(
            select(func.sum(DepositRequest.amount_usdt))
            .where(DepositRequest.status == 'approved')
        )
        turnover_total = safe_float(r.scalar())
    except Exception:
        turnover_total = 0.0

    # Оборот за сегодня
    try:
        today_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        r = await db.execute(
            select(func.sum(DepositRequest.amount_usdt))
            .where(
                DepositRequest.status == 'approved',
                DepositRequest.created_at >= today_start,
            )
        )
        turnover_today = safe_float(r.scalar())
    except Exception:
        turnover_today = 0.0

    # График за 7 дней
    day_names = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]
    chart_labels = []
    chart_data = []
    try:
        for i in range(6, -1, -1):
            day = (datetime.now(timezone.utc) - timedelta(days=i)).replace(hour=0, minute=0, second=0, microsecond=0)
            day_end = day + timedelta(days=1)
            r = await db.execute(
                select(func.sum(DepositRequest.amount_usdt))
                .where(
                    DepositRequest.status == 'approved',
                    DepositRequest.created_at >= day,
                    DepositRequest.created_at < day_end,
                )
            )
            chart_data.append(safe_float(r.scalar()))
            chart_labels.append(day_names[day.weekday()])
    except Exception:
        chart_labels = ["Пн","Вт","Ср","Чт","Пт","Сб","Вс"]
        chart_data = [0, 0, 0, 0, 0, 0, 0]

    return {
        "turnover_total": turnover_total,
        "turnover_today": turnover_today,
        "profit_total": 0.0,
        "profit_today": 0.0,
        "chart_data": chart_data,
        "chart_labels": chart_labels,
    }



@router.get("/dashboard/stats")
async def dashboard_stats(
    db: AsyncSession = Depends(get_db),
    _staff: Staff = Depends(require_permission("audit.read")),
):
    today_start = datetime.combine(
        datetime.now(timezone.utc).date(), time.min, tzinfo=timezone.utc,
    )
    staff_total = (
        await db.execute(select(func.count()).select_from(Staff))
    ).scalar_one()
    audit_today = (
        await db.execute(
            select(func.count()).select_from(AuditLog)
            .where(AuditLog.created_at >= today_start)
        )
    ).scalar_one()
    merchants_total = (
        await db.execute(select(func.count()).select_from(Merchant))
    ).scalar_one()
    traders_total = (
        await db.execute(select(func.count()).select_from(Trader))
    ).scalar_one()
    return {
        "staff_total": staff_total,
        "audit_today": audit_today,
        "merchants_total": merchants_total,
        "traders_total": traders_total,
        "open_disputes": 0,
        "payouts_pending": 0,
    }


# ─────────────────────────── merchants ─────────────────────────

@router.get("/merchants")
async def list_merchants(
    q: str | None = Query(default=None),
    status: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    _staff: Staff = Depends(require_permission("merchants.read")),
):
    stmt = select(Merchant).order_by(Merchant.created_at.desc())
    if status:
        stmt = stmt.where(Merchant.status == status)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(
            Merchant.email.ilike(like),
            Merchant.name.ilike(like),
            Merchant.company_name.ilike(like),
        ))
    rows = (await db.execute(stmt)).scalars().all()
    return {"items": [_serialize_merchant(m) for m in rows]}


@router.post("/merchants", status_code=201)
async def create_merchant(
    payload: CreateMerchantRequest,
    db: AsyncSession = Depends(get_db),
    staff: Staff = Depends(require_permission("merchants.write")),
):
    email = payload.email.lower().strip()
    if await _email_taken(db, email):
        raise HTTPException(status_code=409, detail="email_taken")

    generated: str | None = None
    if payload.generate_password or not payload.password:
        generated = generate_password()
        password = generated
    else:
        password = payload.password

    m = Merchant(
        email=email,
        password_hash=hash_password(password),
        name=payload.name.strip(),
        company_name=(payload.company_name or "").strip() or None,
        status="active",
        kyc_status="none",
        created_by=staff.id,
    )
    db.add(m)
    await db.flush()

    db.add(AuditLog(
        actor_id=staff.id, actor_role=staff.role,
        action="merchant.create",
        entity_type="merchant", entity_id=m.id,
        after={"email": m.email, "name": m.name, "company_name": m.company_name},
    ))
    await db.commit()
    await db.refresh(m)

    result = _serialize_merchant(m)
    result["generated_password"] = generated  # показывается ОДИН раз
    return result



@router.get("/merchants/{merchant_id}/settings")
async def get_merchant_settings(
    merchant_id: int,
    db: AsyncSession = Depends(get_db),
    _staff: Staff = Depends(require_permission("merchants.read")),
):
    merchant = (await db.execute(select(Merchant).where(Merchant.id == merchant_id))).scalar_one_or_none()
    if not merchant:
        raise HTTPException(404, "merchant_not_found")
    return {"hold_time_hours": merchant.hold_time_hours}


@router.post("/merchants/{merchant_id}/settings")
async def update_merchant_settings(
    merchant_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
    staff: Staff = Depends(require_permission("merchants.write")),
):
    merchant = (await db.execute(select(Merchant).where(Merchant.id == merchant_id))).scalar_one_or_none()
    if not merchant:
        raise HTTPException(404, "merchant_not_found")
        
    data = await request.json()
    if "hold_time_hours" in data:
        merchant.hold_time_hours = int(data["hold_time_hours"])

    db.add(AuditLog(
        actor_id=staff.id, actor_role=staff.role,
        action="merchant.update_settings",
        entity_type="merchant", entity_id=merchant.id,
    ))
    await db.commit()
    return {"ok": True}

@router.post("/merchants/{merchant_id}/block")
async def block_merchant(
    merchant_id: int,
    db: AsyncSession = Depends(get_db),
    staff: Staff = Depends(require_permission("merchants.block")),
):
    m = (await db.execute(select(Merchant).where(Merchant.id == merchant_id))).scalar_one_or_none()
    if not m:
        raise HTTPException(404, "merchant_not_found")
    before = {"status": m.status}
    m.status = "blocked"
    db.add(AuditLog(
        actor_id=staff.id, actor_role=staff.role,
        action="merchant.block",
        entity_type="merchant", entity_id=m.id,
        before=before, after={"status": "blocked"},
    ))
    await db.commit()
    return {"ok": True}


@router.post("/merchants/{merchant_id}/unblock")
async def unblock_merchant(
    merchant_id: int,
    db: AsyncSession = Depends(get_db),
    staff: Staff = Depends(require_permission("merchants.block")),
):
    m = (await db.execute(select(Merchant).where(Merchant.id == merchant_id))).scalar_one_or_none()
    if not m:
        raise HTTPException(404, "merchant_not_found")
    before = {"status": m.status}
    m.status = "active"
    db.add(AuditLog(
        actor_id=staff.id, actor_role=staff.role,
        action="merchant.unblock",
        entity_type="merchant", entity_id=m.id,
        before=before, after={"status": "active"},
    ))
    await db.commit()
    return {"ok": True}


@router.post("/merchants/{merchant_id}/reset-password")
async def reset_merchant_password(
    merchant_id: int,
    db: AsyncSession = Depends(get_db),
    staff: Staff = Depends(require_permission("merchants.write")),
):
    m = (await db.execute(select(Merchant).where(Merchant.id == merchant_id))).scalar_one_or_none()
    if not m:
        raise HTTPException(404, "merchant_not_found")
    new_password = generate_password()
    m.password_hash = hash_password(new_password)
    db.add(AuditLog(
        actor_id=staff.id, actor_role=staff.role,
        action="merchant.reset_password",
        entity_type="merchant", entity_id=m.id,
    ))
    await db.commit()
    return {"ok": True, "generated_password": new_password}


# ─────────────────────────── traders ───────────────────────────

@router.get("/traders")
async def list_traders(
    q: str | None = Query(default=None),
    status: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    _staff: Staff = Depends(require_permission("traders.read")),
):
    stmt = select(Trader).order_by(Trader.created_at.desc())
    if status:
        stmt = stmt.where(Trader.status == status)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(
            Trader.email.ilike(like),
            Trader.name.ilike(like),
        ))
    rows = (await db.execute(stmt)).scalars().all()
    return {"items": [_serialize_trader(t) for t in rows]}


@router.post("/traders", status_code=201)
async def create_trader(
    payload: CreateTraderRequest,
    db: AsyncSession = Depends(get_db),
    staff: Staff = Depends(require_permission("traders.write")),
):
    email = payload.email.lower().strip()
    if await _email_taken(db, email):
        raise HTTPException(status_code=409, detail="email_taken")

    generated: str | None = None
    if payload.generate_password or not payload.password:
        generated = generate_password()
        password = generated
    else:
        password = payload.password

    t = Trader(
        email=email,
        password_hash=hash_password(password),
        name=payload.name.strip(),
        status="active",
        kyc_status="none",
        created_by=staff.id,
    )
    db.add(t)
    await db.flush()

    db.add(AuditLog(
        actor_id=staff.id, actor_role=staff.role,
        action="trader.create",
        entity_type="trader", entity_id=t.id,
        after={"email": t.email, "name": t.name},
    ))
    await db.commit()
    await db.refresh(t)

    result = _serialize_trader(t)
    result["generated_password"] = generated
    return result



@router.get("/traders/{trader_id}/settings")
async def get_trader_settings(
    trader_id: int,
    db: AsyncSession = Depends(get_db),
    _staff: Staff = Depends(require_permission("traders.read")),
):
    trader = (await db.execute(select(Trader).where(Trader.id == trader_id))).scalar_one_or_none()
    if not trader:
        raise HTTPException(404, "trader_not_found")
        
    merchants = (await db.execute(select(Merchant).order_by(Merchant.name))).scalars().all()
    
    # Получаем связи
    links = (await db.execute(
        select(TraderMerchant).where(TraderMerchant.trader_id == trader_id)
    )).scalars().all()
    link_map = {l.merchant_id: l.enabled for l in links}
    
    merchants_data = []
    for m in merchants:
        # По умолчанию все включены, если нет записи
        is_enabled = link_map.get(m.id, True) 
        merchants_data.append({
            "id": m.id, "name": m.name, "email": m.email, "enabled": is_enabled
        })
        
    return {
        "hold_time_hours": trader.hold_time_hours,
        "merchants": merchants_data
    }


@router.post("/traders/{trader_id}/settings")
async def update_trader_settings(
    trader_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
    staff: Staff = Depends(require_permission("traders.write")),
):
    trader = (await db.execute(select(Trader).where(Trader.id == trader_id))).scalar_one_or_none()
    if not trader:
        raise HTTPException(404, "trader_not_found")
        
    data = await request.json()
    
    if "hold_time_hours" in data:
        trader.hold_time_hours = int(data["hold_time_hours"])
        
    if "merchants" in data:
        for m_data in data["merchants"]:
            m_id = m_data["id"]
            is_enabled = m_data["enabled"]
            
            link = (await db.execute(
                select(TraderMerchant).where(
                    TraderMerchant.trader_id == trader_id,
                    TraderMerchant.merchant_id == m_id
                )
            )).scalar_one_or_none()
            
            if link:
                link.enabled = is_enabled
            else:
                db.add(TraderMerchant(trader_id=trader_id, merchant_id=m_id, enabled=is_enabled))

    db.add(AuditLog(
        actor_id=staff.id, actor_role=staff.role,
        action="trader.update_settings",
        entity_type="trader", entity_id=trader.id,
    ))
    await db.commit()
    return {"ok": True}

@router.post("/traders/{trader_id}/block")
async def block_trader(
    trader_id: int,
    db: AsyncSession = Depends(get_db),
    staff: Staff = Depends(require_permission("traders.block")),
):
    t = (await db.execute(select(Trader).where(Trader.id == trader_id))).scalar_one_or_none()
    if not t:
        raise HTTPException(404, "trader_not_found")
    before = {"status": t.status}
    t.status = "blocked"
    db.add(AuditLog(
        actor_id=staff.id, actor_role=staff.role,
        action="trader.block",
        entity_type="trader", entity_id=t.id,
        before=before, after={"status": "blocked"},
    ))
    await db.commit()
    return {"ok": True}


@router.post("/traders/{trader_id}/unblock")
async def unblock_trader(
    trader_id: int,
    db: AsyncSession = Depends(get_db),
    staff: Staff = Depends(require_permission("traders.block")),
):
    t = (await db.execute(select(Trader).where(Trader.id == trader_id))).scalar_one_or_none()
    if not t:
        raise HTTPException(404, "trader_not_found")
    before = {"status": t.status}
    t.status = "active"
    db.add(AuditLog(
        actor_id=staff.id, actor_role=staff.role,
        action="trader.unblock",
        entity_type="trader", entity_id=t.id,
        before=before, after={"status": "active"},
    ))
    await db.commit()
    return {"ok": True}


@router.post("/traders/{trader_id}/reset-password")
async def reset_trader_password(
    trader_id: int,
    db: AsyncSession = Depends(get_db),
    staff: Staff = Depends(require_permission("traders.write")),
):
    t = (await db.execute(select(Trader).where(Trader.id == trader_id))).scalar_one_or_none()
    if not t:
        raise HTTPException(404, "trader_not_found")
    new_password = generate_password()
    t.password_hash = hash_password(new_password)
    db.add(AuditLog(
        actor_id=staff.id, actor_role=staff.role,
        action="trader.reset_password",
        entity_type="trader", entity_id=t.id,
    ))
    await db.commit()
    return {"ok": True, "generated_password": new_password}

@router.post("/impersonate/{user_type}/{user_id}")
async def impersonate_user(
    user_type: str,
    user_id: int,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
    staff: Staff = Depends(require_permission("impersonate")),
):
    from datetime import datetime, timedelta, timezone
    from app.models import AuthSession
    from app.security import generate_session_token, hash_token
    import hashlib

    if user_type not in ("merchant", "trader"):
        raise HTTPException(400, "invalid_user_type")

    model = Merchant if user_type == "merchant" else Trader
    user = (await db.execute(select(model).where(model.id == user_id))).scalar_one_or_none()
    if not user:
        raise HTTPException(404, f"{user_type}_not_found")
    if user.status != "active":
        raise HTTPException(400, "user_blocked")

    # Сохраняем текущую сессию админа в куку для возврата
    admin_token = request.cookies.get("pg_admin_session")
    if not admin_token:
        raise HTTPException(400, "no_admin_session")

    # Создаём новую сессию для юзера
    new_token = generate_session_token()
    now = datetime.now(timezone.utc)
    db.add(AuthSession(
        subject_type=user_type,
        subject_id=user.id,
        token_hash=hash_token(new_token),
        ip=request.client.host if request.client else None,
        user_agent=(request.headers.get("user-agent") or "")[:500],
        expires_at=now + timedelta(minutes=30), # Impersonate сессия живёт 30 минут
    ))

    db.add(AuditLog(
        actor_id=staff.id, actor_role=staff.role,
        action=f"{user_type}.impersonate",
        entity_type=user_type, entity_id=user.id,
    ))
    await db.commit()

    # Ставим куку с новой сессией
    response.set_cookie(
        "pg_admin_session", new_token,
        httponly=True, secure=False, samesite="lax", max_age=1800, path="/",
    )
    # Куку для возврата
    response.set_cookie(
        "pg_admin_impersonate_token", admin_token,
        httponly=True, secure=False, samesite="lax", max_age=1800, path="/",
    )

    return {"ok": True, "redirect": f"/{user_type}"}

# --- Удаление мерчантов и трейдеров ---
from fastapi import HTTPException
from app.models import Trader

@router.delete("/merchants/{merchant_id}")
async def delete_merchant(
    merchant_id: int,
    db: AsyncSession = Depends(get_db),
    staff: Staff = Depends(require_permission("merchants.write")),
):
    merchant = await db.get(Merchant, merchant_id)
    if not merchant:
        raise HTTPException(404, "Мерчант не найден")
    await db.delete(merchant)
    await db.commit()
    return {"ok": True}

@router.delete("/traders/{trader_id}")
async def delete_trader(
    trader_id: int,
    db: AsyncSession = Depends(get_db),
    staff: Staff = Depends(require_permission("merchants.write")), # можно заменить на traders.write, если есть
):
    trader = await db.get(Trader, trader_id)
    if not trader:
        raise HTTPException(404, "Трейдер не найден")
    await db.delete(trader)
    await db.commit()
    return {"ok": True}


@router.delete("/api/rates/pairs/{pair_id}")
async def delete_currency_pair(
    pair_id: int,
    db: AsyncSession = Depends(get_db),
    staff: Staff = Depends(require_permission("rates.write")),
):
    from app.models import CurrencyPair
    pair = await db.get(CurrencyPair, pair_id)
    if not pair:
        raise HTTPException(404, "Валютная пара не найдена")
    await db.delete(pair)
    await db.commit()
    return {"ok": True}
