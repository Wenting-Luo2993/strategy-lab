"""Observe the owner's account subscription; never request another subscription."""

from datetime import datetime, timezone

from vibe.common.models.account_evidence import AccountEvidence, AccountMetric


class OwnedAccountUpdates:
    def __init__(
        self, account_id: str, base_currency: str, generation: int, *, started_at: datetime | None = None,
    ):
        self.account_id = account_id
        self.base_currency = base_currency
        self.generation = generation
        self.started_at = started_at if started_at is not None else datetime.now(timezone.utc)
        self.completed_at = None
        self.ready = None
        self.metrics = {}
        self.error = None

    def value(
        self, key: str, value: str, currency: str, account: str, *, received_at: datetime | None = None,
    ) -> None:
        if account != self.account_id:
            return
        now = received_at if received_at is not None else datetime.now(timezone.utc)
        try:
            if key.lower() == "accountready":
                if value.lower() not in {"true", "false"}:
                    raise ValueError("Invalid AccountReady")
                self.ready = value.lower() == "true"
                return
            if key not in {"NetLiquidationByCurrency", "CashBalance", "ExchangeRate", "SettledCashByDate"}:
                return
            if currency == "BASE":
                return  # Never add presentation/duplicate rows to real currency holdings.
            rows = [(None, value)]
            if key == "SettledCashByDate":
                from datetime import datetime as dt

                rows = [(dt.strptime(day, "%Y%m%d").date(), amount) for day, amount in (
                    part.split(":", 1) for part in value.split(";") if part
                )]
                if not rows:
                    raise ValueError("Empty settlement schedule")
            for settlement_date, amount in rows:
                metric = AccountMetric(
                    tag=key, currency=currency, value=amount, received_at=now,
                    settlement_date=settlement_date,
                )
                identity = (key, currency, settlement_date)
                previous = self.metrics.get(identity)
                if self.completed_at is None and previous is not None and previous.value != metric.value:
                    raise ValueError("Conflicting initial account values")
                self.metrics[identity] = metric
        except (ValueError, TypeError, ArithmeticError):
            # Callback errors must not leak private values through transport logs.
            self.error = "Malformed, unsupported or conflicting account-update evidence"

    def end(self, account: str, *, completed_at: datetime | None = None) -> None:
        if account == self.account_id and self.completed_at is None:
            self.completed_at = completed_at if completed_at is not None else datetime.now(timezone.utc)

    def snapshot(self) -> AccountEvidence:
        if self.error or self.completed_at is None or self.ready is None:
            raise ValueError(self.error or "Account download completion/AccountReady unavailable")
        return AccountEvidence(
            account_id=self.account_id, base_currency=self.base_currency,
            generation=self.generation, download_started_at=self.started_at,
            download_completed_at=self.completed_at, account_ready=self.ready,
            metrics=tuple(self.metrics.values()),
        )
