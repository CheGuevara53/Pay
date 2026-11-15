from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.deps import require_permission
from app.models import (
    Staff, CurrencyPair, RateProvider, ProviderPair, BaseRate, UserMarkup, RateHistory,
)
from app.schemas import CreateRateProviderRequest, SetUserMarkupRequest
from app.services.rate_fetcher import fetch_provider_rate

router = APIRouter(prefix="/admin/api/rates", tags=["admin-rates"])


@router.get("/pairs")
async def list_pairs(
    db: AsyncSession = Depends(get_db),
    _staff: Staff = Depends(require_permission("rates.read")),
):
    pairs = (await db.execute(select(CurrencyPair).order_by(CurrencyPair.base))).scalars().all()
    brs = {br.pair_id: br for br in (await db.execute(select(BaseRate))).scalars().all()}
    return [
        {
            "id": p.id, "base": p.base, "quote": p.quote, "enabled": p.enabled,
            "rate": str(brs[p.id].rate) if p.id in brs else None,
            "fetched_at": brs[p.id].fetched_at.isoformat() if p.id in brs else None,
            "is_stale": brs[p.id].is_stale if p.id in brs else True,
        }
        for p in pairs
    ]


@router.get("/providers")
async def list_providers(
    db: AsyncSession = Depends(get_db),
    _staff: Staff = Depends(require_permission("rates.read")),
):
    providers = (await db.execute(select(RateProvider).order_by(RateProvider.id))).scalars().all()
    links = (await db.execute(select(ProviderPair))).scalars().all()
    by_provider = {}
    for l in links:
        by_provider.setdefault(l.provider_id, []).append(l.pair_id)
    return [
        {
            "id": p.id, "name": p.name, "type": p.type, "enabled": p.enabled,
            "endpoint_url": p.endpoint_url,
            "last_fetched_at": p.last_fetched_at.isoformat() if p.last_fetched_at else None,
            "last_value": str(p.last_value) if p.last_value is not None else None,
            "last_error": p.last_error,
            "pair_ids": by_provider.get(p.id, []),
        }
        for p in providers
    ]


@router.post("/providers", status_code=201)
async def create_provider(
    payload: CreateRateProviderRequest,
    db: AsyncSession = Depends(get_db),
    staff: Staff = Depends(require_permission("rates.write")),
):
    p = RateProvider(
        name=payload.name, type=payload.type,
        endpoint_url=payload.endpoint_url, http_method=payload.http_method,
        headers=payload.headers, response_path=payload.response_path,
        extract_regex=payload.extract_regex,
        refresh_interval_sec=payload.refresh_interval_sec,
        min_value=payload.min_value, max_value=payload.max_value,
        enabled=True, created_by=staff.id,
    )
    db.add(p)
    await db.flush()
    for pid in payload.pair_ids:
        db.add(ProviderPair(provider_id=p.id, pair_id=pid))
    await db.commit()
    return {"id": p.id}


@router.post("/providers/{provider_id}/test")
async def test_provider(
    provider_id: int,
    db: AsyncSession = Depends(get_db),
    _staff: Staff = Depends(require_permission("rates.write")),
):
    p = (await db.execute(select(RateProvider).where(RateProvider.id == provider_id))).scalar_one_or_none()
    if not p:
        raise HTTPException(404, "provider_not_found")
    try:
        val = await fetch_provider_rate(p)
        return {"ok": True, "value": str(val)}
    except Exception as e:
        return {"ok": False, "error": str(e)}


@router.post("/providers/{provider_id}/refresh")
async def refresh_provider(
    provider_id: int,
    db: AsyncSession = Depends(get_db),
    _staff: Staff = Depends(require_permission("rates.write")),
):
    p = (await db.execute(select(RateProvider).where(RateProvider.id == provider_id))).scalar_one_or_none()
    if not p:
        raise HTTPException(404, "provider_not_found")
    try:
        val = await fetch_provider_rate(p)
    except Exception as e:
        p.last_error = str(e)
        await db.commit()
        return {"ok": False, "error": str(e)}

    links = (await db.execute(select(ProviderPair).where(ProviderPair.provider_id == p.id))).scalars().all()
    for link in links:
        br = (await db.execute(select(BaseRate).where(BaseRate.pair_id == link.pair_id))).scalar_one_or_none()
        if not br:
            db.add(BaseRate(pair_id=link.pair_id, rate=val, provider_id=p.id, is_stale=False))
        else:
            br.rate = val
            br.provider_id = p.id
            br.fetched_at = func.now()
            br.is_stale = False
        db.add(RateHistory(pair_id=link.pair_id, rate=val, provider_id=p.id))
    p.last_value = val
    p.last_fetched_at = func.now()
    p.last_error = None
    await db.commit()
    return {"ok": True, "value": str(val)}


@router.get("/users/{user_type}/{user_id}/markups")
async def list_user_markups(
    user_type: str, user_id: int,
    db: AsyncSession = Depends(get_db),
    _staff: Staff = Depends(require_permission("rates.read")),
):
    if user_type not in ("merchant", "trader"):
        raise HTTPException(400, "invalid_user_type")
    rows = (await db.execute(
        select(UserMarkup).where(
            UserMarkup.user_type == user_type, UserMarkup.user_id == user_id,
        ).order_by(UserMarkup.pair_id)
    )).scalars().all()
    active = {r.pair_id: r for r in rows if r.valid_until is None}
    pairs = (await db.execute(select(CurrencyPair).order_by(CurrencyPair.base))).scalars().all()
    brs = {br.pair_id: br for br in (await db.execute(select(BaseRate))).scalars().all()}
    return [
        {
            "pair_id": p.id, "pair_label": f"{p.base}/{p.quote}",
            "base_rate": str(brs[p.id].rate) if p.id in brs else None,
            "markup_id": active[p.id].id if p.id in active else None,
            "markup_bps": active[p.id].markup_bps if p.id in active else 0,
        }
        for p in pairs
    ]


@router.post("/users/{user_type}/{user_id}/markups")
async def set_user_markup(
    user_type: str, user_id: int,
    payload: SetUserMarkupRequest,
    db: AsyncSession = Depends(get_db),
    staff: Staff = Depends(require_permission("rates.write")),
):
    if user_type not in ("merchant", "trader"):
        raise HTTPException(400, "invalid_user_type")
    existing = (await db.execute(
        select(UserMarkup).where(
            UserMarkup.user_type == user_type,
            UserMarkup.user_id == user_id,
            UserMarkup.pair_id == payload.pair_id,
            UserMarkup.valid_until.is_(None),
        )
    )).scalars().all()
    for e in existing:
        e.valid_until = func.now()
    db.add(UserMarkup(
        user_type=user_type, user_id=user_id, pair_id=payload.pair_id,
        markup_bps=payload.markup_bps, created_by=staff.id,
    ))
    await db.commit()
    return {"ok": True}


@router.post("/refresh-all")
async def refresh_all(
    _staff: Staff = Depends(require_permission("rates.write")),
):
    from app.services.rate_worker import refresh_all_providers
    return await refresh_all_providers()
