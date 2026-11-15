from fastapi import APIRouter, Depends

from app.deps import get_current_merchant
from app.models import Merchant

router = APIRouter(prefix="/merchant/api", tags=["merchant"])


@router.get("/me")
async def me(merchant: Merchant = Depends(get_current_merchant)):
    return {
        "id": merchant.id,
        "email": merchant.email,
        "name": merchant.name,
        "company_name": merchant.company_name,
        "status": merchant.status,
        "kyc_status": merchant.kyc_status,
    }