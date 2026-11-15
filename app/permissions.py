ALL_PERMISSIONS = [
    "merchants.read", "merchants.write", "merchants.block", "merchants.kyc",
    "traders.read",   "traders.write",   "traders.block",   "traders.kyc",
    "orders.read",    "orders.cancel",   "orders.force",
    "finance.ledger", "finance.payout.approve", "finance.adjust",
    "settings.read",  "settings.write",
    "staff.read",     "staff.write",
    "audit.read",
    "impersonate",
    "rates.read",     "rates.write",
]

ROLE_PRESETS: dict[str, list[str]] = {
    "super_admin": ALL_PERMISSIONS,
    "support": [
        "merchants.read", "traders.read", "orders.read", "orders.cancel",
        "audit.read",
    ],
    "finance": [
        "merchants.read", "traders.read", "orders.read",
        "finance.ledger", "finance.payout.approve", "finance.adjust",
        "audit.read", "rates.read",
    ],
}
