import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import Depends, FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db import get_db
from app.models import AuthSession, Merchant, Staff, Trader
from app.routes import admin, auth, merchants, rates, traders
from app.security import hash_token
from app.services.rate_worker import rate_worker_loop

@asynccontextmanager
async def lifespan(app: FastAPI):
    from app.bot import bot, dp
    task = asyncio.create_task(rate_worker_loop(settings.rate_refresh_seconds))
    bot_task = asyncio.create_task(dp.start_polling(bot))
    try:
        yield
    finally:
        task.cancel()
        bot_task.cancel()
        await bot.session.close()
        try:
            await task
            await bot_task
        except asyncio.CancelledError:
            pass

app = FastAPI(title=settings.app_name, lifespan=lifespan)
app.mount("/static", StaticFiles(directory="app/static"), name="static")
templates = Jinja2Templates(directory="app/templates")

app.include_router(auth.router)
app.include_router(admin.router)
app.include_router(merchants.router)
app.include_router(traders.router)
app.include_router(rates.router)

MODEL_BY_TYPE = {"staff": Staff, "merchant": Merchant, "trader": Trader}


async def _current(
    request: Request, db: AsyncSession,
) -> tuple[str, object] | None:
    token = request.cookies.get(settings.session_cookie_name)
    if not token:
        return None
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
        return None
    model = MODEL_BY_TYPE[sess.subject_type]
    subject = (
        await db.execute(select(model).where(model.id == sess.subject_id))
    ).scalar_one_or_none()
    if not subject or subject.status != "active":
        return None
    return sess.subject_type, subject


@app.get("/", response_class=HTMLResponse)
async def root(request: Request, db: AsyncSession = Depends(get_db)):
    current = await _current(request, db)
    if current:
        type_, _ = current
        return RedirectResponse(
            {"staff": "/admin", "merchant": "/merchant", "trader": "/trader"}[type_],
            status_code=302,
        )
    return templates.TemplateResponse("login.html", {"request": request})


@app.get("/admin", response_class=HTMLResponse)
async def admin_page(request: Request, db: AsyncSession = Depends(get_db)):
    current = await _current(request, db)
    if not current or current[0] != "staff":
        return RedirectResponse("/", status_code=302)
    return templates.TemplateResponse(
        "admin/dashboard.html",
        {"request": request, "staff": current[1]},
    )


@app.get("/admin/merchants", response_class=HTMLResponse)
async def admin_merchants_page(request: Request, db: AsyncSession = Depends(get_db)):
    current = await _current(request, db)
    if not current or current[0] != "staff":
        return RedirectResponse("/", status_code=302)
    return templates.TemplateResponse(
        "admin/merchants.html",
        {"request": request, "staff": current[1]},
    )


@app.get("/admin/traders", response_class=HTMLResponse)
async def admin_traders_page(request: Request, db: AsyncSession = Depends(get_db)):
    current = await _current(request, db)
    if not current or current[0] != "staff":
        return RedirectResponse("/", status_code=302)
    return templates.TemplateResponse(
        "admin/traders.html",
        {"request": request, "staff": current[1]},
    )


@app.get("/merchant/finance", response_class=HTMLResponse)
async def merchant_finance_page(request: Request, db: AsyncSession = Depends(get_db)):
    current = await _current(request, db)
    if not current or current[0] != "merchant":
        return RedirectResponse("/", status_code=302)
    return templates.TemplateResponse(
        "merchant/finance.html",
        {"request": request, "merchant": current[1]},
    )

@app.get("/merchant", response_class=HTMLResponse)
async def merchant_page(request: Request, db: AsyncSession = Depends(get_db)):
    current = await _current(request, db)
    if not current or current[0] != "merchant":
        return RedirectResponse("/", status_code=302)
    return templates.TemplateResponse(
        "merchant/dashboard.html",
        {"request": request, "merchant": current[1]},
    )



@app.get("/merchant/orders", response_class=HTMLResponse)
async def merchant_orders_page(request: Request, db: AsyncSession = Depends(get_db)):
    current = await _current(request, db)
    if not current or current[0] != "merchant":
        return RedirectResponse("/", status_code=302)
    return templates.TemplateResponse(
        "merchant/orders.html",
        {"request": request, "merchant": current[1]},
    )

@app.get("/merchant/requisites", response_class=HTMLResponse)
async def merchant_requisites_page(request: Request, db: AsyncSession = Depends(get_db)):
    current = await _current(request, db)
    if not current or current[0] != "merchant":
        return RedirectResponse("/", status_code=302)
    return templates.TemplateResponse(
        "merchant/requisites.html",
        {"request": request, "merchant": current[1]},
    )

@app.get("/merchant/api", response_class=HTMLResponse)
async def merchant_api_docs(request: Request, db: AsyncSession = Depends(get_db)):
    current = await _current(request, db)
    if not current or current[0] != "merchant":
        return RedirectResponse("/", status_code=302)
    return templates.TemplateResponse(
        "merchant/api.html",
        {"request": request, "merchant": current[1]},
    )


@app.get("/trader/finance", response_class=HTMLResponse)
async def trader_finance_page(request: Request, db: AsyncSession = Depends(get_db)):
    current = await _current(request, db)
    if not current or current[0] != "trader":
        return RedirectResponse("/", status_code=302)
    return templates.TemplateResponse(
        "trader/finance.html",
        {"request": request, "trader": current[1]},
    )

@app.get("/trader", response_class=HTMLResponse)
async def trader_page(request: Request, db: AsyncSession = Depends(get_db)):
    current = await _current(request, db)
    if not current or current[0] != "trader":
        return RedirectResponse("/", status_code=302)
    return templates.TemplateResponse(
        "trader/dashboard.html",
        {"request": request, "trader": current[1]},
    )

@app.get("/admin/settings", response_class=HTMLResponse)
async def admin_settings_page(request: Request, db: AsyncSession = Depends(get_db)):
    current = await _current(request, db)
    if not current or current[0] != "staff": return RedirectResponse("/", status_code=302)
    return templates.TemplateResponse("admin/settings.html", {"request": request, "staff": current[1]})

@app.get("/admin/finance", response_class=HTMLResponse)
async def admin_finance_page(request: Request, db: AsyncSession = Depends(get_db)):
    current = await _current(request, db)
    if not current or current[0] != "staff": return RedirectResponse("/", status_code=302)
    return templates.TemplateResponse("admin/finance.html", {"request": request, "staff": current[1]})

@app.get("/admin/rates", response_class=HTMLResponse)
async def admin_rates_page(request: Request, db: AsyncSession = Depends(get_db)):
    current = await _current(request, db)
    if not current or current[0] != "staff":
        return RedirectResponse("/", status_code=302)
    return templates.TemplateResponse(
        "admin/rates.html",
        {"request": request, "staff": current[1]},
    )
