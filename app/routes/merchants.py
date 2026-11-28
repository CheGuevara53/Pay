from fastapi import APIRouter, Depends, HTTPException, Form
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.deps import get_current_merchant
from app.db import get_db
from app.models import Merchant, Requisite, Order

router = APIRouter(prefix="/merchant/api", tags=["merchant"])

@router.get("/me")
async def me(merchant: Merchant = Depends(get_current_merchant)):
    return {
        "id": merchant.id,
        "email": merchant.email,
        "name": merchant.name,
        "company_name": merchant.company_name,
        "telegram_id": merchant.telegram_id,
        "status": merchant.status,
        "kyc_status": merchant.kyc_status,
    }

# --- Реквизиты ---
@router.get("/requisites")
async def get_requisites(
    merchant: Merchant = Depends(get_current_merchant),
    db: AsyncSession = Depends(get_db)
):
    reqs = (await db.execute(select(Requisite).where(Requisite.merchant_id == merchant.id))).scalars().all()
    return [{
        "id": r.id, 
        "currency": r.currency, 
        "requisite_type": getattr(r, 'requisite_type', 'card'), 
        "bank_name": getattr(r, 'bank_name', None), 
        "details": r.details, 
        "is_active": r.is_active, 
        "check_limit": r.check_limit,
        "amount_rub": float(getattr(r, "amount_rub", 0))
    } for r in reqs]

@router.post("/requisites")
async def create_requisite(
    currency: str = Form(...),
    details: str = Form(...),
    requisite_type: str = Form("card"),
    bank_name: str | None = Form(None),
    check_limit: int = Form(0),
    amount_rub: float = Form(0),
    merchant: Merchant = Depends(get_current_merchant),
    db: AsyncSession = Depends(get_db)
):
    req = Requisite(
        merchant_id=merchant.id, 
        currency=currency, 
        requisite_type=requisite_type, 
        bank_name=bank_name, 
        details=details, 
        check_limit=check_limit,
        amount_rub=amount_rub
    )
    db.add(req)
    await db.commit()
    await db.refresh(req)
    return {"ok": True, "id": req.id}

@router.delete("/requisites/{req_id}")
async def delete_requisite(
    req_id: int,
    merchant: Merchant = Depends(get_current_merchant),
    db: AsyncSession = Depends(get_db)
):
    req = await db.get(Requisite, req_id)
    if not req or req.merchant_id != merchant.id:
        raise HTTPException(404, "Реквизит не найден")
    await db.delete(req)
    await db.commit()
    return {"ok": True}

# --- Заявки ---
@router.get("/orders")
async def get_my_orders(
    merchant: Merchant = Depends(get_current_merchant),
    db: AsyncSession = Depends(get_db)
):
    stmt = select(Order, Requisite).outerjoin(Requisite, Order.requisite_id == Requisite.id).where(Order.merchant_id == merchant.id).order_by(Order.created_at.desc())
    results = (await db.execute(stmt)).all()
    
    return [{
        "id": o.id,
        "amount_rub": float(o.amount_rub),
        "amount_usdt": float(o.amount_usdt),
        "checks_total": o.checks_total,
        "checks_closed": o.checks_closed,
        "status": o.status,
        "created_at": o.created_at.isoformat(),
        "requisite_bank": r.bank_name if r else None,
        "requisite_details": r.details if r else None,
        "requisite_type": r.requisite_type if r else None
    } for o, r in results]
