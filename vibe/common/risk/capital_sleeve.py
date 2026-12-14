"""Replay a sleeve from corrected owned fills, never from currency reclassification."""

from decimal import Decimal

from vibe.common.models.account_evidence import money
from vibe.common.risk.capital_policy import CapitalAllocation


SYMBOLS = frozenset({"QQQ", "AMZN", "GOOGL", "MSFT", "TSLA"})


def sleeve_equity(
    allocation: CapitalAllocation, fills: list[dict],
    holdings: dict[str, tuple[Decimal, Decimal]], cash_usd: Decimal, cash_cad: Decimal,
) -> Decimal:
    """Fills must already be correction-collapsed and independently ownership-checked."""
    if allocation.initial_cash_usd is None or allocation.initial_cash_cad is None:
        raise ValueError("Known original USD/CAD cash required for sleeve reconciliation")
    cash_delta = Decimal("0")
    quantities: dict[str, Decimal] = {}
    for fill in fills:
        symbol = fill["symbol"]
        if (
            symbol not in SYMBOLS or fill["side"] not in {"buy", "sell"}
            or fill.get("instrument_currency") != "USD"
            or fill.get("commission_currency") != "USD" or fill.get("commission") is None
        ):
            raise ValueError("Complete owned USD stock fills and USD commissions required")
        quantity, price, fee = (money(fill[k]) for k in ("quantity", "price", "commission"))
        if quantity <= 0 or price <= 0:
            raise ValueError("Positive owned execution quantity and price required")
        signed = quantity if fill["side"] == "buy" else -quantity
        quantities[symbol] = quantities.get(symbol, Decimal("0")) + signed
        cash_delta -= signed * price + fee
    expected = {s: q for s, q in quantities.items() if q}
    actual = {s: money(values[0]) for s, values in holdings.items() if values[0]}
    if expected != actual:
        raise ValueError("Broker exposure differs from exact owned sleeve executions")
    if (
        abs(money(cash_usd) - (allocation.initial_cash_usd + cash_delta)) > Decimal("0.02")
        or abs(money(cash_cad) - allocation.initial_cash_cad) > Decimal("0.02")
    ):
        raise ValueError("Unexplained account flow or incomplete fill/fee reconciliation")
    marked = Decimal("0")
    for symbol, quantity in actual.items():
        if symbol not in SYMBOLS:
            raise ValueError("Unsupported sleeve instrument")
        price = money(holdings[symbol][1])
        if price <= 0:
            raise ValueError("Positive broker portfolio mark required")
        marked += quantity * price
    return allocation.allocated_e0_usd + cash_delta + marked
