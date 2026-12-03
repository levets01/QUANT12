"""Double-checked money ledger built on Decimal. Every movement is recorded."""

from __future__ import annotations

from decimal import Decimal

from backend.core.money import D, quantize_crypto
from backend.database import repository
from backend.models import LedgerEntry

ACCOUNT_CASH = "CASH"
ACCOUNT_RESERVED = "RESERVED"
ACCOUNT_FEES = "FEES"
ACCOUNT_REALIZED_PNL = "REALIZED_PNL"
ACCOUNT_POSITIONS = "POSITIONS"
ACCOUNT_FX_CONVERSION = "FX_CONVERSION"


class Ledger:
    def __init__(self):
        self.cash_usdt = Decimal(0)
        self.reserved_usdt = Decimal(0)
        self.fees_paid_usdt = Decimal(0)
        self.realized_pnl_usdt = Decimal(0)

    def record(
        self,
        account: str,
        kind: str,
        amount: Decimal,
        balance_after: Decimal | None = None,
        ref_order_id: str | None = None,
        note: str = "",
        synthetic: bool = True,
        persist: bool = True,
    ) -> LedgerEntry:
        amount = quantize_crypto(D(amount))
        entry = LedgerEntry(
            account=account, kind=kind, amount=amount, currency="USDT",
            balance_after=None if balance_after is None else quantize_crypto(D(balance_after)),
            ref_order_id=ref_order_id, note=note, synthetic=synthetic,
        )
        if persist:
            repository.save_ledger(entry)
        return entry
