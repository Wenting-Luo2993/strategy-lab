"""Pre-market warm-up phase manager.

This module handles the pre-market warm-up phase (9:25-9:30 AM EST) which prepares
the trading bot for market open by pre-fetching data, connecting to real-time providers,
and running health checks.
"""

import asyncio
import sqlite3
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from typing import Dict, Any

from vibe.trading_bot.core.phases.base import BasePhase
from vibe.trading_bot.data.providers.types import WebSocketDataProvider
from vibe.trading_bot.api.health import set_health_state, set_readiness_blocker
from vibe.trading_bot.notifications.helper import discord_notification_context
from vibe.trading_bot.notifications.payloads import (
    RiskAlertPayload,
    SystemAlertPayload,
    SystemStatusPayload,
)
from vibe.trading_bot.utils.datetime_utils import get_market_now
from vibe.trading_bot.version import BUILD_VERSION
from vibe.common.models import OrderStatus, Position


@dataclass(frozen=True)
class WarmupOutcome:
    prepared: bool
    healthy: bool
    equity_ready: bool
    observed_at: datetime
    entry_ready: bool
    entry_blocked_reason: str | None
    exit_management_ready: bool


class WarmupPhaseManager(BasePhase):
    """Manages warm-up phase for provider connection and health verification.

    The warm-up phase prepares the bot for trading by:
    1. Pre-fetching 2 days of historical data (warm cache)
    2. Connecting to real-time data provider (WebSocket or REST)
    3. Verifying WebSocket ping/pong (confirms connection health)
    4. Pre-calculating indicators (currently just verification)
    5. Running health checks on all components
    6. Sending Discord notification with status (optional, only for pre-market)

    Used for both:
    - Pre-market warmup (9:25-9:30 AM EST) - sends Discord notification
    - Intraday restart - skips Discord notification
    """

    WEBSOCKET_PING_TIMEOUT = 70  # Finnhub pings ~60s, wait up to 70s
    CARRYOVER_FLATTEN_TIMEOUT_SECONDS = 360

    def __init__(self, orchestrator) -> None:
        super().__init__(orchestrator)
        self._critical_broker_alert_sent = False
        self.last_outcome: WarmupOutcome | None = None

    async def execute(self, send_notification: bool = True) -> bool:
        """Execute warm-up phase: prefetch data, connect provider, verify health.

        Args:
            send_notification: If True, send Discord notification (for pre-market).
                             If False, skip notification (for intraday restart).

        Returns:
            True if warm-up successful, False if errors occurred
        """
        self.last_outcome = None
        azure_runtime = getattr(self.orchestrator, "azure_runtime", None)
        recovering = (
            azure_runtime.begin_warmup(self.orchestrator._shared_ib_broker)
            if azure_runtime is not None else False
        )
        self.logger.info("=" * 60)
        if send_notification:
            self.logger.info("PRE-MARKET WARM-UP PHASE")
        else:
            self.logger.info("WARM-UP PHASE (Intraday Restart)")
        self.logger.info("=" * 60)

        market_open = self.market_scheduler.get_open_time()
        if market_open:
            self.logger.info(f"Market opens at: {market_open.strftime('%H:%M:%S %Z')}")

        warmup_success = True

        # Step 0: Clear stale data from previous session
        self._cleanup_stale_data()

        # Step 1: Pre-fetch historical data
        warmup_success &= await self._prefetch_historical_data()

        # Borrowed IB data providers need their execution owner connected first.
        broker_healthy = await self._verify_broker_health()
        warmup_success &= broker_healthy

        # Step 2: Connect to real-time provider
        warmup_success &= await self._connect_realtime_provider()

        # Step 2.5: Verify and recreate bar aggregators if missing (CRITICAL for real-time bars)
        warmup_success &= await self._verify_bar_aggregators()

        # Step 3: Pre-calculate indicators (optional)
        await self._precalculate_indicators()

        risk_manager = getattr(self.orchestrator, "portfolio_risk_manager", None)
        equity_ready = False
        if broker_healthy:
            if recovering:
                try:
                    await azure_runtime.verify_management_broker(self.orchestrator._shared_ib_broker)
                except (RuntimeError, OSError, ValueError, sqlite3.Error) as error:
                    warmup_success = False
                    self.logger.error("Azure management reconciliation failed: %s", error, exc_info=True)
                if risk_manager is not None:
                    try:
                        now = get_market_now(self.market_scheduler)
                        risk_manager.require_persisted_snapshot(
                            now.date(), self.config.broker.ib_account_id,
                            self.market_scheduler.get_open_time(now), now,
                        )
                        equity_ready = True
                    except (RuntimeError, OSError, ValueError) as error:
                        self.logger.error("Original Azure E0 is unavailable; no recovery rebasing: %s", error)
            elif azure_runtime is None:
                warmup_success &= await self._apply_carryover_position_policy(
                    send_notification=send_notification
                )
            else:
                # A new Azure owner must never inherit the legacy automatic
                # carryover flatten path, even after an earlier flat response.
                await azure_runtime.verify_startup_broker(self.orchestrator._shared_ib_broker)
            # A snapshot failure blocks entries, but not exit management.
            if not recovering:
                snapshot_ok = await self._take_session_equity_snapshot()
                equity_ready = snapshot_ok and risk_manager is not None and risk_manager.snapshot is not None
        else:
            # A transient disconnect must not persist a session-long E0 failure.
            self.logger.error(
                "Skipping carryover handling and equity snapshot until the "
                "execution connection recovers; warm-up will be retried"
            )

        # Step 5: Run health checks
        health_status, all_healthy = await self._run_health_checks()
        requires_equity = risk_manager is not None and risk_manager.require_durable_state
        preparation_ready = warmup_success and (not requires_equity or equity_ready)
        entry_blocked_reason = risk_manager.entries_blocked_reason() if risk_manager is not None else None
        if recovering and entry_blocked_reason is None:
            entry_blocked_reason = azure_runtime.recovery_entry_blocked_reason()
        if entry_blocked_reason is None and not preparation_ready:
            entry_blocked_reason = "Warm-up preparation/equity is not ready"
        if entry_blocked_reason is None and not all_healthy:
            entry_blocked_reason = "Warm-up health checks failed"
        entry_ready = preparation_ready and all_healthy and entry_blocked_reason is None
        self.last_outcome = WarmupOutcome(
            prepared=warmup_success, healthy=all_healthy, equity_ready=equity_ready,
            observed_at=get_market_now(self.market_scheduler), entry_ready=entry_ready,
            entry_blocked_reason=entry_blocked_reason, exit_management_ready=warmup_success,
        )
        if azure_runtime is not None:
            from vibe.trading_bot.core.daily_lifecycle import LifecycleBlocked

            if not recovering:
                try:
                    await azure_runtime.admit(
                        self.orchestrator._shared_ib_broker, risk_manager, self.last_outcome,
                    )
                except LifecycleBlocked as error:
                    entry_ready = False
                    entry_blocked_reason = str(error)
                    self.last_outcome = replace(
                        self.last_outcome, entry_ready=False, entry_blocked_reason=entry_blocked_reason,
                    )
            set_readiness_blocker("azure_admission", None if entry_ready else entry_blocked_reason)

        # Summary
        self.logger.info("=" * 60)
        if entry_ready:
            if send_notification:
                self.logger.info("WARM-UP COMPLETE - Ready for market open!")
            else:
                self.logger.info("WARM-UP COMPLETE - Ready for trading!")
        else:
            self.logger.warning(
                "WARM-UP COMPLETE - New entries blocked: %s "
                "(prepared=%s, equity_ready=%s, healthy=%s, exit_management_ready=%s)",
                entry_blocked_reason, preparation_ready, equity_ready, all_healthy, warmup_success,
            )
        self.logger.info("=" * 60)

        # Step 5: Send Discord notification (only for pre-market)
        if send_notification:
            await self._send_discord_notification(self.last_outcome, health_status)

        return warmup_success

    def _cleanup_stale_data(self) -> None:
        """Clear stale data and reset state from previous trading session.

        This ensures we start fresh each day:
        - Clear old real-time bars (but keep bar aggregators with callbacks)
        - Reset logging state trackers (ORB logs, approach logs)
        - Reset market closed flags
        - Reset cooldown state
        - Reset daily statistics

        Note: Bar aggregators are kept alive (they have callbacks registered).
        """
        self.logger.info("Step 0/6: Cleaning up stale data from previous session...")

        # 1. Clear stale real-time bars
        if hasattr(self.orchestrator, '_realtime_bars'):
            bars_count = len(self.orchestrator._realtime_bars)
            self.orchestrator._realtime_bars.clear()
            if bars_count > 0:
                self.logger.info(f"  Cleared {bars_count} stale bar series")
            else:
                self.logger.info("  No stale bars to clear")

        # 2. Reset logging state trackers (for fresh daily logs)
        if hasattr(self.orchestrator, '_orb_logged_today'):
            self.orchestrator._orb_logged_today.clear()
            self.logger.info("  Reset ORB logging tracker")

        if hasattr(self.orchestrator, '_last_approach_logged'):
            self.orchestrator._last_approach_logged.clear()
            self.logger.info("  Reset approach logging tracker")

        # 3. Reset market closed flag (used to avoid log spam after cooldown)
        if hasattr(self.orchestrator, '_market_closed_logged'):
            self.orchestrator._market_closed_logged = False
            self.logger.info("  Reset market closed flag")

        # 4. Reset ORB notification flag for new day
        if hasattr(self.orchestrator, '_orb_notification_sent_date'):
            self.orchestrator._orb_notification_sent_date = None
            self.logger.info("  Reset ORB notification flag")

        # 5. Reset daily statistics (proactive instead of reactive)
        from datetime import datetime
        if hasattr(self.orchestrator, '_daily_stats'):
            current_date = datetime.now(self.market_scheduler.timezone).date().isoformat()
            if self.orchestrator._daily_stats.get("date") != current_date:
                self.orchestrator._daily_stats = self.orchestrator._initialize_daily_stats()
                self.logger.info(f"  Reset daily statistics for {current_date}")

        # 6. Reset cooldown manager state from previous day
        if hasattr(self.orchestrator, 'cooldown_manager'):
            self.orchestrator.cooldown_manager.reset()
            self.logger.info("  Reset cooldown manager state")

        self.logger.info("Cleanup complete!")

    async def _prefetch_historical_data(self) -> bool:
        """Warm cache by pre-fetching 2 days of historical data.

        Returns:
            True if successful, False if errors occurred
        """
        self.logger.info("Step 1/5: Warming cache with historical data...")

        try:
            for symbol in self.orchestrator.active_symbols:
                self.logger.info(f"  Pre-fetching 2 days of data for {symbol}...")
                bars = await self.data_manager.get_data(
                    symbol=symbol,
                    timeframe="5m",
                    days=2,  # Fetch 2 days for indicator context
                )

                if bars is not None and not bars.empty:
                    self.logger.info(f"  OK {symbol}: {len(bars)} bars loaded")
                else:
                    self.logger.warning(f"  WARNING {symbol}: No data fetched")
                    return False

            self.logger.info("Cache warm-up complete!")
            return True

        except Exception as e:
            self.logger.error(f"Error during cache warm-up: {e}", exc_info=True)
            return False

    async def _connect_realtime_provider(self) -> bool:
        """Connect to real-time data provider and verify WebSocket health.

        Returns:
            True if connected successfully, False otherwise
        """
        self.logger.info("Step 2/5: Connecting to real-time data provider...")

        try:
            if self.primary_provider:
                await self.primary_provider.connect()

                if self.primary_provider.connected:
                    self.logger.info(f"   [OK] Connected to {self.primary_provider.provider_name}")

                    # Update health state
                    set_health_state(websocket_connected=True, recent_heartbeat=True)

                    # Subscribe if WebSocket
                    if isinstance(self.primary_provider, WebSocketDataProvider):
                        for symbol in self.orchestrator.active_symbols:
                            await self.primary_provider.subscribe(symbol)
                        self.logger.info(f"   [OK] Subscribed to {len(self.orchestrator.active_symbols)} symbols")

                        # Wait for first ping/pong to verify connection is truly healthy
                        # Finnhub sends pings every ~60s, so we need to wait longer
                        self.logger.info("   [*] Waiting for WebSocket ping/pong verification (up to 70s)...")
                        waited = 0
                        while waited < self.WEBSOCKET_PING_TIMEOUT:
                            if hasattr(self.primary_provider, 'last_pong_time') and self.primary_provider.last_pong_time:
                                self.logger.info(f"   [OK] WebSocket ping/pong verified after {waited:.1f}s")
                                break
                            await asyncio.sleep(1)
                            waited += 1

                        if not (hasattr(self.primary_provider, 'last_pong_time') and self.primary_provider.last_pong_time):
                            self.logger.warning("   [!] WebSocket ping/pong not received within 70s timeout")
                            self.logger.warning("   [!] Connection may be unstable (continuing anyway)")

                    return True
                else:
                    raise Exception("Connection failed - provider not connected")
            else:
                self.logger.info("No real-time provider configured (will use Yahoo Finance only)")
                return True

        except Exception as e:
            self.logger.error(f"   ❌ Failed to connect: {e}", exc_info=True)
            if self.secondary_provider:
                await self._switch_to_secondary_provider()
            self.logger.warning("Continuing without Finnhub (Yahoo Finance fallback)")
            return False

    async def _switch_to_secondary_provider(self) -> None:
        """Switch to secondary provider if primary fails."""
        try:
            self.logger.info("Attempting to switch to secondary provider...")
            await self.secondary_provider.connect()
            if self.secondary_provider.connected:
                self.orchestrator.active_provider = self.secondary_provider
                self.logger.info(f"Switched to secondary provider: {self.secondary_provider.provider_name}")
        except Exception as e:
            self.logger.error(f"Failed to connect to secondary provider: {e}")

    async def _verify_bar_aggregators(self) -> bool:
        """Verify bar aggregators exist and recreate if missing.

        Bar aggregators can be destroyed if an exception occurs during
        provider initialization. This check ensures they're always present
        after warmup completes, making the system self-healing.

        Returns:
            True if aggregators are ready, False if errors occurred
        """
        self.logger.info("Step 2.5/5: Verifying bar aggregators...")

        try:
            from vibe.trading_bot.data.aggregator import BarAggregator
            from vibe.trading_bot.data.providers.types import WebSocketDataProvider

            missing_symbols = []

            # Check if each symbol has an aggregator
            for symbol in self.orchestrator.active_symbols:
                if symbol not in self.orchestrator.bar_aggregators:
                    missing_symbols.append(symbol)

            if missing_symbols:
                self.logger.warning(f"   [!] Missing bar aggregators for: {missing_symbols}")
                self.logger.info("   [*] Recreating bar aggregators (self-healing)...")

                # Recreate missing aggregators
                for symbol in missing_symbols:
                    aggregator = BarAggregator(
                        bar_interval=self.orchestrator._bar_interval,
                        timezone=str(self.market_scheduler.timezone)
                    )
                    # Set up bar completion callback with symbol binding
                    aggregator.on_bar_complete(
                        lambda bar_dict, sym=symbol: self.orchestrator._handle_completed_bar(sym, bar_dict)
                    )
                    self.orchestrator.bar_aggregators[symbol] = aggregator
                    self.logger.info(f"   [OK] Recreated aggregator for {symbol}")

                # Re-register trade callback if WebSocket
                if self.primary_provider and isinstance(self.primary_provider, WebSocketDataProvider):
                    self.primary_provider.on_trade(self.orchestrator._handle_realtime_trade)
                    self.logger.info("   [OK] Re-registered trade callback")

                self.logger.info("   [✓] Bar aggregators restored!")
            else:
                self.logger.info(f"   [OK] All {len(self.orchestrator.active_symbols)} bar aggregators present")

            return True

        except Exception as e:
            self.logger.error(f"   ❌ Failed to verify bar aggregators: {e}", exc_info=True)
            return False

    async def _precalculate_indicators(self) -> bool:
        """Pre-calculate indicators (optional optimization).

        Currently just verifies indicator engine is ready.

        Returns:
            True if successful
        """
        self.logger.info("Step 3/5: Pre-calculating indicators...")

        try:
            if self.indicator_engine:
                self.logger.info("Indicator engine ready!")
            else:
                self.logger.warning("Indicator engine not initialized")
            return True
        except Exception as e:
            self.logger.error(f"Error checking indicators: {e}")
            return False

    async def _run_health_checks(self) -> tuple[Dict[str, Any], bool]:
        """Run health checks on all components.

        Returns:
            Tuple of (health_status dict, all_healthy bool)
        """
        self.logger.info("Step 4/5: Running health checks...")

        health_result = self.health_monitor.get_health()
        health_status = health_result.get("components", {})

        all_healthy = all(comp["status"] == "healthy" for comp in health_status.values())

        if all_healthy:
            self.logger.info("All systems healthy!")
        else:
            self.logger.warning("Some systems unhealthy:")
            for component, status in health_status.items():
                if status["status"] != "healthy":
                    self.logger.warning(f"  {component}: {status['status']}")

        return health_status, all_healthy

    async def _verify_broker_health(self) -> bool:
        """Reconnect and verify the persistent IB execution client.

        Returns:
            True if broker health is verified or not required, False otherwise
        """
        broker_config = getattr(self.config, "broker", None)
        broker_type = getattr(broker_config, "broker_type", "mock") if broker_config else "mock"

        if broker_type != "interactive_brokers":
            self.logger.info("Step 4/6: Broker health check skipped (broker_type=%s)", broker_type)
            return True

        self.logger.info("Step 4/6: Connecting and verifying IB execution client...")

        try:
            # A separate diagnostic client can pass while the order client is
            # still disconnected after the gateway's nightly restart.
            broker = self.orchestrator.exchange.broker
            if not await broker.connect():
                raise ConnectionError("IB execution client could not connect")

            if not getattr(broker_config, "health_check_enabled", True):
                self.logger.info(
                    "IB execution client connected; additional health checks disabled"
                )
                self._critical_broker_alert_sent = False
                return True

            account = await broker.get_account_info()
            if broker_config.ib_account_id and account.account_id != broker_config.ib_account_id:
                raise RuntimeError("IB account does not match the configured expectation")

            quote_symbol = broker_config.health_check_symbol or self.orchestrator.active_symbols[0]
            quote = await broker.get_market_data(quote_symbol)
            positions = await broker.get_positions()

            self.logger.info(
                "   [OK] IB execution client healthy: expected_account_verified=%s positions=%s quote=%s market_price=%s",
                bool(broker_config.ib_account_id and account.account_id == broker_config.ib_account_id),
                len(positions),
                quote.symbol,
                quote.market_price,
            )
            self.orchestrator._ib_upstream_error = None
            await self.orchestrator._report_dependency_failure("ib_upstream", None)
            self._critical_broker_alert_sent = False
            return True

        except Exception as e:
            self.logger.error("   [!] Interactive Brokers health check failed: %s", e, exc_info=True)
            await self._send_critical_broker_alert(e)
            return False

    async def _take_session_equity_snapshot(self) -> bool:
        """Capture E0, the account equity every sizing cap uses for the session.

        Only runs when the ruleset has a ``portfolio:`` block. A snapshot
        already persisted for today (bot restarted mid-session) is reused, so
        the caps do not drift with intraday equity. After the open a snapshot
        is only taken from a provably untouched account (flat, no working
        orders, no fills today), whose NLV still equals session-start equity;
        it is flagged ``late`` for audit. Otherwise, and on any failure,
        entries stay blocked for the session and one EQUITY_SNAPSHOT_FAILED
        alert is sent; there is no fallback value. This step never raises.
        """
        risk_manager = getattr(self.orchestrator, "portfolio_risk_manager", None)
        if risk_manager is None:
            return True

        from vibe.trading_bot.execution.portfolio_risk import (
            SNAPSHOT_FAILED,
            SessionEquitySnapshot,
        )

        now = get_market_now(self.market_scheduler)
        session_date = now.date()
        try:
            existing = risk_manager.begin_session(session_date)
            if existing is not None:
                if risk_manager.require_durable_state:
                    risk_manager.require_persisted_snapshot(
                        session_date, self.config.broker.ib_account_id,
                        self.market_scheduler.get_open_time(now), now,
                    )
                if risk_manager.capital_policy.enabled:
                    self.orchestrator.exchange.bind_capital_allocation(
                        risk_manager._allocation(), initial=False,
                    )
                self.logger.info(
                    "Step 4.6/6: Reusing session equity snapshot E0=$%.2f taken at %s",
                    existing.equity,
                    existing.taken_at.isoformat(),
                )
                return True

            if risk_manager.halted_reason == SNAPSHOT_FAILED:
                self.logger.error(
                    "Step 4.6/6: Session equity snapshot already failed for %s; "
                    "entries blocked: %s",
                    session_date,
                    risk_manager.halt_detail,
                )
                await self._alert_snapshot_failure(risk_manager, now)
                return False

            market_open = self.market_scheduler.get_open_time(now)
            late = market_open is not None and now >= market_open
            if late:
                if risk_manager.account_base_currency == "CAD":
                    raise RuntimeError("Late USD E0 cannot be inferred from untouched CAD cash; FX can move")
                # After the open, NLV equals session-start equity only if the
                # account has not been touched today.
                untouched, detail = await self._session_untouched(session_date)
                if not untouched:
                    raise RuntimeError(
                        "no session-start snapshot and the account traded or holds "
                        f"orders/positions this session ({detail}); a late snapshot "
                        "would size off intraday equity"
                    )

            self.logger.info(
                "Step 4.6/6: Taking session-start equity snapshot%s...",
                " (late: account flat with no fills today)" if late else "",
            )
            account = await self.orchestrator.exchange.get_account()
            account_available_at = get_market_now(self.market_scheduler)
            valuation = await risk_manager.prepare_valuation(
                account, self.orchestrator.exchange,
                decision_at=(
                    (lambda: get_market_now(self.market_scheduler))
                    if risk_manager.account_currency(account) == "CAD"
                    else (lambda: account_available_at)
                ),
            )
            equity = risk_manager.current_equity(account, valuation)
            if equity is None:
                raise ValueError(
                    f"NetLiquidation unavailable or non-positive: {account.broker_equity!r}"
                )
            captured_at = valuation.decision_at if valuation else account_available_at
            if risk_manager.capital_policy.enabled and (
                await self.orchestrator.exchange.get_positions()
                or await self.orchestrator.exchange.get_open_orders()
            ):
                raise ValueError("New capital allocation requires a fresh flat, order-free broker view")
            allocation = await risk_manager.initial_capital_allocation(
                account, self.orchestrator.exchange, equity, valuation,
            )
            if allocation is not None:
                captured_at = get_market_now(self.market_scheduler)
                if market_open is None or captured_at >= market_open:
                    raise ValueError("New capital allocation requires completed pre-open evidence")
                self.orchestrator.exchange.bind_capital_allocation(allocation, initial=True)
            if valuation is not None and valuation.account_base_currency == "CAD" and (
                market_open is None or captured_at >= market_open
            ):
                raise RuntimeError("CAD-to-USD E0 became available after the pre-open deadline")
            snapshot = SessionEquitySnapshot(
                session_date=session_date,
                equity=equity,
                taken_at=captured_at,
                account_id=account.account_id,
                late=late or (risk_manager.require_durable_state and (
                    market_open is None or captured_at >= market_open
                )),
                equity_currency="USD" if valuation else getattr(account, "equity_currency", None),
                native_equity=risk_manager.native_equity(account) if valuation else None,
                native_equity_currency=getattr(account, "equity_currency", None) if valuation else None,
                risk_valuation=valuation.to_dict() if valuation else None,
                account_available_at=account_available_at if valuation else None,
                capital_allocation=allocation,
            )
            risk_manager.record_snapshot(snapshot)
            if risk_manager.require_durable_state:
                risk_manager.require_persisted_snapshot(
                    session_date, self.config.broker.ib_account_id, market_open, captured_at,
                )
            self.logger.info(
                "   [OK] Session equity E0=%.2f (currency=%s, late=%s)",
                snapshot.equity,
                snapshot.equity_currency or "unknown",
                snapshot.late,
            )
        except Exception as e:
            self.logger.error(
                "   [!] Session equity snapshot failed; entries blocked for %s: %s",
                session_date,
                e,
                exc_info=True,
            )
            try:
                risk_manager.record_snapshot_failure(session_date, str(e))
            except Exception as record_error:
                self.logger.error(
                    "Could not record snapshot failure: %s", record_error, exc_info=True
                )
            await self._alert_snapshot_failure(risk_manager, now)
            return False

        persist = getattr(self.orchestrator, "_persist_dashboard_account_and_positions", None)
        if persist is not None:
            await persist(reason="session_start_equity", account=account)
        return True

    async def _session_untouched(self, session_date) -> tuple[bool, str]:
        """Whether the account is flat, has no working orders and no fills today.

        Only then is current NetLiquidation the session-start equity, so a
        snapshot taken after the open is still exact. Any doubt (a source
        that cannot be read) counts as touched.
        """
        exchange = self.orchestrator.exchange
        list_positions = getattr(exchange, "list_positions", None)
        if list_positions is None:
            return False, "positions cannot be listed"
        positions = [p for p in await list_positions() if float(p.quantity) != 0]
        if positions:
            return False, "open positions: " + ", ".join(sorted(p.symbol for p in positions))

        working = []
        list_open_orders = getattr(exchange, "list_open_orders", None)
        if list_open_orders is not None:
            working = [order.order_id for order in list_open_orders()]
        elif hasattr(exchange, "get_all_orders"):
            working = [
                order.order_id
                for order in exchange.get_all_orders().values()
                if order.status in (
                    OrderStatus.CREATED,
                    OrderStatus.PENDING,
                    OrderStatus.SUBMITTED,
                    OrderStatus.PARTIAL,
                )
            ]
        else:
            return False, "open orders cannot be listed"
        trade_executor = getattr(self.orchestrator, "trade_executor", None)
        pending_entries = getattr(trade_executor, "_pending_entries", {}) or {}
        working.extend(pending_entries)
        if working:
            return False, f"working orders: {', '.join(sorted(set(map(str, working))))}"

        reconcile = getattr(exchange, "reconcile_todays_executions", None)
        if reconcile is not None:
            # The local journal misses fills that happened while the bot was
            # down (e.g. a broker-side protective stop). Unreadable history
            # counts as touched.
            try:
                await reconcile()
            except Exception as exc:
                self.logger.error(
                    "Broker execution reconciliation failed: %s", exc, exc_info=True
                )
                return False, f"broker execution history unavailable: {exc}"

        list_executions = getattr(exchange, "list_durable_executions", None)
        if list_executions is not None:
            executions = list_executions()
        elif hasattr(exchange, "get_all_orders"):
            executions = [
                execution
                for order in exchange.get_all_orders().values()
                for execution in order.executions
            ]
        else:
            return False, "executions cannot be listed"
        tz = self.market_scheduler.timezone
        today = [
            execution
            for execution in executions
            if self._execution_market_date(execution.get("filled_at"), tz) in (session_date, None)
        ]
        if today:
            return False, f"{len(today)} execution(s) today"
        return True, "flat, no working orders, no fills today"

    @staticmethod
    def _execution_market_date(value, tz):
        """Market date of an execution timestamp; None when unparseable (counts as today)."""
        if value is None:
            return None
        try:
            filled_at = value if isinstance(value, datetime) else datetime.fromisoformat(str(value))
        except ValueError:
            return None
        if filled_at.tzinfo is None:
            filled_at = filled_at.replace(tzinfo=timezone.utc)
        return filled_at.astimezone(tz).date()

    async def _alert_snapshot_failure(self, risk_manager, now) -> None:
        """Send EQUITY_SNAPSHOT_FAILED once per session."""
        if not risk_manager.take_unsent_failure_alert():
            return
        await self._send_risk_alert(
            RiskAlertPayload(
                event_type="EQUITY_SNAPSHOT_FAILED",
                timestamp=now,
                session_date=now.date().isoformat(),
                message=(
                    "No session-start equity snapshot is available, so position "
                    "sizing has no basis. New entries are blocked for this session; "
                    "open positions are still managed."
                ),
                error=risk_manager.halt_detail or risk_manager.snapshot_error,
                version=BUILD_VERSION,
            )
        )

    async def _send_risk_alert(self, payload: RiskAlertPayload) -> None:
        webhook_url = self.config.notifications.discord_webhook_url
        if not webhook_url:
            self.logger.warning("Risk alert not sent to Discord: webhook not configured")
            return
        try:
            async with discord_notification_context(webhook_url) as notifier:
                await notifier.send_risk_alert(payload)
        except Exception as e:
            self.logger.error("Failed to send risk alert: %s", e, exc_info=True)

    async def _send_critical_broker_alert(self, error: Exception) -> None:
        """Notify operators when all IB warm-up connection attempts fail."""
        if self._critical_broker_alert_sent:
            return

        webhook_url = self.config.notifications.discord_webhook_url
        if not webhook_url:
            self.logger.warning(
                "Critical IB warm-up failure could not be sent to Discord: webhook not configured"
            )
            return

        payload = SystemAlertPayload(
            event_type="SYSTEM_ERROR",
            timestamp=get_market_now(self.market_scheduler),
            severity="critical",
            title="Critical: IB Warm-up Failed",
            message=(
                "The trading bot could not complete Interactive Brokers connection "
                "and synchronization after all configured attempts. Trading is disabled."
            ),
            component="interactive_brokers",
            action_required=(
                "Check IB Gateway login, connectivity and market-data access. "
                "The bot will retry warm-up."
            ),
            version=BUILD_VERSION,
            details={
                "attempts": self.config.broker.ib_connect_max_retries,
                "error": str(error),
            },
        )

        try:
            async with discord_notification_context(webhook_url) as notifier:
                sent = await notifier.send_system_alert(payload)
            if not sent:
                self.logger.error("Discord rejected the critical IB warm-up alert")
                return
            self._critical_broker_alert_sent = True
        except Exception as notification_error:
            self.logger.error(
                "Failed to send critical IB warm-up alert: %s",
                notification_error,
                exc_info=True,
            )

    async def _apply_carryover_position_policy(self, send_notification: bool) -> bool:
        """Apply configured policy for broker positions carried into a new trading day.

        ORB is an intraday strategy, so the production default is to flatten carryovers
        during pre-market warmup. Intraday restarts skip automatic flattening to avoid
        accidentally closing a same-day recovery position.
        """
        policy = getattr(self.config.strategy, "carryover_position_policy", "block_new_entries")
        policy = (policy or "block_new_entries").strip().lower()

        if policy in {"block_new_entries", "manual_only"}:
            self.logger.info("Step 4.5/6: Carryover position policy=%s; no warmup flattening", policy)
            return True

        if policy != "flatten_at_market_open":
            self.logger.warning(
                "Step 4.5/6: Unknown carryover_position_policy=%s; blocking entries without flattening",
                policy,
            )
            return True

        if not send_notification:
            self.logger.info(
                "Step 4.5/6: Skipping carryover flattening during intraday restart"
            )
            return True

        exchange = getattr(self.orchestrator, "exchange", None)
        if exchange is None:
            self.logger.info("Step 4.5/6: No exchange available for carryover check")
            return True

        self.logger.info("Step 4.5/6: Flattening broker carryover positions for intraday ORB policy...")
        success = True

        for symbol in self.orchestrator.active_symbols:
            try:
                position = await exchange.get_position(symbol)
                if position is None or position.quantity == 0:
                    self.logger.info("  [OK] %s: no broker carryover position", symbol)
                    continue

                flattened = await self._flatten_carryover_position(symbol, position)
                success &= flattened

            except Exception as e:
                success = False
                self.logger.error("  [!] Failed to apply carryover policy for %s: %s", symbol, e, exc_info=True)

        return success

    async def _flatten_carryover_position(self, symbol: str, position: Position) -> bool:
        """Submit a market order to close one broker carryover position."""
        quantity = abs(int(position.quantity))

        self.logger.warning(
            "  [CARRYOVER FLATTEN] %s: closing %s %s share(s) at market before ORB entries",
            symbol,
            position.side,
            quantity,
        )

        result = await self.orchestrator.trade_executor._close_position(
            symbol,
            cancel_after_seconds=self.CARRYOVER_FLATTEN_TIMEOUT_SECONDS,
        )
        if not result.success:
            self.logger.error(
                "  [!] %s carryover flatten failed: %s",
                symbol,
                result.reason,
            )
            return False

        self.logger.info(
            "  [OK] %s carryover flattened: order_id=%s filled=%s avg_price=%s",
            symbol,
            result.order_id,
            result.position_size,
            result.avg_price,
        )

        strategy = getattr(self.orchestrator, "strategy", None)
        if strategy is not None:
            strategy.close_position(symbol)
            if hasattr(strategy, "clear_traded_today"):
                strategy.clear_traded_today(symbol)

        return True

    async def _send_discord_notification(
        self,
        outcome: WarmupOutcome,
        health_status: Dict[str, Any]
    ) -> None:
        """Send warm-up status to Discord.

        Args:
            outcome: Separate preparation/equity/entry/exit readiness evidence
            health_status: Health status details from health monitor
        """
        if (
            not self.config.notifications.discord_webhook_url
            or not getattr(self.config.notifications, "notify_routine", True)
        ):
            self.logger.debug("Routine Discord notifications disabled or webhook not configured, skipping warm-up notification")
            return

        try:
            # Determine overall status
            overall_status = "healthy" if outcome.entry_ready else "degraded"

            # Get provider status and verify ping/pong
            primary_provider_status = None
            primary_provider_name = None
            websocket_ping_received = False

            if self.primary_provider:
                primary_provider_name = self.primary_provider.provider_name
                primary_provider_status = "connected" if self.primary_provider.connected else "disconnected"

                # Check if WebSocket ping/pong was actually verified
                if hasattr(self.primary_provider, 'last_pong_time') and self.primary_provider.last_pong_time:
                    websocket_ping_received = True

            payload = SystemStatusPayload(
                event_type="MARKET_START",
                timestamp=get_market_now(self.market_scheduler),
                overall_status=overall_status,
                warmup_completed=outcome.prepared,
                entry_ready=outcome.entry_ready,
                entry_blocked_reason=outcome.entry_blocked_reason,
                exit_management_ready=outcome.exit_management_ready,
                equity_ready=(
                    outcome.equity_ready
                    if getattr(self.orchestrator, "portfolio_risk_manager", None) is not None else None
                ),
                primary_provider_status=primary_provider_status,
                primary_provider_name=primary_provider_name,
                websocket_ping_received=websocket_ping_received,
                market_status="pre_market",
                version=BUILD_VERSION,
                details={
                    "components": health_status,
                    "all_healthy": outcome.healthy,
                    "message": "Ready for market open!" if outcome.entry_ready
                               else f"New entries blocked: {outcome.entry_blocked_reason}"
                }
            )
            async with discord_notification_context(self.config.notifications.discord_webhook_url) as notifier:
                await notifier.send_system_status(payload)
            self.logger.debug("Warm-up status notification sent to Discord")

        except Exception as e:
            self.logger.warning("Failed to send warm-up notification to Discord (%s)", type(e).__name__)
