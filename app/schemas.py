from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=8, max_length=256)
    totp: str | None = None


class CreateMerchantRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    name: str = Field(min_length=1, max_length=255)
    company_name: str | None = None
    password: str | None = Field(default=None, min_length=8, max_length=256)
    generate_password: bool = True


class CreateTraderRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    name: str = Field(min_length=1, max_length=255)
    password: str | None = Field(default=None, min_length=8, max_length=256)
    generate_password: bool = True


class CreateRateProviderRequest(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    type: str = Field(pattern="^(api|url|manual)$")
    endpoint_url: str | None = None
    http_method: str | None = "GET"
    headers: dict[str, str] | None = None
    response_path: str | None = None
    extract_regex: str | None = None
    refresh_interval_sec: int = 60
    min_value: float | None = None
    max_value: float | None = None
    pair_ids: list[int] = []


class SetUserMarkupRequest(BaseModel):
    pair_id: int
    markup_bps: int
    valid_until: str | None = None
