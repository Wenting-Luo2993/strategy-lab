"""Main trading orchestrator coordinating all components."""

import asyncio
import logging
import math
import time
import uuid
from dataclasses import asdict, dataclass
from types import SimpleNamespace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Optional, List, Dict, Any, Callable

from vibe.trading_bot.config.settings import AppSettings, get_settings
from vibe.trading_bot.core.market_schedulers import create_scheduler, BaseMarketScheduler
from vibe.trading_bot.core.health_monitor import HealthMonitor
from vibe.trading_bot.api.health import (
    start_health_server_task, set_health_state, set_readiness_blocker,
)
from vibe.trading_bot.data.manager import DataManager
from vibe.trading_bot.data.aggregator import BarAggregator
from vibe.trading_bot.data.providers.yahoo import YahooDataProvider
from vibe.trading_bot.data.providers.finnhub import FinnhubWebSocketClient
from vibe.trading_bot.data.providers.factory import DataProviderFactory
from vibe.trading_bot.data.providers.interactive_brokers import InteractiveBrokersDataProvider
from vibe.trading_bot.data.providers.types import RealtimeDataProvider, WebSocketDataProvider, RESTDataProvider
from vibe.trading_bot.storage.trade_store import TradeStore
from vibe.trading_bot.storage.ib_execution_store import (
    IBExecutionStore, canonical_execution, dedupe_corrections, execution_order_identity,
)
from vibe.trading_bot.storage.metrics_store import MetricType, MetricsStore
from vibe.trading_bot.storage.dashboard_store import (
    AccountRecord,
    DashboardStore,
    EquitySnapshot,
    OrderEvent,
    PositionSnapshot,
    PriceBar,
    PriceBarStore,
    PublicationAcknowledgement,
    PublishOutboxEvent,
    PublishOutboxStore,
    StrategyAnnotation,
)
from vibe.trading_bot.publishing.remote_data_publisher import RemoteDataPublisher, SupabaseRestDestination
import pandas as pd
from vibe.trading_bot.exchange.mock_exchange import MockExchange
from vibe.trading_bot.exchange.ib_exchange import InteractiveBrokersExecutionEngine
from vibe.trading_bot.brokers.interactive_brokers import BrokerClosureEvidence, InteractiveBrokersAPI
from vibe.trading_bot.execution.order_manager import OrderManager, OrderRetryPolicy
from vibe.trading_bot.execution.trade_executor import (
    EntryOrderIntent,
    ExecutionResult,
    TradeExecutor,
)
from vibe.trading_bot.execution.portfolio_risk import (
    DAILY_LOSS_LIMIT,
    NET_LIQUIDATION_UNAVAILABLE,
    PortfolioRiskManager,
    SessionEquitySnapshot,
)
from vibe.common.risk.portfolio_sizing import net_liquidation
from vibe.common.models import OrderStatus, Trade
from vibe.common.risk import PositionSizer
from vibe.common.strategies import ORBStrategy
from vibe.common.strategies.orb import ORBStrategyConfig, take_profit_settings
from vibe.common.indicators.engine import IncrementalIndicatorEngine
from vibe.trading_bot.core.owned_indicator_state import IndicatorRecoveryBinding, OwnedIndicatorStateStore
from vibe.trading_bot.core.owned_logging import OwnedLoggingSource
from vibe.trading_bot.notifications.discord import DiscordNotifier
from vibe.trading_bot.notifications.payloads import (
    OrderNotificationPayload,
    RiskAlertPayload,
    TradeClosedPayload,
    SystemStatusPayload,
)

if TYPE_CHECKING:
    from vibe.trading_bot.core.azure_session import AzureSessionRuntime
    from vibe.trading_bot.core.phases.cooldown import CooldownPhaseManager


@dataclass(frozen=True, repr=False)
class _ProviderStopOwner:
    provider: Optional[RealtimeDataProvider]
    broker: Optional[InteractiveBrokersAPI]
    owns_broker_lifecycle: Optional[bool]


@dataclass(frozen=True, repr=False)
class _AggregatorStopOwner:
    aggregator: BarAggregator
    mutation_lock: object
    callback: Optional[object]


@dataclass(frozen=True, repr=False)
class _DataStopOwner:
    manager: Optional[DataManager]
    provider: Optional[object]
    cache: Optional[object]
    manager_aggregator: Optional[BarAggregator]
    aggregators: tuple[tuple[str, BarAggregator], ...]
    manager_work: Optional[object]
    manager_callbacks: tuple[Optional[object], ...]
    provider_work: Optional[object]
    cache_lock: Optional[object]
    cache_path: Optional[object]
    aggregator_work: tuple[_AggregatorStopOwner, ...]


@dataclass(frozen=True, repr=False)
class _StoreStopOwner:
    name: str
    store: Optional[object]
    connections: Optional[object]
    path: Optional[object]
    binding: Optional[object]


@dataclass(frozen=True, repr=False)
class _IndicatorStopOwner:
    engine: Optional[IncrementalIndicatorEngine]
    states: Optional[object]
    directory: Optional[Path]
    store: Optional[object]
    work: Optional[object]
    thread: Optional[object]
    authority: Optional[object]
    disposer: Optional[object]
    recovery: Optional[object]
    verified_keys: Optional[object]
    file_records: Optional[object]


@dataclass(frozen=True, repr=False)
class _LoggingStopOwner:
    source: Optional[OwnedLoggingSource]
    handler: Optional[object]
    routes: Optional[object]
    work: Optional[object]
    lock: Optional[object]
    context: Optional[object]
    count_lock: Optional[object]
    configuration: Optional[object]
    directory: Optional[object]
    directory_disposer: Optional[object]
    recovery: Optional[object]


@dataclass(frozen=True, repr=False)
class _ApplicationStopOwner:
    runtime: Optional["AzureSessionRuntime"]
    broker: Optional[InteractiveBrokersAPI]
    exchange: object
    guard: Optional[object]
    adopted_broker: Optional[object]
    account_id: Optional[str]
    client_id: int
    providers: tuple[_ProviderStopOwner, ...]
    data: _DataStopOwner
    publisher: Optional[object]
    publisher_outbox: Optional[object]
    stores: tuple[_StoreStopOwner, ...]
    risk: Optional[PortfolioRiskManager]
    risk_snapshot: Optional[SessionEquitySnapshot]
    risk_snapshot_sha: Optional[str]
    risk_state_path: Optional[Path]
    risk_work: Optional[object]
    risk_thread: Optional[object]
    risk_context: Optional[object]
    risk_lock: Optional[object]
    risk_mode: Optional[bool]
    risk_file_binding: Optional[object]
    indicators: _IndicatorStopOwner
    logging: _LoggingStopOwner
    executor: Optional[TradeExecutor]
    order_manager: Optional[OrderManager]
    strategy: Optional[ORBStrategy]
    cooldown: Optional["CooldownPhaseManager"]
    report_work: Optional[object]
    fence: _StoreStopOwner


def _iso_datetime(value: datetime | str) -> str:
    return value.isoformat() if isinstance(value, datetime) else value


def _as_aware_datetime(value: datetime | str | None) -> Optional[datetime]:
    if value is None:
        return None
    parsed = datetime.fromisoformat(value) if isinstance(value, str) else value
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)


def _elapsed_ms(start: datetime | str | None, end: datetime | str | None) -> Optional[float]:
    start_dt = _as_aware_datetime(start)
    end_dt = _as_aware_datetime(end)
    if start_dt is None or end_dt is None:
        return None
    return max((end_dt - start_dt).total_seconds() * 1000.0, 0.0)
from vibe.trading_bot.notifications.helper import discord_notification_context
from vibe.trading_bot.version import BUILD_VERSION
from vibe.trading_bot.core.phases import WarmupPhaseManager, CooldownPhaseManager
from vibe.common.ruleset import StrategyRuleSet, RuleSetLoader, OrbLevelStopLoss, OrbRangeMultipleTakeProfit
from vibe.common.ruleset.support import unsupported_settings
from vibe.common.indicators.daily_atr import (
    _bar_timestamps as _daily_atr_bar_timestamps,
    add_daily_atr,
    daily_atr_column,
)


logger = logging.getLogger(__name__)


class TradingOrchestrator:
    """Main orchestrator coordinating all trading bot components.

    Manages initialization, main trading loop, graceful shutdown, and component
    integration for complete trading system lifecycle.
    """

    OR_SOURCE = "ibkr_historical_1m"
    OR_SOURCE_DEADLINE_S = 60
    OR_FETCH_TIMEOUT_S = 10
    # IBKR's historical bar for the last OR minute includes late prints by then.
    RESTING_WAKE_DELAY_S = 10
    """Seconds after the opening range ends at which resting entries are placed."""
    RESTING_FAST_POLL_S = 5
    """Polling cadence while a resting pair is due right after the range ends."""
    RESTING_FAST_POLL_WINDOW_S = 300
    """How long after the range end the fast cadence lasts."""

    def __init__(
        self,
        config: Optional[AppSettings] = None,
        ruleset: Optional[StrategyRuleSet] = None,
        market_scheduler: Optional[BaseMarketScheduler] = None,
        testing_mode: bool = False,
        bar_interval: str = "5m",
        azure_runtime=None,
        logging_source: Optional[OwnedLoggingSource] = None,
    ):
        """Initialize trading orchestrator.

        Args:
            config: Application settings (uses get_settings() if None)
            ruleset: Strategy ruleset (loads from config.active_ruleset if None)
            market_scheduler: Market scheduler (creates default if None)
            testing_mode: If True, use shorter sleep intervals for faster testing
            bar_interval: Bar aggregation interval (e.g., "1m", "5m"). Default "5m" for production.
                         Use "1m" for integration testing to see bars complete faster.
        """
        self.config = config or get_settings()
        self.azure_runtime = azure_runtime
        self.logging_source = logging_source
        if azure_runtime is not None:
            from vibe.trading_bot.core.azure_session import AzureSessionRuntime

            if not isinstance(azure_runtime, AzureSessionRuntime):
                raise ValueError("An actual verified Azure bootstrap runtime is required")
            if testing_mode or market_scheduler is not None or ruleset is not None or bar_interval != "5m":
                raise ValueError("Azure runtime cannot use injected trading/scheduler overrides")
            azure_runtime.assert_pre_store_current(self.config)
            set_readiness_blocker("azure_admission", "Azure daily entry admission is pending")
        self.logger = logging.getLogger(__name__)
        self._testing_mode = testing_mode
        self._bar_interval = bar_interval

        # Load ruleset if not provided
        if ruleset is None:
            try:
                ruleset = RuleSetLoader.from_name(self.config.active_ruleset)
            except Exception as e:
                self.logger.error(f"Failed to load ruleset '{self.config.active_ruleset}': {e}")
                raise
        self.ruleset = ruleset

        # Component initialization order matters
        # Allow dependency injection for testing (defaults to real scheduler for production)
        if market_scheduler is None:
            self.market_scheduler: BaseMarketScheduler = create_scheduler(
                market_type=self.config.trading.market_type,
                exchange=self.config.trading.exchange,
            )
        else:
            self.market_scheduler: BaseMarketScheduler = market_scheduler
        self.health_monitor = HealthMonitor()
        self.trade_store = TradeStore(
            db_path=self.config.database_path, file_binding=self._store_binding(self.config.database_path),
        )
        self.operational_metrics_store: Optional[MetricsStore] = None
        if self.config.operational_metrics.enabled:
            self.operational_metrics_store = MetricsStore(
                db_path=self.config.operational_metrics.local_database_path,
                file_binding=self._store_binding(self.config.operational_metrics.local_database_path),
            )
        self.dashboard_price_store: Optional[PriceBarStore] = None
        self.dashboard_store: Optional[DashboardStore] = None
        self.dashboard_outbox_store: Optional[PublishOutboxStore] = None
        self.remote_data_publisher: Optional[RemoteDataPublisher] = None
        self.dashboard_publish_wake_event = asyncio.Event()
        self._resolved_dashboard_account_id: Optional[str] = None
        self._dashboard_order_trade_ids: Dict[str, str] = {}
        self._dashboard_symbol_trade_ids: Dict[str, str] = {}
        self._dashboard_trade_row_ids: Dict[str, int] = {}
        self._dashboard_order_sent_at: Dict[str, datetime] = {}
        self._dashboard_exit_order_progress: Dict[str, tuple[float, float]] = {}
        self._pending_exit_reasons: Dict[str, str] = {}
        self._execution_projection_failures: set[str] = set()
        self._position_publication_process_id = uuid.uuid4().hex
        self._positions_published_this_process: set[str] = set()
        if self.config.dashboard.enabled:
            self.dashboard_price_store = PriceBarStore(
                db_path=self.config.dashboard.local_price_db_path,
                file_binding=self._store_binding(self.config.dashboard.local_price_db_path),
            )
            self.dashboard_store = DashboardStore(
                db_path=self.config.dashboard.local_dashboard_db_path,
                file_binding=self._store_binding(self.config.dashboard.local_dashboard_db_path),
            )
            self.dashboard_outbox_store = PublishOutboxStore(
                db_path=self.config.dashboard.local_outbox_db_path,
                file_binding=self._store_binding(self.config.dashboard.local_outbox_db_path),
            )

        # Retry/backoff state
        self._consecutive_failures = 0
        self._max_consecutive_failures = 10

        # Sleep intervals: shorter in testing mode for faster test execution
        if testing_mode:
            self._base_cycle_interval = 1   # 1 second when monitoring positions (testing)
            self._idle_cycle_interval = 2   # 2 seconds when no positions (testing)
            self._max_backoff_seconds = 5   # 5 seconds max backoff (testing)
        else:
            self._base_cycle_interval = 60   # 60 seconds when monitoring positions (production)
            self._idle_cycle_interval = 300  # 5 minutes when no positions (production)
            self._max_backoff_seconds = 900  # 15 minutes max backoff (production)
        self.data_manager: Optional[DataManager] = None
        self._shared_ib_broker: Optional[InteractiveBrokersAPI] = None
        self._ib_upstream_error: Optional[int] = None
        self._dependency_failures: Dict[str, str] = {}
        self._dependency_alerted: set[str] = set()
        self.exchange = self._create_execution_engine()
        add_execution_listener = getattr(self.exchange, "add_execution_listener", None)
        if add_execution_listener is not None:
            add_execution_listener(self._ingest_durable_ib_execution)
        self.trade_executor: Optional[TradeExecutor] = None
        # Set when the ruleset declares a ``portfolio:`` block; owns the
        # session-start equity snapshot (E0) and the daily loss halt.
        self.portfolio_risk_manager: Optional[PortfolioRiskManager] = None
        self.strategy: Optional[ORBStrategy] = None
        self.indicator_engine: Optional[IncrementalIndicatorEngine] = None

        # Trading loop control
        self._running = False
        self._shutdown_event = asyncio.Event()
        self._stop_requested = asyncio.Event()

        # Main loop task
        self._main_task: Optional[asyncio.Task] = None
        self._run_body_finished = asyncio.Event()
        self._run_body_finished.set()
        self._shutdown_task: Optional[asyncio.Task] = None
        self._shutdown_deadline: Optional[float] = None
        self._shutdown_owner: Optional[_ApplicationStopOwner] = None
        self._shutdown_capture_failed = False
        self._azure_broker_closure: Optional[BrokerClosureEvidence] = None
        self._registered_stores_closed = False
        self._retained_source_inventory: Optional[Dict[str, Any]] = None
        self._risk_source_inventory: Optional[Dict[str, Any]] = None
        self._indicator_source_inventory: Optional[Dict[str, Any]] = None
        self._logging_source_inventory: Optional[Dict[str, Any]] = None
        self._final_publication_report: Optional[Dict[str, Any]] = None
        self._application_stop_evidence: Optional[Dict[str, Any]] = None

        # Health API server task
        self._health_server_task: Optional[asyncio.Task] = None

        # Strategy logging state tracking (to avoid duplicate logs)
        self._orb_logged_today: Dict[str, str] = {}  # symbol -> date_str
        self._last_approach_logged: Dict[str, float] = {}  # symbol -> timestamp

        # Daily statistics tracking for end-of-day summary
        self._daily_stats: Dict[str, Any] = self._initialize_daily_stats()
        self._last_summary_date: Optional[str] = None
        self._orb_notification_sent_date: Optional[str] = None  # Track ORB Discord notification
        self._entry_attempts: Dict[tuple[str, str], int] = {}

        # Market closed state tracking (to avoid log spam after cooldown completes)
        # Note: Cooldown manager has its own internal state
        self._market_closed_logged: bool = False

        # Real-time data providers (configurable)
        self.primary_provider: Optional[RealtimeDataProvider] = None
        self.secondary_provider: Optional[RealtimeDataProvider] = None
        self.active_provider: Optional[RealtimeDataProvider] = None

        # Finnhub websocket for real-time intraday data (backward compatibility)
        self.finnhub_ws: Optional[FinnhubWebSocketClient] = None
        self.bar_aggregators: Dict[str, BarAggregator] = {}  # One aggregator per symbol

        # Real-time bars storage (symbol -> DataFrame with today's bars)
        self._realtime_bars: Dict[str, pd.DataFrame] = {}

        # Latest close price per symbol (updated each trading cycle for position monitoring)
        self._latest_bar_prices: Dict[str, float] = {}
        # Symbols with a broker position at the last resting-stop sweep.
        self._broker_position_symbols: set[str] = set()
        # (symbol, session date) -> complete IBKR opening range (high, low).
        self._opening_range_levels: Dict[tuple, tuple[float, float]] = {}

        # Daily-ATR fetch attempts per (symbol, trading date), for ATR take-profits
        self._daily_atr_attempts: Dict[tuple, int] = {}
        # Polling task for REST providers
        self._polling_task: Optional[asyncio.Task] = None

        # Phase managers (warmup, cooldown)
        self.warmup_manager: Optional[WarmupPhaseManager] = None
        self.cooldown_manager: Optional[CooldownPhaseManager] = None
        self._warmup_ready = False

        # Log active ruleset at initialization
        self.logger.info(
            f"Active ruleset: {self.ruleset.name} (v{self.ruleset.version}) — "
            f"Symbols: {', '.join(self.ruleset.instruments.symbols)} | "
            f"Timeframe: {self.ruleset.instruments.timeframe}"
        )

    def _store_binding(self, path: str):
        return self.azure_runtime.bind_store(path) if self.azure_runtime is not None else None

    def _create_execution_engine(self):
        """Create the configured execution engine and shared IB broker if needed."""
        broker_config = getattr(self.config, "broker", None)
        broker_type = getattr(broker_config, "broker_type", "mock") if broker_config else "mock"
        if broker_type == "interactive_brokers":
            self._shared_ib_broker = InteractiveBrokersAPI(
                host=broker_config.ib_host,
                port=broker_config.ib_port,
                client_id=broker_config.ib_client_id,
                account_id=broker_config.ib_account_id,
                exchange=broker_config.ib_exchange,
                currency=broker_config.ib_currency,
                account_base_currency=broker_config.ib_account_base_currency,
                observed_cad_acceptance=broker_config.observed_cad_acceptance,
                broker_mode=broker_config.mode,
                capital_policy=broker_config.capital_policy,
                model_code=broker_config.ib_model_code,
                account_data_timeout_seconds=broker_config.ib_account_data_timeout_seconds,
                market_data_type=broker_config.ib_market_data_type,
                connect_timeout=broker_config.ib_connect_timeout,
                connect_max_retries=broker_config.ib_connect_max_retries,
                connect_retry_delay_seconds=broker_config.ib_connect_retry_delay_seconds,
                execution_db_path=broker_config.ib_execution_db_path,
                entry_guard=self.azure_runtime.entry_guard if self.azure_runtime is not None else None,
                execution_file_binding=self._store_binding(broker_config.ib_execution_db_path),
                execution_history_start=(
                    self.azure_runtime.execution_history_start if self.azure_runtime is not None else None
                ),
            )
            self._shared_ib_broker.ib.errorEvent += self._on_ib_connectivity_error
            if hasattr(self._shared_ib_broker.ib, "disconnectedEvent"):
                self._shared_ib_broker.ib.disconnectedEvent += self._on_ib_disconnect
            return InteractiveBrokersExecutionEngine(self._shared_ib_broker)
        return MockExchange()

    def _on_ib_connectivity_error(
        self, req_id: int, code: int, message: str, *args: Any,
    ) -> None:
        if code in {1100, 2110}:
            self._ib_upstream_error = code
            reason = f"IB upstream unavailable (code {code})"
        elif code in {1101, 1102}:
            self._ib_upstream_error = None
            reason = "Awaiting fresh account verification"
        else:
            return
        self._warmup_ready = False
        if getattr(self, "azure_runtime", None) is not None:
            self.azure_runtime.invalidate_admission(reason)
        self._dependency_failures["ib_upstream"] = reason
        set_readiness_blocker("ib_upstream", reason)

    def _on_ib_disconnect(self) -> None:
        self._warmup_ready = False
        reason = "IB execution connection lost"
        self._dependency_failures["ib_upstream"] = reason
        set_readiness_blocker("ib_upstream", reason)
        if getattr(self, "azure_runtime", None) is not None:
            self.azure_runtime.invalidate_admission(reason)

    async def _report_dependency_failure(
        self, component: str, reason: Optional[str],
    ) -> None:
        set_readiness_blocker(component, reason)
        if reason is None:
            self._dependency_failures.pop(component, None)
            self._dependency_alerted.discard(component)
            return
        first_failure = component not in self._dependency_alerted
        self._dependency_failures[component] = reason
        if first_failure:
            self._dependency_alerted.add(component)
            await self._send_operator_alert(
                "Trading dependency unavailable",
                f"{component}: {reason}. Readiness is blocked; verify broker "
                "positions and working orders. Recovery is not confirmed.",
            )

    def _entry_dependencies_available(self, symbol: str) -> bool:
        failures = {
            key: value for key, value in self._dependency_failures.items()
            if key in {"ib_upstream", "account_risk", f"market_data:{symbol}"}
        }
        if self._ib_upstream_error is not None:
            failures["ib_upstream"] = f"IB code {self._ib_upstream_error}"
        if failures:
            self.logger.warning("Entry blocked for %s: %s", symbol, failures)
            return False
        return True

    @property
    def active_symbols(self) -> List[str]:
        """Trading symbols driven by ruleset if available, else fall back to config."""
        if self.ruleset and self.ruleset.instruments.symbols:
            return list(self.ruleset.instruments.symbols)
        return list(self.config.trading.symbols)

    def _symbols_in_priority_order(self) -> List[str]:
        """Active symbols ordered by ``portfolio.symbol_priority``.

        Entries are sized one at a time against shared equity headroom, so
        when several symbols signal in the same cycle the declared priority
        decides which are funded first. Unlisted symbols keep their order.
        """
        symbols = self.active_symbols
        portfolio = getattr(self.ruleset, "portfolio", None) if self.ruleset else None
        if portfolio is None or not portfolio.symbol_priority:
            return symbols
        rank = {symbol: index for index, symbol in enumerate(portfolio.symbol_priority)}
        return sorted(symbols, key=lambda symbol: rank.get(symbol, len(rank)))

    def _dashboard_enabled(self) -> bool:
        return bool(
            self.config.dashboard.enabled
            and self.dashboard_store is not None
            and self.dashboard_outbox_store is not None
        )

    def _dashboard_account_id(self) -> str:
        return (
            self.config.dashboard.account_id
            or self.config.broker.ib_account_id
            or self._resolved_dashboard_account_id
            or "default"
        )

    def _dashboard_broker_name(self) -> str:
        broker_type = getattr(self.config.broker, "broker_type", "mock")
        return "interactive_brokers" if broker_type == "interactive_brokers" else broker_type

    async def _start_dashboard_publisher(self) -> None:
        if not self.config.dashboard.enabled or self.dashboard_outbox_store is None:
            return
        if self.config.dashboard.remote_provider != "supabase":
            self.logger.info("Dashboard remote publisher disabled for provider=%s", self.config.dashboard.remote_provider)
            return
        if not self.config.dashboard.supabase_url or not self.config.dashboard.supabase_service_key:
            self.logger.info("Dashboard Supabase publisher not started; URL/service key not configured")
            return
        destination = SupabaseRestDestination(
            url=self.config.dashboard.supabase_url,
            service_key=self.config.dashboard.supabase_service_key,
            request_timeout_seconds=10.0,
        )
        self.remote_data_publisher = RemoteDataPublisher(
            outbox_store=self.dashboard_outbox_store,
            destination=destination,
            wake_event=self.dashboard_publish_wake_event,
            batch_size=25,
            poll_interval_seconds=self.config.dashboard.publish_interval_seconds,
            published_retention_days=self.config.dashboard.local_retention_days,
            prune_batch_size=self.config.dashboard.outbox_prune_batch_size,
        )
        source_stores = [
            store
            for store in (self.dashboard_store, self.dashboard_price_store, self.trade_store)
            if store is not None
        ]
        if self.azure_runtime is not None:
            source_stores = [self.dashboard_store, self.dashboard_price_store, self.trade_store]
            unidentified = self.trade_store.unidentified_publication_rows() if self.trade_store is not None else 0
            if unidentified:
                self.logger.warning(
                    "%s durable legacy trade rows lack retained trade/account identity; "
                    "preserved locally and unverified for publication",
                    unidentified,
                )
            if self.config.operational_metrics.enabled:
                source_stores.append(self.operational_metrics_store)
                if self.operational_metrics_store is not None:
                    unidentified = self.operational_metrics_store.unidentified_publication_rows()
                    if unidentified:
                        self.logger.warning(
                            "%s durable legacy metric rows have no retained remote identity; "
                            "preserved locally and unverified for publication",
                            unidentified,
                        )
        if source_stores:
            from vibe.trading_bot.utils.datetime_utils import get_market_date

            reconciled = self.remote_data_publisher.reconcile_sources(
                source_stores,
                get_market_date(self.market_scheduler),
                strict=self.azure_runtime is not None,
            )
            if reconciled:
                self.logger.info("Reconciled %s durable dashboard publish events", reconciled)
        await self.remote_data_publisher.start()
        self.logger.info("Dashboard RemoteDataPublisher started")

    def _enqueue_dashboard_event(
        self,
        *,
        event_id: str,
        event_type: str,
        aggregate_type: str,
        aggregate_id: str,
        payload: Dict[str, Any],
        original_event_timestamp: datetime | str,
        strict: bool = False,
    ) -> bool:
        if self.dashboard_outbox_store is None:
            if strict and self._dashboard_enabled():
                raise RuntimeError("Required dashboard publication outbox is unavailable")
            return False
        try:
            enqueued = self.dashboard_outbox_store.enqueue_event(PublishOutboxEvent(
                event_id=event_id,
                event_type=event_type,
                aggregate_type=aggregate_type,
                aggregate_id=aggregate_id,
                destination=self.config.dashboard.remote_provider,
                payload=payload,
                original_event_timestamp=original_event_timestamp,
            ))
            self.dashboard_publish_wake_event.set()
            return enqueued or self.dashboard_outbox_store.is_published(event_id)
        except Exception as exc:
            self.logger.warning("Dashboard outbox enqueue failed for %s: %s", event_id, exc)
            if strict:
                raise
            return False

    def _trade_payload_from_row(self, row: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "trade_id": row.get("trade_id") or str(row.get("id")),
            "account_id": row.get("account_id"),
            "symbol": row.get("symbol"),
            "side": "long" if row.get("side") == "buy" else "short",
            "quantity": row.get("quantity"),
            "entry_price": row.get("entry_price"),
            "entry_time": row.get("entry_time"),
            "exit_price": row.get("exit_price"),
            "exit_time": row.get("exit_time"),
            "status": row.get("status"),
            "pnl": row.get("pnl"),
            "pnl_pct": row.get("pnl_pct"),
            "pnl_currency": row.get("pnl_currency"),
            "strategy": row.get("strategy"),
            "exit_reason": row.get("exit_reason"),
            "broker_order_id": row.get("broker_order_id"),
            "created_at": row.get("created_at"),
            "updated_at": row.get("updated_at"),
        }

    def _enqueue_trade_row(self, trade_id: str, original_event_timestamp: datetime | str) -> None:
        row_id = self._dashboard_trade_row_ids.get(trade_id)
        if row_id is None:
            return
        row = self.trade_store.get_trade_by_id(row_id)
        if row is None:
            return
        self._enqueue_dashboard_event(
            event_id=f"trade:{trade_id}",
            event_type="upsert",
            aggregate_type="trade",
            aggregate_id=trade_id,
            payload=self._trade_payload_from_row(row),
            original_event_timestamp=original_event_timestamp,
        )

    async def _persist_dashboard_trade_entry(
        self,
        *,
        symbol: str,
        order_id: str,
        signal_value: int,
        quantity: float,
        entry_price: float,
        entry_time: datetime,
    ) -> Optional[str]:
        if not self.config.dashboard.enabled:
            return None
        try:
            ib = self._uses_ib_executions()
            order = await self.exchange.get_order(order_id)
            if ib:
                executions = self._ib_order_executions(order_id, symbol, "buy" if signal_value == 1 else "sell")
            else:
                executions = list(getattr(order, "executions", []) or [])
            account_id = self._dashboard_account_id()
            if executions:
                projected_row = None
                for execution in sorted(
                    executions,
                    key=lambda item: (
                        _as_aware_datetime(item.get("filled_at"))
                        or datetime.min.replace(tzinfo=timezone.utc),
                        str(item.get("execution_id") or ""),
                    ),
                ):
                    if ib:
                        self._reconcile_ib_fill(execution, account_id, action="entry")
                    projected_row, _ = (
                        self.trade_store.apply_entry_execution_projection(
                            execution_id=str(execution["execution_id"]),
                            broker_order_id=order_id,
                            # Dashboard account scoping is authoritative. Mock
                            # execution IDs use an internal "mock" account tag
                            # that must not create a second logical account.
                            account_id=account_id,
                            symbol=str(execution.get("symbol") or symbol),
                            side=str(execution.get("side") or order.side),
                            quantity=float(execution["quantity"]),
                            price=float(execution["price"]),
                            entry_time=(
                                _as_aware_datetime(execution.get("filled_at"))
                                or entry_time
                            ),
                            pnl_currency=execution.get("trade_currency"),
                            strategy=self.strategy.config.name
                            if self.strategy
                            else "orb",
                            ib_execution=execution if ib else None,
                        )
                    )
                if projected_row is None:
                    return None
                trade_id = str(projected_row["trade_id"])
                row_id = int(projected_row["id"])
                self._dashboard_order_trade_ids[order_id] = trade_id
                if projected_row["status"] == "open":
                    self._dashboard_symbol_trade_ids[symbol] = trade_id
                self._dashboard_trade_row_ids[trade_id] = row_id
                self._enqueue_trade_row(trade_id, entry_time)
                await self._record_dashboard_order_event("ORDER_SENT", order_id)
                await self._record_dashboard_order_event("ORDER_FILLED", order_id)
                return trade_id

            existing = self.trade_store.get_trades(
                symbol=symbol,
                status="open",
                account_id=account_id,
                limit=1,
            )
            if existing:
                row = existing[0]
                row_id = int(row["id"])
                trade_id = row.get("trade_id")
                position = await self.exchange.get_position(symbol)
                cumulative_quantity = (
                    float(position.quantity) if position is not None else float(row["quantity"]) + quantity
                )
                weighted_entry = (
                    float(position.entry_price)
                    if position is not None
                    else (
                        float(row["entry_price"]) * float(row["quantity"])
                        + entry_price * quantity
                    ) / cumulative_quantity
                )
                self.trade_store.update_trade(
                    row_id,
                    quantity=cumulative_quantity,
                    entry_price=weighted_entry,
                    broker_order_id=order_id,
                )
                if trade_id is not None:
                    self._dashboard_order_trade_ids[order_id] = trade_id
                    self._dashboard_symbol_trade_ids[symbol] = trade_id
                    self._dashboard_trade_row_ids[trade_id] = row_id
                    self._enqueue_trade_row(trade_id, entry_time)
                return trade_id
            trade_id = f"{account_id}:{order_id}"
            trade_side = "buy" if signal_value == 1 else "sell"
            trade = Trade(
                trade_id=trade_id,
                symbol=symbol,
                side=trade_side,
                quantity=quantity,
                entry_price=entry_price,
                entry_time=entry_time,
                pnl_currency=getattr(order, "trade_currency", None),
                strategy=self.strategy.config.name if self.strategy else "orb",
            )
            row_id = self.trade_store.insert_trade(trade)
            self.trade_store.update_trade(
                row_id,
                account_id=account_id,
                broker_order_id=order_id,
                status="open",
            )
            self._dashboard_order_trade_ids[order_id] = trade_id
            self._dashboard_symbol_trade_ids[symbol] = trade_id
            self._dashboard_trade_row_ids[trade_id] = row_id
            self._enqueue_trade_row(trade_id, entry_time)
            await self._record_dashboard_order_event("ORDER_SENT", order_id)
            await self._record_dashboard_order_event("ORDER_FILLED", order_id)
            return trade_id
        except Exception as exc:
            self.logger.warning("Dashboard trade entry persistence failed for %s: %s", order_id, exc)
            return None

    async def _persist_dashboard_trade_exit(
        self,
        *,
        symbol: str,
        order_id: str,
        exit_price: float,
        exit_time: datetime,
        exit_reason: str,
        filled_quantity: Optional[float] = None,
        remaining_quantity: float = 0.0,
    ) -> None:
        if not self.config.dashboard.enabled:
            return
        try:
            executions = None
            if self._uses_ib_executions():
                executions = self._ib_order_executions(order_id, symbol)
                for execution in executions:
                    self._reconcile_ib_fill(execution, self._dashboard_account_id(), action="exit")
                filled_quantity = sum(float(item["quantity"]) for item in executions)
                exit_price = sum(
                    float(item["quantity"]) * float(item["price"]) for item in executions
                ) / filled_quantity
            trade_id = self._dashboard_symbol_trade_ids.get(symbol)
            row_id = self._dashboard_trade_row_ids.get(trade_id) if trade_id is not None else None
            row = self.trade_store.get_trade_by_id(row_id) if row_id is not None else None
            if row is None:
                open_trades = self.trade_store.get_trades(
                    symbol=symbol,
                    status="open",
                    account_id=self._dashboard_account_id(),
                    limit=1,
                )
                if not open_trades:
                    return
                row = open_trades[0]
                row_id = int(row["id"])
                trade_id = row.get("trade_id")
                if trade_id is None:
                    return
                self._dashboard_symbol_trade_ids[symbol] = trade_id
                self._dashboard_trade_row_ids[trade_id] = row_id
            if row is None:
                return
            if executions is not None and (
                row["account_id"] != self._dashboard_account_id() or row["symbol"] != symbol
                or any(item["side"] == row["side"] for item in executions)
            ):
                raise RuntimeError("IB exit conflicts with the projected trade")
            cumulative_order_quantity = (
                float(filled_quantity)
                if filled_quantity is not None
                else float(row["quantity"])
            )
            updated_row = self.trade_store.apply_exit_projection(
                trade_row_id=row_id,
                trade_id=trade_id,
                order_id=order_id,
                cumulative_quantity=cumulative_order_quantity,
                cumulative_avg_price=exit_price,
                remaining_quantity=remaining_quantity,
                exit_time=exit_time,
                exit_reason=exit_reason,
                ib_executions=executions,
            )
            if updated_row is None:
                return
            is_flat = remaining_quantity <= 0
            self._dashboard_order_trade_ids[order_id] = trade_id
            self._dashboard_exit_order_progress[order_id] = (
                cumulative_order_quantity,
                exit_price * cumulative_order_quantity,
            )
            self._enqueue_trade_row(trade_id, exit_time)
            await self._record_dashboard_order_event("ORDER_FILLED", order_id)
            if is_flat:
                await self._record_dashboard_order_event("TRADE_CLOSED", order_id)
                self._dashboard_symbol_trade_ids.pop(symbol, None)
        except Exception as exc:
            self.logger.warning("Dashboard trade exit persistence failed for %s: %s", order_id, exc)

    def _log_gap_fill_timing(self, order: Any) -> None:
        """Log fill - submission for gap-flagged entries (calibrates late placement)."""
        if not getattr(order, "gap_fill", None):
            return
        filled_at = _as_aware_datetime(getattr(order, "filled_at", None))
        submitted_at = _as_aware_datetime(getattr(order, "submitted_at", None))
        if filled_at is None or submitted_at is None:
            return
        self.logger.info(
            "[GAP FILL] %s %s entry %s filled %.3f s after submission",
            order.symbol, order.side, order.order_id,
            (filled_at - submitted_at).total_seconds(),
        )

    def _clear_pending_entry_if_complete(self, order: Any) -> None:
        """Drop an entry's pending context once it can no longer fill.

        A partially filled resting entry keeps its context: the completing fill
        activates its bracket stop through it, and a close must still find and
        cancel the working remainder.
        """
        if self.trade_executor is None:
            return
        if getattr(order, "order_role", None) == "entry" and float(order.filled_qty or 0.0) < float(
            order.quantity
        ):
            return
        self.trade_executor.clear_pending_entry(order.order_id)

    async def _sync_open_trade_after_entry_fill(self, order: Any) -> None:
        """Project later entry/retry fills onto the existing logical trade."""
        position = await self.exchange.get_position(order.symbol)
        if (
            position is None
            and getattr(order, "order_role", None) == "entry"
            and float(order.filled_qty or 0.0) > 0
            and float(order.avg_price or 0.0) > 0
        ):
            # The broker position can lag the execution; the fill itself is
            # authoritative, and dropping it would leave the position without
            # EOD handling and leak the pending-entry context.
            position = SimpleNamespace(
                quantity=float(order.filled_qty), entry_price=float(order.avg_price)
            )
        if position is None:
            return
        tracked = self.strategy.get_position(order.symbol) if self.strategy is not None else None
        pending_entry = (
            self.trade_executor.get_pending_entry(order.order_id)
            if self.trade_executor is not None
            else None
        )
        open_trades = (
            self.trade_store.get_trades(
                symbol=order.symbol,
                status="open",
                account_id=self._dashboard_account_id(),
                limit=1,
            )
            if self.config.dashboard.enabled
            else []
        )
        row = open_trades[0] if open_trades else None
        projected_side = (
            row["side"]
            if row is not None
            else tracked.get("side")
            if tracked is not None
            else pending_entry.get("side")
            if pending_entry is not None
            else None
        )
        if projected_side != order.side:
            return

        if tracked is not None:
            tracked["quantity"] = float(position.quantity)
            tracked["entry_price"] = float(position.entry_price)
        elif self.strategy is not None and pending_entry is not None:
            entry_time = order.filled_at or datetime.now(timezone.utc)
            trailing_stop = getattr(
                getattr(self.ruleset, "exit", None),
                "trailing_stop",
                None,
            )
            self.strategy.track_position(
                symbol=order.symbol,
                side=order.side,
                entry_price=float(position.entry_price),
                take_profit=pending_entry.get("take_profit"),
                stop_loss=pending_entry.get("stop_price"),
                timestamp=entry_time,
                quantity=float(position.quantity),
                trailing_stop=(
                    trailing_stop.model_dump()
                    if trailing_stop is not None
                    else None
                ),
            )
            if hasattr(self.strategy, "mark_traded_today"):
                self.strategy.mark_traded_today(order.symbol, entry_time.date())

        if not self.config.dashboard.enabled:
            if pending_entry is not None and self.trade_executor is not None:
                self._clear_pending_entry_if_complete(order)
            return
        if row is None or self._uses_ib_executions():
            # A broker position snapshot is not an execution watermark.
            await self._persist_dashboard_trade_entry(
                symbol=order.symbol,
                order_id=order.order_id,
                signal_value=1 if order.side == "buy" else -1,
                quantity=float(position.quantity),
                entry_price=float(position.entry_price),
                entry_time=order.filled_at or datetime.now(timezone.utc),
            )
            if pending_entry is not None and self.trade_executor is not None:
                self._clear_pending_entry_if_complete(order)
            return
        row_id = int(row["id"])
        trade_id = row.get("trade_id")
        self.trade_store.update_trade(
            row_id,
            quantity=float(position.quantity),
            entry_price=float(position.entry_price),
            broker_order_id=order.order_id,
        )
        if trade_id is not None:
            self._dashboard_order_trade_ids[order.order_id] = trade_id
            self._dashboard_symbol_trade_ids[order.symbol] = trade_id
            self._dashboard_trade_row_ids[trade_id] = row_id
            self._enqueue_trade_row(
                trade_id,
                order.filled_at or datetime.now(timezone.utc),
            )
        if pending_entry is not None and self.trade_executor is not None:
            self._clear_pending_entry_if_complete(order)

    async def _sync_open_trade_after_exit_fill(self, order: Any) -> None:
        """Apply asynchronous close/retry fills and close state only when flat."""
        if not order.filled_qty:
            return
        exit_reason = self._pending_exit_reasons.get(
            order.symbol,
            "broker_close_fill",
        )
        tracked = self.strategy.get_position(order.symbol) if self.strategy is not None else None
        open_trades = (
            self.trade_store.get_trades(
                symbol=order.symbol,
                status="open",
                account_id=self._dashboard_account_id(),
                limit=1,
            )
            if self.config.dashboard.enabled
            else []
        )
        tracked_side = (
            open_trades[0]["side"]
            if open_trades
            else tracked.get("side")
            if tracked is not None
            else None
        )
        if tracked_side is None or tracked_side == order.side:
            return
        logical_quantity = (
            float(open_trades[0].get("quantity") or 0.0)
            if open_trades
            else float(tracked.get("quantity") or 0.0)
            if tracked is not None
            else 0.0
        )
        order_id = str(getattr(order, "order_id", ""))
        durable_projection = (
            self.trade_store.get_exit_projection(order_id)
            if self.config.dashboard.enabled
            else None
        )
        previous_order_filled = (
            float(durable_projection["applied_quantity"])
            if durable_projection is not None
            else self._dashboard_exit_order_progress.get(order_id, (0.0, 0.0))[0]
        )
        cumulative_order_filled = float(order.filled_qty or 0.0)
        newly_filled_quantity = max(
            cumulative_order_filled - previous_order_filled,
            0.0,
        )
        remaining_quantity = max(logical_quantity - newly_filled_quantity, 0.0)
        if remaining_quantity <= 0:
            if self.strategy is not None:
                self.strategy.close_position(order.symbol)
            if self.trade_executor is not None:
                self.trade_executor.clear_pending_close(symbol=order.symbol)
        elif tracked is not None:
            tracked["quantity"] = remaining_quantity

        if not self.config.dashboard.enabled:
            self._dashboard_exit_order_progress[order_id] = (
                cumulative_order_filled,
                float(order.avg_price or order.price) * cumulative_order_filled,
            )
            if remaining_quantity <= 0:
                self._pending_exit_reasons.pop(order.symbol, None)
            return
        exit_time = order.filled_at or datetime.now(timezone.utc)
        await self._persist_dashboard_trade_exit(
            symbol=order.symbol,
            order_id=order.order_id,
            exit_price=float(order.avg_price or order.price),
            exit_time=exit_time,
            exit_reason=exit_reason,
            filled_quantity=float(order.filled_qty),
            remaining_quantity=remaining_quantity,
        )
        if remaining_quantity <= 0:
            self._pending_exit_reasons.pop(order.symbol, None)

    def _record_dashboard_fill_metrics(
        self,
        *,
        event: OrderEvent,
        execution_revision: int = 0,
        strict: bool = False,
    ) -> None:
        if self.operational_metrics_store is None:
            if strict and self.config.operational_metrics.enabled:
                raise RuntimeError("Required execution metrics store is unavailable")
            return
        try:
            if event.execution_id is None:
                return
            dimensions = {
                "account_id": event.account_id,
                "broker": event.broker,
                "symbol": event.symbol,
                "side": event.side,
                "execution_id": event.execution_id,
                "broker_order_id": event.broker_order_id,
                "permanent_order_id": event.permanent_order_id or "",
                "event_type": event.event_type,
                "status": event.raw_status or "",
                "trade_currency": event.trade_currency or "unknown",
                "commission_currency": event.commission_currency or "unknown",
                "slippage_version": str(event.slippage_version),
                "slippage_valid": str(event.slippage_valid).lower(),
            }
            samples = [
                ("actual_fill_price", event.price),
                ("fill_quantity", event.quantity),
                ("commission", event.commission),
            ]
            # Resting-stop lifecycle fills (entry, protective stop, EOD) carry
            # their role and gap-fill flag, and stop-trigger fills report
            # signed slippage in ticks against the trigger level -- the figure
            # the backtest models as 2 ticks.
            lifecycle_getter = getattr(self.exchange, "order_lifecycle", None)
            lifecycle = (
                lifecycle_getter(str(event.strategy_order_id or event.broker_order_id))
                if lifecycle_getter is not None
                else {}
            ) or {}
            if lifecycle.get("order_role"):
                dimensions["order_role"] = lifecycle["order_role"]
                gap_fill = lifecycle.get("gap_fill")
                dimensions["gap_fill"] = "unknown" if gap_fill is None else str(bool(gap_fill)).lower()
            if (
                lifecycle.get("benchmark_type") == "stop_trigger"
                or event.benchmark_type == "stop_trigger"
            ) and event.slippage_amount is not None:
                samples.append(("slippage_ticks", event.slippage_amount / 0.01))
            if event.benchmark_price not in (None, 0):
                samples.append(("expected_fill_price", event.benchmark_price))
            if event.slippage_amount is not None:
                samples.append(("slippage", event.slippage_amount))
            if event.slippage_bps is not None:
                samples.append(("slippage_bps", event.slippage_bps))
            latency_ms = event.submission_to_fill_latency_ms
            if latency_ms is None:
                latency_ms = _elapsed_ms(event.submitted_at, event.filled_at or event.occurred_at)
            if latency_ms is not None:
                samples.append(("latency_ms", latency_ms))

            for metric_name, metric_value in samples:
                aggregate_id = f"{event.execution_id}:{metric_name}"
                if metric_value is None:
                    if metric_name != "commission" or execution_revision <= 1:
                        continue
                    # Both stores require numbers. Supersede the old fee under
                    # the same ID with a pending flag, never a zero-dollar fee.
                    metric_name, metric_value = "commission_pending", 1.0
                self.operational_metrics_store.record_metric(
                    metric_type=MetricType.TRADE.value,
                    metric_name=metric_name,
                    metric_value=float(metric_value),
                    dimensions=dimensions,
                    timestamp=_iso_datetime(event.filled_at or event.occurred_at),
                    idempotency_key=aggregate_id,
                )
                self._enqueue_dashboard_event(
                    event_id=f"metric:{aggregate_id}",
                    event_type="upsert",
                    aggregate_type="metric",
                    aggregate_id=aggregate_id,
                    payload={
                        "metric_id": aggregate_id,
                        "metric_name": metric_name,
                        "metric_value": float(metric_value),
                        "dimensions": dimensions,
                        "timestamp": _iso_datetime(event.filled_at or event.occurred_at),
                    },
                    original_event_timestamp=event.filled_at or event.occurred_at,
                    strict=strict,
                )
        except Exception as exc:
            self.logger.warning("Dashboard fill metric persistence failed for %s: %s", event.execution_id, exc)
            if strict:
                raise

    def record_parity_report(self, report: Any, *, require_context: Optional[Callable[[], None]] = None) -> None:
        """Persist the daily parity report and publish its summary as metrics.

        The full report is written as JSON next to the local databases; the
        summary and per-symbol results go through the existing metrics store
        and dashboard outbox (synced to Supabase), so no new remote table is
        needed. Each metric is idempotent per session date.
        """
        from vibe.trading_bot.core.azure_session import AzureSessionRuntime

        if require_context is not None:
            require_context()
        strict = isinstance(self.azure_runtime, AzureSessionRuntime)
        session = report.session_date.isoformat()
        try:
            directory = Path(self.config.database_path).parent / "parity_reports"
            directory.mkdir(parents=True, exist_ok=True)
            import json

            if require_context is not None:
                require_context()
            (directory / f"{session}.json").write_text(
                json.dumps(report.to_dict(), indent=2, default=str), encoding="utf-8"
            )
            if require_context is not None:
                require_context()
        except Exception as exc:
            self.logger.error("Failed to write parity report file: %s", exc, exc_info=True)
            if strict:
                raise

        timestamp = datetime.now(timezone.utc).isoformat()
        samples: List[tuple[str, float, Dict[str, Any]]] = [
            ("parity_matched", float(report.matched), {}),
            ("parity_mismatched", float(len(report.mismatched)), {}),
            ("parity_gap_fills", float(report.gap_fills), {}),
            ("parity_late_placements", float(report.late_placements), {}),
            ("parity_entry_fills", float(len(report.fills)), {}),
            ("parity_normal_fills", float(len(report.entry_slippage_ticks)), {}),
            ("parity_errors", float(len(report.errors)), {}),
        ]
        if report.mean_slippage_ticks is not None:
            samples.append(("parity_entry_slippage_ticks_mean", float(report.mean_slippage_ticks), {}))
            samples.append(("parity_entry_slippage_ticks_median", float(report.median_slippage_ticks), {}))
        if report.mean_gap_slippage_ticks is not None:
            samples.append(
                ("parity_gap_slippage_ticks_mean", float(report.mean_gap_slippage_ticks), {})
            )
        # Errored symbols are not in report.symbols; untraded ones say nothing.
        for item in report.traded:
            samples.append((
                "parity_symbol_matched",
                1.0 if item.matched else 0.0,
                {"symbol": item.symbol, "mismatches": ",".join(item.mismatches) or "none"},
            ))
        for metric_name, value, extra in samples:
            dimensions = {"report": "daily_parity", "session_date": session, **extra}
            aggregate_id = f"parity:{session}:{metric_name}:{extra.get('symbol', 'all')}"
            try:
                if require_context is not None:
                    require_context()
                if self.operational_metrics_store is not None:
                    self.operational_metrics_store.record_metric(
                        metric_type=MetricType.TRADE.value,
                        metric_name=metric_name,
                        metric_value=value,
                        dimensions=dimensions,
                        timestamp=timestamp,
                        idempotency_key=aggregate_id,
                    )
                if require_context is not None:
                    require_context()
                self._enqueue_dashboard_event(
                    event_id=f"metric:{aggregate_id}",
                    event_type="upsert",
                    aggregate_type="metric",
                    aggregate_id=aggregate_id,
                    payload={
                        "metric_id": aggregate_id,
                        "metric_name": metric_name,
                        "metric_value": value,
                        "dimensions": dimensions,
                        "timestamp": timestamp,
                    },
                    original_event_timestamp=timestamp,
                    strict=strict,
                )
                if require_context is not None:
                    require_context()
            except Exception as exc:
                self.logger.warning("Parity metric %s not recorded: %s", metric_name, exc)
                if strict:
                    raise

    def _uses_ib_executions(self) -> bool:
        return self._dashboard_broker_name() == "interactive_brokers" or isinstance(
            self.exchange, InteractiveBrokersExecutionEngine
        )

    def _durable_execution_is_in_scope(
        self, execution: Dict[str, Any], *, strict: bool = False,
        legacy_account: Optional[str] = None,
    ) -> bool:
        require_owner = strict or self._uses_ib_executions()
        configured_account = self._execution_account_id()
        if not require_owner:
            configured_account = configured_account or legacy_account
        execution_account = str(execution.get("account_id") or "").strip()
        if require_owner and not configured_account:
            raise RuntimeError("Execution projection requires a verified broker account identity")
        if require_owner and not execution_account:
            raise RuntimeError("Durable execution is missing the required broker account identity")
        if configured_account and execution_account and execution_account != configured_account:
            self.logger.warning(
                "Skipping known foreign-account execution projection %s",
                execution.get("execution_id"),
            )
            return False
        if require_owner:
            order_account = str((execution.get("order_metadata") or {}).get("account_id") or "").strip()
            if order_account and order_account != execution_account:
                raise RuntimeError("Durable execution conflicts with the order account")
        return True

    def _execution_account_id(self) -> Optional[str]:
        configured = str(self.config.broker.ib_account_id or "").strip()
        if not self._uses_ib_executions():
            return configured or None
        broker = getattr(self.exchange, "broker", None)
        if configured:
            if configured == "All" or getattr(broker, "account_id", None) not in (None, "", configured):
                raise RuntimeError("Invalid or conflicting configured IB account")
            return configured
        if self.azure_runtime is not None:
            return None
        # Outside Azure an omitted account is supported only for a single IB account.
        managed_accounts = getattr(getattr(broker, "ib", None), "managedAccounts", None)
        if not callable(managed_accounts):
            return None
        accounts = {account.strip() for account in managed_accounts() if account and account.strip()}
        if len(accounts) != 1 or "All" in accounts:
            raise RuntimeError("Implicit IB execution projection requires a single managed account")
        account = accounts.pop()
        if getattr(broker, "account_id", None) not in (None, "", account):
            raise RuntimeError("Broker IB account does not match the single managed account")
        return account

    def _ib_order_executions(
        self, order_id: str, symbol: str, side: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Never substitute an order snapshot or dashboard label for owned IB fills."""
        fills = self._ib_order_journal(order_id)
        if not fills or not all(
            self._durable_execution_is_in_scope(item)
            and item["symbol"] == symbol and (side is None or item["side"] == side)
            for item in fills
        ):
            raise RuntimeError(f"IB order {order_id} requires matching durable executions")
        self._resolved_dashboard_account_id = str(fills[0]["account_id"]).strip()
        return fills

    def _ib_order_journal(self, order_id: str) -> List[Dict[str, Any]]:
        journal = getattr(self.exchange, "list_durable_executions", None)
        if journal is None:
            raise RuntimeError("IB fill notification requires the durable execution journal")
        return [item for item in dedupe_corrections(journal()) if execution_order_identity(item) == order_id]

    def _reconcile_ib_fill(
        self, execution: Dict[str, Any], account_id: str, *,
        action: Optional[str] = None, trade_row_id: Optional[int] = None,
    ) -> None:
        row = self.trade_store.reconcile_ib_execution(
            execution, account_id, action=action, trade_row_id=trade_row_id,
        )
        if row is None:
            return
        symbol = row["symbol"]
        if row["status"] == "open" and self._dashboard_symbol_trade_ids.get(symbol) == row["trade_id"]:
            tracked = self.strategy.get_position(symbol) if self.strategy is not None else None
            if tracked is not None:
                tracked["entry_price"] = row["entry_price"]
            if self.trade_executor is not None and symbol in self.trade_executor._open_trades:
                self.trade_executor._open_trades[symbol].avg_price = row["entry_price"]
        if self._dashboard_enabled():
            self._dashboard_trade_row_ids[row["trade_id"]] = row["id"]
            self._enqueue_trade_row(row["trade_id"], row["exit_time"] or row["entry_time"])

    def _ingest_durable_ib_execution(
        self, execution: Dict[str, Any], *, strict: bool = False,
    ) -> None:
        """Project one durable IB execution or commission correction idempotently."""
        ib = self._uses_ib_executions()
        if self.dashboard_store is None and self.operational_metrics_store is None:
            if strict:
                raise RuntimeError("Required durable execution projection stores are unavailable")
            if not ib:
                return
        if ib:
            execution = canonical_execution(execution)
        execution_id = str(execution.get("execution_id") or "unknown_execution")
        try:
            if not self._durable_execution_is_in_scope(execution, strict=strict):
                return
            if execution.get("account_id"):
                self._resolved_dashboard_account_id = str(execution["account_id"]).strip()
            metadata = execution.get("order_metadata") or {}
            benchmark_price = metadata.get("benchmark_price")
            benchmark_version = int(metadata.get("benchmark_version") or 1)
            benchmark_valid = (
                benchmark_version == 2 and benchmark_price not in (None, 0)
            )
            execution_price = float(execution["price"])
            slippage_amount = None
            slippage_bps = None
            if benchmark_valid:
                benchmark = float(benchmark_price)
                slippage_amount = (
                    execution_price - benchmark
                    if execution["side"] == "buy"
                    else benchmark - execution_price
                )
                slippage_bps = (slippage_amount / benchmark) * 10000.0
            filled_at = execution["filled_at"]
            submitted_at = metadata.get("submitted_at")
            decision_at = metadata.get("decision_at")
            event_id = f"EXECUTION:{execution['execution_id']}"
            existing_event = self.dashboard_store.get_row(
                "order_events", "event_id", event_id
            ) if self.dashboard_store is not None else None
            account_id = (
                self._dashboard_account_id() if self._dashboard_enabled()
                else str(execution.get("account_id") or self.config.broker.ib_account_id or "unknown").strip()
            )
            if ib:
                if existing_event and existing_event["account_id"] != account_id:
                    raise RuntimeError("Existing order event has conflicting reporting identity")
                self._reconcile_ib_fill(execution, account_id)
            event = OrderEvent(
                event_id=event_id,
                execution_id=str(execution["execution_id"]),
                account_id=account_id,
                broker="interactive_brokers",
                broker_order_id=str(execution["broker_order_id"]),
                strategy_order_id=execution_order_identity(execution),
                permanent_order_id=execution.get("permanent_order_id"),
                event_type="ORDER_FILLED",
                symbol=execution["symbol"],
                side=execution["side"],
                quantity=float(execution["quantity"]),
                trade_id=(
                    self._dashboard_order_trade_ids.get(execution_order_identity(execution))
                    or (existing_event or {}).get("trade_id")
                ),
                price=execution_price,
                expected_price=benchmark_price,
                benchmark_type=metadata.get("benchmark_type"),
                benchmark_price=benchmark_price,
                quote_bid=metadata.get("quote_bid"),
                quote_ask=metadata.get("quote_ask"),
                quote_midpoint=metadata.get("quote_midpoint"),
                stop_price=metadata.get("stop_price"),
                limit_price=metadata.get("limit_price"),
                trade_currency=execution.get("trade_currency"),
                commission=execution.get("commission"),
                commission_currency=execution.get("commission_currency"),
                decision_at=decision_at,
                submitted_at=submitted_at,
                filled_at=filled_at,
                decision_to_submission_latency_ms=_elapsed_ms(decision_at, submitted_at),
                submission_to_fill_latency_ms=_elapsed_ms(submitted_at, filled_at),
                latency_ms=_elapsed_ms(submitted_at, filled_at),
                slippage_amount=slippage_amount,
                slippage_bps=slippage_bps,
                slippage_version=benchmark_version,
                slippage_valid=benchmark_valid,
                occurred_at=filled_at,
                raw_status="Filled",
            )
            if self._dashboard_enabled():
                self._persist_and_publish_order_event(event, strict=True)
            self._record_dashboard_fill_metrics(
                event=event, execution_revision=int(execution.get("execution_revision") or 0), strict=True,
            )
            self._execution_projection_failures.discard(execution_id)
        except Exception as exc:
            self._execution_projection_failures.add(execution_id)
            self.logger.exception(
                "Durable IB execution projection failed for %s: %s",
                execution.get("execution_id"),
                exc,
            )
            if strict:
                raise

    def _recover_durable_execution_projections(self, *, strict: bool = False) -> None:
        """Repair execution projections and metrics across crash boundaries."""
        list_executions = getattr(self.exchange, "list_durable_executions", None)
        if strict and list_executions is None:
            raise RuntimeError("Required durable broker execution journal is unavailable")
        if list_executions is not None:
            journal = list_executions()
            if self._uses_ib_executions():
                journal = dedupe_corrections(journal)
            for execution in journal:
                self._ingest_durable_ib_execution(execution, strict=strict)
        # A reporting label on an old order event cannot prove IB ownership.
        # The verified journal pass above already repairs IB metrics.
        if self.dashboard_store is not None and not self._uses_ib_executions():
            for event in self.dashboard_store.iter_execution_order_events():
                self._record_dashboard_fill_metrics(event=event, strict=strict)

    async def _recover_durable_lifecycle_projections(self) -> None:
        """Replay durable executions into trades and live strategy state."""
        list_executions = getattr(self.exchange, "list_durable_executions", None)
        if (
            list_executions is None
            or self.trade_executor is None
            or self.strategy is None
        ):
            return

        ib = self._uses_ib_executions()
        journal = list_executions()
        legacy_account = None if ib else self._execution_account_id() or self._dashboard_account_id()
        if ib:
            journal = dedupe_corrections(journal)
        executions = sorted(
            (item for item in journal if self._durable_execution_is_in_scope(item, legacy_account=legacy_account)),
            key=lambda item: (
                (
                    _as_aware_datetime(item.get("filled_at"))
                    or datetime.min.replace(tzinfo=timezone.utc)
                ).astimezone(timezone.utc),
                str(item.get("execution_id") or ""),
            ),
        )
        positions: Dict[tuple[str, str], Dict[str, Any]] = {}
        close_progress: Dict[str, tuple[float, float]] = {}
        for execution in executions:
            execution_id = str(execution["execution_id"])
            order_id = execution_order_identity(execution)
            broker_account_id = str(execution.get("account_id") or "").strip() or legacy_account
            if ib:
                self._resolved_dashboard_account_id = broker_account_id
            account_id = self._dashboard_account_id() if self._dashboard_enabled() else broker_account_id
            symbol = str(execution["symbol"])
            side = str(execution["side"])
            quantity = abs(float(execution["quantity"]))
            price = float(execution["price"])
            filled_at = _as_aware_datetime(execution.get("filled_at"))
            if filled_at is None:
                raise RuntimeError(
                    f"Durable execution {execution_id} is missing filled_at"
                )
            metadata = execution.get("order_metadata") or {}
            key = (broker_account_id, symbol)
            state = positions.setdefault(
                key,
                {
                    "signed_quantity": 0.0,
                    "avg_price": 0.0,
                    "entry_metadata": {},
                    "last_order_id": order_id,
                    "opened_at": filled_at,
                },
            )
            signed_fill = quantity if side == "buy" else -quantity
            previous_signed = float(state["signed_quantity"])
            is_entry = (
                previous_signed == 0
                or (previous_signed > 0 and signed_fill > 0)
                or (previous_signed < 0 and signed_fill < 0)
            )

            if ib:
                self._reconcile_ib_fill(
                    execution, account_id, action="entry" if is_entry else "exit",
                    trade_row_id=state["trade_row_id"] if previous_signed else None,
                )
            if is_entry:
                row, _ = self.trade_store.apply_entry_execution_projection(
                    execution_id=execution_id,
                    broker_order_id=order_id,
                    account_id=account_id,
                    symbol=symbol,
                    side=side,
                    quantity=quantity,
                    price=price,
                    entry_time=filled_at,
                    pnl_currency=execution.get("trade_currency"),
                    strategy=metadata.get("strategy_name")
                    or self.strategy.config.name,
                    ib_execution=execution if ib else None,
                )
                if row.get("account_id") != account_id:
                    raise RuntimeError("Existing trade projection has conflicting reporting identity")
                previous_quantity = abs(previous_signed)
                total_quantity = previous_quantity + quantity
                state["avg_price"] = (
                    float(state["avg_price"]) * previous_quantity
                    + price * quantity
                ) / total_quantity
                state["entry_metadata"] = {
                    **state["entry_metadata"],
                    **metadata,
                }
                if previous_quantity == 0:
                    state["opened_at"] = filled_at
                trade_id = str(row["trade_id"])
                state["trade_id"] = trade_id
                state["trade_row_id"] = int(row["id"])
                self._dashboard_symbol_trade_ids[symbol] = trade_id
                self._dashboard_order_trade_ids[order_id] = trade_id
                self._dashboard_trade_row_ids[trade_id] = int(row["id"])
            else:
                # The original entry owns this exit even after the trade
                # closed and a newer position opened in the same symbol.
                trade_id = state["trade_id"]
                cumulative_quantity, cumulative_notional = close_progress.get(order_id, (0.0, 0.0))
                cumulative_quantity += quantity
                cumulative_notional += quantity * price
                close_progress[order_id] = (cumulative_quantity, cumulative_notional)
                if not self.trade_store.has_execution_lifecycle_projection(execution_id):
                    self.trade_store.apply_exit_projection(
                        trade_row_id=state["trade_row_id"],
                        trade_id=trade_id,
                        order_id=order_id,
                        cumulative_quantity=cumulative_quantity,
                        cumulative_avg_price=cumulative_notional / cumulative_quantity,
                        remaining_quantity=abs(previous_signed + signed_fill),
                        exit_time=filled_at,
                        exit_reason=metadata.get("exit_reason") or "recovered_broker_close",
                        ib_executions=[execution] if ib else None,
                    )
                    if not ib:
                        self.trade_store.mark_execution_lifecycle_projection(
                            execution_id=execution_id,
                            action="exit",
                            trade_id=trade_id,
                            trade_row_id=state["trade_row_id"],
                        )
                self._dashboard_order_trade_ids[order_id] = trade_id

            new_signed = previous_signed + signed_fill
            if previous_signed and new_signed and (
                (previous_signed > 0) != (new_signed > 0)
            ):
                # Strategy orders are not allowed to reverse through zero.
                self.logger.error(
                    "Ignoring unsupported recovered position reversal for %s",
                    symbol,
                )
                new_signed = 0.0
            state["signed_quantity"] = new_signed
            state["last_order_id"] = order_id

        for (_, symbol), state in positions.items():
            signed_quantity = float(state["signed_quantity"])
            if abs(signed_quantity) <= 1e-9:
                self._dashboard_symbol_trade_ids.pop(symbol, None)
                if self.trade_executor._open_trades.pop(symbol, None) is not None:
                    self.trade_executor.risk_manager.close_position()
                    self.strategy.close_position(symbol)
                continue
            quantity = abs(signed_quantity)
            side = "buy" if signed_quantity > 0 else "sell"
            metadata = state["entry_metadata"]
            stop_price = metadata.get("strategy_stop_price")
            if stop_price is None:
                stop_price = metadata.get("stop_price")
            if stop_price is None:
                # Unknown historical risk levels must not create an immediate
                # price-triggered exit; EOD management remains active.
                stop_price = 0.0 if side == "buy" else float("inf")
            self.strategy.track_position(
                symbol=symbol,
                side=side,
                entry_price=float(state["avg_price"]),
                take_profit=metadata.get("take_profit"),
                stop_loss=float(stop_price),
                timestamp=state["opened_at"],
                quantity=quantity,
            )
            if hasattr(self.strategy, "mark_traded_today"):
                self.strategy.mark_traded_today(
                    symbol,
                    state["opened_at"].date(),
                )
            if symbol not in self.trade_executor._open_trades:
                self.trade_executor.risk_manager.register_position()
            self.trade_executor._open_trades[symbol] = ExecutionResult(
                success=True,
                order_id=str(state["last_order_id"]),
                reason="Recovered from durable broker executions",
                position_size=quantity,
                avg_price=float(state["avg_price"]),
                remaining_position_size=quantity,
            )

    def _persist_dashboard_price_bar(self, symbol: str, bar_dict: dict) -> None:
        if not self.config.dashboard.enabled or self.dashboard_price_store is None:
            return
        try:
            bar_start = bar_dict.get("timestamp")
            if bar_start is None:
                return
            provider = self.active_provider.provider_name if self.active_provider else "unknown"
            ingestion_time = datetime.now(timezone.utc)
            price_bar = PriceBar(
                symbol=symbol,
                timeframe=self._bar_interval,
                bar_start=bar_start,
                open=float(bar_dict["open"]),
                high=float(bar_dict["high"]),
                low=float(bar_dict["low"]),
                close=float(bar_dict["close"]),
                volume=float(bar_dict.get("volume", 0.0)),
                provider=provider,
                ingestion_time=ingestion_time,
                is_complete=True,
            )
            self.dashboard_price_store.upsert_bar(price_bar)
            bar_start_text = bar_start.isoformat() if isinstance(bar_start, datetime) else str(bar_start)
            aggregate_id = f"{symbol}|{self._bar_interval}|{bar_start_text}"
            self._enqueue_dashboard_event(
                event_id=f"price_bar:{aggregate_id}",
                event_type="upsert",
                aggregate_type="price_bar",
                aggregate_id=aggregate_id,
                payload={
                    "symbol": symbol,
                    "timeframe": self._bar_interval,
                    "bar_start": bar_start_text,
                    "open": price_bar.open,
                    "high": price_bar.high,
                    "low": price_bar.low,
                    "close": price_bar.close,
                    "volume": price_bar.volume,
                    "provider": provider,
                    "ingestion_time": ingestion_time.isoformat(),
                    "is_complete": True,
                },
                original_event_timestamp=bar_start,
                strict=self.azure_runtime is not None,
            )
        except Exception as exc:
            self.logger.warning("Dashboard price bar persistence failed for %s: %s", symbol, exc)
            if self.azure_runtime is not None:
                raise

    async def _persist_dashboard_account_and_positions(
        self,
        reason: str = "poll",
        account: Any = None,
    ) -> None:
        """Persist and publish one account/position snapshot.

        ``account`` lets a caller publish the exact broker state it acted on,
        e.g. the session-start equity snapshot (``reason="session_start_equity"``).
        """
        if not self._dashboard_enabled():
            return
        account_id = self._dashboard_account_id()
        broker_name = self._dashboard_broker_name()
        try:
            if account is None:
                account = await self.exchange.get_account()
            if getattr(account, "account_id", None):
                self._resolved_dashboard_account_id = account.account_id
            account_id = self._dashboard_account_id()
            from vibe.trading_bot.utils.datetime_utils import ensure_timezone_aware

            observed_at = ensure_timezone_aware(account.timestamp, self.market_scheduler.timezone)
            base_currency = account.base_currency
            account_record = AccountRecord(
                account_id=account_id,
                broker=broker_name,
                display_name=account_id,
                currency=base_currency,
                mode=getattr(self.config.broker, "mode", "paper"),
            )
            position_records = []
            for symbol in self.active_symbols:
                position_snapshot_getter = getattr(
                    self.exchange,
                    "get_position_snapshot",
                    None,
                )
                broker_position = (
                    await position_snapshot_getter(symbol)
                    if position_snapshot_getter is not None
                    else None
                )
                position = (
                    None
                    if position_snapshot_getter is not None
                    else await self.exchange.get_position(symbol)
                )
                position_source = broker_position or position
                if position is None:
                    if broker_position is None:
                        quantity = 0.0
                        side = "flat"
                        avg_cost = None
                        market_price = None
                        unrealized_pnl = None
                    else:
                        quantity = abs(float(broker_position.quantity))
                        side = "long" if broker_position.quantity > 0 else "short"
                        avg_cost = broker_position.avg_cost
                        market_price = broker_position.market_price
                        unrealized_pnl = broker_position.unrealized_pnl
                else:
                    quantity = position.quantity
                    side = position.side if position.quantity != 0 else "flat"
                    avg_cost = position.entry_price
                    market_price = position.current_price
                    unrealized_pnl = position.unrealized_pnl
                instrument_currency = (
                    getattr(position_source, "instrument_currency", None)
                    if position_source is not None
                    else None
                )
                unrealized_pnl_currency = (
                    getattr(position_source, "unrealized_pnl_currency", None)
                    if position_source is not None
                    else None
                )
                position_record = PositionSnapshot(
                    position_id=f"{account_id}:{symbol}",
                    account_id=account_id,
                    symbol=symbol,
                    quantity=quantity,
                    side=side,
                    avg_cost=avg_cost,
                    market_price=market_price,
                    unrealized_pnl=unrealized_pnl,
                    updated_at=observed_at,
                    instrument_currency=instrument_currency,
                    unrealized_pnl_currency=unrealized_pnl_currency,
                )
                position_payload = {
                    "position_id": position_record.position_id,
                    "account_id": account_id,
                    "symbol": symbol,
                    "quantity": quantity,
                    "side": side,
                    "avg_cost": avg_cost,
                    "market_price": market_price,
                    "unrealized_pnl": unrealized_pnl,
                    "instrument_currency": position_record.instrument_currency,
                    "unrealized_pnl_currency": position_record.unrealized_pnl_currency,
                    "updated_at": observed_at.isoformat(),
                    "reason": reason,
                }
                position_records.append((position_record, position_payload))
            closed_trades = self.trade_store.get_trades(
                status="closed",
                account_id=account_id,
                limit=10000,
            )
            partially_closed_trades = [
                trade
                for trade in self.trade_store.get_trades(
                    status="open",
                    account_id=account_id,
                    limit=10000,
                )
                if float(trade.get("closed_quantity") or 0.0) > 0
                and trade.get("pnl") is not None
            ]
            realized_trades = [*closed_trades, *partially_closed_trades]
            pnl_currencies = {
                trade.get("pnl_currency")
                for trade in realized_trades
                if trade.get("pnl") is not None and trade.get("pnl_currency")
            }
            all_realized_currencies_known = all(
                trade.get("pnl_currency")
                for trade in realized_trades
                if trade.get("pnl") is not None
            )
            local_realized_pnl = (
                sum(
                    float(trade["pnl"])
                    for trade in realized_trades
                    if trade.get("pnl") is not None
                )
                if len(pnl_currencies) == 1 and all_realized_currencies_known
                else None
            )
            local_realized_pnl_currency = (
                next(iter(pnl_currencies))
                if len(pnl_currencies) == 1 and all_realized_currencies_known
                else None
            )
            snapshot = EquitySnapshot(
                snapshot_id=f"{account_id}:{observed_at.isoformat()}",
                account_id=account_id,
                timestamp=observed_at,
                net_liquidation=account.broker_equity if account.broker_equity is not None else account.equity,
                cash=account.broker_cash if account.broker_cash is not None else account.cash,
                buying_power=(
                    account.broker_buying_power
                    if account.broker_buying_power is not None
                    else account.buying_power
                ),
                realized_pnl=account.realized_pnl,
                unrealized_pnl=account.unrealized_pnl,
                base_currency=account.base_currency,
                net_liquidation_currency=account.equity_currency,
                cash_currency=account.cash_currency,
                buying_power_currency=account.buying_power_currency,
                realized_pnl_currency=account.realized_pnl_currency,
                unrealized_pnl_currency=account.unrealized_pnl_currency,
                pnl_provenance=(
                    "broker"
                    if account.realized_pnl is not None
                    or account.unrealized_pnl is not None
                    else None
                ),
                realized_pnl_provenance=(
                    "broker" if account.realized_pnl is not None else None
                ),
                unrealized_pnl_provenance=(
                    "broker" if account.unrealized_pnl is not None else None
                ),
                pnl_version=2,
                local_realized_pnl=local_realized_pnl,
                local_realized_pnl_currency=local_realized_pnl_currency,
                event_type=reason,
                source=broker_name,
            )
            self.dashboard_store.upsert_account(account_record)
            self.dashboard_store.upsert_equity_snapshot(snapshot)
            self._enqueue_dashboard_event(
                event_id=f"account:{account_id}",
                event_type="upsert",
                aggregate_type="account",
                aggregate_id=account_id,
                payload=account_record.__dict__,
                original_event_timestamp=observed_at,
            )
            self._enqueue_dashboard_event(
                event_id=f"equity_snapshot:{snapshot.snapshot_id}",
                event_type="upsert",
                aggregate_type="equity_snapshot",
                aggregate_id=snapshot.snapshot_id,
                payload={
                    "snapshot_id": snapshot.snapshot_id,
                    "account_id": account_id,
                    "timestamp": observed_at.isoformat(),
                    "net_liquidation": snapshot.net_liquidation,
                    "cash": snapshot.cash,
                    "buying_power": snapshot.buying_power,
                    "realized_pnl": account.realized_pnl,
                    "unrealized_pnl": account.unrealized_pnl,
                    "base_currency": snapshot.base_currency,
                    "net_liquidation_currency": snapshot.net_liquidation_currency,
                    "cash_currency": snapshot.cash_currency,
                    "buying_power_currency": snapshot.buying_power_currency,
                    "realized_pnl_currency": snapshot.realized_pnl_currency,
                    "unrealized_pnl_currency": snapshot.unrealized_pnl_currency,
                    "pnl_provenance": snapshot.pnl_provenance,
                    "realized_pnl_provenance": snapshot.realized_pnl_provenance,
                    "unrealized_pnl_provenance": snapshot.unrealized_pnl_provenance,
                    "pnl_version": snapshot.pnl_version,
                    "local_realized_pnl": snapshot.local_realized_pnl,
                    "local_realized_pnl_currency": snapshot.local_realized_pnl_currency,
                    "granularity": snapshot.granularity,
                    "period_start": None,
                    "event_type": reason,
                    "source": broker_name,
                },
                original_event_timestamp=observed_at,
            )

            for position_record, position_payload in position_records:
                first_observation = (
                    position_record.position_id
                    not in self._positions_published_this_process
                )
                changed = self.dashboard_store.upsert_position_if_changed(
                    position_record,
                    market_price_threshold=self.config.dashboard.position_market_price_threshold,
                    unrealized_pnl_threshold=self.config.dashboard.position_unrealized_pnl_threshold,
                )
                needs_publication = self.dashboard_store.position_needs_publication(
                    position_record.position_id
                )
                if not changed and not needs_publication and not first_observation:
                    continue
                enqueued = self._enqueue_dashboard_event(
                    event_id=(
                        f"position-startup:{self._position_publication_process_id}:"
                        f"{position_record.position_id}"
                        if first_observation and not needs_publication
                        else f"position:{position_record.position_id}"
                    ),
                    event_type="upsert",
                    aggregate_type="position",
                    aggregate_id=position_record.position_id,
                    payload=position_payload,
                    original_event_timestamp=observed_at,
                )
                if enqueued:
                    self.dashboard_store.mark_position_enqueued(position_record.position_id)
                    self._positions_published_this_process.add(position_record.position_id)
        except Exception as exc:
            self.logger.warning("Dashboard account/position persistence failed: %s", exc)

    async def _record_dashboard_order_event(self, event_type: str, order_id: str) -> None:
        if not self._dashboard_enabled():
            return
        try:
            if event_type == "ORDER_FILLED" and self._uses_ib_executions():
                # Raw order callbacks may still include both sides of a correction.
                executions = self._ib_order_journal(order_id)
                if not executions:
                    raise RuntimeError(f"IB fill notification has no durable executions for order {order_id}")
                for execution in executions:
                    self._ingest_durable_ib_execution(execution, strict=True)
                return
            order = await self.exchange.get_order(order_id)
            if order is None:
                return
            from vibe.trading_bot.utils.datetime_utils import get_market_now
            occurred_at = get_market_now(self.market_scheduler)
            account_id = self._dashboard_account_id()
            fill_price = order.avg_price if order.avg_price > 0 else None
            if event_type == "ORDER_SENT":
                event_id = f"{event_type}:{order_id}"
                existing_sent_event = self.dashboard_store.get_row("order_events", "event_id", event_id)
                if existing_sent_event is not None:
                    occurred_at = datetime.fromisoformat(existing_sent_event["occurred_at"])
                self._dashboard_order_sent_at[order_id] = occurred_at
            trade_id = self._dashboard_order_trade_ids.get(order_id)
            if event_type == "ORDER_FILLED":
                executions = list(getattr(order, "executions", []) or [])
                if not executions:
                    execution_id = getattr(order, "execution_id", None)
                    executions = [{
                        "execution_id": execution_id or f"{self._dashboard_broker_name()}:{order_id}:aggregate",
                        "broker_order_id": order_id,
                        "permanent_order_id": getattr(order, "permanent_order_id", None),
                        "account_id": getattr(order, "account_id", None),
                        "symbol": order.symbol,
                        "side": order.side,
                        "quantity": order.filled_qty,
                        "price": fill_price,
                        "filled_at": getattr(order, "filled_at", None) or occurred_at,
                        "trade_currency": getattr(order, "trade_currency", None),
                        "commission": order.commission,
                        "commission_currency": getattr(order, "commission_currency", None),
                    }]
                for execution in executions:
                    execution_id = str(execution["execution_id"])
                    execution_price = float(execution["price"])
                    benchmark_price = getattr(order, "benchmark_price", None)
                    slippage_amount = None
                    slippage_bps = None
                    benchmark_valid = bool(
                        getattr(order, "benchmark_valid", False)
                        and benchmark_price not in (None, 0)
                    )
                    if benchmark_valid:
                        if order.side == "buy":
                            slippage_amount = execution_price - benchmark_price
                        else:
                            slippage_amount = benchmark_price - execution_price
                        slippage_bps = (slippage_amount / benchmark_price) * 10000.0
                    fill_at = execution.get("filled_at") or getattr(order, "filled_at", None) or occurred_at
                    submitted_at = getattr(order, "submitted_at", None)
                    decision_at = getattr(order, "decision_at", None)
                    order_event = OrderEvent(
                        event_id=f"EXECUTION:{execution_id}",
                        execution_id=execution_id,
                        account_id=execution.get("account_id") or account_id,
                        broker=self._dashboard_broker_name(),
                        broker_order_id=str(execution.get("broker_order_id") or order.broker_order_id or order_id),
                        strategy_order_id=order_id,
                        permanent_order_id=execution.get("permanent_order_id"),
                        event_type=event_type,
                        symbol=execution.get("symbol") or order.symbol,
                        side=execution.get("side") or order.side,
                        quantity=float(execution.get("quantity") or 0.0),
                        trade_id=trade_id,
                        price=execution_price,
                        expected_price=benchmark_price,
                        benchmark_type=getattr(order, "benchmark_type", None),
                        benchmark_price=benchmark_price,
                        quote_bid=getattr(order, "quote_bid", None),
                        quote_ask=getattr(order, "quote_ask", None),
                        quote_midpoint=getattr(order, "quote_midpoint", None),
                        stop_price=getattr(order, "stop_price", None),
                        limit_price=getattr(order, "limit_price", None),
                        trade_currency=execution.get("trade_currency") or getattr(order, "trade_currency", None),
                        commission=(
                            float(execution["commission"])
                            if execution.get("commission") is not None
                            else None
                        ),
                        commission_currency=execution.get("commission_currency"),
                        decision_at=decision_at,
                        submitted_at=submitted_at,
                        filled_at=fill_at,
                        decision_to_submission_latency_ms=_elapsed_ms(decision_at, submitted_at),
                        submission_to_fill_latency_ms=_elapsed_ms(submitted_at, fill_at),
                        latency_ms=_elapsed_ms(submitted_at, fill_at),
                        slippage_amount=slippage_amount,
                        slippage_bps=slippage_bps,
                        slippage_version=int(getattr(order, "benchmark_version", 2)),
                        slippage_valid=benchmark_valid,
                        occurred_at=fill_at,
                        raw_status=getattr(order.status, "name", str(order.status)),
                    )
                    self._persist_and_publish_order_event(order_event)
                    self._record_dashboard_fill_metrics(
                        event=order_event, execution_revision=int(execution.get("execution_revision") or 0),
                    )
                return

            order_event = OrderEvent(
                event_id=f"{event_type}:{order_id}",
                account_id=account_id,
                broker=self._dashboard_broker_name(),
                broker_order_id=order.broker_order_id or order_id,
                strategy_order_id=order_id,
                event_type=event_type,
                symbol=order.symbol,
                side=order.side,
                quantity=order.filled_qty if event_type == "TRADE_CLOSED" and order.filled_qty > 0 else order.quantity,
                trade_id=trade_id,
                price=fill_price if event_type == "TRADE_CLOSED" else order.price,
                trade_currency=getattr(order, "trade_currency", None),
                expected_price=None,
                slippage_version=2,
                slippage_valid=False,
                occurred_at=occurred_at,
                raw_status=getattr(order.status, "name", str(order.status)),
            )
            self._persist_and_publish_order_event(order_event)
        except Exception as exc:
            self.logger.warning("Dashboard order event persistence failed for %s: %s", order_id, exc)

    def run_dashboard_retention_maintenance(self) -> None:
        """Stage and advance crash-safe local/remote dashboard retention."""
        if self.dashboard_store is not None:
            from vibe.trading_bot.utils.datetime_utils import get_market_now

            result = self.dashboard_store.downsample_equity_snapshots(
                now=get_market_now(self.market_scheduler),
                raw_retention_days=self.config.dashboard.equity_raw_retention_days,
                five_minute_retention_days=self.config.dashboard.equity_five_minute_retention_days,
                five_minute_bucket_minutes=self.config.dashboard.equity_bucket_minutes,
                market_timezone=self.config.dashboard.equity_market_timezone,
            )
            self.logger.info(
                "Equity retention staged: aggregated=%s retained=%s removed=%s",
                result.aggregated,
                result.retained,
                result.removed,
            )
            removed = self._advance_equity_retention_jobs()
            if removed:
                self.logger.info(
                    "Equity retention finalized after remote confirmation: removed=%s",
                    removed,
                )
        if self.remote_data_publisher is not None:
            self.remote_data_publisher.run_retention_maintenance(force=True)

    def _advance_equity_retention_jobs(self) -> int:
        if self.dashboard_store is None or self.dashboard_outbox_store is None:
            return 0
        removed = 0
        for job in self.dashboard_store.pending_equity_retention_jobs():
            aggregate_id = job["aggregate_snapshot_id"]
            aggregate_event_id = f"equity_snapshot:{aggregate_id}"
            payload = self.dashboard_store.equity_snapshot_payload(aggregate_id)
            if payload is None:
                continue
            if not self.dashboard_outbox_store.is_published(aggregate_event_id, payload):
                self._enqueue_dashboard_event(
                    event_id=aggregate_event_id,
                    event_type="upsert",
                    aggregate_type="equity_snapshot",
                    aggregate_id=aggregate_id,
                    payload=payload,
                    original_event_timestamp=payload["timestamp"],
                )
                continue

            delete_event_id = f"equity_retention_delete:{job['job_id']}"
            delete_payload = {"snapshot_ids": job["source_snapshot_ids"]}
            if not self.dashboard_outbox_store.is_published(delete_event_id, delete_payload):
                self._enqueue_dashboard_event(
                    event_id=delete_event_id,
                    event_type="delete",
                    aggregate_type="equity_snapshot_delete",
                    aggregate_id=job["job_id"],
                    payload=delete_payload,
                    original_event_timestamp=datetime.now(timezone.utc),
                )
                continue

            removed += self.dashboard_store.complete_equity_retention_job(job["job_id"])
        return removed

    def _persist_and_publish_order_event(self, event: OrderEvent, *, strict: bool = False) -> None:
        existing = self.dashboard_store.get_row("order_events", "event_id", event.event_id)
        if existing is not None and existing.get("account_id") != event.account_id:
            raise RuntimeError("Existing order event has conflicting reporting identity")
        self.dashboard_store.upsert_order_event(event)
        payload = {
            key: _iso_datetime(value) if isinstance(value, datetime) else value
            for key, value in event.__dict__.items()
        }
        self._enqueue_dashboard_event(
            event_id=f"order_event:{event.event_id}",
            event_type="upsert",
            aggregate_type="order_event",
            aggregate_id=event.event_id,
            payload=payload,
            original_event_timestamp=event.occurred_at,
            strict=strict,
        )

    async def initialize(self) -> bool:
        """Initialize all components in correct order.

        Returns:
            True if all components initialized successfully

        Raises:
            Exception if initialization fails critically
        """
        try:
            self.logger.info("Starting component initialization...")

            # 1. Initialize data manager
            try:
                # Create data provider
                data_provider = YahooDataProvider()

                # Create cache directory
                cache_dir = Path(self.config.data.cache_dir) if hasattr(self.config.data, 'cache_dir') else Path("./data/cache")
                cache_dir.mkdir(parents=True, exist_ok=True)

                # Create aggregator for real-time data
                # Use configured interval (default 5m, but 1m for integration testing)
                aggregator = BarAggregator(bar_interval=self._bar_interval)

                # Initialize data manager
                self.data_manager = DataManager(
                    provider=data_provider,
                    cache_dir=cache_dir,
                    aggregator=aggregator,
                    cache_ttl_seconds=self.config.data.data_cache_ttl_seconds,
                )
                self.logger.info("Data manager initialized")
            except Exception as e:
                self.logger.error(f"Failed to initialize data manager: {e}")
                raise

            # 2. Initialize exchange
            try:
                await self.exchange.initialize()
                if self.azure_runtime is not None:
                    await self.azure_runtime.verify_initialization_broker(self._shared_ib_broker)
                self._recover_durable_execution_projections()
                self.logger.info("Exchange initialized")
            except Exception as e:
                self.logger.error(f"Failed to initialize exchange: {e}")
                raise

            # 3. Initialize trading components
            try:
                # Create position sizer with percentage-based risk
                # Risk amount is calculated dynamically based on current account value
                # Risk pct driven by ruleset if available, else default 1%
                risk_pct = 0.01
                max_shares = None
                max_position_pct = None
                if self.ruleset and self.ruleset.position_size.method == "max_loss_pct":
                    risk_pct = self.ruleset.position_size.value
                    max_shares = self.ruleset.position_size.max_shares
                    max_position_pct = self.ruleset.position_size.max_position_pct
                position_sizer = PositionSizer(
                    risk_pct=risk_pct,
                    max_position_size=max_shares,
                    max_position_pct=max_position_pct,
                )

                # Create order manager with retry policy
                retry_policy = OrderRetryPolicy(
                    max_retries=3,
                    base_delay_seconds=1.0,
                    cancel_after_seconds=60,
                )
                order_manager = OrderManager(
                    exchange=self.exchange,
                    retry_policy=retry_policy,
                    on_order_created=self._on_order_created,
                    on_order_filled=self._on_order_filled,
                    on_order_cancelled=self._on_order_cancelled,
                    on_alert=self._send_operator_alert,
                )

                # Create trade executor
                if self.ruleset is not None and self.ruleset.portfolio is not None:
                    risk_state_path = Path(self.config.database_path).parent / "session_risk_state.json"
                    risk_file_binding = None
                    if self.azure_runtime is not None:
                        risk_file_binding = await self.azure_runtime._off_loop(
                            self.azure_runtime.bind_risk_state, risk_state_path,
                        )
                    self.portfolio_risk_manager = PortfolioRiskManager(
                        config=self.ruleset.portfolio,
                        position_sizer=position_sizer,
                        state_path=risk_state_path,
                        market_timezone=str(self.market_scheduler.timezone),
                        account_base_currency=self.config.broker.ib_account_base_currency,
                        expected_account_id=self.config.broker.ib_account_id,
                        observed_cad_acceptance=self.config.broker.observed_cad_acceptance,
                        require_durable_state=self.azure_runtime is not None,
                        file_binding=risk_file_binding,
                        capital_policy=self.config.broker.capital_policy,
                    )
                    self.logger.info(
                        "Account-level risk enabled: %s",
                        self.ruleset.portfolio.model_dump(),
                    )
                self.trade_executor = TradeExecutor(
                    exchange=self.exchange,
                    order_manager=order_manager,
                    position_sizer=position_sizer,
                    risk_manager=self.portfolio_risk_manager,
                )
                self.trade_executor.on_alert = self._send_operator_alert
                self.logger.info("Trade executor initialized")
            except Exception as e:
                self.logger.error(f"Failed to initialize trade executor: {e}")
                raise

            # 4. Initialize indicator engine
            try:
                indicator_state_dir = Path(self.config.database_path).parent / "indicator_state"
                indicator_store = None
                if self.azure_runtime is not None:
                    indicator_recovery = await self.azure_runtime._off_loop(
                        self.azure_runtime.bind_indicator_state, indicator_state_dir,
                    )
                    if type(indicator_recovery) is not IndicatorRecoveryBinding:
                        raise RuntimeError("Azure indicator initialization requires original recovery binding")
                    indicator_store = OwnedIndicatorStateStore(
                        indicator_state_dir, expected_uid=1000, recovery=indicator_recovery,
                    )
                self.indicator_engine = IncrementalIndicatorEngine(
                    state_dir=indicator_state_dir, state_store=indicator_store,
                )
                self.logger.info("Indicator engine initialized")
            except Exception as e:
                self.logger.error(f"Failed to initialize indicator engine: {e}")
                raise

            # 5. Initialize strategy — driven by ruleset if available, else fall back to .env
            try:
                if self.ruleset:
                    if (
                        self.ruleset.trade_filter.entry_confirmation is not None
                        or self.ruleset.strategy.range_atr_filter is not None
                    ):
                        from vibe.common.ruleset.support import require_supported
                        require_supported(self.ruleset, "live")
                    for problem in unsupported_settings(self.ruleset, "live"):
                        self.logger.error(
                            f"Ruleset '{self.ruleset.name}' setting ignored by live trading: {problem}"
                        )
                    orb_params = self.ruleset.strategy
                    tp_settings = take_profit_settings(self.ruleset.exit.take_profit)
                    tp_multiplier = tp_settings["take_profit_multiplier"]
                    tp_method = tp_settings.get("take_profit_method", "orb_range_multiple")
                    # Stop loss: True if ORB level stop, False if ATR-based
                    stop_at_level = isinstance(self.ruleset.exit.stop_loss, OrbLevelStopLoss)
                    strategy_config = ORBStrategyConfig(
                        name="ORB",
                        orb_start_time=orb_params.orb_start_time,
                        orb_duration_minutes=orb_params.orb_duration_minutes,
                        orb_body_pct_filter=orb_params.orb_body_pct_filter,
                        direction_mode=orb_params.direction_mode,
                        breakout_evaluation=orb_params.breakout_evaluation,
                        entry_cutoff_time=orb_params.entry_cutoff_time,
                        **tp_settings,
                        stop_loss_at_level=stop_at_level,
                        use_volume_filter=self.ruleset.trade_filter.volume_confirmation,
                        volume_threshold=self.ruleset.trade_filter.volume_threshold,
                        market_close_time=self.config.strategy.market_close_time,
                    )
                    self.logger.info(
                        f"Strategy config from ruleset '{self.ruleset.name}': "
                        f"ORB {orb_params.orb_start_time}+{orb_params.orb_duration_minutes}m, "
                        f"body_filter={orb_params.orb_body_pct_filter:.0%}, "
                        f"breakout={orb_params.breakout_evaluation}, "
                        f"tp={'disabled' if tp_multiplier == 0 else f'{tp_multiplier}x {tp_method}'}, "
                        f"sl={'orb_level' if stop_at_level else 'atr'}"
                    )
                else:
                    strategy_config = ORBStrategyConfig(
                        name="ORB",
                        orb_start_time=self.config.strategy.orb_start_time,
                        orb_duration_minutes=self.config.strategy.orb_duration_minutes,
                        orb_body_pct_filter=self.config.strategy.orb_body_pct_filter,
                        entry_cutoff_time=self.config.strategy.entry_cutoff_time,
                        take_profit_multiplier=self.config.strategy.take_profit_multiplier,
                        stop_loss_at_level=self.config.strategy.stop_loss_at_level,
                        use_volume_filter=self.config.strategy.use_volume_filter,
                        volume_threshold=self.config.strategy.volume_threshold,
                        market_close_time=self.config.strategy.market_close_time,
                    )
                    self.logger.info(
                        f"Strategy config from .env: ORB window={self.config.strategy.orb_start_time} "
                        f"duration={self.config.strategy.orb_duration_minutes}m"
                    )
                self.strategy = ORBStrategy(config=strategy_config)
                await self._recover_durable_lifecycle_projections()
                list_open_orders = getattr(self.exchange, "list_open_orders", None)
                if (
                    self.azure_runtime is None
                    and list_open_orders is not None and self.trade_executor is not None
                ):
                    open_orders = list_open_orders()
                    await self._adopt_restored_protective_stops(open_orders)
                    restored_count = self.trade_executor.order_manager.restore_open_orders(
                        open_orders
                    )
                    pending_count = self.trade_executor.restore_pending_entries(
                        open_orders
                    )
                    expired_restored = (
                        await self.trade_executor.cancel_restored_expired_entries()
                    )
                    for order in open_orders:
                        if (
                            order.order_type == "stop"
                            and order.entry_signal_bar_timestamp is not None
                        ):
                            trading_date = order.entry_signal_bar_timestamp.astimezone(
                                self.market_scheduler.timezone
                            ).date()
                            self._record_entry_attempt(order.symbol, trading_date)
                    if restored_count:
                        self.logger.info(
                            "Restored %s open broker orders into lifecycle monitoring",
                            restored_count,
                        )
                    if pending_count:
                        self.logger.info(
                            "Restored %s pending entry contexts",
                            pending_count,
                        )
                    if expired_restored:
                        self.logger.info(
                            "Cancelled %s restored entries beyond bar expiry",
                            len(expired_restored),
                        )
            except Exception as e:
                self.logger.error(f"Failed to initialize strategy: {e}")
                raise

            # 6. Initialize real-time data providers (primary + secondary)
            try:
                # Get API keys from config
                finnhub_key = getattr(self.config.data, 'finnhub_api_key', None)
                polygon_key = getattr(self.config.data, 'polygon_api_key', None)

                # Create primary provider (MANDATORY)
                primary_type = getattr(self.config.data, 'primary_provider', 'polygon')
                self.logger.info(f"Initializing primary data provider: {primary_type}")

                self.primary_provider = DataProviderFactory.create_realtime_provider(
                    provider_type=primary_type,
                    finnhub_api_key=finnhub_key,
                    polygon_api_key=polygon_key,
                    ib_host=self.config.broker.ib_host,
                    ib_port=self.config.broker.ib_port,
                    ib_client_id=self.config.broker.ib_client_id + 1,
                    ib_account_id=self.config.broker.ib_account_id,
                    ib_exchange=self.config.broker.ib_exchange,
                    ib_currency=self.config.broker.ib_currency,
                    ib_market_data_type=self.config.broker.ib_market_data_type,
                    ib_connect_timeout=self.config.broker.ib_connect_timeout,
                    ib_connect_max_retries=self.config.broker.ib_connect_max_retries,
                    ib_connect_retry_delay_seconds=self.config.broker.ib_connect_retry_delay_seconds,
                    ib_broker=self._shared_ib_broker,
                )

                if not self.primary_provider:
                    raise ValueError(f"Failed to create primary provider: {primary_type}")

                self.active_provider = self.primary_provider
                self.logger.info(
                    f"[OK] Primary provider: {self.primary_provider.provider_name} "
                    f"(type={self.primary_provider.provider_type.value}, "
                    f"real_time={self.primary_provider.is_real_time})"
                )

                # Create secondary provider (OPTIONAL fallback)
                secondary_type = getattr(self.config.data, 'secondary_provider', None)
                if secondary_type:
                    self.logger.info(f"Initializing secondary data provider: {secondary_type}")
                    try:
                        self.secondary_provider = DataProviderFactory.create_realtime_provider(
                            provider_type=secondary_type,
                            finnhub_api_key=finnhub_key,
                            polygon_api_key=polygon_key,
                            ib_host=self.config.broker.ib_host,
                            ib_port=self.config.broker.ib_port,
                            ib_client_id=self.config.broker.ib_client_id + 2,
                            ib_account_id=self.config.broker.ib_account_id,
                            ib_exchange=self.config.broker.ib_exchange,
                            ib_currency=self.config.broker.ib_currency,
                            ib_market_data_type=self.config.broker.ib_market_data_type,
                            ib_connect_timeout=self.config.broker.ib_connect_timeout,
                            ib_connect_max_retries=self.config.broker.ib_connect_max_retries,
                            ib_connect_retry_delay_seconds=self.config.broker.ib_connect_retry_delay_seconds,
                            ib_broker=self._shared_ib_broker,
                        )
                        if self.secondary_provider:
                            self.logger.info(
                                f"[OK] Secondary provider: {self.secondary_provider.provider_name} (fallback)"
                            )
                    except Exception as e:
                        self.logger.warning(f"Failed to create secondary provider: {e}")
                        self.secondary_provider = None

                # Create bar aggregators for all active symbols (driven by ruleset)
                for symbol in self.active_symbols:
                    aggregator = BarAggregator(
                        bar_interval=self._bar_interval,
                        timezone=str(self.market_scheduler.timezone)
                    )
                    # Set up bar completion callback with symbol binding
                    aggregator.on_bar_complete(
                        lambda bar_dict, sym=symbol: self._handle_completed_bar(sym, bar_dict)
                    )
                    self.bar_aggregators[symbol] = aggregator

                # Handle WebSocket provider (callback-based)
                if isinstance(self.primary_provider, WebSocketDataProvider):
                    self.logger.info("Primary provider is WebSocket - setting up callbacks")
                    self.finnhub_ws = self.primary_provider  # For backward compatibility

                    # Set up trade callback to feed aggregators
                    self.primary_provider.on_trade(self._handle_realtime_trade)
                    self.primary_provider.on_error(self._handle_provider_error)

                    self.logger.info("WebSocket callbacks configured (will connect at market open)")

                # Handle REST provider (polling-based)
                elif isinstance(self.primary_provider, RESTDataProvider):
                    self.logger.info("Primary provider is REST - will poll at intervals")
                    poll_with = getattr(self.config.data, 'poll_interval_with_position', 60)
                    poll_without = getattr(self.config.data, 'poll_interval_no_position', 300)
                    self.logger.info(
                        f"Poll interval: {poll_with}s with positions, {poll_without}s without"
                    )

            except Exception as e:
                self.logger.error(f"Failed to initialize data providers: {e}")
                self.logger.warning("Falling back to Yahoo Finance only (15-min delay)")
                self.primary_provider = None
                self.secondary_provider = None
                self.active_provider = None
                self.finnhub_ws = None
                # NOTE: Do NOT clear bar_aggregators here!
                # Bar aggregators have callbacks registered - clearing them destroys callbacks
                # and prevents real-time bars even if provider reconnects later.
                # Keep aggregators alive - they'll be reset in warmup phase.

            # 7. Register health checks
            self._register_health_checks()

            # 8. Initialize phase managers
            self.warmup_manager = WarmupPhaseManager(self)
            self.cooldown_manager = CooldownPhaseManager(self)

            # 8.5. Start dashboard remote publisher if configured.
            await self._start_dashboard_publisher()
            # Publish the first broker-observed account/position state once per
            # process even when the market is closed and no trading cycle runs.
            await self._persist_dashboard_account_and_positions(reason="startup")

            # 9. Provider connection now handled in warm-up phase (Step 2)
            # Removed old duplicate connection code that was causing rate limiting

            # Log data source configuration
            market_is_open = self.market_scheduler.is_market_open()
            self.logger.info("=" * 60)
            self.logger.info("DATA SOURCE CONFIGURATION")
            self.logger.info("=" * 60)
            if self.active_provider:
                if market_is_open:
                    self.logger.info("Market Status: OPEN")
                    self.logger.info(
                        "Primary Source: %s (%s)",
                        self.active_provider.provider_name,
                        "real-time" if self.active_provider.is_real_time else "delayed",
                    )
                    self.logger.info("Fallback Source: Yahoo Finance (15-min delayed)")
                    self.logger.info("Expected Gap: ~15 minutes between yfinance and realtime provider on restart")
                else:
                    self.logger.info("Market Status: CLOSED")
                    self.logger.info(
                        "Data Source: Yahoo Finance historical plus %s at market open",
                        self.active_provider.provider_name,
                    )
            else:
                self.logger.info("Realtime provider: Not configured")
                self.logger.info("Data Source: Yahoo Finance only (15-min delayed)")
            self.logger.info("=" * 60)

            self.logger.info("All components initialized successfully")
            return True

        except Exception as e:
            self.logger.error(f"Component initialization failed: {e}", exc_info=True)
            raise

    def _register_health_checks(self) -> None:
        """Register health check callbacks for all components."""
        def check_data():
            return {"status": "healthy" if self.data_manager else "unhealthy"}

        def check_exchange():
            return {"status": "healthy" if self.exchange else "unhealthy"}

        def check_strategy():
            return {"status": "healthy" if self.strategy else "unhealthy"}

        self.health_monitor.register_component("data", check_data)
        self.health_monitor.register_component("exchange", check_exchange)
        self.health_monitor.register_component("strategy", check_strategy)

    def _initialize_daily_stats(self) -> Dict[str, Any]:
        """Initialize daily statistics dictionary."""
        from datetime import datetime
        return {
            "date": datetime.now().date().isoformat(),
            "orb_levels": {},  # symbol -> {high, low, range}
            "breakouts_detected": 0,
            "breakouts_rejected": {},  # reason -> count
            "signals_generated": 0,
            "trades_executed": 0,
            "signals_by_symbol": {},  # symbol -> count
        }

    def _entry_attempt_key(self, symbol: str, trading_date: Any) -> tuple[str, str]:
        date_value = (
            trading_date.isoformat()
            if hasattr(trading_date, "isoformat")
            else str(trading_date)
        )
        return symbol, date_value

    def _entry_attempt_count(self, symbol: str, trading_date: Any) -> int:
        return self._entry_attempts.get(
            self._entry_attempt_key(symbol, trading_date),
            0,
        )

    async def _adopt_restored_protective_stops(self, orders: List[Any]) -> None:
        """Treat a restored role-less stop that closes an open position as protective.

        A protective stop must never be mistaken for a pending entry after a
        restart: that would reserve exposure on the wrong side and let the
        timeout policy cancel the live stop. Journals written before every
        lifecycle field was carried (or any other gap) are covered by this
        broker-position check.
        """
        for order in orders:
            if getattr(order, "order_role", None) is not None or order.order_type != "stop":
                continue
            try:
                position = await self.exchange.get_position(order.symbol)
            except Exception as exc:
                self.logger.error(
                    "Could not read %s position to classify restored stop %s: %s",
                    order.symbol, order.order_id, exc, exc_info=True,
                )
                if getattr(order, "broker_order_id", None) is not None:
                    raise RuntimeError("Cannot classify restored IB stop; broker reconciliation required") from exc
                continue
            if position is None or not float(position.quantity or 0.0):
                if getattr(order, "broker_order_id", None) is not None:
                    raise RuntimeError("Unidentified live IB stop without a matching position; reconciliation required")
                continue
            closes = (position.side == "long" and order.side == "sell") or (
                position.side == "short" and order.side == "buy"
            )
            if closes and float(order.quantity) <= float(position.quantity) + 1e-9:
                order.order_role = "protective_stop"
                self.logger.warning(
                    "[RESTORE] %s stop %s (%s %s) closes the open position; treating it "
                    "as its protective stop",
                    order.symbol, order.order_id, order.side, order.quantity,
                )
            elif getattr(order, "broker_order_id", None) is not None:
                raise RuntimeError("Unidentified IB stop does not match broker exposure; reconciliation required")

    def _record_entry_attempt(self, symbol: str, trading_date: Any) -> None:
        key = self._entry_attempt_key(symbol, trading_date)
        self._entry_attempts[key] = self._entry_attempts.get(key, 0) + 1

    def _market_datetime(self, trading_date: Any, hhmm: str) -> datetime:
        """``hhmm`` on ``trading_date`` in the market timezone (DST-correct)."""
        hour, minute = map(int, hhmm.split(":"))
        naive = datetime.combine(
            trading_date, datetime.min.time().replace(hour=hour, minute=minute)
        )
        market_timezone = self.market_scheduler.timezone
        localize = getattr(market_timezone, "localize", None)
        return (
            localize(naive)
            if localize is not None
            else naive.replace(tzinfo=market_timezone)
        )

    async def _place_due_resting_entries(self) -> None:
        """Place today's resting pairs for every symbol still awaiting one.

        Runs at the start of each cycle, independent of the per-symbol data
        and signal loop: the opening range comes from IBKR's own historical
        bars, not from the real-time aggregator.
        """
        if not self.market_scheduler.is_market_open():
            return
        for symbol in self._symbols_in_priority_order():
            try:
                await self._maybe_place_resting_entries(symbol)
            except Exception as exc:
                self.logger.error(
                    "[RESTING ENTRY] %s placement failed: %s", symbol, exc, exc_info=True
                )

    async def _opening_range_from_broker(
        self, symbol: str, or_start: datetime, or_end: datetime
    ) -> tuple[Optional[tuple[float, float]], str]:
        """``((high, low), "")`` from IBKR 1-minute bars covering the whole window.

        This is the only accepted source: snapshot-built bars sit inside the
        true range. Returns ``(None, reason)`` while any minute is missing.
        """
        fetch = getattr(self.exchange, "fetch_opening_range_bars", None)
        if fetch is None:
            return None, f"{type(self.exchange).__name__} has no historical minute bars"
        try:
            bars = await asyncio.wait_for(
                fetch(symbol, or_start, or_end), timeout=self.OR_FETCH_TIMEOUT_S
            )
        except Exception as exc:
            return None, f"historical bars unavailable: {exc}"
        if not self._opening_range_complete(bars, or_start, or_end):
            have = 0 if bars is None else len(bars)
            return None, f"{have} of {int((or_end - or_start).total_seconds() // 60)} OR minutes"
        high, low = float(bars["high"].max()), float(bars["low"].min())
        if not high > low:
            return None, f"degenerate opening range {low}-{high}"
        return (high, low), ""

    @staticmethod
    def _opening_range_complete(bars: Any, or_start: datetime, or_end: datetime) -> bool:
        """Whether ``bars`` hold a 1-minute bar for every minute of ``[or_start, or_end)``."""
        if bars is None or len(bars) == 0:
            return False
        expected = pd.date_range(
            pd.Timestamp(or_start), pd.Timestamp(or_end), freq="1min", inclusive="left"
        )
        index = pd.DatetimeIndex(bars.index)
        if index.tz is None:
            return False
        return expected.tz_convert("UTC").isin(index.tz_convert("UTC")).all()

    async def _maybe_place_resting_entries(
        self,
        symbol: str,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Rest the session's OCA entry pair once IBKR's opening range is complete.

        At most one pair per symbol per session: the in-memory attempt count,
        a pending entry, an open position, today's traded flag and the
        durable submission journal (which survives restarts) all block it.
        If IBKR's bars for the window are not complete by ``or_end`` +
        ``OR_SOURCE_DEADLINE_S`` the symbol sits the session out, alerted.
        ``metadata`` is accepted for the signal-loop call shape; its levels
        are not used.
        """
        if self.trade_executor is None:
            return
        from vibe.trading_bot.utils.datetime_utils import get_market_now

        if not self._entry_dependencies_available(symbol):
            return
        now = get_market_now(self.market_scheduler)
        trading_date = now.date()
        strategy_cfg = self.ruleset.strategy
        cutoff = self._market_datetime(trading_date, strategy_cfg.entry_cutoff_time)
        if now >= cutoff:
            return
        or_start = self._market_datetime(trading_date, strategy_cfg.orb_start_time)
        or_end = or_start + timedelta(minutes=strategy_cfg.orb_duration_minutes)
        if now < or_end + timedelta(seconds=self.RESTING_WAKE_DELAY_S):
            # Levels from a partial opening range would rest the pair at the
            # wrong prices for the whole session; IBKR's last OR bar is only
            # final a few seconds after the window.
            return
        if self._entry_attempt_count(symbol, trading_date) >= 1:
            return
        if self.trade_executor.has_pending_entry(symbol):
            return
        if getattr(self.strategy, "_traded_today", {}).get(symbol) == trading_date:
            return
        broker_position = await self.exchange.get_position(symbol)
        if broker_position is not None and broker_position.quantity != 0:
            return
        session_start = self._market_datetime(trading_date, "00:00")
        has_submitted = getattr(self.exchange, "has_submitted_entry", None)
        if has_submitted is not None and has_submitted(symbol, session_start):
            # A pair was already placed this session (e.g. before a restart).
            self._record_entry_attempt(symbol, trading_date)
            self.logger.info(
                "[RESTING ENTRY] %s: pair already submitted today; not resubmitting", symbol
            )
            return

        cache_key = (symbol, trading_date)
        levels = self._opening_range_levels.get(cache_key)
        why = ""
        if levels is None:
            levels, why = await self._opening_range_from_broker(symbol, or_start, or_end)
            if levels is not None:
                # Fetched once: entries blocked by risk checks retry every
                # cycle without re-requesting IBKR history.
                self._opening_range_levels[cache_key] = levels
        if levels is None:
            now = get_market_now(self.market_scheduler)
            if now >= or_end + timedelta(seconds=self.OR_SOURCE_DEADLINE_S):
                # Never place late from sampled data: sit the session out.
                self._record_entry_attempt(symbol, trading_date)
                self.logger.error(
                    "[RESTING ENTRY] %s: IBKR opening range unavailable (%s); "
                    "skipping today", symbol, why,
                )
                await self._send_operator_alert(
                    "Opening range unavailable",
                    f"{symbol}: IBKR 1-minute bars for {or_start.strftime('%H:%M')}-"
                    f"{or_end.strftime('%H:%M')} were not available by "
                    f"{(or_end + timedelta(seconds=self.OR_SOURCE_DEADLINE_S)).strftime('%H:%M:%S')}"
                    f" ({why}); no resting entry today.",
                )
            else:
                self.logger.info("[RESTING ENTRY] %s waiting for IBKR OR bars: %s", symbol, why)
            return
        orb_high, orb_low = levels
        or_source = getattr(self.exchange, "opening_range_source", self.OR_SOURCE)

        direction = strategy_cfg.direction_mode
        if not self._entry_dependencies_available(symbol):
            return
        result = await self.trade_executor.place_resting_stop_entries(
            symbol,
            long_level=orb_high if direction != "short_only" else None,
            short_level=orb_low if direction != "long_only" else None,
            long_stop=orb_low,
            short_stop=orb_high,
            cancel_after_seconds=max((cutoff - now).total_seconds(), 1.0),
            strategy_name=self.strategy.config.name if self.strategy else "ORB",
            signal_timestamp=or_end,
            tick_size=strategy_cfg.entry_order.tick_size,
            placement_metadata={
                "or_end": or_end,
                "clock": lambda: get_market_now(self.market_scheduler),
                "or_source": or_source,
                "or_high": orb_high,
                "or_low": orb_low,
            },
        )
        if result.order_id or result.broker_contacted:
            # Even a failed submission may have reached IBKR: never retry it.
            self._record_entry_attempt(symbol, trading_date)
            self.logger.info(
                "[RESTING ENTRY] %s: OR %.2f-%.2f (%s), cancel at %s (%s)",
                symbol, orb_low, orb_high, or_source, cutoff.strftime("%H:%M"),
                result.reason,
            )
        else:
            self.logger.warning("[RESTING ENTRY] %s not placed: %s", symbol, result.reason)

    def _resting_window(self, now: datetime) -> Optional[tuple[datetime, datetime]]:
        """Today's (OR end, entry cutoff) for a resting-stop ruleset, else None."""
        if not self._resting_stop_policy():
            return None
        strategy_cfg = self.ruleset.strategy
        or_end = self._market_datetime(now.date(), strategy_cfg.orb_start_time) + timedelta(
            minutes=strategy_cfg.orb_duration_minutes
        )
        return or_end, self._market_datetime(now.date(), strategy_cfg.entry_cutoff_time)

    def _build_entry_order_intent(
        self,
        *,
        signal_value: int,
        current_bar: Dict[str, Any],
        trading_date: Any,
    ) -> EntryOrderIntent:
        policy = getattr(
            getattr(self.ruleset, "strategy", None),
            "entry_order",
            None,
        )
        current_price = float(current_bar["close"])
        if policy is None or policy.type == "market":
            return EntryOrderIntent(
                order_type="market",
                trigger_price=current_price,
            )

        side = "buy" if signal_value > 0 else "sell"
        reference_field = (
            policy.buy_reference
            if side == "buy"
            else policy.sell_reference
        )
        reference_price = float(current_bar[reference_field])
        direction = 1 if side == "buy" else -1
        trigger_price = round(
            reference_price
            + direction * policy.offset_ticks * policy.tick_size,
            10,
        )
        signal_bar_timestamp = _as_aware_datetime(current_bar.get("timestamp"))
        if signal_bar_timestamp is None:
            raise ValueError("stop entry requires a signal bar timestamp")

        cutoff_hour, cutoff_minute = map(
            int,
            self.ruleset.strategy.entry_cutoff_time.split(":"),
        )
        cutoff_naive = datetime.combine(
            trading_date,
            datetime.min.time().replace(
                hour=cutoff_hour,
                minute=cutoff_minute,
            ),
        )
        market_timezone = self.market_scheduler.timezone
        localize = getattr(market_timezone, "localize", None)
        cutoff = (
            localize(cutoff_naive)
            if localize is not None
            else cutoff_naive.replace(tzinfo=market_timezone)
        )
        from vibe.trading_bot.utils.datetime_utils import get_market_now

        now = get_market_now(self.market_scheduler)
        seconds_to_cutoff = max((cutoff - now).total_seconds(), 0.001)
        cancel_after_seconds = seconds_to_cutoff
        if policy.expiry_minutes is not None:
            cancel_after_seconds = min(
                cancel_after_seconds,
                float(policy.expiry_minutes) * 60,
            )

        return EntryOrderIntent(
            order_type="stop",
            trigger_price=trigger_price,
            cancel_after_seconds=cancel_after_seconds,
            expiry_bars=policy.expiry_bars,
            signal_bar_timestamp=signal_bar_timestamp,
            bar_interval_seconds=float(
                pd.Timedelta(self.ruleset.instruments.timeframe).total_seconds()
            ),
        )

    def _update_daily_stats(self, symbol: str, signal_value: int, metadata: Dict[str, Any]) -> None:
        """Update daily statistics based on strategy evaluation."""
        from datetime import datetime

        # Safety check: Reset stats if new day (warmup phase should handle this proactively)
        current_date = datetime.now(self.market_scheduler.timezone).date().isoformat()
        if self._daily_stats["date"] != current_date:
            self.logger.debug(f"Late daily stats reset during trading (expected in warmup)")
            self._daily_stats = self._initialize_daily_stats()

        # Record ORB levels (include body_pct from current bar)
        if "orb_high" in metadata and symbol not in self._daily_stats["orb_levels"]:
            # Guard: only store ORB levels for today's trading date.
            # At startup, replayed yfinance bars carry yesterday's date — reject those
            # so they cannot prematurely trigger the ORB Discord notification.
            orb_trading_date = metadata.get("orb_trading_date")
            if orb_trading_date is not None and orb_trading_date.isoformat() != current_date:
                self.logger.debug(
                    f"[ORB SKIP] {symbol}: ORB levels from {orb_trading_date} "
                    f"(stale historical data, today={current_date}) — skipping"
                )
            else:
                # Calculate body percentage of current bar if available
                body_pct = 0.0
                if "current_bar" in metadata:
                    bar = metadata["current_bar"]
                    if "open" in bar and "close" in bar and "high" in bar and "low" in bar:
                        total_range = bar["high"] - bar["low"]
                        if total_range > 0:
                            body_pct = abs(bar["close"] - bar["open"]) / total_range * 100

                self._daily_stats["orb_levels"][symbol] = {
                    "high": metadata["orb_high"],
                    "low": metadata["orb_low"],
                    "range": metadata["orb_range"],
                    "body_pct": body_pct,
                }
                self._persist_dashboard_orb_annotations(
                    symbol=symbol,
                    trading_day=current_date,
                    levels=self._daily_stats["orb_levels"][symbol],
                )
                self.logger.info(
                    f"[ORB STORED] {symbol}: High=${metadata['orb_high']:.2f}, "
                    f"Low=${metadata['orb_low']:.2f}, Range=${metadata['orb_range']:.2f}"
                )

        # Count breakouts detected
        price_position = metadata.get("price_position", "")
        if price_position in ["above_high", "below_low"] and signal_value == 0:
            self._daily_stats["breakouts_detected"] += 1

            # Count rejection reasons
            reason = metadata.get("reason", "unknown")
            if reason in self._daily_stats["breakouts_rejected"]:
                self._daily_stats["breakouts_rejected"][reason] += 1
            else:
                self._daily_stats["breakouts_rejected"][reason] = 1

        # Count signals generated
        if signal_value != 0:
            self._daily_stats["signals_generated"] += 1

            # Count by symbol
            if symbol in self._daily_stats["signals_by_symbol"]:
                self._daily_stats["signals_by_symbol"][symbol] += 1
            else:
                self._daily_stats["signals_by_symbol"][symbol] = 1

    def _persist_dashboard_orb_annotations(self, *, symbol: str, trading_day: str, levels: Dict[str, Any]) -> None:
        if not self._dashboard_enabled() or self.dashboard_store is None:
            return
        try:
            account_id = self._dashboard_account_id()
            strategy_name = self.strategy.config.name if self.strategy else "ORB"
            created_at = datetime.now(self.market_scheduler.timezone)
            annotations = {
                "orb_high": {"price": float(levels["high"]), "label": "ORB High"},
                "orb_low": {"price": float(levels["low"]), "label": "ORB Low"},
                "orb_range": {"range": float(levels["range"]), "body_pct": float(levels.get("body_pct", 0.0))},
            }
            for key, value_json in annotations.items():
                annotation_id = f"{account_id}:{symbol}:{trading_day}:{key}"
                annotation = StrategyAnnotation(
                    annotation_id=annotation_id,
                    account_id=account_id,
                    symbol=symbol,
                    strategy=strategy_name,
                    trading_day=trading_day,
                    annotation_type="level" if key in {"orb_high", "orb_low"} else "label",
                    key=key,
                    value_json=value_json,
                    enabled=True,
                )
                self.dashboard_store.upsert_strategy_annotation(annotation)
                self._enqueue_dashboard_event(
                    event_id=f"strategy_annotation:{annotation_id}",
                    event_type="upsert",
                    aggregate_type="strategy_annotation",
                    aggregate_id=annotation_id,
                    payload={
                        "annotation_id": annotation.annotation_id,
                        "account_id": annotation.account_id,
                        "symbol": annotation.symbol,
                        "strategy": annotation.strategy,
                        "trading_day": annotation.trading_day,
                        "annotation_type": annotation.annotation_type,
                        "key": annotation.key,
                        "value_json": annotation.value_json,
                        "enabled": annotation.enabled,
                    },
                    original_event_timestamp=created_at,
                )
        except Exception as exc:
            self.logger.warning("Dashboard ORB annotation persistence failed for %s: %s", symbol, exc)

    async def _check_and_send_orb_notification(self) -> None:
        """Check if ORB levels are ready and send Discord notification once per day.

        Sends notification when:
        1. ORB levels collected for all tracked symbols
        2. Notification not sent yet today
        3. Discord notifications enabled
        """
        from datetime import datetime

        # Check if routine notifications enabled
        if (
            not self.config.notifications.discord_webhook_url
            or not getattr(self.config.notifications, "notify_routine", True)
        ):
            return

        # Use market timezone for date comparison
        now = datetime.now(self.market_scheduler.timezone)
        current_date = now.date().isoformat()

        # Only send once per day
        if self._orb_notification_sent_date == current_date:
            return

        # Check if we have ORB levels for all symbols
        orb_levels = self._daily_stats.get("orb_levels", {})
        expected_symbols = set(self.active_symbols)
        collected_symbols = set(orb_levels.keys())

        if not collected_symbols or not collected_symbols.issuperset(expected_symbols):
            # Not all symbols have ORB levels yet
            return

        # All ORB levels collected - send notification
        try:
            from vibe.trading_bot.notifications.payloads import ORBLevelsPayload
            from vibe.trading_bot.notifications.discord import DiscordNotifier
            from vibe.trading_bot.version import BUILD_VERSION

            self.logger.info(
                f"[ORB NOTIFICATION] Sending Discord notification for {len(orb_levels)} symbols..."
            )

            payload = ORBLevelsPayload(
                event_type="ORB_ESTABLISHED",
                timestamp=now,
                symbols=orb_levels,
                version=BUILD_VERSION,
            )

            # Create notifier temporarily (like _send_daily_summary does)
            notifier = DiscordNotifier(webhook_url=self.config.notifications.discord_webhook_url)
            await notifier.start()

            success = await notifier.send_orb_notification(payload)

            await notifier.stop()

            if success:
                self._orb_notification_sent_date = current_date
                self.logger.info("[ORB NOTIFICATION] Discord notification sent successfully")
            else:
                self.logger.warning(
                    "[ORB NOTIFICATION] Discord notification failed — will retry next cycle"
                )

        except Exception as e:
            self.logger.error(f"Failed to send ORB Discord notification: {e}", exc_info=True)
            # Don't set the flag so we can retry

    async def _check_and_send_daily_summary(self) -> None:
        """Check if it's time to send daily summary and send if needed."""
        from vibe.trading_bot.utils.datetime_utils import get_market_now

        # Use market scheduler's time (supports both real and mock schedulers)
        now = get_market_now(self.market_scheduler)
        current_date = now.date().isoformat()

        # Only send once per day, after session end
        if self._last_summary_date == current_date:
            return

        # Get session end time for today
        session_end = self.market_scheduler.get_session_end_time()
        if not session_end:
            return

        # Check if we're past session end (already have 'now' in market timezone)
        if now >= session_end:
            await self._send_daily_summary()
            self._last_summary_date = current_date

    async def _send_daily_summary(self) -> None:
        """Generate and send end-of-day summary to Discord."""
        if (
            not self.config.notifications.discord_webhook_url
            or not getattr(self.config.notifications, "notify_routine", True)
        ):
            self.logger.debug("Routine Discord notifications disabled or webhook not configured, skipping daily summary")
            return

        try:
            from vibe.trading_bot.utils.datetime_utils import get_market_now
            from vibe.trading_bot.notifications.payloads import DailySummaryPayload
            from vibe.trading_bot.notifications.helper import discord_notification_context
            from vibe.trading_bot.notifications.formatter import DiscordNotificationFormatter
            from vibe.trading_bot.version import BUILD_VERSION
            import aiohttp

            # Get current time in market timezone
            now = get_market_now(self.market_scheduler)

            # Get account equity (guard against corrupted state e.g. negative cash)
            initial_capital = self.config.trading.initial_capital
            try:
                account = await self.exchange.get_account()
                account_value = account.equity
            except Exception as acct_err:
                self.logger.warning(
                    f"Could not read account state for daily summary "
                    f"(using initial capital as fallback): {acct_err}"
                )
                account_value = initial_capital
            pnl_pct = ((account_value - initial_capital) / initial_capital) * 100

            # Build ORB levels dict
            orb_levels = {}
            for symbol, levels in self._daily_stats["orb_levels"].items():
                orb_levels[symbol] = {
                    "high": levels["high"],
                    "low": levels["low"],
                    "range": levels["range"]
                }

            # Create payload
            payload = DailySummaryPayload(
                event_type="DAILY_SUMMARY",
                timestamp=now,
                date=self._daily_stats["date"],
                account_equity=account_value,
                initial_capital=initial_capital,
                pnl_pct=pnl_pct,
                orb_levels=orb_levels,
                breakouts_detected=self._daily_stats["breakouts_detected"],
                signals_generated=self._daily_stats["signals_generated"],
                trades_executed=self._daily_stats["trades_executed"],
                signals_by_symbol=self._daily_stats["signals_by_symbol"].copy(),
                breakouts_rejected=self._daily_stats["breakouts_rejected"].copy(),
                version=BUILD_VERSION
            )

            # Use formatter to convert payload to webhook format
            formatter = DiscordNotificationFormatter()
            webhook_payload = formatter.format_daily_summary(payload)

            # Send directly using aiohttp (notifier doesn't have send_daily_summary method yet)
            async with aiohttp.ClientSession() as session:
                await session.post(
                    self.config.notifications.discord_webhook_url,
                    json=webhook_payload,
                    timeout=aiohttp.ClientTimeout(total=10)
                )

            self.logger.info(f"Daily summary sent to Discord for {self._daily_stats['date']}")

        except Exception as e:
            self.logger.error(f"Error sending daily summary: {e}", exc_info=True)

    async def _handle_realtime_trade(self, trade: dict) -> None:
        """
        Handle real-time trade from Finnhub websocket.

        Feeds trades to appropriate BarAggregator which builds 5m bars.

        Args:
            trade: Trade dict with {symbol, price, size, timestamp}
        """
        try:
            symbol = trade.get("symbol")
            price = trade.get("price")
            size = trade.get("size", 0)
            timestamp = trade.get("timestamp")

            if not all([symbol, price, timestamp]):
                return

            # Get aggregator for this symbol
            aggregator = self.bar_aggregators.get(symbol)
            if not aggregator:
                return

            # Add trade to aggregator (will trigger _handle_completed_bar when bar completes)
            aggregator.add_trade(
                timestamp=timestamp,
                price=price,
                size=size
            )

        except Exception as e:
            self.logger.error(f"Error handling real-time trade: {e}", exc_info=True)

    def _handle_completed_bar(self, symbol: str, bar_dict: dict) -> None:
        """
        Handle completed 5m bar from aggregator.

        Stores completed bar for use in strategy evaluation.

        Args:
            symbol: Trading symbol
            bar_dict: Completed bar dict with {timestamp, open, high, low, close, volume}
        """
        try:
            self.logger.info(
                f"[REALTIME BAR] {symbol}: "
                f"timestamp={bar_dict.get('timestamp')}, "
                f"O={bar_dict.get('open'):.2f}, "
                f"H={bar_dict.get('high'):.2f}, "
                f"L={bar_dict.get('low'):.2f}, "
                f"C={bar_dict.get('close'):.2f}, "
                f"V={bar_dict.get('volume'):.0f}"
            )

            # Convert to DataFrame row
            bar_row = pd.DataFrame([bar_dict])

            # Append to real-time bars for this symbol
            if symbol in self._realtime_bars:
                self._realtime_bars[symbol] = pd.concat(
                    [self._realtime_bars[symbol], bar_row],
                    ignore_index=True
                )
            else:
                self._realtime_bars[symbol] = bar_row

            self._persist_dashboard_price_bar(symbol, bar_dict)

        except Exception as e:
            self.logger.error(f"Error handling completed bar for {symbol}: {e}", exc_info=True)
            if self.azure_runtime is not None:
                raise

    async def _flush_elapsed_bars(self) -> None:
        """
        Flush bars that have crossed time boundaries (quiet market handling).

        This is the TIME-TRIGGERED completion path that complements the existing
        TRADE-TRIGGERED completion. Called periodically from trading loop.

        Why needed:
        - Trade-triggered: Bar completes when first trade of NEXT minute arrives (fast)
        - Time-triggered: Bar completes after time boundary even if no trades (safety net)

        Example scenario:
        - 9:32:00 bar is building with trades at 9:32:05, 9:32:15, 9:32:30
        - Market goes quiet - NO trades arrive at 9:33:00+
        - Without this method: 9:32:00 bar never completes!
        - With this method: 9:32:00 bar completes within 1-60 seconds (guaranteed)

        Called every iteration of trading loop (1-60 seconds depending on mode).
        """
        from vibe.trading_bot.utils.datetime_utils import get_market_now

        try:
            current_time = get_market_now(self.market_scheduler)

            for symbol, aggregator in self.bar_aggregators.items():
                # Check if this aggregator has a bar that crossed time boundary
                # NOTE: flush_if_elapsed() already calls the callback if bar completes,
                # so we don't need to call _handle_completed_bar() here
                aggregator.flush_if_elapsed(current_time)

        except Exception as e:
            self.logger.error(f"Error flushing elapsed bars: {e}", exc_info=True)

    # Old Finnhub connection methods removed - now handled by provider system in warm-up phase

    async def _start_rest_polling(self):
        """
        Start polling loop for REST API providers (Polygon-style).

        Polls at different intervals based on whether we have open positions:
        - With positions: poll every 60 seconds (monitor closely)
        - No positions: poll every 300 seconds (reduce API calls)
        """
        if not isinstance(self.active_provider, RESTDataProvider):
            return

        self.logger.info("Starting REST API polling loop")

        try:
            while self._running and self.market_scheduler.is_market_open():
                try:
                    # Determine poll interval based on positions
                    positions = {}
                    if hasattr(self.exchange, "get_all_positions"):
                        positions = self.exchange.get_all_positions()
                    elif hasattr(self.exchange, "get_positions"):
                        maybe_positions = self.exchange.get_positions()
                        positions = await maybe_positions if hasattr(maybe_positions, "__await__") else maybe_positions
                    has_positions = len(positions) > 0
                    poll_interval = (
                        self.config.data.poll_interval_with_position if has_positions
                        else self.config.data.poll_interval_no_position
                    )

                    self.logger.debug(
                        f"Polling {self.active_provider.provider_name} "
                        f"(positions={has_positions}, interval={poll_interval}s)"
                    )

                    # Fetch latest bars for all symbols
                    bars = await self.active_provider.get_multiple_latest_bars(
                        symbols=self.active_symbols,
                        timeframe="5"  # 5-minute bars (Massive free tier supports 5min, not 1min)
                    )

                    # Process each bar
                    for symbol in self.active_symbols:
                        bar = bars.get(symbol)
                        await self._report_dependency_failure(
                            f"market_data:{symbol}",
                            None if bar else "No live bar returned by the provider",
                        )
                        if bar:
                            # Feed to bar aggregator (same as WebSocket flow)
                            aggregator = self.bar_aggregators.get(symbol)
                            if aggregator:
                                # Convert bar to trade format for aggregator
                                aggregator.add_trade(
                                    timestamp=bar['timestamp'],
                                    price=bar['close'],
                                    size=bar['volume']
                                )
                        else:
                            self.logger.warning(f"No bar data received for {symbol}")

                    # Wait before next poll
                    await self._sleep_until_shutdown(poll_interval, wake_for_stop=False)

                except Exception as e:
                    self.logger.error(f"Error during REST polling: {e}", exc_info=True)
                    for symbol in self.active_symbols:
                        await self._report_dependency_failure(
                            f"market_data:{symbol}", f"Polling failed ({type(e).__name__})",
                        )

                    # Try fallback to secondary provider
                    if self._shutdown_event.is_set():
                        break
                    if self.secondary_provider and self.active_provider != self.secondary_provider:
                        await self._switch_to_secondary_provider()

                    # Wait before retry
                    await self._sleep_until_shutdown(30, wake_for_stop=False)

        except asyncio.CancelledError:
            self.logger.info("REST polling task cancelled")
            raise
        except Exception as e:
            self.logger.error(f"Fatal error in REST polling: {e}", exc_info=True)
            raise

    async def _switch_to_secondary_provider(self):
        """Switch from primary to secondary provider on failure."""
        if not self.secondary_provider:
            self.logger.error("No secondary provider available for fallback")
            return

        self.logger.warning(
            f"Switching from {self.active_provider.provider_name} "
            f"to {self.secondary_provider.provider_name}"
        )

        # Disconnect primary
        try:
            await self.active_provider.disconnect()
        except Exception as e:
            self.logger.error(f"Error disconnecting primary provider: {e}")

        # Switch to secondary
        self.active_provider = self.secondary_provider

        # Connect secondary
        try:
            await self.active_provider.connect()

            if self.active_provider.connected:
                self.logger.info(f"[OK] Successfully switched to {self.active_provider.provider_name}")

                # If WebSocket, subscribe to symbols
                if isinstance(self.active_provider, WebSocketDataProvider):
                    for symbol in self.active_symbols:
                        await self.active_provider.subscribe(symbol)
                    self.active_provider.on_trade(self._handle_realtime_trade)
                    self.active_provider.on_error(self._handle_provider_error)

                # If REST, polling loop will handle it automatically
                elif isinstance(self.active_provider, RESTDataProvider):
                    self.logger.info("REST provider - will continue polling")
            else:
                self.logger.error("Secondary provider connected but status not set")

        except Exception as e:
            self.logger.error(f"Failed to connect to secondary provider: {e}", exc_info=True)

    async def _handle_provider_error(self, error_data: dict):
        """Handle errors from real-time data provider."""
        error_type = error_data.get("type", "unknown")
        message = error_data.get("message", "Unknown error")

        self.logger.error(f"Provider error ({error_type}): {message}")

        # If critical error, try secondary provider
        critical_errors = ["connection_error", "auth_error", "rate_limit", "gap_detected"]
        if error_type in critical_errors and self.secondary_provider:
            await self._switch_to_secondary_provider()

    async def run(self) -> None:
        """Own the main body and join retained cleanup, without self-joining."""
        if self._main_task is not None:
            raise RuntimeError("The trading main body cannot be started more than once")
        self._main_task = asyncio.current_task()
        self._run_body_finished.clear()
        try:
            if not self._shutdown_event.is_set():
                await self._run_trading_loop()
        finally:
            self._run_body_finished.set()
            await self.shutdown()

    async def _sleep_until_shutdown(self, seconds: float, *, wake_for_stop: bool = True) -> None:
        events = (self._shutdown_event, self._stop_requested) if wake_for_stop else (self._shutdown_event,)
        if any(event.is_set() for event in events):
            return
        waiters = [asyncio.create_task(event.wait()) for event in events]
        try:
            await asyncio.wait(waiters, timeout=max(0, seconds), return_when=asyncio.FIRST_COMPLETED)
        finally:
            for waiter in waiters:
                if not waiter.done():
                    waiter.cancel()
            await asyncio.gather(*waiters, return_exceptions=True)

    async def _run_trading_loop(self) -> None:
        """Run main trading loop.

        Continuously checks market hours, fetches data, generates signals,
        and executes trades until shutdown is triggered.
        """
        initialized = await self.initialize()
        if self.azure_runtime is not None and not initialized:
            set_readiness_blocker("azure_admission", "Azure component initialization failed")
            raise RuntimeError("Azure initialization failed; no trading loop is authorized")
        if self._shutdown_event.is_set():
            return

        # Start health API server for Docker healthcheck
        self._health_server_task = await start_health_server_task(
            host="0.0.0.0",
            port=self.config.health_check_port,
            shutdown_event=self._shutdown_event,
        )
        if self._shutdown_event.is_set():
            return
        self.logger.info(f"Health API server started on port {self.config.health_check_port}")

        # Mark bot as alive for healthcheck
        set_health_state(is_alive=True)

        self._running = True
        self.logger.info("Trading loop started")

        try:
            while not self._shutdown_event.is_set():
                management_stop_active = False
                try:
                    if (
                        self.azure_runtime is not None and not self._stop_requested.is_set()
                        and self.azure_runtime.session_finished(datetime.now(timezone.utc))
                    ):
                        self.logger.warning(
                            "Azure daily process window ended; fencing entries before broker reconciliation"
                        )
                        self.request_shutdown()
                        if self._shutdown_event.is_set():
                            break
                    if self._stop_requested.is_set() and not self._shutdown_event.is_set():
                        management_stop_active = True
                        if await self._prepare_azure_management_stop():
                            self._shutdown_event.set()
                            break
                        await self._trading_cycle(management_only=True)
                        self.health_monitor.check_heartbeat()
                        await self._sleep_until_shutdown(self._base_cycle_interval, wake_for_stop=False)
                        continue
                    # Check if we should send end-of-day summary
                    await self._check_and_send_daily_summary()

                    # Check if bot should be active (warm-up OR market open)
                    from vibe.trading_bot.utils.datetime_utils import get_market_now

                    if not self.market_scheduler.should_bot_be_active():
                        now = get_market_now(self.market_scheduler)

                        # If provider already disconnected, we've completed cooldown - just sleep until morning
                        if self.active_provider and not self.active_provider.connected:
                            # Calculate sleep time until next warm-up
                            # Use next_market_open() and subtract 5 min to ensure FUTURE time
                            next_open = self.market_scheduler.next_market_open()
                            target_time = next_open - timedelta(minutes=5)  # Warmup is 5 min before open

                            # Log once
                            if not self._market_closed_logged:
                                current_time = get_market_now(self.market_scheduler)
                                hours_until_warmup = (target_time - current_time).total_seconds() / 3600
                                self.logger.info(
                                    f"Market closed, sleeping until warm-up at {target_time.strftime('%Y-%m-%d %H:%M:%S %Z')} "
                                    f"({hours_until_warmup:.1f} hours). "
                                    f"Checking for shutdown every 5 minutes."
                                )
                                self._market_closed_logged = True

                            sleep_seconds = (target_time - get_market_now(
                                self.market_scheduler
                            )).total_seconds()
                            # Use shorter sleep in testing mode
                            max_sleep = 1 if self._testing_mode else 300
                            await self._sleep_until_shutdown(min(sleep_seconds, max_sleep))
                            continue

                        # Run cooldown phase (process final data, disconnect provider)
                        await self.cooldown_manager.execute()

                        # If cooldown complete, sleep until next warmup
                        if self.cooldown_manager.is_cooldown_complete():
                            sleep_seconds = self.cooldown_manager.calculate_sleep_until_warmup()
                            # Use next_market_open() and subtract 5 min to ensure FUTURE time
                            next_open = self.market_scheduler.next_market_open()
                            target_time = next_open - timedelta(minutes=5)  # Warmup is 5 min before open

                            # Log sleep message once (avoid spam)
                            if sleep_seconds > 0 and self.cooldown_manager.should_log_sleep_message():
                                self.logger.info(
                                    f"Market closed, sleeping until warm-up at {target_time.strftime('%Y-%m-%d %H:%M:%S %Z')} "
                                    f"({sleep_seconds/3600:.1f} hours). "
                                    f"Checking for shutdown every 5 minutes."
                                )

                            # Check for shutdown every 5 minutes (or 1s in testing mode)
                            max_sleep = 1 if self._testing_mode else 300
                            await self._sleep_until_shutdown(min(sleep_seconds, max_sleep))

                        continue

                    # Bot is active - check if warm-up phase or trading
                    if self.market_scheduler.is_warmup_phase():
                        # Pre-market warm-up phase (9:25-9:30 AM)
                        self.logger.info("Entering pre-market warm-up phase...")

                        # Reset cooldown from previous day
                        self.cooldown_manager.reset()

                        self._warmup_ready = await self.warmup_manager.execute()

                        # Sleep until market actually opens
                        market_open = self.market_scheduler.get_open_time()
                        if market_open:
                            now = get_market_now(self.market_scheduler)
                            sleep_until_open = (market_open - now).total_seconds()

                            if sleep_until_open > 0:
                                self.logger.info(
                                    f"Warm-up complete. Waiting {sleep_until_open:.0f}s "
                                    f"until market open at {market_open.strftime('%H:%M:%S')}..."
                                )
                                # Use shorter sleep in testing mode
                                max_sleep = 1 if self._testing_mode else sleep_until_open
                                await self._sleep_until_shutdown(max_sleep)

                        continue

                    elif self.market_scheduler.is_market_open():
                        # If bot started during market hours, run warmup (without Discord notification)
                        # Note: Warmup phase handles all state reset (bars, flags, stats, etc.)
                        if (
                            not self._warmup_ready
                            or (self.primary_provider and not self.primary_provider.connected)
                            or (
                                isinstance(self.exchange, InteractiveBrokersExecutionEngine)
                                and not self.exchange.broker.ib.isConnected()
                            )
                        ):
                            self.logger.info(
                                "Warm-up or connection recovery required during market hours"
                            )
                            self._warmup_ready = await self.warmup_manager.execute(
                                send_notification=False
                            )
                            if not self._warmup_ready:
                                self.logger.error(
                                    "Warm-up failed; trading cycle is blocked until dependencies recover"
                                )
                                await self._sleep_until_shutdown(1 if self._testing_mode else 60)
                                continue

                        # Run trading cycle
                        success = await self._trading_cycle()

                    # Update failure counter
                    if success:
                        self._consecutive_failures = 0
                    else:
                        self._consecutive_failures += 1

                    # Heartbeat
                    self.health_monitor.check_heartbeat()

                    # Calculate sleep interval with exponential backoff
                    sleep_interval = self._calculate_sleep_interval()

                    if self._consecutive_failures > 0:
                        self.logger.warning(
                            f"Consecutive failures: {self._consecutive_failures}, "
                            f"sleeping for {sleep_interval}s before retry"
                        )

                    await self._sleep_until_shutdown(sleep_interval)

                except asyncio.CancelledError:
                    self.logger.info("Trading loop cancelled")
                    break
                except Exception as e:
                    self.logger.error(f"Error in trading cycle: {e}", exc_info=True)
                    self.health_monitor.record_error("trading_cycle")
                    self._consecutive_failures += 1
                    # Use exponential backoff on errors too
                    backoff = min(5 * (2 ** min(self._consecutive_failures, 5)), 300)
                    self.logger.info(f"Backing off for {backoff}s after error")
                    await self._sleep_until_shutdown(
                        backoff, wake_for_stop=not management_stop_active,
                    )

        finally:
            self._running = False

    def _has_active_positions(self) -> bool:
        """Check if we have any active positions.

        Engines with a synchronous position list (mock) are asked directly;
        otherwise (IBKR, whose positions are async) local state decides:
        tracked positions, broker positions seen this cycle (including
        untracked ones), broker-side stops, pending entries and closes.

        Returns:
            True if any positions are open, False otherwise
        """
        get_positions = getattr(self.exchange, "get_positions", None)
        if get_positions is not None:
            try:
                return len(get_positions()) > 0
            except Exception as e:
                self.logger.debug(f"Error checking positions: {e}")
                # On error, assume we have positions (conservative approach)
                return True
        executor = self.trade_executor
        return bool(
            (self.strategy is not None and self.strategy.positions)
            or self._broker_position_symbols
            or (
                executor is not None
                and (
                    executor._active_protective
                    or executor._pending_entries
                    or executor._pending_closes
                )
            )
        )

    def _log_strategy_events(
        self,
        symbol: str,
        signal_value: int,
        metadata: Dict[str, Any],
    ) -> None:
        """
        Smart event-based logging for strategy evaluation.

        Only logs interesting events to avoid spam:
        - ORB establishment (once per day per symbol)
        - Price approaching breakout levels (within 0.5%)
        - Breakout detected but rejected by filters
        - Signal generated (handled by caller)

        Args:
            symbol: Trading symbol
            signal_value: Signal value (1=long, -1=short, 0=no signal)
            metadata: Strategy metadata dict
        """
        # Check if we have ORB data in metadata
        if "orb_high" not in metadata or "orb_low" not in metadata:
            return

        orb_high = metadata.get("orb_high", 0)
        orb_low = metadata.get("orb_low", 0)
        orb_range = metadata.get("orb_range", 0)
        current_price = metadata.get("current_price", 0)

        # Get current date for tracking
        from datetime import datetime
        current_date = datetime.now().date().isoformat()

        # Event 1: Log ORB establishment once per day per symbol
        if symbol not in self._orb_logged_today or self._orb_logged_today[symbol] != current_date:
            self.logger.info(
                f"[ORB] {symbol}: Opening range established "
                f"${orb_low:.2f}-${orb_high:.2f} (range: ${orb_range:.2f})"
            )
            self._orb_logged_today[symbol] = current_date

        # Event 2: Price approaching breakout (within 0.5%, but don't spam)
        price_position = metadata.get("price_position", "")
        distance_to_high = metadata.get("distance_to_high_pct", 100)
        distance_to_low = metadata.get("distance_to_low_pct", 100)

        # Approaching high breakout
        if price_position == "within_range" and 0 < distance_to_high < 0.5:
            # Only log if we haven't logged in the last 5 minutes (300 seconds)
            last_approach = self._last_approach_logged.get(f"{symbol}_high", 0)
            if datetime.now().timestamp() - last_approach > 300:
                self.logger.info(
                    f"[ORB] {symbol}: Price approaching HIGH breakout - "
                    f"Current: ${current_price:.2f}, Breakout: ${orb_high:.2f} "
                    f"({distance_to_high:.2f}% away)"
                )
                self._last_approach_logged[f"{symbol}_high"] = datetime.now().timestamp()

        # Approaching low breakout
        elif price_position == "within_range" and 0 < distance_to_low < 0.5:
            last_approach = self._last_approach_logged.get(f"{symbol}_low", 0)
            if datetime.now().timestamp() - last_approach > 300:
                self.logger.info(
                    f"[ORB] {symbol}: Price approaching LOW breakout - "
                    f"Current: ${current_price:.2f}, Breakout: ${orb_low:.2f} "
                    f"({distance_to_low:.2f}% away)"
                )
                self._last_approach_logged[f"{symbol}_low"] = datetime.now().timestamp()

        # Event 3: Breakout detected but rejected by filters
        if signal_value == 0 and price_position in ["above_high", "below_low"]:
            reason = metadata.get("reason", "unknown")
            reason_detail = metadata.get("reason_detail", "")

            # Only log interesting rejection reasons (not repetitive ones)
            interesting_reasons = {
                "after_entry_cutoff_time",
                "insufficient_volume",
                "position_already_open",
                "weak_breakout_candle",
            }

            if reason in interesting_reasons:
                # Avoid logging the same rejection multiple times
                last_rejection = self._last_approach_logged.get(f"{symbol}_rejection_{reason}", 0)
                if datetime.now().timestamp() - last_rejection > 600:  # 10 minutes
                    breakout_type = "HIGH" if price_position == "above_high" else "LOW"
                    detail_str = f" ({reason_detail})" if reason_detail else ""

                    self.logger.info(
                        f"[ORB] {symbol}: {breakout_type} breakout detected at ${current_price:.2f} "
                        f"but REJECTED - Reason: {reason}{detail_str}"
                    )
                    self._last_approach_logged[f"{symbol}_rejection_{reason}"] = datetime.now().timestamp()

    def _resting_entries_due(self) -> bool:
        """Whether some symbol still awaits today's resting-stop pair before the cutoff."""
        policy = getattr(getattr(self.ruleset, "strategy", None), "entry_order", None)
        if policy is None or policy.type != "resting_stop":
            return False
        from vibe.trading_bot.utils.datetime_utils import get_market_now

        now = get_market_now(self.market_scheduler)
        if now >= self._market_datetime(now.date(), self.ruleset.strategy.entry_cutoff_time):
            return False
        return any(
            self._entry_attempt_count(symbol, now.date()) < 1
            for symbol in self.active_symbols
        )

    def _calculate_sleep_interval(self) -> int:
        """Calculate sleep interval with exponential backoff on failures.

        Optimizes interval based on position status:
        - With active positions: 60s (active monitoring)
        - No positions: 300s (idle, less frequent checks)

        Returns:
            Sleep interval in seconds
        """
        # Check if we're in failure/backoff mode
        if self._consecutive_failures > 0:
            # Check if we've exceeded max failures
            if self._consecutive_failures >= self._max_consecutive_failures:
                self.logger.error(
                    f"Exceeded max consecutive failures ({self._max_consecutive_failures}). "
                    f"Pausing for {self._max_backoff_seconds}s. "
                    "This may indicate a persistent issue (e.g., no market data available)."
                )
                return self._max_backoff_seconds

            # Exponential backoff: base * 2^failures, capped at max
            backoff = min(
                self._base_cycle_interval * (2 ** self._consecutive_failures),
                self._max_backoff_seconds
            )
            return int(backoff)

        # No failures - choose the interval deliberately.
        from vibe.trading_bot.utils.datetime_utils import get_market_now

        now = get_market_now(self.market_scheduler)
        window = self._resting_window(now)
        if window is not None and self._resting_entries_due():
            or_end, _cutoff = window
            if now < or_end:
                # Wake right after the opening range ends: placement latency
                # turns ordinary breakouts into late fills.
                return max(
                    1,
                    min(
                        self._idle_cycle_interval,
                        math.ceil((or_end - now).total_seconds()) + self.RESTING_WAKE_DELAY_S,
                    ),
                )
            if now < or_end + timedelta(seconds=self.RESTING_FAST_POLL_WINDOW_S):
                return 1 if self._testing_mode else self.RESTING_FAST_POLL_S

        has_positions = self._has_active_positions()

        if has_positions:
            self.logger.debug(f"Active positions detected, using {self._base_cycle_interval}s interval")
            return self._base_cycle_interval
        if window is None and self.market_scheduler.is_market_open():
            # Signal-driven rulesets evaluate every completed bar; they have
            # always polled at the base cadence while the market is open.
            return self._base_cycle_interval
        else:
            self.logger.info(
                f"No active positions, using idle interval: {self._idle_cycle_interval}s "
                f"(checking for entry signals)"
            )
            return self._idle_cycle_interval

    async def _ensure_daily_atr(self, symbol: str, bar_timestamp: Any) -> None:
        """Cache today's open-known daily ATR for an ATR take-profit.

        The trading cycle fetches one day of bars, too few for the daily ATR,
        so it is computed once per symbol per session from ~35 calendar days.
        If it still cannot be computed the strategy refuses the entry.
        """
        if bar_timestamp is None:
            return
        stamp = pd.Timestamp(bar_timestamp)
        stamp = (
            stamp.tz_localize("America/New_York")
            if stamp.tzinfo is None
            else stamp.tz_convert("America/New_York")
        )
        trading_date = stamp.date()
        if self.strategy.has_daily_atr(symbol, trading_date):
            return
        attempts = self._daily_atr_attempts.get((symbol, trading_date), 0)
        if attempts >= 3:
            return
        self._daily_atr_attempts[(symbol, trading_date)] = attempts + 1
        period = self.strategy.config.take_profit_atr_period
        try:
            history = await self.data_manager.get_data(symbol=symbol, timeframe="5m", days=35)
            value = None
            if history is not None and not history.empty:
                with_atr = add_daily_atr(history, period)
                local_dates = pd.Series(
                    [d.date() for d in _daily_atr_bar_timestamps(with_atr)]
                )
                today = with_atr[daily_atr_column(period)].to_numpy()[
                    (local_dates == trading_date).to_numpy()
                ]
                if len(today) and not pd.isna(today[-1]):
                    value = float(today[-1])
            self.strategy.set_daily_atr(symbol, trading_date, value)
            if value is None:
                self.logger.error(
                    f"[ATR TP] {symbol}: daily ATR({period}) unavailable for {trading_date}; "
                    "entries will be refused"
                )
            else:
                self.logger.info(f"[ATR TP] {symbol}: daily ATR({period}) = {value:.4f} for {trading_date}")
        except Exception as e:
            self.logger.error(
                f"[ATR TP] {symbol}: failed to compute daily ATR: {e}; entries will be refused",
                exc_info=True,
            )

    async def _trading_cycle(self, *, management_only: bool = False) -> bool:
        """Execute one trading cycle: fetch data, generate signals, execute trades.

        Returns:
            True if cycle completed successfully, False if data fetch failed
        """
        successful_fetches = 0
        try:
            # Start REST polling if needed and market is open
            if isinstance(self.active_provider, RESTDataProvider):
                market_open = self.market_scheduler.is_market_open()
                if market_open and (not self._polling_task or self._polling_task.done()):
                    self._polling_task = asyncio.create_task(self._start_rest_polling())
                    self.logger.info("Started REST API polling task")

            # 1. Fetch fresh data for all symbols
            # During market hours with a live provider active, don't use Yahoo Finance fallback
            # (Yahoo is 15-min delayed and would interfere with real-time data)
            market_open = self.market_scheduler.is_market_open()
            await self._enforce_account_risk_limits()
            if not management_only and not self._stop_requested.is_set() and self._resting_entries_due():
                await self._place_due_resting_entries()
            realtime_provider_active = bool(
                self.active_provider
                and self.active_provider.connected
                and self.active_provider.is_real_time
            )

            allow_yfinance = not (market_open and realtime_provider_active)

            if market_open and not allow_yfinance:
                self.logger.debug(
                    f"Market is open and {self.active_provider.provider_name} is active - relying on real-time data"
                )

            symbol_timings: List[tuple[str, float]] = []
            loop_started = time.perf_counter()
            for symbol in self._symbols_in_priority_order():
                symbol_timings.append((symbol, time.perf_counter()))
                try:
                    # Fetch historical data from Yahoo (includes yesterday + today with staleness check)
                    # During market hours with a live provider, disable yfinance fallback
                    bars = await self.data_manager.get_data(
                        symbol=symbol,
                        timeframe="5m",
                        days=1,
                        allow_yfinance_fallback=allow_yfinance,
                    )

                    if bars is None or bars.empty:
                        # Only log on first few failures, then reduce verbosity
                        if self._consecutive_failures < 3:
                            self.logger.warning(f"No bars fetched for {symbol}")
                        continue

                    # If we have real-time bars from a live provider, append them
                    if symbol in self._realtime_bars and not self._realtime_bars[symbol].empty:
                        realtime_bars = self._realtime_bars[symbol]

                        # Detect data gap between yfinance (delayed) and real-time provider data
                        if "timestamp" in bars.columns and not bars.empty:
                            import pytz
                            last_yf_bar = pd.to_datetime(bars.iloc[-1]["timestamp"])
                            first_rt_bar = pd.to_datetime(realtime_bars.iloc[0]["timestamp"])

                            # Ensure timezone awareness
                            if last_yf_bar.tzinfo is None:
                                last_yf_bar = pytz.utc.localize(last_yf_bar)
                            if first_rt_bar.tzinfo is None:
                                first_rt_bar = pytz.utc.localize(first_rt_bar)

                            gap_minutes = (first_rt_bar - last_yf_bar).total_seconds() / 60

                            # Expected gap is 5 minutes (one bar interval)
                            # If gap > 10 minutes, we're missing data
                            # Note: This happens when bot restarts during market hours due to yfinance 15-min delay.
                            # Consider keeping bot running or using Finnhub REST API for backfill.
                            if gap_minutes > 10:
                                self.logger.warning(
                                    f"[DATA GAP] {symbol}: {gap_minutes:.1f} minute gap between "
                                    f"yfinance (last: {last_yf_bar.strftime('%H:%M:%S')}) and "
                                    f"realtime (first: {first_rt_bar.strftime('%H:%M:%S')})"
                                )

                        # Combine historical (Yahoo) + real-time provider bars
                        bars = pd.concat([bars, realtime_bars], ignore_index=True)

                        # Remove duplicates based on timestamp (prefer real-time data)
                        if "timestamp" in bars.columns:
                            bars = bars.drop_duplicates(subset=["timestamp"], keep="last")
                            bars = bars.sort_values("timestamp").reset_index(drop=True)

                            # CRITICAL: Ensure timestamp is datetime (fixes dtype issues from stale cache)
                            if not pd.api.types.is_datetime64_any_dtype(bars["timestamp"]):
                                self.logger.warning(
                                    f"[DTYPE FIX] {symbol}: timestamp column is {bars['timestamp'].dtype}, converting to datetime"
                                )
                                bars["timestamp"] = pd.to_datetime(bars["timestamp"], utc=True)

                        self.logger.info(
                            f"[HYBRID DATA] {symbol}: Combined {len(bars) - len(realtime_bars)} "
                            f"yfinance bars + {len(realtime_bars)} real-time provider bars"
                        )

                    # Successfully fetched data
                    successful_fetches += 1

                    # 2. Calculate technical indicators (ATR required for strategy)
                    try:
                        # Calculate ATR_14 using the incremental indicator engine
                        self.logger.info(f"Calculating indicators for {symbol} ({len(bars)} bars)...")

                        bars = self.indicator_engine.update(
                            df=bars,
                            start_idx=0,
                            indicators=[{"name": "atr", "params": {"length": 14}}],
                            symbol=symbol,
                            timeframe="5m",
                        )

                        if "ATR_14" in bars.columns:
                            # Count how many bars have valid ATR (non-null)
                            valid_atr_count = bars["ATR_14"].notna().sum()
                            self.logger.info(
                                f"ATR_14 calculated for {symbol}: {valid_atr_count}/{len(bars)} bars have valid values"
                            )
                        else:
                            self.logger.error(
                                f"CRITICAL: ATR_14 column not added to DataFrame for {symbol}! "
                                f"Strategy evaluation will fail."
                            )
                            self.health_monitor.record_error(f"indicators_{symbol}")

                    except Exception as e:
                        # DO NOT CATCH SILENTLY - Log as ERROR with traceback
                        self.logger.error(
                            f"CRITICAL: Failed to calculate indicators for {symbol}: {e}",
                            exc_info=True
                        )
                        self.health_monitor.record_error(f"indicators_{symbol}")
                        # Continue without indicators - strategy will return early with error

                    # 3. Generate signals using incremental method (for real-time trading)
                    if bars.empty or len(bars) == 0:
                        self.logger.debug(f"Empty bars for {symbol}, skipping signal generation")
                        continue

                    # Get the latest bar for incremental signal generation
                    current_bar = bars.iloc[-1].to_dict()
                    self._latest_bar_prices[symbol] = float(current_bar.get("close", 0.0))
                    current_bar_timestamp = _as_aware_datetime(
                        current_bar.get("timestamp")
                    )
                    if (
                        self.trade_executor is not None
                        and current_bar_timestamp is not None
                    ):
                        await self.trade_executor.advance_pending_entry_bar(
                            symbol,
                            current_bar_timestamp,
                        )

                    if management_only or self._stop_requested.is_set():
                        continue

                    if getattr(self.strategy, "needs_daily_atr", False):
                        await self._ensure_daily_atr(symbol, current_bar.get("timestamp"))

                    # Generate signal for current bar with historical context
                    signal_value, signal_metadata = self.strategy.generate_signal_incremental(
                        symbol=symbol,
                        current_bar=current_bar,
                        df_context=bars,
                        reject_retraced_wick=True,
                    )

                    # Log strategy evaluation issues at INFO level for visibility
                    reason = signal_metadata.get('reason', None)
                    if reason == 'insufficient_data':
                        self.logger.warning(
                            f"[STRATEGY] {symbol}: Insufficient data - "
                            f"missing ATR_14 or empty context. Strategy cannot evaluate."
                        )
                    elif reason and signal_value == 0:
                        # Log no-signal reasons at info level for visibility
                        self.logger.info(
                            f"[STRATEGY] {symbol}: No signal - {reason}"
                        )

                    # Smart logging based on metadata
                    self._log_strategy_events(symbol, signal_value, signal_metadata)

                    # Update daily statistics
                    self._update_daily_stats(symbol, signal_value, signal_metadata)

                    entry_policy = getattr(
                        getattr(self.ruleset, "strategy", None),
                        "entry_order",
                        None,
                    )
                    if entry_policy is not None and entry_policy.type == "resting_stop":
                        # Resting stops never act on a completed-bar signal:
                        # both edges rest from the end of the opening range
                        # (placed by _place_due_resting_entries).
                        continue

                    # 4. Execute trade if we have a signal
                    if signal_value != 0:  # 1=long, -1=short, 0=no signal
                        broker_position = await self.exchange.get_position(symbol)
                        if broker_position is not None and broker_position.quantity != 0:
                            self.logger.warning(
                                f"[STRATEGY] {symbol}: No signal - carryover_position_active "
                                f"({broker_position.side} {broker_position.quantity}). "
                                "New entries are blocked until the position is flattened."
                            )
                            continue

                        entry_policy = getattr(
                            getattr(self.ruleset, "strategy", None),
                            "entry_order",
                            None,
                        )
                        trading_date = signal_metadata.get("orb_trading_date")
                        if trading_date is None:
                            trading_date = (
                                current_bar_timestamp.astimezone(
                                    self.market_scheduler.timezone
                                ).date()
                                if current_bar_timestamp is not None
                                else datetime.now(
                                    self.market_scheduler.timezone
                                ).date()
                            )
                        max_attempts = (
                            entry_policy.max_attempts_per_day
                            if entry_policy is not None
                            else 1
                        )
                        if self._entry_attempt_count(symbol, trading_date) >= max_attempts:
                            self.logger.info(
                                "[STRATEGY] %s: No entry - max_entry_attempts_reached (%s)",
                                symbol,
                                max_attempts,
                            )
                            continue
                        if (
                            self.trade_executor is not None
                            and self.trade_executor.has_pending_entry(symbol)
                        ):
                            self.logger.info(
                                "[STRATEGY] %s: No entry - entry_order_already_pending",
                                symbol,
                            )
                            continue

                        tp = signal_metadata.get('take_profit')
                        rr = signal_metadata.get('risk_reward')
                        tp_str = f"${tp:.2f}" if tp is not None else "none"
                        rr_str = f"{rr:.1f}" if rr is not None else "n/a"
                        self.logger.info(
                            f"[SIGNAL] {symbol}: {signal_metadata.get('signal', 'unknown').upper()} at "
                            f"${signal_metadata.get('current_price', 0):.2f} "
                            f"(ORB: ${signal_metadata.get('orb_low', 0):.2f}-${signal_metadata.get('orb_high', 0):.2f}, "
                            f"TP: {tp_str}, "
                            f"SL: ${signal_metadata.get('stop_loss', 0):.2f}, "
                            f"R/R: {rr_str})"
                        )
                        # Execute trade via TradeExecutor
                        try:
                            entry_price = signal_metadata.get('current_price', 0.0)
                            stop_price = signal_metadata.get('stop_loss', 0.0)
                            # Sizing is logged by TradeExecutor ([SIZING]) from
                            # the real sizer result, not estimated here.
                            entry_order_intent = self._build_entry_order_intent(
                                signal_value=signal_value,
                                current_bar=current_bar,
                                trading_date=trading_date,
                            )
                            if not self._entry_dependencies_available(symbol):
                                continue
                            result = await self.trade_executor.execute_signal(
                                symbol=symbol,
                                signal=signal_value,
                                entry_price=entry_price,
                                stop_price=stop_price,
                                take_profit=signal_metadata.get('take_profit'),
                                strategy_name=self.strategy.config.name,
                                entry_order=entry_order_intent,
                            )
                            if result.order_id and (result.success or result.pending):
                                self._record_entry_attempt(symbol, trading_date)

                            if result.success:
                                # Use actual fill price from exchange (includes slippage).
                                # Falls back to bar close price if avg_price unavailable.
                                actual_fill_price = result.avg_price if result.avg_price > 0 else entry_price
                                slippage_dollars = (actual_fill_price - entry_price) * int(result.position_size)
                                commission_est = actual_fill_price * int(result.position_size) * 0.001
                                position_cost = actual_fill_price * int(result.position_size)
                                self.logger.info(
                                    f"[TRADE ENTRY] {symbol}: {int(result.position_size)} shares | "
                                    f"Bar: ${entry_price:.2f} | Fill: ${actual_fill_price:.2f} | "
                                    f"Slippage: ${slippage_dollars:+.2f} | Commission: ~${commission_est:.2f} | "
                                    f"Position cost: ${position_cost:.2f}"
                                )
                                self._daily_stats["trades_executed"] += 1

                                from vibe.trading_bot.utils.datetime_utils import get_market_now
                                entry_time = get_market_now(self.market_scheduler)
                                await self._persist_dashboard_trade_entry(
                                    symbol=symbol,
                                    order_id=result.order_id,
                                    signal_value=signal_value,
                                    quantity=result.position_size,
                                    entry_price=actual_fill_price,
                                    entry_time=entry_time,
                                )

                                # Log account state after fill to track cash/equity impact
                                try:
                                    _acct = await self.exchange.get_account()
                                    self.logger.info(
                                        f"[ACCOUNT] After entry: Cash=${_acct.cash:.2f} | "
                                        f"Equity=${_acct.equity:.2f} | "
                                        f"P&L vs start: ${_acct.equity - self.config.trading.initial_capital:+.2f}"
                                    )
                                except Exception as _acct_err:
                                    self.logger.warning(f"Could not read account state after entry: {_acct_err}")

                                # Wire position into strategy tracking using actual fill price
                                trade_side = "buy" if signal_value == 1 else "sell"
                                self.strategy.track_position(
                                    symbol=symbol,
                                    side=trade_side,
                                    entry_price=actual_fill_price,
                                    take_profit=signal_metadata.get("take_profit"),
                                    stop_loss=stop_price,
                                    timestamp=entry_time,
                                    quantity=result.position_size,
                                    trailing_stop=(
                                        self.ruleset.exit.trailing_stop.model_dump()
                                        if self.ruleset and self.ruleset.exit.trailing_stop
                                        else None
                                    ),
                                )
                                if hasattr(self.strategy, "mark_traded_today"):
                                    trading_date = signal_metadata.get("orb_trading_date") or entry_time.date()
                                    self.strategy.mark_traded_today(symbol, trading_date)

                            elif result.pending:
                                pending = self.trade_executor.get_pending_entry(
                                    result.order_id
                                )
                                self.logger.info(
                                    "[ENTRY PENDING] %s: order=%s trigger=$%.2f expiry_bars=%s",
                                    symbol,
                                    result.order_id,
                                    entry_order_intent.trigger_price,
                                    pending.get("expiry_bars") if pending else None,
                                )
                            else:
                                self.logger.warning(
                                    f"[TRADE] {symbol}: Execution failed — {result.reason}"
                                )

                        except Exception as e:
                            self.logger.error(
                                f"Failed to execute signal for {symbol}: {e}",
                                exc_info=True
                            )
                            self.health_monitor.record_error("execution")

                except Exception as e:
                    # Only log full traceback on first few failures
                    if self._consecutive_failures < 3:
                        self.logger.error(f"Error processing {symbol}: {e}", exc_info=True)
                    else:
                        self.logger.debug(f"Error processing {symbol}: {e}")
                    self.health_monitor.record_error(f"data_{symbol}")

            self._log_cycle_timings(symbol_timings, loop_started, time.perf_counter())

            # Monitor open positions for stop-loss, take-profit, and EOD exits
            await self._monitor_open_positions()

            # Check if ORB notification should be sent (after all symbols evaluated)
            await self._check_and_send_orb_notification()

            # Flush any bars that crossed time boundaries (quiet market handling)
            # This is the TIME-TRIGGERED completion path (complements trade-triggered)
            await self._flush_elapsed_bars()

            # Persist account/position snapshot at the trading-cycle polling cadence.
            await self._persist_dashboard_account_and_positions(reason="poll")

            # Return success if we got data for at least one symbol
            return successful_fetches > 0

        except Exception as e:
            self.logger.error(f"Trading cycle error: {e}", exc_info=True)
            return False

    async def _enforce_account_risk_limits(self) -> None:
        """Apply the account-level daily loss limit (``portfolio:`` rulesets only).

        On breach: cancel every pending entry, flatten every position, block
        entries until the next session, and alert. While halted, any position
        that is still open (a close that did not complete) is retried.

        Failures here never abort the trading cycle: exits must still run. A
        failed evaluation blocks entries (fail-closed) until one succeeds.
        """
        risk_manager = self.portfolio_risk_manager
        if risk_manager is None or self.trade_executor is None:
            return
        if self._ib_upstream_error is not None:
            await self._report_dependency_failure(
                "ib_upstream", f"IB upstream unavailable (code {self._ib_upstream_error})",
            )
        try:
            risk_manager.evaluation_error = await self._evaluate_account_risk_limits(
                risk_manager
            )
        except Exception as exc:
            risk_manager.evaluation_error = f"{type(exc).__name__}: {exc}"
            self.logger.error(
                "[RISK] Account risk evaluation failed; entries blocked until it succeeds: %s",
                risk_manager.evaluation_error,
                exc_info=True,
            )
        if self._ib_upstream_error is not None and risk_manager.evaluation_error is None:
            risk_manager.evaluation_error = "IB upstream recovery is not verified"
        await self._report_dependency_failure(
            "account_risk",
            "Account risk evaluation unavailable; new entries are blocked"
            if risk_manager.evaluation_error is not None else None,
        )

    async def _evaluate_account_risk_limits(
        self, risk_manager: PortfolioRiskManager
    ) -> Optional[str]:
        """One daily-loss evaluation; returns why it could not run, else None."""
        from vibe.trading_bot.utils.datetime_utils import get_market_now

        now = get_market_now(self.market_scheduler)
        # A new date without a warm-up drops yesterday's E0, which blocks
        # entries rather than sizing today off a stale snapshot.
        risk_manager.begin_session(now.date())

        if risk_manager.halted_reason == DAILY_LOSS_LIMIT:
            if await self.trade_executor.account_positions():
                await self.trade_executor.cancel_all_pending_entries()
                await self._flatten_all_positions(DAILY_LOSS_LIMIT)
            return

        if risk_manager.account_base_currency == "CAD" or (
            risk_manager.snapshot is not None
            and risk_manager.snapshot.native_equity_currency == "CAD"
        ):
            try:
                risk_manager.require_observed_cad_policy()
            except ValueError as exc:
                self.logger.error("[RISK] %s", exc, exc_info=True)
                return str(exc)

        if risk_manager.config.daily_loss_limit_pct is None or risk_manager.session_equity is None:
            return
        account = await self.exchange.get_account()
        current_equity = net_liquidation(account)
        if current_equity is None:
            # A missing NetLiquidation is a data problem, not a loss. Keep the
            # current state, and keep entries blocked until a cycle actually
            # evaluates the limit.
            self.logger.warning(
                "[RISK] Daily loss check skipped: NetLiquidation unavailable (%r)",
                account.broker_equity,
            )
            return NET_LIQUIDATION_UNAVAILABLE
        valuation = await risk_manager.prepare_valuation(account, self.exchange)
        if valuation is not None and valuation.account_base_currency == "CAD":
            risk_manager.require_observed_cad_policy(valuation)
        current_equity = risk_manager.current_equity(account, valuation)
        if self._ib_upstream_error is None:
            await self._report_dependency_failure("ib_upstream", None)
        risk_currency = "USD" if valuation else account.equity_currency
        status = risk_manager.check_daily_loss(current_equity, risk_currency)
        if not status.triggered:
            return

        detail = (
            f"session P&L {status.pnl:+,.2f} <= limit {status.limit:+,.2f} "
            f"(E0 {status.session_equity:,.2f}, NLV {status.current_equity:,.2f}; "
            f"currency={risk_currency or 'unknown'}; "
            f"basis={'observed broker totals; embedded mark time/error unknown' if valuation and valuation.account_base_currency == 'CAD' else 'broker NLV'})"
        )
        self.logger.error("[RISK] Daily loss limit reached: %s", detail)
        risk_manager.halt(DAILY_LOSS_LIMIT, detail)
        cancelled = await self.trade_executor.cancel_all_pending_entries()
        flattened = await self._flatten_all_positions(DAILY_LOSS_LIMIT)

        webhook_url = self.config.notifications.discord_webhook_url
        if not webhook_url:
            self.logger.error("Daily loss alert not sent: Discord webhook not configured")
            return
        try:
            async with discord_notification_context(webhook_url) as notifier:
                await notifier.send_risk_alert(
                    RiskAlertPayload(
                        event_type="DAILY_LOSS_LIMIT",
                        timestamp=now,
                        session_date=now.date().isoformat(),
                        message=(
                            "The session loss reached the daily limit; new entries are halted. "
                            "Pending-entry cancellation and ownership-safe position closes "
                            "were attempted. Submitted closes may remain in flight; "
                            "account flatness is not confirmed."
                        ),
                        session_equity=status.session_equity,
                        currency=risk_currency,
                        current_equity=status.current_equity,
                        pnl=status.pnl,
                        limit=status.limit,
                        cancelled_entries=len(cancelled),
                        flattened_symbols=flattened,
                        version=BUILD_VERSION,
                    )
                )
        except Exception as exc:
            self.logger.error("Failed to send daily loss alert: %s", exc, exc_info=True)

    async def _flatten_all_positions(self, exit_reason: str) -> List[str]:
        """Close every open broker position at market; returns symbols submitted."""
        flattened: List[str] = []
        try:
            positions = await self.trade_executor.account_positions()
        except Exception as exc:
            self.logger.error("Cannot list positions to flatten: %s", exc, exc_info=True)
            return flattened
        for symbol, position in positions.items():
            if self.trade_executor.has_pending_close(symbol):
                # A close is already in flight; resubmitting would only log a
                # failure (and could re-notify) every cycle.
                continue
            try:
                tracked = self.strategy.get_position(symbol) if self.strategy else None
                if tracked is not None:
                    result = await self._close_position_with_notification(
                        symbol,
                        tracked,
                        float(position.current_price),
                        exit_reason,
                    )
                else:
                    self._pending_exit_reasons[symbol] = exit_reason
                    result = await self.trade_executor._close_position(
                        symbol, exit_reason=exit_reason
                    )
                if not result.order_id:
                    self._pending_exit_reasons.pop(symbol, None)
                    self.logger.error("[RISK] Flatten %s failed: %s", symbol, result.reason)
                    continue
                flattened.append(symbol)
            except Exception as exc:
                self.logger.error("[RISK] Flatten %s failed: %s", symbol, exc, exc_info=True)
        return flattened

    def _log_cycle_timings(
        self,
        starts: List[tuple[str, float]],
        loop_started: float,
        loop_finished: float,
    ) -> Dict[str, float]:
        """Log how long the per-symbol data/signal loop took (ms per symbol).

        With several symbols the loop must finish well within one bar; this
        line is how that is verified in production logs.
        """
        timings: Dict[str, float] = {}
        for index, (symbol, started) in enumerate(starts):
            ended = starts[index + 1][1] if index + 1 < len(starts) else loop_finished
            timings[symbol] = (ended - started) * 1000.0
        total_ms = (loop_finished - loop_started) * 1000.0
        bar_ms = pd.Timedelta(self._bar_interval).total_seconds() * 1000.0
        slowest = max(timings.items(), key=lambda item: item[1]) if timings else ("-", 0.0)
        log = self.logger.warning if total_ms > 0.5 * bar_ms else self.logger.info
        log(
            "[CYCLE] %d symbols in %.0f ms (%.1f%% of a %s bar; slowest %s %.0f ms) %s",
            len(timings),
            total_ms,
            100.0 * total_ms / bar_ms if bar_ms else 0.0,
            self._bar_interval,
            slowest[0],
            slowest[1],
            {symbol: round(ms) for symbol, ms in timings.items()},
        )
        return timings

    async def _monitor_open_positions(self) -> None:
        """Check all open positions for stop-loss, take-profit, and EOD exit triggers.

        Called every trading cycle. Uses current bar prices captured during the cycle.
        """
        from vibe.trading_bot.utils.datetime_utils import get_market_now

        if self._resting_stop_policy():
            await self._monitor_untracked_positions(get_market_now(self.market_scheduler))
        if not self.strategy or not self.strategy.positions:
            return

        now = get_market_now(self.market_scheduler)
        bar_time_str = now.strftime("%H:%M")

        # Get EOD exit time from ruleset (default 15:55)
        eod_time_str = "15:55"
        if self.ruleset and self.ruleset.exit.eod_time:
            eod_time_str = self.ruleset.exit.eod_time

        for symbol in list(self.strategy.positions.keys()):
            if (
                self.trade_executor is not None
                and self.trade_executor.has_protective_stop(symbol)
            ):
                await self._monitor_broker_protected_position(
                    symbol, now, eod_time_str
                )
                continue

            current_price = self._latest_bar_prices.get(symbol)
            if not current_price:
                continue

            pos = self.strategy.get_position(symbol)
            if pos is None:
                continue

            exit_signal = self.strategy.check_exit_conditions(
                symbol=symbol,
                current_price=current_price,
                current_time=bar_time_str,
                market_close=eod_time_str,
            )

            if exit_signal is None:
                # Log position status
                entry = pos["entry_price"]
                pnl_pct = ((current_price - entry) / entry * 100) if pos["side"] == "buy" \
                    else ((entry - current_price) / entry * 100)
                self.logger.info(
                    f"[POSITION] {symbol} {pos['side'].upper()} @ ${entry:.2f} | "
                    f"Current: ${current_price:.2f} | P&L: {pnl_pct:+.2f}% | "
                    f"SL: ${pos['stop_loss']:.2f}"
                    + (f" | TP: ${pos['take_profit']:.2f}" if pos.get("take_profit") else " | TP: EOD")
                )
                continue

            self.logger.info(
                f"[EXIT TRIGGERED] {symbol}: {exit_signal.exit_type.upper()} — {exit_signal.reason}"
            )
            await self._close_position_with_notification(symbol, pos, current_price, exit_signal.exit_type)

    def _resting_stop_policy(self) -> bool:
        policy = getattr(getattr(self.ruleset, "strategy", None), "entry_order", None)
        return policy is not None and policy.type == "resting_stop"

    async def _monitor_untracked_positions(self, now: datetime) -> None:
        """Every cycle: orphan-stop sweep; at EOD: flatten untracked positions.

        Resting-stop rulesets only. A fill whose projection was missed, or a
        protective stop whose symbol lost its strategy state, must still be
        closed at EOD rather than held overnight under a DAY stop that
        expires. A protective stop left working on a flat account is
        cancelled. The broker's position symbols are cached so the cycle
        cadence stays active while any (even untracked) position is open.
        """
        if self.trade_executor is None or self.strategy is None:
            return
        try:
            broker_symbols = set(await self.trade_executor.account_positions())
        except Exception as exc:
            self.logger.error("Untracked-position check failed: %s", exc, exc_info=True)
            return
        self._broker_position_symbols = broker_symbols
        try:
            await self.trade_executor.sweep_orphan_protective_stops()
        except Exception as exc:
            self.logger.error("Orphan protective-stop sweep failed: %s", exc, exc_info=True)
        eod_time_str = self.ruleset.exit.eod_time or "15:55"
        if now.strftime("%H:%M") < eod_time_str:
            return
        candidates = (broker_symbols | set(self.trade_executor._active_protective)) - set(
            self.strategy.positions
        )
        for symbol in sorted(candidates):
            if symbol not in broker_symbols or self.trade_executor.has_pending_close(symbol):
                continue
            self.logger.warning("[EXIT TRIGGERED] %s: untracked position at EOD", symbol)
            await self._flatten_symbol(symbol, "time_exit")

    async def _monitor_broker_protected_position(
        self,
        symbol: str,
        now: datetime,
        eod_time_str: str,
    ) -> None:
        """Exits for a position whose stop rests at the broker.

        The broker stop is the stop-loss: the client never sends its own stop
        exit, so it cannot double-exit a position the stop already closed.
        Broker positions are the source of truth; a flat broker position
        clears local state. Only the EOD exit is client-side. The stop's own
        status is checked every cycle: one the broker cancelled or rejected is
        replaced (or handed to the client-side stop) at once.
        """
        protective_id = self.trade_executor.protective_stop_order_id(symbol)
        protective = await self.exchange.get_order(protective_id) if protective_id else None
        if (
            protective is not None
            and protective.status == OrderStatus.CANCELLED
            and float(protective.filled_qty or 0.0) < float(protective.quantity)
        ):
            outcome = await self.trade_executor.handle_protective_stop_ended(protective)
            self.logger.warning(
                "[POSITION] %s protective stop %s ended at the broker: %s",
                symbol, protective_id, outcome,
            )
            if not self.trade_executor.has_protective_stop(symbol):
                return  # the client-side stop path takes over next cycle
        snapshot_getter = getattr(self.exchange, "get_position_snapshot", None)
        if snapshot_getter is not None:
            broker_position = await snapshot_getter(symbol)
            flat = broker_position is None or float(broker_position.quantity) == 0
        else:
            broker_position = await self.exchange.get_position(symbol)
            flat = broker_position is None or float(broker_position.quantity) == 0
        if flat:
            protective_id = self.trade_executor.protective_stop_order_id(symbol)
            protective = (
                await self.exchange.get_order(protective_id) if protective_id else None
            )
            if protective is not None and protective.status not in (
                OrderStatus.FILLED,
                OrderStatus.CANCELLED,
            ):
                # Broker portfolio updates can lag a fresh entry fill; while
                # the stop is still working the position is presumed open.
                self.logger.debug("[POSITION] %s not yet visible at the broker", symbol)
                return
            self.logger.info(
                "[POSITION] %s flat at the broker (protective stop %s); clearing local state",
                symbol,
                protective.status.name if protective is not None else "unknown",
            )
            self.strategy.close_position(symbol)
            self.trade_executor.clear_protective_stop(symbol)
            return

        pos = self.strategy.get_position(symbol)
        current_price = self._latest_bar_prices.get(symbol) or float(pos["entry_price"])
        if now.strftime("%H:%M") >= eod_time_str:
            self.logger.info("[EXIT TRIGGERED] %s: TIME_EXIT — EOD (broker stop cancelled first)", symbol)
            await self._close_position_with_notification(symbol, pos, current_price, "time_exit")
            return
        self.logger.info(
            "[POSITION] %s %s @ $%.2f | Current: $%.2f | broker stop $%.2f (order %s)",
            symbol,
            pos["side"].upper(),
            pos["entry_price"],
            current_price,
            pos["stop_loss"],
            self.trade_executor.protective_stop_order_id(symbol),
        )

    async def _on_order_created_notification(self, order_id: str) -> None:
        """Send ORDER_SENT Discord notification when OrderManager submits an order."""
        if (
            not self.config.notifications.discord_webhook_url
            or not getattr(self.config.notifications, "notify_routine", True)
            or not self.config.notifications.notify_on_trade
        ):
            return
        try:
            from vibe.trading_bot.utils.datetime_utils import get_market_now
            order = await self.exchange.get_order(order_id)
            if order is None:
                return
            payload = OrderNotificationPayload(
                event_type="ORDER_SENT",
                timestamp=get_market_now(self.market_scheduler),
                order_id=order_id,
                symbol=order.symbol,
                side=order.side,
                order_type=order.order_type,
                quantity=order.quantity,
                strategy_name=self.strategy.config.name if self.strategy else "unknown",
                order_price=order.price,
                exchange="PAPER",
            )
            async with discord_notification_context(
                self.config.notifications.discord_webhook_url
            ) as notifier:
                await notifier.send_order_event(payload)
        except Exception as e:
            self.logger.error(f"Failed to send ORDER_SENT notification: {e}", exc_info=True)

    async def _on_order_created(self, order_id: str) -> None:
        """Record and notify ORDER_SENT events."""
        await self._record_dashboard_order_event("ORDER_SENT", order_id)
        await self._on_order_created_notification(order_id)

    async def _on_order_filled_notification(self, order_id: str) -> None:
        """Send ORDER_FILLED Discord notification when OrderManager detects a fill."""
        if (
            not self.config.notifications.discord_webhook_url
            or not getattr(self.config.notifications, "notify_routine", True)
            or not self.config.notifications.notify_on_trade
        ):
            return
        try:
            from vibe.trading_bot.utils.datetime_utils import get_market_now
            order = await self.exchange.get_order(order_id)
            if order is None:
                return
            payload = OrderNotificationPayload(
                event_type="ORDER_FILLED",
                timestamp=get_market_now(self.market_scheduler),
                order_id=order_id,
                symbol=order.symbol,
                side=order.side,
                order_type=order.order_type,
                quantity=order.quantity,
                strategy_name=self.strategy.config.name if self.strategy else "unknown",
                fill_price=order.avg_price if order.avg_price > 0 else order.price,
                filled_quantity=order.filled_qty if order.filled_qty > 0 else order.quantity,
                order_price=order.price,
                exchange="PAPER",
            )
            async with discord_notification_context(
                self.config.notifications.discord_webhook_url
            ) as notifier:
                await notifier.send_order_event(payload)
        except Exception as e:
            self.logger.error(f"Failed to send ORDER_FILLED notification: {e}", exc_info=True)

    async def _on_order_filled(self, order_id: str) -> None:
        """Record and notify ORDER_FILLED events."""
        await self._record_dashboard_order_event("ORDER_FILLED", order_id)
        order = await self.exchange.get_order(order_id)
        if order is not None and self._uses_ib_executions():
            self._ib_order_executions(order_id, order.symbol, order.side)
        role = getattr(order, "order_role", None) if order is not None else None
        if order is not None and self.trade_executor is not None:
            if role == "entry":
                self._log_gap_fill_timing(order)
                if float(order.filled_qty or 0.0) >= float(order.quantity):
                    # Only a complete parent activates its attached stop at
                    # IBKR; until then the client-side stop protects the fill.
                    self.trade_executor.mark_entry_filled(order_id, order.symbol)
            elif role == "protective_stop":
                self._pending_exit_reasons.setdefault(order.symbol, "stop_loss")
                if float(order.filled_qty or 0.0) >= float(order.quantity):
                    self.trade_executor.clear_protective_stop(order.symbol)
            await self.trade_executor.refresh_open_trade(order.symbol, order_id)
        if order is not None:
            await self._sync_open_trade_after_entry_fill(order)
            await self._sync_open_trade_after_exit_fill(order)
        await self._persist_dashboard_account_and_positions(reason="order_filled")
        await self._on_order_filled_notification(order_id)

    async def _on_order_cancelled(self, order_id: str) -> None:
        """Record ORDER_CANCELLED events."""
        if self.trade_executor is not None:
            order = await self.exchange.get_order(order_id)
            role = getattr(order, "order_role", None) if order is not None else None
            if role == "entry":
                outcome = await self.trade_executor.handle_entry_cancelled(order)
                if outcome == "unprotected":
                    await self._flatten_symbol(order.symbol, "unprotected_partial_entry")
            elif role == "protective_stop":
                await self.trade_executor.handle_protective_stop_ended(order)
            self.trade_executor.clear_pending_entry(order_id)
            if order is not None and role not in ("entry", "protective_stop"):
                self.trade_executor.clear_pending_close(symbol=order.symbol)
        await self._record_dashboard_order_event("ORDER_CANCELLED", order_id)

    async def _flatten_symbol(self, symbol: str, exit_reason: str) -> None:
        """Close one symbol's position at market (tracked or not)."""
        tracked = self.strategy.get_position(symbol) if self.strategy else None
        if tracked is not None:
            price = self._latest_bar_prices.get(symbol) or float(tracked["entry_price"])
            await self._close_position_with_notification(symbol, tracked, price, exit_reason)
            return
        self._pending_exit_reasons[symbol] = exit_reason
        result = await self.trade_executor._close_position(symbol, exit_reason=exit_reason)
        if not result.order_id:
            self._pending_exit_reasons.pop(symbol, None)
            self.logger.error("[RISK] Flatten %s failed: %s", symbol, result.reason)

    async def _send_operator_alert(self, title: str, message: str) -> None:
        """Discord SYSTEM_ERROR for conditions that need operator attention."""
        webhook_url = self.config.notifications.discord_webhook_url
        if not webhook_url:
            self.logger.error("Operator alert not sent: Discord webhook not configured (%s)", title)
            return
        from vibe.trading_bot.notifications.payloads import SystemAlertPayload
        from vibe.trading_bot.utils.datetime_utils import get_market_now

        try:
            async with discord_notification_context(webhook_url) as notifier:
                delivered = await notifier.send_system_alert(
                    SystemAlertPayload(
                        event_type="SYSTEM_ERROR",
                        timestamp=get_market_now(self.market_scheduler),
                        severity="critical",
                        title=title,
                        message=message,
                        component="execution",
                        action_required="Check the IBKR position and working orders.",
                        version=BUILD_VERSION,
                    )
                )
                if not delivered:
                    self.logger.error("Discord rejected operator alert: %s", title)
        except Exception as exc:
            self.logger.error("Failed to send operator alert: %s", exc, exc_info=True)

    async def _close_position_with_notification(
        self,
        symbol: str,
        pos: dict,
        current_price: float,
        exit_reason: str,
    ) -> ExecutionResult:
        """Close a position and send TRADE_CLOSED Discord notification."""
        from vibe.trading_bot.utils.datetime_utils import get_market_now

        self._pending_exit_reasons[symbol] = exit_reason
        close_result = await self.trade_executor._close_position(
            symbol,
            exit_reason=exit_reason,
        )

        if not close_result.success:
            # An accepted zero-fill order remains asynchronous and still owns
            # this reason. Only a pre-submission failure has no order ID.
            if not close_result.order_id:
                self._pending_exit_reasons.pop(symbol, None)
            self.logger.warning(f"[EXIT FAILED] {symbol}: {close_result.reason}")
            return close_result

        entry_price = pos["entry_price"]  # actual fill price (set by track_position since v1.4.5)
        quantity = abs(int(close_result.position_size)) if close_result.position_size else 0

        # Use actual exit fill price from exchange (includes slippage).
        # Falls back to bar close price if unavailable.
        actual_exit_price = close_result.avg_price if close_result.avg_price > 0 else current_price
        exit_order = await self.exchange.get_order(close_result.order_id)
        benchmark_price = (
            getattr(exit_order, "benchmark_price", None)
            if exit_order is not None
            else None
        )
        close_side = "sell" if pos["side"] == "buy" else "buy"
        if benchmark_price is None:
            slippage_dollars_exit = None
        else:
            per_share_slippage = (
                actual_exit_price - benchmark_price
                if close_side == "buy"
                else benchmark_price - actual_exit_price
            )
            slippage_dollars_exit = per_share_slippage * quantity
        commission_est_exit = getattr(exit_order, "commission", 0.0) if exit_order is not None else 0.0

        pnl_per_share = (actual_exit_price - entry_price) if pos["side"] == "buy" \
            else (entry_price - actual_exit_price)
        pnl_total = pnl_per_share * quantity
        pnl_pct = (pnl_per_share / entry_price) * 100 if entry_price > 0 else 0.0

        lifecycle_label = "TRADE CLOSED" if close_result.fully_closed else "TRADE PARTIALLY CLOSED"
        self.logger.info(
            f"[{lifecycle_label}] {symbol}: {exit_reason} | "
            f"Bar: ${current_price:.2f} | Fill: ${actual_exit_price:.2f} | "
            f"Entry (fill): ${entry_price:.2f} | {quantity} shares | "
            f"Slippage: {slippage_dollars_exit if slippage_dollars_exit is not None else 'unavailable'} | "
            f"Commission: {commission_est_exit:.2f} | "
            f"P&L (fills): ${pnl_total:+.2f} ({pnl_pct:+.2f}%)"
        )

        # Log account state immediately after exit for full audit trail
        try:
            _acct = await self.exchange.get_account()
            self.logger.info(
                f"[ACCOUNT] After exit: Cash=${_acct.cash:.2f} | "
                f"Equity=${_acct.equity:.2f} | "
                f"P&L vs start: ${_acct.equity - self.config.trading.initial_capital:+.2f}"
            )
        except Exception as _acct_err:
            self.logger.warning(f"Could not read account state after exit: {_acct_err}")

        await self._persist_dashboard_trade_exit(
            symbol=symbol,
            order_id=close_result.order_id,
            exit_price=actual_exit_price,
            exit_time=get_market_now(self.market_scheduler),
            exit_reason=exit_reason,
            filled_quantity=quantity,
            remaining_quantity=close_result.remaining_position_size,
        )
        await self._persist_dashboard_account_and_positions(
            reason="trade_closed" if close_result.fully_closed else "partial_close"
        )

        if not close_result.fully_closed:
            pos["quantity"] = close_result.remaining_position_size
            self.logger.info(
                "[POSITION RETAINED] %s: %s shares remain open",
                symbol,
                close_result.remaining_position_size,
            )
            return close_result

        # Remove strategy state only after the broker confirms the position is flat.
        self.strategy.close_position(symbol)
        self._pending_exit_reasons.pop(symbol, None)

        # Send TRADE_CLOSED notification with actual fill-based P&L
        if (
            self.config.notifications.discord_webhook_url
            and getattr(self.config.notifications, "notify_routine", True)
            and self.config.notifications.notify_on_trade
        ):
            now = get_market_now(self.market_scheduler)
            try:
                async with discord_notification_context(
                    self.config.notifications.discord_webhook_url
                ) as notifier:
                    await notifier.send_trade_closed(
                        TradeClosedPayload(
                            event_type="TRADE_CLOSED",
                            timestamp=now,
                            symbol=symbol,
                            strategy_name=self.strategy.config.name,
                            side=pos["side"],
                            entry_price=entry_price,
                            exit_price=actual_exit_price,
                            quantity=quantity,
                            pnl_total=pnl_total,
                            pnl_pct=pnl_pct,
                            exit_reason=exit_reason,
                            version=BUILD_VERSION,
                        )
                    )
            except Exception as e:
                self.logger.error(f"Failed to send TRADE_CLOSED notification: {e}", exc_info=True)
        return close_result

    async def _execute_signal(self, signal: Any) -> None:
        """Execute a single trade signal.

        Args:
            signal: Trade signal from strategy
        """
        try:
            # Execute the trade
            result = await self.trade_executor.execute(
                signal=signal,
                account=None,  # Use default
            )

            if result.success:
                self.logger.info(f"Trade executed: {signal.symbol} {result.reason}")
            else:
                self.logger.warning(f"Trade execution failed: {result.reason}")

        except Exception as e:
            self.logger.error(f"Signal execution error: {e}", exc_info=True)

    def _stop_stores(self) -> tuple[tuple[str, Optional[object]], ...]:
        return (
            ("trades", self.trade_store),
            ("metrics", self.operational_metrics_store),
            ("prices", self.dashboard_price_store),
            ("dashboard", self.dashboard_store),
            ("outbox", self.dashboard_outbox_store),
            ("journal", getattr(self._shared_ib_broker, "execution_store", None)),
        )

    @staticmethod
    def _stop_snapshot_sha(snapshot: Optional[SessionEquitySnapshot]) -> Optional[str]:
        return None if snapshot is None else PublicationAcknowledgement.digest({
            **asdict(snapshot), "session_date": snapshot.session_date.isoformat(),
        })

    def _capture_stop_owner(self) -> _ApplicationStopOwner:
        runtime = self.azure_runtime
        risk = self.portfolio_risk_manager
        snapshot = risk.snapshot if risk is not None else None
        fence = getattr(runtime, "fence", None)
        engine = self.indicator_engine
        indicator_store = getattr(engine, "_state_store_owner", None)
        logging_source = self.logging_source
        log_handler = getattr(logging_source, "_handler_owner", None)
        return _ApplicationStopOwner(
            runtime, self._shared_ib_broker, self.exchange,
            getattr(runtime, "entry_guard", None),
            getattr(runtime, "_startup_broker", None),
            self.config.broker.ib_account_id, self.config.broker.ib_client_id,
            tuple(
                _ProviderStopOwner(
                    provider,
                    provider.broker if isinstance(provider, InteractiveBrokersDataProvider) else None,
                    provider.owns_broker_lifecycle if isinstance(provider, InteractiveBrokersDataProvider) else None,
                )
                for provider in (self.primary_provider, self.active_provider, self.secondary_provider)
            ),
            _DataStopOwner(
                self.data_manager,
                self.data_manager.provider if self.data_manager is not None else None,
                self.data_manager.cache if self.data_manager is not None else None,
                self.data_manager.aggregator if self.data_manager is not None else None,
                tuple(self.bar_aggregators.items()),
                getattr(self.data_manager, "_source_work", None),
                tuple(
                    getattr(self.data_manager, name, None)
                    for name in ("_on_data_update", "_on_data_gap", "_on_quality_check")
                ),
                getattr(getattr(self.data_manager, "provider", None), "_source_work", None),
                getattr(getattr(self.data_manager, "cache", None), "_mutation_lock", None),
                getattr(getattr(self.data_manager, "cache", None), "cache_dir", None),
                tuple(
                    _AggregatorStopOwner(
                        aggregator, getattr(aggregator, "_mutation_lock", None),
                        getattr(aggregator, "_on_bar_complete", None),
                    )
                    for aggregator in (
                        *self.bar_aggregators.values(),
                        *((self.data_manager.aggregator,) if (
                            self.data_manager is not None and self.data_manager.aggregator is not None
                        ) else ()),
                    )
                ),
            ),
            self.remote_data_publisher,
            getattr(self.remote_data_publisher, "outbox_store", None),
            tuple(
                _StoreStopOwner(
                    name, store, getattr(store, "_connections", None),
                    getattr(store, "db_path", None), getattr(store, "file_binding", None),
                )
                for name, store in self._stop_stores()
            ),
            risk, snapshot, self._stop_snapshot_sha(snapshot), getattr(risk, "state_path", None),
            getattr(risk, "_state_source_owner", None), getattr(risk, "_state_source_thread", None),
            getattr(risk, "_state_context_owner", None), getattr(risk, "_state_count_lock", None),
            getattr(risk, "_state_source_mode", None),
            getattr(risk, "_file_binding_owner", None),
            _IndicatorStopOwner(
                engine, getattr(engine, "states", None), getattr(engine, "state_dir", None),
                indicator_store, getattr(indicator_store, "_work_owner", None),
                getattr(indicator_store, "_source_thread", None),
                getattr(indicator_store, "_authority_owner", None),
                getattr(indicator_store, "_handles_owner", None),
                getattr(indicator_store, "_recovery_owner", None),
                getattr(indicator_store, "_verified_keys_owner", None),
                getattr(indicator_store, "_file_records_owner", None),
            ),
            _LoggingStopOwner(
                logging_source, log_handler, getattr(logging_source, "_routes_owner", None),
                getattr(log_handler, "_work_owner", None), getattr(log_handler, "_lock_owner", None),
                getattr(log_handler, "_context_owner", None), getattr(log_handler, "_count_owner", None),
                getattr(log_handler, "_configuration", None),
                getattr(log_handler, "_directory_owner", None),
                getattr(log_handler, "_directory_handles_owner", None),
                getattr(log_handler, "_recovery_owner", None),
            ),
            self.trade_executor, getattr(self.trade_executor, "order_manager", None), self.strategy,
            self.cooldown_manager, getattr(self.cooldown_manager, "_source_work", None),
            _StoreStopOwner(
                "daily_fence", fence, getattr(fence, "_connections", None),
                getattr(fence, "path", None), getattr(fence, "file_binding", None),
            ),
        )

    def request_shutdown(self) -> None:
        """Fence admission even if synchronous owner capture itself fails."""
        from vibe.trading_bot.core.azure_session import AzureSessionRuntime

        if self._shutdown_deadline is None:
            self._shutdown_deadline = time.monotonic() + self.config.shutdown_timeout_seconds
        self._stop_requested.set()
        if self._shutdown_capture_failed:
            raise RuntimeError("First application stop capture failed; reconciliation is required")
        runtime = self._shutdown_owner.runtime if self._shutdown_owner is not None else self.azure_runtime
        try:
            if self._shutdown_owner is None:
                self._shutdown_capture_failed = True
                self._shutdown_owner = self._capture_stop_owner()
                self._shutdown_capture_failed = False
        finally:
            if runtime is not None:
                if isinstance(runtime, AzureSessionRuntime) and not self._shutdown_capture_failed:
                    runtime.begin_entry_close()
                else:
                    set_readiness_blocker("azure_admission", "Azure runtime is terminally stopping")
                    runtime.begin_close()
            if self.azure_runtime is not runtime:
                set_readiness_blocker("azure_admission", "Application stop runtime ownership changed")
                if self.azure_runtime is not None:
                    self.azure_runtime.begin_close()
            if (
                self._shutdown_capture_failed or not isinstance(runtime, AzureSessionRuntime)
                or self._run_body_finished.is_set() or runtime._startup_broker is None
            ):
                self._shutdown_event.set()
                self._running = False
        self._require_shutdown_owner()

    async def _prepare_azure_management_stop(self) -> bool:
        """Use the original live session, never local positions or a replacement owner."""
        self._require_azure_stop_owner()
        owner = self._shutdown_owner
        assert owner is not None and owner.runtime is not None
        broker = owner.broker
        if not isinstance(broker, InteractiveBrokersAPI) or owner.adopted_broker is not broker:
            raise RuntimeError("Stop management requires the original cold-adopted session broker")
        await owner.runtime.fence_entries_for_stop()
        self._require_azure_stop_owner()
        if (
            not self._warmup_ready
            or (self.primary_provider and not self.primary_provider.connected)
            or not broker.ib.isConnected()
        ):
            self._warmup_ready = await self.warmup_manager.execute(send_notification=False)
            self._require_azure_stop_owner()
            if not self._warmup_ready:
                raise RuntimeError("Original stop-management dependencies have not recovered")
        observation = await broker.get_fresh_shutdown_observation()
        self._require_azure_stop_owner()
        broker.assert_management_observation_current(observation)
        if observation.flat_and_settled:
            await self._join_azure_reporting(owner)
            self._require_azure_stop_owner()
            observation = await broker.get_fresh_shutdown_observation()
            self._require_azure_stop_owner()
            broker.assert_management_observation_current(observation)
        if not observation.flat_and_settled:
            self.logger.warning(
                "Azure stop is blocked by broker exposure/orders/unresolved executions; "
                "original management remains active with entries fenced"
            )
        return observation.flat_and_settled

    def _require_shutdown_owner(self) -> None:
        if self._shutdown_capture_failed:
            raise RuntimeError("First application stop capture failed; reconciliation is required")
        owner = self._shutdown_owner
        if owner is None or self.azure_runtime is not owner.runtime:
            raise RuntimeError("Application stop ownership changed; reconciliation is required")
        if owner.runtime is None:
            return
        logging_owner = owner.logging
        if (
            self.logging_source is not logging_owner.source
            or getattr(logging_owner.source, "handler", None) is not logging_owner.handler
            or getattr(logging_owner.source, "_handler_owner", None) is not logging_owner.handler
            or getattr(logging_owner.source, "_routes", None) is not logging_owner.routes
            or getattr(logging_owner.source, "_routes_owner", None) is not logging_owner.routes
            or getattr(logging_owner.handler, "_source_work", None) is not logging_owner.work
            or getattr(logging_owner.handler, "_work_owner", None) is not logging_owner.work
            or getattr(logging_owner.handler, "lock", None) is not logging_owner.lock
            or getattr(logging_owner.handler, "_lock_owner", None) is not logging_owner.lock
            or getattr(logging_owner.handler, "_calls", None) is not logging_owner.context
            or getattr(logging_owner.handler, "_context_owner", None) is not logging_owner.context
            or getattr(logging_owner.handler, "_count_lock", None) is not logging_owner.count_lock
            or getattr(logging_owner.handler, "_count_owner", None) is not logging_owner.count_lock
            or getattr(logging_owner.handler, "_configuration", None) is not logging_owner.configuration
            or getattr(logging_owner.handler, "_directory", None) is not logging_owner.directory
            or getattr(logging_owner.handler, "_directory_owner", None) is not logging_owner.directory
            or getattr(logging_owner.handler, "_directory_handles", None) is not logging_owner.directory_disposer
            or getattr(logging_owner.handler, "_directory_handles_owner", None) is not logging_owner.directory_disposer
            or getattr(logging_owner.handler, "_recovery", None) is not logging_owner.recovery
            or getattr(logging_owner.handler, "_recovery_owner", None) is not logging_owner.recovery
        ):
            if type(logging_owner.source) is OwnedLoggingSource:
                logging_owner.source._failed = True
                logging_owner.handler._work_owner.mark_failed()
            raise RuntimeError("Application logging stop ownership changed; reconciliation is required")
        if type(logging_owner.source) is OwnedLoggingSource:
            logging_owner.source.require_current()
        indicator = owner.indicators
        if (
            self.indicator_engine is not indicator.engine
            or getattr(indicator.engine, "states", None) is not indicator.states
            or getattr(indicator.engine, "state_dir", None) != indicator.directory
            or getattr(indicator.engine, "state_store", None) is not indicator.store
            or getattr(indicator.engine, "_state_store_owner", None) is not indicator.store
            or getattr(indicator.store, "_source_work", None) is not indicator.work
            or getattr(indicator.store, "_source_thread", None) is not indicator.thread
            or getattr(indicator.store, "_authority", None) is not indicator.authority
            or getattr(indicator.store, "_handles", None) is not indicator.disposer
            or getattr(indicator.store, "_handles_owner", None) is not indicator.disposer
            or getattr(indicator.store, "_recovery", None) is not indicator.recovery
            or getattr(indicator.store, "_recovery_owner", None) is not indicator.recovery
            or getattr(indicator.store, "_verified_keys", None) is not indicator.verified_keys
            or getattr(indicator.store, "_verified_keys_owner", None) is not indicator.verified_keys
            or getattr(indicator.store, "_file_records", None) is not indicator.file_records
            or getattr(indicator.store, "_file_records_owner", None) is not indicator.file_records
        ):
            if isinstance(indicator.store, OwnedIndicatorStateStore):
                indicator.store.mark_failed()
            raise RuntimeError("Application indicator stop ownership changed; reconciliation is required")
        fence = owner.fence
        if (
            getattr(owner.runtime, "fence", None) is not fence.store
            or getattr(owner.guard, "fence", None) is not fence.store
            or getattr(fence.store, "_connections", None) is not fence.connections
            or getattr(fence.store, "path", None) != fence.path
            or getattr(fence.store, "file_binding", None) is not fence.binding
        ):
            raise RuntimeError("Application daily fence stop ownership changed; reconciliation is required")
        if self.cooldown_manager is not owner.cooldown or (
            owner.cooldown is not None and (
                getattr(owner.cooldown, "orchestrator", None) is not self
                or getattr(owner.cooldown, "_source_work", None) is not owner.report_work
            )
        ):
            raise RuntimeError("Application daily reporting stop ownership changed; reconciliation is required")
        risk_source_changed = (
            getattr(owner.risk, "_source_work", None) is not owner.risk_work
            or getattr(owner.risk, "_state_source_thread", None) is not owner.risk_thread
            or getattr(owner.risk, "_state_calls", None) is not owner.risk_context
            or getattr(owner.risk, "_state_count_lock", None) is not owner.risk_lock
            or getattr(owner.risk, "require_durable_state", None) is not owner.risk_mode
            or getattr(owner.risk, "file_binding", None) is not owner.risk_file_binding
        )
        if risk_source_changed and isinstance(owner.risk, PortfolioRiskManager):
            owner.risk._state_source_owner.mark_failed()
        if (
            self.portfolio_risk_manager is not owner.risk
            or getattr(owner.risk, "snapshot", None) is not owner.risk_snapshot
            or self._stop_snapshot_sha(getattr(owner.risk, "snapshot", None)) != owner.risk_snapshot_sha
            or getattr(owner.risk, "state_path", None) != owner.risk_state_path
            or risk_source_changed
            or self.trade_executor is not owner.executor
            or getattr(owner.executor, "order_manager", None) is not owner.order_manager
            or self.strategy is not owner.strategy
        ):
            raise RuntimeError("Application management/E0 stop ownership changed; reconciliation is required")
        if (
            self.remote_data_publisher is not owner.publisher
            or getattr(owner.publisher, "outbox_store", None) is not owner.publisher_outbox
            or any(
                name != binding.name or store is not binding.store
                or getattr(store, "_connections", None) is not binding.connections
                or getattr(store, "db_path", None) != binding.path
                or getattr(store, "file_binding", None) is not binding.binding
                for binding, (name, store) in zip(owner.stores, self._stop_stores(), strict=True)
            )
        ):
            raise RuntimeError("Application store/publisher stop ownership changed; reconciliation is required")
        if (
            self._shared_ib_broker is not owner.broker or self.exchange is not owner.exchange
            or getattr(self.azure_runtime, "entry_guard", None) is not owner.guard
            or getattr(self.azure_runtime, "_startup_broker", None) is not owner.adopted_broker
            or self.config.broker.ib_account_id != owner.account_id
            or self.config.broker.ib_client_id != owner.client_id
            or (owner.broker is not None and (
                owner.broker.account_id != owner.account_id or owner.broker.client_id != owner.client_id
                or owner.broker.entry_guard is not owner.guard
                or (isinstance(owner.exchange, InteractiveBrokersExecutionEngine)
                    and owner.exchange.broker is not owner.broker)
            ))
        ):
            raise RuntimeError("Application stop ownership changed; reconciliation is required")
        for binding, provider in zip(
            owner.providers, (self.primary_provider, self.active_provider, self.secondary_provider), strict=True,
        ):
            if provider is not binding.provider or (
                isinstance(provider, InteractiveBrokersDataProvider) and (
                    provider.broker is not binding.broker
                    or provider.owns_broker_lifecycle is not binding.owns_broker_lifecycle
                )
            ):
                raise RuntimeError("Application stop ownership changed; reconciliation is required")
        data = owner.data
        if (
            self.data_manager is not data.manager
            or (data.manager is not None and (
                data.manager.provider is not data.provider or data.manager.cache is not data.cache
                or data.manager.aggregator is not data.manager_aggregator
                or getattr(data.manager, "_source_work", None) is not data.manager_work
                or any(
                    getattr(data.manager, name, None) is not callback
                    for name, callback in zip(
                        ("_on_data_update", "_on_data_gap", "_on_quality_check"),
                        data.manager_callbacks, strict=True,
                    )
                )
                or getattr(data.provider, "_source_work", None) is not data.provider_work
                or getattr(data.cache, "_mutation_lock", None) is not data.cache_lock
                or getattr(data.cache, "cache_dir", None) != data.cache_path
            ))
            or len(self.bar_aggregators) != len(data.aggregators)
            or any(self.bar_aggregators.get(symbol) is not aggregator for symbol, aggregator in data.aggregators)
            or any(
                getattr(binding.aggregator, "_mutation_lock", None) is not binding.mutation_lock
                or getattr(binding.aggregator, "_on_bar_complete", None) is not binding.callback
                for binding in data.aggregator_work
            )
        ):
            raise RuntimeError("Application data stop ownership changed; reconciliation is required")

    def _require_azure_stop_owner(self) -> None:
        self._require_shutdown_owner()
        owner = self._shutdown_owner
        if owner is None or owner.runtime is None:
            raise RuntimeError("Azure terminal closure requires its original stop owner")
        if (
            not isinstance(owner.broker, InteractiveBrokersAPI)
            or not isinstance(owner.exchange, InteractiveBrokersExecutionEngine)
            or owner.exchange.broker is not owner.broker or owner.guard is None
            or (owner.adopted_broker is not None and owner.adopted_broker is not owner.broker)
        ):
            raise RuntimeError("Azure terminal closure requires the actual owning IB exchange")
        for binding in owner.providers:
            if binding.provider is not None and (
                not isinstance(binding.provider, InteractiveBrokersDataProvider)
                or binding.broker is not owner.broker or binding.owns_broker_lifecycle is not False
            ):
                raise RuntimeError("Azure stop requires reviewed borrowed IB provider ownership")

    @staticmethod
    def _shutdown_done(task: asyncio.Task) -> None:
        if task.cancelled():
            logging.getLogger(__name__).error("Retained application cleanup was unexpectedly cancelled")
        elif task.exception() is not None:
            logging.getLogger(__name__).error(
                "Retained application cleanup failed (%s); no safe-stop evidence",
                type(task.exception()).__name__,
            )

    async def shutdown(self) -> None:
        """Join retained application cleanup; this does not certify safe shutdown."""
        self.request_shutdown()
        if asyncio.current_task() is self._main_task and not self._run_body_finished.is_set():
            raise RuntimeError("The owned run body cannot join itself; request shutdown instead")
        if self._shutdown_task is None:
            self._shutdown_task = asyncio.create_task(self._shutdown_application())
            self._shutdown_task.add_done_callback(self._shutdown_done)
        try:
            await asyncio.wait_for(
                asyncio.shield(self._shutdown_task), timeout=self.config.shutdown_timeout_seconds,
            )
        except asyncio.TimeoutError:
            raise RuntimeError("Application retained cleanup did not join; reconciliation is required") from None

    async def _shutdown_application(self) -> None:
        from vibe.trading_bot.core.azure_session import AzureSessionRuntime

        await self._run_body_finished.wait()
        self._require_shutdown_owner()
        owner = self._shutdown_owner
        assert owner is not None
        runtime = owner.runtime
        stop_deadline = self._shutdown_deadline
        if stop_deadline is None:
            raise RuntimeError("Original shutdown request deadline is missing")
        self.logger.info("Joining application cleanup...")
        if isinstance(runtime, AzureSessionRuntime):
            self._require_azure_stop_owner()
            await runtime.fence_entries_for_stop()
            self._require_azure_stop_owner()
            broker = owner.broker
            assert isinstance(broker, InteractiveBrokersAPI)
            observation = await broker.get_fresh_shutdown_observation()
            self._require_azure_stop_owner()
            broker.assert_observation_generation_current(observation)
            await self._join_azure_reporting(owner)
            self._require_azure_stop_owner()
            observation = await broker.get_fresh_shutdown_observation()
            self._require_azure_stop_owner()
            broker.assert_observation_generation_current(observation)
            if owner.risk is not None:
                self._preflight_risk_state_source(owner)
            self._preflight_indicator_source(owner)
            self._preflight_logging_source(owner)
        if runtime is not None:
            await runtime.close()
        self._require_shutdown_owner()
        if self._polling_task is not None:
            await asyncio.shield(self._polling_task)
        self._require_shutdown_owner()
        if self.trade_executor is not None:
            await self.trade_executor.order_manager.stop_local_producers()
        self._require_shutdown_owner()
        set_health_state(is_alive=False, websocket_connected=False)
        if self._health_server_task is not None:
            try:
                await asyncio.shield(self._health_server_task)
            except asyncio.CancelledError:
                if asyncio.current_task().cancelling() or not self._health_server_task.cancelled():
                    raise
                raise RuntimeError("Health server was cancelled; request producers did not join") from None
        self._require_shutdown_owner()
        if runtime is not None:
            self._require_azure_stop_owner()
            _, active, secondary = (binding.provider for binding in owner.providers)
        else:
            active, secondary = self.active_provider, self.secondary_provider
        for provider in (active, secondary if secondary is not active else None):
            if provider is not None:
                self._require_shutdown_owner()
                await provider.disconnect()
                self._require_shutdown_owner()
        if runtime is not None or isinstance(owner.data.manager, DataManager) or any(
            isinstance(aggregator, BarAggregator) for _, aggregator in owner.data.aggregators
        ):
            await self._close_data_sources(owner.data)
            self._require_shutdown_owner()
        if runtime is not None and owner.risk is not None:
            self._preflight_risk_state_source(owner)
        if runtime is not None:
            await self._close_indicator_state_source(owner)
            await self._close_logging_source(owner)
        if isinstance(runtime, AzureSessionRuntime) and runtime.prepared_shutdown:
            self._preflight_risk_state_source(owner)
            owner.risk.verify_durable_state()
            sequence, generation = owner.broker._broker_event_sequence, owner.broker._connection_generation
            await runtime.checkpoint_for_stop(stop_deadline)
            self._require_azure_stop_owner()
            if (
                sequence != owner.broker._broker_event_sequence
                or generation != owner.broker._connection_generation
            ):
                raise RuntimeError("Broker changed during provisional checkpoint; no safe-stop evidence")
        await self._close_exchange_owner()
        self._require_shutdown_owner()
        if runtime is not None:
            await self._close_risk_state_source(owner)
        if self.remote_data_publisher is not None:
            if runtime is not None and isinstance(owner.publisher, RemoteDataPublisher):
                sources = [
                    binding.store for binding in owner.stores
                    if binding.name in {"trades", "metrics", "prices", "dashboard"}
                    and binding.store is not None
                ]
                self._final_publication_report = await owner.publisher.finalize_sources(
                    sources, timeout_seconds=self.config.shutdown_timeout_seconds,
                    max_batches=5,
                )
            else:
                await self.remote_data_publisher.close(
                    timeout_seconds=self.config.shutdown_timeout_seconds,
                )
        self._require_shutdown_owner()
        if runtime is not None and self._azure_broker_closure is not None:
            self._close_registered_stores(owner)
        elif self.trade_store is not None:
            self.trade_store.close()
        if isinstance(runtime, AzureSessionRuntime) and runtime.prepared_shutdown:
            evidence = self._build_application_stop_evidence(owner)
            runtime.record_application_stop(evidence, stop_deadline)
            self._application_stop_evidence = evidence
        self.logger.info(
            "Application cleanup joined; safe-stop evidence remains incomplete"
            if runtime is not None else "Graceful shutdown complete"
        )

    def _build_application_stop_evidence(self, owner: _ApplicationStopOwner) -> Dict[str, Any]:
        """Recorded pre-disconnect safety and joined configured sources, not a host receipt."""
        from vibe.trading_bot.core.azure_session import ROOTS

        self._require_azure_stop_owner()
        owner.broker.assert_closure_current(self._azure_broker_closure)
        inventory, publication = self._retained_source_inventory, self._final_publication_report
        if (
            not self._registered_stores_closed or inventory is None or inventory["missing_stores"]
            or any(inventory["unidentified_source_rows"].values())
            or inventory["logging"]["status"] != "joined_known_logging_calls"
            or inventory["indicator_state"]["status"] != "joined_known_state_calls"
            or inventory["risk_state"]["status"] != "joined_state_writer"
            or type(owner.data.manager) is not DataManager
            or type(owner.data.provider) is not YahooDataProvider
            or type(owner.order_manager) is not OrderManager
            or self._reporting_source_inventory is None
            or self._reporting_source_inventory["status"] != "joined"
            or not isinstance(publication, dict) or publication.get("supplied_readers") != 4
        ):
            raise RuntimeError("Required configured source/report/publication evidence is incomplete")
        supplied = publication["outbox"]["supplied_sources"]["classifications"]
        retained = publication["outbox"]["classifications"]
        permitted = {"applied_upsert", "applied_delete", "applied_noop", "pending", "failed"}
        if any(count and name not in permitted for name, count in supplied.items()) or any(
            retained.get(name, 0) for name in ("publishing", "dead_letter", "published_unverified", "superseded_unverified")
        ):
            raise RuntimeError("Unreconciled publication history blocks successful application stop")
        databases = {}
        for name, store in (
            *((binding.name, binding.store) for binding in owner.stores),
            ("daily_fence", owner.fence.store),
        ):
            path = (store.path if name == "daily_fence" else store.db_path).absolute()
            matches = [
                prefix + "/" + path.relative_to(root).as_posix()
                for prefix, root in ROOTS.items() if root in path.parents
            ]
            if len(matches) != 1:
                raise RuntimeError("Configured database is outside the stopped recovery inventory")
            rows = inventory["daily_fence"] if name == "daily_fence" else inventory["stores"][name]
            databases[matches[0]] = {
                "schema_sha": rows["schema_sha"],
                "tables": {
                    table: {key: value for key, value in metadata.items() if key != "publication_role"}
                    for table, metadata in rows["tables"].items()
                },
            }
        closure = self._azure_broker_closure
        observed = closure.observation
        return {
            "schema": 1, "identity": asdict(owner.runtime.identity),
            "checkpoint": owner.runtime._checkpoint_evidence,
            "recorded_at": datetime.now(timezone.utc).isoformat(),
            "broker": {
                "observed_at": observed.observed_at.isoformat(),
                "closed_at": closure.closed_at.isoformat(), "flat_and_settled": observed.flat_and_settled,
                "connection_generation": closure.connection_generation,
                "event_sequence": closure.event_sequence, "journal_sha": closure.journal_sha,
            },
            "fence": "closed", "databases": databases,
            "publication": publication["outbox"],
            "sources": {
                name: ("not_started" if name == "health" and self._health_server_task is None else "joined")
                for name in ("reports", "runtime", "health", "orders", "providers", "cache", "bars", "indicators", "logging", "risk", "sdk", "publisher")
            },
        }

    def _preflight_logging_source(self, owner: _ApplicationStopOwner) -> None:
        self._require_azure_stop_owner()
        if owner.logging.source is None:
            return
        if type(owner.logging.source) is not OwnedLoggingSource:
            raise RuntimeError("Azure logging closure requires the actual original owned logging source")
        owner.logging.source.require_current()
        if owner.logging.handler._work_owner._failed:
            raise RuntimeError("Logging writer failed; reconciliation is required before SDK closure")

    async def _close_logging_source(self, owner: _ApplicationStopOwner) -> None:
        self._preflight_logging_source(owner)
        if owner.logging.source is None:
            self._logging_source_inventory = {"status": "missing_unverified"}
            return
        await owner.logging.source.close(
            self.config.shutdown_timeout_seconds, self._require_azure_stop_owner,
        )
        self._require_azure_stop_owner()
        owner.logging.source.assert_closed()
        self._logging_source_inventory = {
            "status": "joined_known_logging_calls", "file_inventory": "unverified",
            "recovered_source_coverage": "unverified", "final_projection": "unverified",
        }

    def _preflight_risk_state_source(self, owner: _ApplicationStopOwner) -> None:
        self._require_azure_stop_owner()
        if type(owner.risk) is not PortfolioRiskManager or owner.risk_mode is not True:
            raise RuntimeError("Azure risk closure requires the actual original durable state owner")
        owner.risk._require_state_source_owner()
        if owner.risk_file_binding is not None:
            owner.risk_file_binding.require_current(owner.risk_state_path)
        if owner.risk._state_source_owner._failed:
            raise RuntimeError("Risk state source failed; reconciliation is required before SDK closure")

    def _preflight_indicator_source(self, owner: _ApplicationStopOwner) -> None:
        self._require_azure_stop_owner()
        indicator = owner.indicators
        if indicator.engine is None:
            return
        if (
            type(indicator.engine) is not IncrementalIndicatorEngine
            or type(indicator.store) is not OwnedIndicatorStateStore
        ):
            raise RuntimeError("Azure indicator closure requires the actual owned indicator state store")
        indicator.store._require_source_owner()
        if indicator.store._work_owner._failed:
            raise RuntimeError("Indicator state source failed; reconciliation is required before SDK closure")

    async def _close_indicator_state_source(self, owner: _ApplicationStopOwner) -> None:
        self._preflight_indicator_source(owner)
        if owner.indicators.engine is None:
            self._indicator_source_inventory = {"status": "missing_unverified"}
            return
        await owner.indicators.store.close(
            self.config.shutdown_timeout_seconds, self._require_azure_stop_owner,
        )
        self._require_azure_stop_owner()
        owner.indicators.store.assert_closed()
        self._indicator_source_inventory = {
            "status": "joined_known_state_calls",
            "file_inventory": owner.indicators.store.retained_file_inventory(),
            "recovered_source_coverage": "unverified", "final_projection": "unverified",
        }

    async def _close_risk_state_source(self, owner: _ApplicationStopOwner) -> None:
        self._require_azure_stop_owner()
        if owner.risk is None:
            self._risk_source_inventory = {"status": "missing_unverified"}
            return
        self._preflight_risk_state_source(owner)
        await owner.risk.close_state_source(self.config.shutdown_timeout_seconds)
        self._require_azure_stop_owner()
        owner.risk.assert_state_source_closed()
        self._risk_source_inventory = {
            "status": "joined_state_writer",
            "file_inventory": (
                "unverified" if owner.risk_file_binding is None
                else owner.risk.retained_state_file_inventory()
            ),
            "final_projection": "unverified",
            "source_coverage": "unverified",
        }

    async def _join_azure_reporting(self, owner: _ApplicationStopOwner) -> None:
        from vibe.trading_bot.core.phases.cooldown import CooldownPhaseManager

        self._require_azure_stop_owner()
        if owner.cooldown is None:
            self._reporting_source_inventory = {"status": "missing_unverified"}
            return
        if type(owner.cooldown) is not CooldownPhaseManager:
            raise RuntimeError("Azure daily reporting requires the actual original phase manager")
        report = await owner.cooldown.finalize_reports_for_stop(self.config.shutdown_timeout_seconds)
        self._require_azure_stop_owner()
        owner.cooldown._source_work.assert_closed()
        self._reporting_source_inventory = {
            "status": "joined",
            "parity": "unavailable_unverified" if report is None else report.to_dict(),
            "source_coverage": "unverified",
            "delivery": "unverified",
        }

    def _close_registered_stores(self, owner: _ApplicationStopOwner) -> None:
        from vibe.trading_bot.core.daily_lifecycle import DailyFence

        self._require_azure_stop_owner()
        if not isinstance(owner.publisher, RemoteDataPublisher) or (
            not owner.publisher._closing or owner.publisher._close_task is None
            or not owner.publisher._close_task.done() or owner.publisher._close_task.cancelled()
            or owner.publisher._close_task.exception() is not None or owner.publisher._producer_failed
            or owner.publisher._flush_tasks or owner.publisher._loop_tasks
        ):
            raise RuntimeError("Registered store closure requires the actual joined publisher")
        classes = {
            "trades": TradeStore, "metrics": MetricsStore, "prices": PriceBarStore,
            "dashboard": DashboardStore, "outbox": PublishOutboxStore, "journal": IBExecutionStore,
        }
        stores = [binding for binding in owner.stores if binding.store is not None]
        if any(type(binding.store) is not classes[binding.name] for binding in stores):
            raise RuntimeError("Registered store closure requires reviewed actual store classes")
        fence = owner.fence.store
        if fence is not None:
            if type(fence) is not DailyFence:
                raise RuntimeError("Fence inventory requires the reviewed actual source owner")
            fence.assert_connections_closed()
        unidentified = {
            binding.name: binding.store.unidentified_publication_rows()
            for binding in stores if binding.name in {"trades", "metrics"}
        }
        for binding in stores:
            binding.store._connections.begin_close()
        # Preflight every set before any disposal; foreign handles remain with their owners.
        for binding in stores:
            store = binding.store
            if not store._connection_lock.acquire(timeout=self.config.shutdown_timeout_seconds):
                raise RuntimeError("Application store connection registration did not join")
            try:
                store._require_binding(initial=False)
                store._connections.require_ready_to_close(require_authority=store.file_binding is not None)
            finally:
                store._connection_lock.release()
        self._require_shutdown_owner()
        for binding in stores:
            binding.store.seal_and_close(self.config.shutdown_timeout_seconds)
        for binding in stores:
            binding.store.assert_connections_closed()
        inventory = {binding.name: binding.store.retained_inventory() for binding in stores}
        publication_tables = {
            "trades": {"trades"}, "metrics": {"metrics"}, "prices": {"price_bars"},
            "dashboard": {
                "accounts", "equity_snapshots", "positions", "order_events",
                "strategy_annotations", "equity_retention_jobs",
            },
            "outbox": {
                "publish_outbox", "publication_ledger", "publication_version_watermarks", "publish_failures",
            },
            "journal": {"ib_submitted_orders", "ib_order_lifetimes", "ib_executions"},
        }
        local_tables = {
            "trades": {"sqlite_sequence", "trade_lifecycle_projections", "execution_lifecycle_watermarks"},
            "metrics": {"sqlite_sequence"}, "prices": set(), "dashboard": set(),
            "outbox": {"sqlite_sequence"}, "journal": set(),
        }
        for name, database in inventory.items():
            for table, rows in database["tables"].items():
                rows["publication_role"] = (
                    "source_unverified" if table in publication_tables[name]
                    else "local_only" if table in local_tables[name]
                    else "unsupported_unverified"
                )
        self._require_shutdown_owner()
        fence_inventory: Dict[str, Any] = {"status": "missing_unverified"}
        if fence is not None:
            fence_inventory = {
                "status": "joined_registered",
                "provenance": "native_bound" if owner.fence.binding is not None else "unverified",
                **fence.retained_inventory(),
            }
            for table, rows in fence_inventory["tables"].items():
                rows["publication_role"] = (
                    "local_only" if table == "daily_lifecycle" else "unsupported_unverified"
                )
        self._require_shutdown_owner()
        owner.broker.assert_closure_current(self._azure_broker_closure)
        self._retained_source_inventory = {
            "stores": inventory,
            "missing_stores": [binding.name for binding in owner.stores if binding.store is None],
            "unidentified_source_rows": unidentified,
            "daily_fence": fence_inventory,
            "risk_state": self._risk_source_inventory,
            "indicator_state": self._indicator_source_inventory,
            "logging": self._logging_source_inventory,
            "publication_coverage": "unverified",
        }
        self._registered_stores_closed = True

    async def _close_data_sources(self, data: _DataStopOwner) -> None:
        """Join retained historical work and elapsed-bar callbacks, not all writers."""
        self._require_shutdown_owner()
        azure = self._shutdown_owner is not None and self._shutdown_owner.runtime is not None
        if azure and data.manager is not None and (
            not isinstance(data.manager, DataManager) or not isinstance(data.provider, YahooDataProvider)
        ):
            raise RuntimeError("Azure data closure requires the reviewed historical source owner")
        aggregators = list(aggregator for _, aggregator in data.aggregators)
        if data.manager_aggregator is not None and all(
            aggregator is not data.manager_aggregator for aggregator in aggregators
        ):
            aggregators.append(data.manager_aggregator)
        if azure and any(not isinstance(aggregator, BarAggregator) for aggregator in aggregators):
            raise RuntimeError("Azure data closure requires the reviewed bar aggregator owners")
        aggregators = [aggregator for aggregator in aggregators if isinstance(aggregator, BarAggregator)]
        timeout = self.config.shutdown_timeout_seconds
        if isinstance(data.manager, DataManager):
            await data.manager.close(timeout)
            self._require_shutdown_owner()
            data.manager.assert_closed()
            if isinstance(data.provider, YahooDataProvider):
                await data.provider.close(timeout)
                self._require_shutdown_owner()
                data.provider.assert_closed()
            await asyncio.to_thread(data.manager.cache.close, timeout)
            self._require_shutdown_owner()
            data.manager.cache.assert_closed()
        from vibe.trading_bot.utils.datetime_utils import get_market_now

        for aggregator in aggregators:
            aggregator.begin_close()
        for aggregator in aggregators:
            await asyncio.to_thread(aggregator.join_callbacks, timeout)
            self._require_shutdown_owner()
            aggregator.close(get_market_now(self.market_scheduler), timeout)
            self._require_shutdown_owner()
            aggregator.assert_closed()

    async def _close_exchange_owner(self) -> None:
        self._require_shutdown_owner()
        owner = self._shutdown_owner
        assert owner is not None
        if owner.runtime is None:
            await self.exchange.close()
            return
        self._require_azure_stop_owner()
        broker = owner.broker
        if not isinstance(broker, InteractiveBrokersAPI):
            raise RuntimeError("Azure terminal closure requires the actual owning IB exchange")
        observation = await broker.get_fresh_shutdown_observation()
        self._require_azure_stop_owner()
        broker.assert_observation_generation_current(observation)
        evidence = await broker.close_owner(observation)
        self._require_azure_stop_owner()
        broker.assert_closure_current(evidence)
        self._recover_durable_execution_projections(strict=True)
        if self._execution_projection_failures:
            raise RuntimeError("Final durable execution projections require reconciliation")
        self._require_azure_stop_owner()
        broker.assert_closure_current(evidence)
        self._azure_broker_closure = evidence

    def get_health(self) -> Dict[str, Any]:
        """Get current system health status."""
        return self.health_monitor.get_health()

    def get_status(self) -> Dict[str, Any]:
        """Get trading bot status."""
        status = {
            "running": self._running,
            "market_open": self.market_scheduler.is_market_open(),
            "health": self.health_monitor.get_status_summary(),
        }
        risk_manager = self.portfolio_risk_manager
        if risk_manager is not None:
            status["portfolio_risk"] = {
                "session_date": (
                    risk_manager.session_date.isoformat()
                    if risk_manager.session_date
                    else None
                ),
                "session_equity": risk_manager.session_equity,
                "entries_blocked_reason": risk_manager.entries_blocked_reason(),
            }
            if risk_manager.capital_policy.enabled:
                allocation = risk_manager.snapshot.capital_allocation if risk_manager.snapshot else None
                status["portfolio_risk"]["capital_policy"] = {
                    **risk_manager.capital_policy.model_dump(mode="json"),
                    "policy_sha": risk_manager.capital_policy.sha,
                    "allocated_session_equity_usd": allocation["allocated_e0_usd"] if allocation else None,
                    "funding_headroom": None,
                    "funding_headroom_status": "requires_current_entry_recheck",
                    "no_borrowing_guarantee": False,
                    "embedded_mark_time_known": False,
                }
        return status

    async def run_backtest(
        self,
        start_date: str,
        end_date: str,
    ) -> Dict[str, Any]:
        """Run backtest for a date range (placeholder for e2e testing).

        Args:
            start_date: Start date (YYYY-MM-DD)
            end_date: End date (YYYY-MM-DD)

        Returns:
            Backtest results
        """
        await self.initialize()

        self.logger.info(f"Running backtest from {start_date} to {end_date}")

        # This is a placeholder - full backtest would be more complex
        # For now, just run a few iterations of the trading cycle
        try:
            for _ in range(5):
                if self._shutdown_event.is_set():
                    break
                await self._trading_cycle()

            return {
                "start_date": start_date,
                "end_date": end_date,
                "status": "completed",
                "trades": self.trade_store.get_trades(limit=100),
            }

        except Exception as e:
            self.logger.error(f"Backtest error: {e}", exc_info=True)
            return {
                "start_date": start_date,
                "end_date": end_date,
                "status": "failed",
                "error": str(e),
            }
        finally:
            await self.shutdown()
