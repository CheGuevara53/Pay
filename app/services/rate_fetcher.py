import re
import httpx

from app.models import RateProvider


async def fetch_provider_rate(provider: RateProvider) -> float:
    if provider.type == "manual":
        raise ValueError("Manual provider cannot be fetched automatically")
    if not provider.endpoint_url:
        raise ValueError("endpoint_url is empty")

    headers = provider.headers or {}
    async with httpx.AsyncClient(timeout=10.0) as client:
        if provider.http_method == "POST":
            resp = await client.post(provider.endpoint_url, headers=headers, json={})
        else:
            resp = await client.get(provider.endpoint_url, headers=headers)
        resp.raise_for_status()
        ct = resp.headers.get("content-type", "")
        data = resp.json() if "application/json" in ct else {"raw": resp.text}

    if provider.response_path:
        val = data
        for part in provider.response_path.split("."):
            if isinstance(val, dict):
                val = val[part]
            elif isinstance(val, list):
                val = val[int(part)]
            else:
                raise ValueError(f"Cannot traverse {part}")
    elif provider.extract_regex:
        raw = data.get("raw", str(data))
        m = re.search(provider.extract_regex, raw)
        if not m:
            raise ValueError("regex did not match")
        val = m.group(1)
    else:
        raise ValueError("Neither response_path nor extract_regex is set")

    rate = float(val)
    if provider.min_value is not None and rate < float(provider.min_value):
        raise ValueError(f"rate {rate} < min {provider.min_value}")
    if provider.max_value is not None and rate > float(provider.max_value):
        raise ValueError(f"rate {rate} > max {provider.max_value}")
    return rate
