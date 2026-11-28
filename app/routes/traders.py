from fastapi import APIRouter, Depends, HTTPException, Form, UploadFile, File
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, or_
import os
from datetime import datetime

from app.deps import get_current_trader
from app.db import get_db
from app.models import Trader, Order, Requisite, Receipt, Merchant
from app.bot import send_closed_order_to_group

router = APIRouter(prefix="/trader/api", tags=["trader"])

@router.get("/me")
async def me(trader: Trader = Depends(get_current_trader)):
    return {
        "id": trader.id,
        "email": trader.email,
        "name": trader.name,
        "status": trader.status,
        "kyc_status": trader.kyc_status,
    }

@router.get("/pool")
async def get_pool_orders(
    trader: Trader = Depends(get_current_trader),
    db: AsyncSession = Depends(get_db)
):
    # Берем заявки в пуле ИЛИ те, что взял именно этот трейдер
    stmt = select(Order).where(
        or_(
            Order.status == 'in_pool',
            (Order.status.in_(['in_work', 'completed', 'disputed'])) & (Order.trader_id == trader.id)
        )
    ).order_by(Order.created_at.desc())
    
    orders = (await db.execute(stmt)).scalars().all()
    
    result = []
    for o in orders:
        req = await db.get(Requisite, o.requisite_id) if o.requisite_id else None
        
        # Получаем список чеков для этой заявки
        receipts = (await db.execute(select(Receipt).where(Receipt.order_id == o.id))).scalars().all()
        receipts_list = [{
            "id": r.id,
            "amount_rub": float(r.amount_rub or 0),
            "amount_usdt": float(r.amount_usdt or 0)
        } for r in receipts]

        result.append({
            "id": o.id,
            "amount_rub": float(o.amount_rub),
            "amount_usdt": float(o.amount_usdt),
            "closed_amount_rub": float(o.closed_amount_rub or 0),
            "closed_amount_usdt": float(o.closed_amount_usdt or 0),
            "checks_total": o.checks_total,
            "checks_closed": o.checks_closed,
            "status": o.status,
            "created_at": o.created_at.isoformat(),
            "requisite_bank": req.bank_name if req else None,
            "requisite_details": req.details if req else None,
            "requisite_type": req.requisite_type if req else None,
            "receipts": receipts_list
        })
    return result

@router.post("/pool/{order_id}/take")
async def take_order(
    order_id: int,
    trader: Trader = Depends(get_current_trader),
    db: AsyncSession = Depends(get_db)
):
    order = await db.get(Order, order_id)
    if not order: raise HTTPException(404, "Заявка не найдена")
    if order.status != "in_pool": raise HTTPException(400, "Заявка уже не в пуле")
    
    order.status = "in_work"
    order.trader_id = trader.id
    await db.commit()
    return {"ok": True}

@router.post("/upload_receipt")
async def upload_receipt(
    order_id: int = Form(...),
    amount_rub: float = Form(...),
    file: UploadFile = File(...),
    trader: Trader = Depends(get_current_trader),
    db: AsyncSession = Depends(get_db)
):
    order = await db.get(Order, order_id)
    if not order: raise HTTPException(404, "Заявка не найдена")
    if order.trader_id != trader.id: raise HTTPException(403, "Это не ваша заявка")
        
    merchant = await db.get(Merchant, order.merchant_id)
    if not merchant or not merchant.telegram_chat_id:
        raise HTTPException(400, "Мерчант не привязал группу для получения чеков.")

    rate = float(order.amount_rub) / float(order.amount_usdt) if order.amount_usdt > 0 else 1.0
    amount_usdt = amount_rub / rate

    # Сохраняем файл на диск
    os.makedirs("app/static/receipts", exist_ok=True)
    file_ext = file.filename.split('.')[-1].lower()
    file_path = f"app/static/receipts/receipt_{order.id}_{int(amount_rub)}.{file_ext}"
    with open(file_path, "wb") as buffer:
        buffer.write(await file.read())

    receipt = Receipt(
        trader_id=trader.id, merchant_id=merchant.id, order_id=order.id,
        amount_rub=amount_rub, amount_usdt=amount_usdt, file_path=file_path, status="pending"
    )
    db.add(receipt)
    
    # Обновляем прогресс заявки
    order.checks_closed += 1
    order.closed_amount_rub = float(order.closed_amount_rub or 0) + amount_rub
    order.closed_amount_usdt = float(order.closed_amount_usdt or 0) + amount_usdt
    
    # Если залили всю сумму (с учетом погрешности), закрываем
    is_completed = float(order.closed_amount_rub) >= float(order.amount_rub) - 0.01
    if is_completed:
        order.status = 'completed'
        
        # --- ФИНАНСОВАЯ ЛОГИКА (ЗАКРЫТИЕ) С УЧЕТОМ МАРКАПОВ ---
        from app.models import UserMarkup
        
        # Получаем маркап трейдера
        trader_markup = (await db.execute(
            select(UserMarkup).where(
                UserMarkup.user_id == trader.id,
                UserMarkup.user_type == 'trader',
                UserMarkup.pair_id == order.pair_id
            )
        )).scalars().first() if order.pair_id else None
        trader_bps = trader_markup.markup_bps if trader_markup else 0
        
        # Вычисляем базовую сумму (без маркапа мерчанта)
        merchant_bps = order.merchant_markup_bps or 0
        base_usdt = float(order.amount_usdt) / (1 + merchant_bps / 10000)
        
        # Начисляем трейдеру с учетом его маркапа (-3% => bps=-300)
        trader_credit = base_usdt * (1 + trader_bps / 10000)
        trader_credit_minor = int(trader_credit * 100)
        
        # Списываем замороженные средства у мерчанта (всю сумму, которую он заплатил)
        frozen_amount = int(float(order.amount_usdt) * 100)
        merchant.frozen_balance_minor = max(0, merchant.frozen_balance_minor - frozen_amount)
        
        # Начисляем трейдеру
        trader.balance_minor += trader_credit_minor
        # --------------------------------------------------------
    
    await db.commit()
    await db.refresh(receipt)

    # Если заявка закрыта, вызываем отправку отчетов в бот
    if is_completed:
        await send_closed_order_to_group(order.id)

    return {"ok": True, "receipt_id": receipt.id}

@router.delete("/receipts/{receipt_id}")
async def delete_receipt(
    receipt_id: int,
    trader: Trader = Depends(get_current_trader),
    db: AsyncSession = Depends(get_db)
):
    receipt = await db.get(Receipt, receipt_id)
    merchant = await db.get(Merchant, receipt.merchant_id)
    if not receipt: raise HTTPException(404, "Чек не найден")
    if receipt.trader_id != trader.id: raise HTTPException(403, "Это не ваш чек")
        
    order = await db.get(Order, receipt.order_id)
    if order:
        # Откатываем суммы
        order.checks_closed -= 1
        order.closed_amount_rub = max(0, float(order.closed_amount_rub or 0) - float(receipt.amount_rub))
        order.closed_amount_usdt = max(0, float(order.closed_amount_usdt or 0) - float(receipt.amount_usdt))
        
        if order.status == 'completed':
            order.status = 'in_work'
            
            # --- ФИНАНСОВАЯ ЛОГИКА (ОТМЕНА) ---
            # Возвращаем мерчанту в заморозку
            amount_to_return = int(order.amount_usdt * 100)
            merchant.frozen_balance_minor += amount_to_return
            
            # Забираем у трейдера
            trader.balance_minor = max(0, trader.balance_minor - amount_to_return)
            # ----------------------------------
            
    await db.delete(receipt)
    await db.commit()
    return {"ok": True}
