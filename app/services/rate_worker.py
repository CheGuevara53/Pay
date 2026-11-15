import asyncio
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.db import SessionLocal
from app.models import (
    BaseRate, CurrencyPair, ProviderPair, RateHistory, RateProvider,
)
from app.services.rate_fetcher import fetch_provider_rate

logger = logging.getLogger(__name__)

STALE_AFTER = timedelta(minutes=15)


def _is_older_than(dt, delta):
    if dt is None:
        return False
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc) - dt > delta


async def refresh_all_providers() -> dict:
    """Один проход: опросить все активные API/URL-провайдеры, обновить base_rates."""
    now = datetime.now(timezone.utc)
    result = {
        "updated_pairs": 0,
        "ok_providers": 0,
        "failed_providers": 0,
        "providers": [],
        "pairs": [],
    }

    async with SessionLocal() as db:
        providers = (await db.execute(
            select(RateProvider).where(
                RateProvider.enabled.is_(True),
                RateProvider.type.in_(("api", "url")),
            )
        )).scalars().all()

        # 1. Опрашиваем каждого провайдера ровно один раз
        cache: dict[int, tuple[bool, object]] = {}
        for p in providers:
            try:
                val = await fetch_provider_rate(p)
                p.last_value = val
                p.last_fetched_at = now
                p.last_error = None
                cache[p.id] = (True, val)
                result["ok_providers"] += 1
                result["providers"].append(
                    {"id": p.id, "name": p.name, "ok": True, "value": str(val)}
                )
            except Exception as e:
                msg = str(e)[:500]
                p.last_error = msg
                cache[p.id] = (False, msg)
                result["failed_providers"] += 1
                result["providers"].append(
                    {"id": p.id, "name": p.name, "ok": False, "error": msg}
                )
                logger.warning("provider %s failed: %s", p.name, e)

        # 2. Для каждой пары берём провайдера с наименьшим priority
        pairs = (await db.execute(
            select(CurrencyPair).where(CurrencyPair.enabled.is_(True))
        )).scalars().all()

        for pair in pairs:
            links = (await db.execute(
                select(ProviderPair)
                .where(ProviderPair.pair_id == pair.id)
                .order_by(ProviderPair.priority)
            )).scalars().all()

            chosen = None
            for link in links:
                ok, val = cache.get(link.provider_id, (False, "provider missing"))
                if ok:
                    chosen = (link, val)
                    break

            if chosen:
                link, val = chosen
                br = (await db.execute(
                    select(BaseRate).where(BaseRate.pair_id == pair.id)
                )).scalar_one_or_none()
                if br:
                    br.rate = val
                    br.provider_id = link.provider_id
                    br.fetched_at = now
                    br.is_stale = False
                else:
                    db.add(BaseRate(
                        pair_id=pair.id, rate=val,
                        provider_id=link.provider_id, is_stale=False,
                    ))
                db.add(RateHistory(pair_id=pair.id, rate=val, provider_id=link.provider_id))
                result["updated_pairs"] += 1
                result["pairs"].append({
                    "pair": f"{pair.base}/{pair.quote}", "ok": True,
                    "value": str(val), "provider_id": link.provider_id,
                })
            else:
                br = (await db.execute(
                    select(BaseRate).where(BaseRate.pair_id == pair.id)
                )).scalar_one_or_none()
                if br and _is_older_than(br.fetched_at, STALE_AFTER):
                    br.is_stale = True
                result["pairs"].append({
                    "pair": f"{pair.base}/{pair.quote}", "ok": False,
                    "error": "all providers failed" if links else "no providers linked",
                })

        await db.commit()

    return result


async def rate_worker_loop(interval_seconds: int = 300):
    logger.info("rate worker started, interval=%ss", interval_seconds)
    await asyncio.sleep(10)  # небольшая пауза на старте, чтобы БД точно была готова
    while True:
        try:
            res = await refresh_all_providers()
            logger.info(
                "rate refresh: pairs=%s ok_providers=%s failed=%s",
                res["updated_pairs"], res["ok_providers"], res["failed_providers"],
            )
        except asyncio.CancelledError:
            logger.info("rate worker cancelled")
            raise
        except Exception as e:
            logger.exception("rate worker iteration failed: %s", e)
        await asyncio.sleep(interval_seconds)
