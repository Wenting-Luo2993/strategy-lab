"""Discord embed message formatter for order notifications."""

from datetime import datetime
from typing import Dict, List, Any, Optional
from vibe.trading_bot.notifications.payloads import (
    OrderNotificationPayload,
    TradeClosedPayload,
    SystemStatusPayload,
    SystemAlertPayload,
    ORBLevelsPayload,
    DailySummaryPayload,
    ParityReportPayload,
    RiskAlertPayload,
)


class DiscordNotificationFormatter:
    """Formats order notification payloads into Discord embed messages.

    Creates Discord webhook payloads with proper formatting, colors, and field layout.
    Messages are kept under 2000 character limit per Discord API.
    """

    # Color scheme (discord colors as 0x-prefixed integers)
    COLORS = {
        "ORDER_SENT": 0x3498db,      # Blue
        "ORDER_FILLED": 0x2ecc71,    # Green
        "ORDER_CANCELLED": 0xe74c3c,  # Red
        "TRADE_CLOSED_PROFIT": 0x2ecc71,  # Green
        "TRADE_CLOSED_LOSS": 0xe74c3c,    # Red
        "TRADE_CLOSED_FLAT": 0x95a5a6,    # Gray
        "MARKET_START": 0x2ecc71,    # Green
        "MARKET_CLOSE": 0xf39c12,    # Orange
        "ORB_ESTABLISHED": 0x9b59b6,  # Purple
        "SYSTEM_WARNING": 0xf39c12,   # Orange
        "SYSTEM_ERROR": 0xe74c3c,     # Red
        "DAILY_LOSS_LIMIT": 0xe74c3c,        # Red
        "EQUITY_SNAPSHOT_FAILED": 0xe74c3c,  # Red
        "PARITY_MATCH": 0x2ecc71,     # Green
        "PARITY_MISMATCH": 0xf39c12,  # Orange
    }

    STATUS_COLORS = {
        "healthy": 0x2ecc71,      # Green
        "degraded": 0xf39c12,     # Orange
        "unhealthy": 0xe74c3c,    # Red
    }

    def format(self, payload: OrderNotificationPayload) -> Dict[str, Any]:
        """Format notification payload into Discord webhook message.

        Args:
            payload: Order notification payload

        Returns:
            Dictionary with 'embeds' key containing Discord embed data
        """
        color = self.COLORS.get(payload.event_type, 0x95a5a6)

        if payload.event_type == "ORDER_SENT":
            embed = self._format_order_sent(payload, color)
        elif payload.event_type == "ORDER_FILLED":
            embed = self._format_order_filled(payload, color)
        elif payload.event_type == "ORDER_CANCELLED":
            embed = self._format_order_cancelled(payload, color)
        else:
            embed = self._format_generic(payload, color)

        return {"embeds": [embed]}

    def _format_order_sent(
        self,
        payload: OrderNotificationPayload,
        color: int
    ) -> Dict[str, Any]:
        """Format ORDER_SENT notification."""
        fields = [
            {"name": "Symbol", "value": payload.symbol, "inline": True},
            {"name": "Side", "value": payload.side.upper(), "inline": True},
            {"name": "Type", "value": payload.order_type, "inline": True},
            {"name": "Quantity", "value": f"{payload.quantity:,.0f}", "inline": True},
            {"name": "Strategy", "value": payload.strategy_name, "inline": True},
        ]

        if payload.order_price is not None:
            fields.append({
                "name": "Order Price",
                "value": f"${payload.order_price:.2f}",
                "inline": True
            })

        if payload.signal_reason:
            fields.append({
                "name": "Signal Reason",
                "value": payload.signal_reason,
                "inline": False
            })

        return {
            "title": f"📤 Order Sent - {payload.symbol}",
            "color": color,
            "fields": fields,
            "timestamp": payload.timestamp.isoformat(),
            "footer": {"text": f"Order ID: {payload.order_id}"}
        }

    def _format_order_filled(
        self,
        payload: OrderNotificationPayload,
        color: int
    ) -> Dict[str, Any]:
        """Format ORDER_FILLED notification with P&L for closing trades."""
        fields = [
            {"name": "Symbol", "value": payload.symbol, "inline": True},
            {"name": "Side", "value": payload.side.upper(), "inline": True},
            {"name": "Type", "value": payload.order_type, "inline": True},
            {
                "name": "Fill Price",
                "value": f"${payload.fill_price:.2f}",
                "inline": True
            },
            {
                "name": "Filled Qty",
                "value": f"{payload.filled_quantity:,.0f}",
                "inline": True
            },
            {"name": "Strategy", "value": payload.strategy_name, "inline": True},
        ]

        # Add slippage if calculable
        slippage = payload.get_slippage()
        if slippage is not None:
            slippage_str = f"${slippage:.2f}"
            if abs(slippage) > 0.01:  # Only show if significant
                fields.append({
                    "name": "Slippage",
                    "value": slippage_str,
                    "inline": True
                })

        if payload.signal_reason:
            fields.append({
                "name": "Reason",
                "value": payload.signal_reason,
                "inline": False
            })

        return {
            "title": f"✅ Order Filled - {payload.symbol}",
            "color": color,
            "fields": fields,
            "timestamp": payload.timestamp.isoformat(),
            "footer": {"text": f"Order ID: {payload.order_id}"}
        }

    def _format_order_cancelled(
        self,
        payload: OrderNotificationPayload,
        color: int
    ) -> Dict[str, Any]:
        """Format ORDER_CANCELLED notification."""
        fields = [
            {"name": "Symbol", "value": payload.symbol, "inline": True},
            {"name": "Side", "value": payload.side.upper(), "inline": True},
            {"name": "Type", "value": payload.order_type, "inline": True},
            {"name": "Quantity", "value": f"{payload.quantity:,.0f}", "inline": True},
            {"name": "Strategy", "value": payload.strategy_name, "inline": True},
        ]

        if payload.filled_quantity is not None and payload.filled_quantity > 0:
            fields.append({
                "name": "Filled",
                "value": f"{payload.filled_quantity:,.0f}",
                "inline": True
            })

        if payload.remaining_quantity is not None and payload.remaining_quantity > 0:
            fields.append({
                "name": "Unfilled",
                "value": f"{payload.remaining_quantity:,.0f}",
                "inline": True
            })

        if payload.cancel_reason:
            fields.append({
                "name": "Reason",
                "value": payload.cancel_reason,
                "inline": False
            })

        return {
            "title": f"❌ Order Cancelled - {payload.symbol}",
            "color": color,
            "fields": fields,
            "timestamp": payload.timestamp.isoformat(),
            "footer": {"text": f"Order ID: {payload.order_id}"}
        }

    def _format_generic(
        self,
        payload: OrderNotificationPayload,
        color: int
    ) -> Dict[str, Any]:
        """Format generic notification for unknown event types."""
        fields = [
            {"name": "Event Type", "value": payload.event_type, "inline": True},
            {"name": "Symbol", "value": payload.symbol, "inline": True},
            {"name": "Side", "value": payload.side.upper(), "inline": True},
        ]

        return {
            "title": f"📋 Order Event - {payload.symbol}",
            "color": color,
            "fields": fields,
            "timestamp": payload.timestamp.isoformat(),
            "footer": {"text": f"Order ID: {payload.order_id}"}
        }

    def format_system_status(self, payload: SystemStatusPayload) -> Dict[str, Any]:
        """Format system status payload into Discord webhook message.

        Args:
            payload: System status notification payload

        Returns:
            Dictionary with 'embeds' key containing Discord embed data
        """
        # Choose color based on overall status
        color = self.STATUS_COLORS.get(payload.overall_status, 0x95a5a6)

        if payload.event_type == "MARKET_START":
            embed = self._format_market_start(payload, color)
        elif payload.event_type == "MARKET_CLOSE":
            embed = self._format_market_close(payload, color)
        else:
            embed = self._format_generic_status(payload, color)

        return {"embeds": [embed]}

    def _format_market_start(
        self,
        payload: SystemStatusPayload,
        color: int
    ) -> Dict[str, Any]:
        """Format MARKET_START notification."""
        # Status emoji
        status_emoji = {
            "healthy": "✅",
            "degraded": "⚠️",
            "unhealthy": "❌"
        }.get(payload.overall_status, "❓")

        fields = [
            {
                "name": "Overall Status",
                "value": f"{status_emoji} **{payload.overall_status.upper()}**",
                "inline": True
            }
        ]

        # Warm-up status
        if payload.warmup_completed is not None:
            warmup_emoji = "✅" if payload.warmup_completed else "❌"
            fields.append({
                "name": "Warm-up Phase",
                "value": f"{warmup_emoji} {'Completed' if payload.warmup_completed else 'Failed'}",
                "inline": True
            })

        for name, ready in (
            ("Entry Readiness", payload.entry_ready),
            ("Session Equity Evidence", payload.equity_ready),
            ("Exit Management", payload.exit_management_ready),
        ):
            if ready is not None:
                fields.append({
                    "name": name, "value": "Ready" if ready else "Blocked", "inline": True,
                })
        if payload.entry_blocked_reason:
            fields.append({
                "name": "Entry Blocked Reason", "value": payload.entry_blocked_reason, "inline": False,
            })

        # Primary provider
        if payload.primary_provider_name:
            provider_status = payload.primary_provider_status or "unknown"
            provider_emoji = {
                "connected": "🟢",
                "disconnected": "🔴",
                "error": "❌"
            }.get(provider_status, "❓")

            fields.append({
                "name": "Primary Data Source",
                "value": f"{provider_emoji} {payload.primary_provider_name} ({provider_status})",
                "inline": False
            })

        # WebSocket ping status
        if payload.websocket_ping_received is not None:
            ping_emoji = "✅" if payload.websocket_ping_received else "⚠️"
            ping_status = "Verified" if payload.websocket_ping_received else "Waiting"
            fields.append({
                "name": "WebSocket Ping/Pong",
                "value": f"{ping_emoji} {ping_status}",
                "inline": True
            })

        # Secondary provider (if exists)
        if payload.secondary_provider_name:
            secondary_status = payload.secondary_provider_status or "unknown"
            secondary_emoji = {
                "connected": "🟢",
                "disconnected": "🔴",
                "error": "❌"
            }.get(secondary_status, "❓")

            fields.append({
                "name": "Fallback Data Source",
                "value": f"{secondary_emoji} {payload.secondary_provider_name} ({secondary_status})",
                "inline": False
            })

        # Additional details
        if payload.details:
            for key, value in payload.details.items():
                fields.append({
                    "name": key,
                    "value": str(value),
                    "inline": True
                })

        # Footer with version info
        footer_text = "Trading Bot Status"
        if payload.version:
            footer_text = f"Trading Bot {payload.version}"

        entry_ready = payload.overall_status == "healthy" and payload.entry_ready is not False
        return {
            "title": "🔔 Market Open - Trading Bot Ready" if entry_ready else "🔔 Market Open - Entry Readiness Degraded",
            "description": (
                "Bot has completed warm-up and is ready for trading" if entry_ready
                else payload.entry_blocked_reason or "Warm-up has not established entry readiness"
            ),
            "color": color,
            "fields": fields,
            "timestamp": payload.timestamp.isoformat(),
            "footer": {"text": footer_text}
        }

    def _format_market_close(
        self,
        payload: SystemStatusPayload,
        color: int
    ) -> Dict[str, Any]:
        """Format MARKET_CLOSE notification."""
        fields = []

        # Add any daily summary info from details
        if payload.details:
            for key, value in payload.details.items():
                fields.append({
                    "name": key,
                    "value": str(value),
                    "inline": True
                })

        # Footer with version info
        footer_text = "Trading Bot Status"
        if payload.version:
            footer_text = f"Trading Bot {payload.version}"

        return {
            "title": "🌙 Market Closed - Cooldown Phase",
            "description": "Market has closed. Bot entering 5-minute cooldown for final processing.",
            "color": color,
            "fields": fields if fields else [{"name": "Status", "value": "Cooldown in progress", "inline": False}],
            "timestamp": payload.timestamp.isoformat(),
            "footer": {"text": footer_text}
        }

    def _format_generic_status(
        self,
        payload: SystemStatusPayload,
        color: int
    ) -> Dict[str, Any]:
        """Format generic system status notification."""
        fields = [
            {
                "name": "Event Type",
                "value": payload.event_type,
                "inline": True
            },
            {
                "name": "Status",
                "value": payload.overall_status,
                "inline": True
            }
        ]

        if payload.details:
            for key, value in payload.details.items():
                fields.append({
                    "name": key,
                    "value": str(value),
                    "inline": True
                })

        return {
            "title": "📊 System Status Update",
            "color": color,
            "fields": fields,
            "timestamp": payload.timestamp.isoformat(),
            "footer": {"text": "Trading Bot Status"}
        }

    def format_system_alert(self, payload: SystemAlertPayload) -> Dict[str, Any]:
        """Format system warning/error payload into Discord webhook message."""
        color = self.COLORS.get(payload.event_type, 0x95a5a6)
        fields = [
            {"name": "Severity", "value": payload.severity.upper(), "inline": True},
        ]
        if payload.component:
            fields.append({"name": "Component", "value": payload.component, "inline": True})
        if payload.action_required:
            fields.append({"name": "Action Required", "value": payload.action_required, "inline": False})
        if payload.details:
            for key, value in payload.details.items():
                fields.append({"name": key, "value": str(value), "inline": True})

        footer_text = "Trading Bot Alert"
        if payload.version:
            footer_text = f"Trading Bot {payload.version}"

        embed = {
            "title": payload.title,
            "description": payload.message,
            "color": color,
            "fields": fields,
            "timestamp": payload.timestamp.isoformat(),
            "footer": {"text": footer_text},
        }
        return {"embeds": [embed]}

    def format_risk_alert(self, payload: RiskAlertPayload) -> Dict[str, Any]:
        """Format an account-level risk event (daily loss limit, snapshot failure)."""
        titles = {
            "DAILY_LOSS_LIMIT": "🛑 Daily Loss Limit Reached",
            "EQUITY_SNAPSHOT_FAILED": "🛑 Session Equity Snapshot Failed",
        }
        fields: List[Dict[str, Any]] = [
            {"name": "Session", "value": payload.session_date, "inline": True},
        ]
        if payload.currency is not None:
            fields.append({"name": "Money Currency", "value": payload.currency, "inline": True})
        if payload.session_equity is not None:
            fields.append(
                {"name": "Session Equity", "value": f"${payload.session_equity:,.2f}", "inline": True}
            )
        if payload.current_equity is not None:
            fields.append(
                {"name": "Current Equity", "value": f"${payload.current_equity:,.2f}", "inline": True}
            )
        if payload.pnl is not None:
            fields.append({"name": "Session P&L", "value": f"${payload.pnl:+,.2f}", "inline": True})
        if payload.limit is not None:
            fields.append({"name": "Limit", "value": f"${payload.limit:+,.2f}", "inline": True})
        if payload.event_type == "DAILY_LOSS_LIMIT":
            fields.append(
                {"name": "Cancelled Entries", "value": str(payload.cancelled_entries), "inline": True}
            )
            fields.append(
                {
                    "name": "Close Orders Submitted",
                    "value": ", ".join(payload.flattened_symbols) or "none",
                    "inline": False,
                }
            )
        if payload.error:
            fields.append({"name": "Error", "value": payload.error[:1000], "inline": False})
        fields.append(
            {"name": "Action", "value": "New entries blocked until the next session", "inline": False}
        )
        return {
            "embeds": [{
                "title": titles[payload.event_type],
                "description": payload.message,
                "color": self.COLORS[payload.event_type],
                "fields": fields,
                "timestamp": payload.timestamp.isoformat(),
                "footer": {"text": f"Trading Bot {payload.version}" if payload.version else "Trading Bot"},
            }]
        }

    def format_parity_report(self, payload: ParityReportPayload) -> Dict[str, Any]:
        """Format the daily live-vs-backtest parity and slippage report."""
        clean = payload.mismatched == 0 and not payload.errors
        color = self.COLORS["PARITY_MATCH" if clean else "PARITY_MISMATCH"]

        def ticks(value: Optional[float]) -> str:
            return "n/a" if value is None else f"{value:+.1f}"

        fields: List[Dict[str, Any]] = [
            {"name": "Matched", "value": str(payload.matched), "inline": True},
            {"name": "Mismatched", "value": str(payload.mismatched), "inline": True},
            {"name": "Entry Fills", "value": str(payload.entry_fills), "inline": True},
            {
                "name": "Entry Slippage (normal fills, ticks)",
                "value": (
                    f"mean {ticks(payload.mean_slippage_ticks)} / "
                    f"median {ticks(payload.median_slippage_ticks)} "
                    f"(modelled +{payload.modelled_slippage_ticks}"
                    + (f", n={payload.normal_fills}" if payload.normal_fills is not None else "")
                    + ")"
                ),
                "inline": False,
            },
            {
                "name": "Market Gaps",
                "value": (
                    f"{payload.gap_fills} (mean {ticks(payload.mean_gap_slippage_ticks)} "
                    "vs backtest base)"
                ),
                "inline": True,
            },
            {"name": "Late Placements", "value": str(payload.late_placements), "inline": True},
        ]
        if payload.mismatch_lines:
            fields.append({
                "name": "Mismatches",
                "value": "\n".join(payload.mismatch_lines)[:1000],
                "inline": False,
            })
        if payload.errors:
            fields.append({
                "name": "Not Compared",
                "value": "\n".join(f"{k}: {v}" for k, v in payload.errors.items())[:1000],
                "inline": False,
            })
        return {
            "embeds": [{
                "title": "🔍 Live vs Backtest Parity",
                "description": (
                    f"Session {payload.session_date}: live trades replayed through the "
                    "backtest resting-stop path with the same ruleset and session equity."
                ),
                "color": color,
                "fields": fields,
                "timestamp": payload.timestamp.isoformat(),
                "footer": {"text": f"Trading Bot {payload.version}" if payload.version else "Trading Bot"},
            }]
        }

    def format_orb_levels(self, payload: ORBLevelsPayload) -> Dict[str, Any]:
        """Format ORB levels payload into Discord webhook message.

        Args:
            payload: ORB levels notification payload

        Returns:
            Dictionary with 'embeds' key containing Discord embed data
        """
        color = self.COLORS.get("ORB_ESTABLISHED", 0x9b59b6)

        # Build description with ORB levels for each symbol
        description_lines = []
        fields = []

        for symbol, levels in sorted(payload.symbols.items()):
            orb_high = levels["high"]
            orb_low = levels["low"]
            orb_range = levels["range"]
            body_pct = levels.get("body_pct", 0)

            # Add field for each symbol
            range_pct = (orb_range / orb_low * 100) if orb_low > 0 else 0

            field_value = (
                f"**High**: ${orb_high:.2f}\n"
                f"**Low**: ${orb_low:.2f}\n"
                f"**Range**: ${orb_range:.2f} ({range_pct:.2f}%)\n"
                f"**First Bar Body**: {body_pct:.1f}%"
            )

            fields.append({
                "name": f"📊 {symbol}",
                "value": field_value,
                "inline": True
            })

        # Summary description
        symbol_count = len(payload.symbols)
        description = (
            f"Opening Range Breakout levels established for **{symbol_count}** symbol(s).\n"
            f"Levels calculated from first 5 minutes of trading (9:30-9:35 AM EST)."
        )

        # Footer with version info
        footer_text = "ORB Strategy"
        if payload.version:
            footer_text = f"Trading Bot {payload.version}"

        return {
            "embeds": [{
                "title": "📈 ORB Levels Established",
                "description": description,
                "color": color,
                "fields": fields,
                "timestamp": payload.timestamp.isoformat(),
                "footer": {"text": footer_text}
            }]
        }

    def format_trade_closed(self, payload: TradeClosedPayload) -> Dict[str, Any]:
        """Format TRADE_CLOSED payload into Discord webhook message.

        Args:
            payload: Trade closed payload with P&L details

        Returns:
            Dictionary with 'embeds' key containing Discord embed data
        """
        if payload.pnl_total > 0:
            color = self.COLORS["TRADE_CLOSED_PROFIT"]
            result_emoji = "🟢"
        elif payload.pnl_total < 0:
            color = self.COLORS["TRADE_CLOSED_LOSS"]
            result_emoji = "🔴"
        else:
            color = self.COLORS["TRADE_CLOSED_FLAT"]
            result_emoji = "⚪"

        pnl_str = f"${payload.pnl_total:+.2f} ({payload.pnl_pct:+.2f}%)"
        fields = [
            {"name": "Symbol", "value": payload.symbol, "inline": True},
            {"name": "Side", "value": payload.side.upper(), "inline": True},
            {"name": "Qty", "value": f"{payload.quantity:,.0f}", "inline": True},
            {"name": "Entry", "value": f"${payload.entry_price:.2f}", "inline": True},
            {"name": "Exit", "value": f"${payload.exit_price:.2f}", "inline": True},
            {"name": f"{result_emoji} P&L", "value": pnl_str, "inline": True},
            {"name": "Exit Reason", "value": payload.exit_reason, "inline": True},
            {"name": "Strategy", "value": payload.strategy_name, "inline": True},
        ]

        footer_text = "Trading Bot"
        if payload.version:
            footer_text = f"Trading Bot {payload.version}"

        return {
            "embeds": [{
                "title": f"{result_emoji} Trade Closed — {payload.symbol}",
                "color": color,
                "fields": fields,
                "timestamp": payload.timestamp.isoformat(),
                "footer": {"text": footer_text}
            }]
        }

    def format_daily_summary(self, payload: DailySummaryPayload) -> Dict[str, Any]:
        """Format daily summary into Discord embed.

        Args:
            payload: Daily summary data

        Returns:
            Discord webhook payload with embed
        """
        # Determine color based on P&L
        if payload.pnl_pct > 0:
            color = 0x2ecc71  # Green
        elif payload.pnl_pct < 0:
            color = 0xe74c3c  # Red
        else:
            color = 0x95a5a6  # Gray

        # Build fields
        fields = [
            {
                "name": "📅 Date",
                "value": payload.date,
                "inline": True
            },
            {
                "name": "💰 Equity",
                "value": f"${payload.account_equity:,.2f}",
                "inline": True
            },
            {
                "name": "📈 P&L",
                "value": f"${payload.account_equity - payload.initial_capital:+,.2f} ({payload.pnl_pct:+.2f}%)",
                "inline": True
            },
            {
                "name": "🔔 Breakouts Detected",
                "value": str(payload.breakouts_detected),
                "inline": True
            },
            {
                "name": "📊 Signals Generated",
                "value": str(payload.signals_generated),
                "inline": True
            },
            {
                "name": "✅ Trades Executed",
                "value": str(payload.trades_executed),
                "inline": True
            }
        ]

        # Add ORB levels if available
        if payload.orb_levels:
            orb_text = "\n".join([
                f"• **{sym}**: ${levels['low']:.2f}-${levels['high']:.2f} (${levels['range']:.2f})"
                for sym, levels in payload.orb_levels.items()
            ])
            fields.append({
                "name": "📏 ORB Levels",
                "value": orb_text,
                "inline": False
            })

        # Add signals breakdown if any
        if payload.signals_by_symbol:
            signals_text = "\n".join([
                f"• **{sym}**: {count}"
                for sym, count in payload.signals_by_symbol.items()
            ])
            fields.append({
                "name": "🎯 Signals by Symbol",
                "value": signals_text,
                "inline": False
            })

        # Add rejected breakouts if any
        if payload.breakouts_rejected:
            rejected_text = "\n".join([
                f"• {reason}: {count}"
                for reason, count in payload.breakouts_rejected.items()
            ])
            fields.append({
                "name": "❌ Breakouts Rejected",
                "value": rejected_text,
                "inline": False
            })

        footer_text = "Trading Bot"
        if payload.version:
            footer_text = f"Trading Bot {payload.version}"

        return {
            "embeds": [{
                "title": "📊 Daily Summary",
                "description": f"Trading activity summary for {payload.date}",
                "color": color,
                "fields": fields,
                "timestamp": payload.timestamp.isoformat(),
                "footer": {"text": footer_text}
            }]
        }
