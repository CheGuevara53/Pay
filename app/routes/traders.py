from fastapi import APIRouter, Depends

from app.deps import get_current_trader
from app.models import Trader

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