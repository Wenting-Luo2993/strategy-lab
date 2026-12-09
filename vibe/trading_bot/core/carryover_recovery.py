"""One private exact-cutover confirmation; never entry or shutdown authority."""

from __future__ import annotations

import asyncio
import json
import logging
import math
import uuid
from datetime import date, datetime, timedelta, timezone

from vibe.trading_bot.core.daily_lifecycle import LifecycleBlocked, aware, digest
from vibe.trading_bot.core.durable_files import atomic_write_durable, read_regular_file
from vibe.trading_bot.storage.ib_execution_store import dedupe_corrections

SYMBOLS = ("QQQ", "AMZN", "GOOGL", "MSFT", "TSLA")
REASON = "Confirmed carryover recovery is exit-only for this entire session"
TERMINAL = {"Filled", "Cancelled", "ApiCancelled", "Inactive"}
logger = logging.getLogger(__name__)


def contract_identity(contract) -> dict:
    result = {
        key: getattr(contract, key, "") for key in
        ("conId", "symbol", "secType", "currency")
    }
    if (
        type(result["conId"]) is not int or result["conId"] <= 0
        or any(not isinstance(value, str) for key, value in result.items() if key != "conId")
        or not result["symbol"] or not result["secType"] or not result["currency"]
    ):
        raise LifecycleBlocked("Carryover contract identity is incomplete")
    return result


def order_inventory(trade) -> dict:
    order, status = trade.order, trade.orderStatus
    permanent = getattr(order, "permId", 0)
    quantity, filled = float(order.totalQuantity), float(status.filled)
    remaining = float(status.remaining)
    if (
        type(permanent) is not int or permanent <= 0
        or not math.isfinite(quantity) or not math.isfinite(filled)
        or not 0 <= filled <= quantity or quantity <= 0
        or not math.isfinite(remaining) or remaining < 0
        or (status.status not in TERMINAL and remaining != quantity - filled)
    ):
        raise LifecycleBlocked("Carryover order lifetime/quantity is incomplete")
    return {
        "contract": contract_identity(trade.contract),
        "account": order.account, "orderId": str(order.orderId), "permId": str(permanent),
        "clientId": order.clientId, "orderRef": str(getattr(order, "orderRef", "")),
        "action": order.action, "quantity": quantity, "filled": filled, "status": status.status,
        "orderType": order.orderType, "stop": float(getattr(order, "auxPrice", 0)),
        "limit": float(getattr(order, "lmtPrice", 0)),
        "parentId": str(getattr(order, "parentId", 0)),
        "ocaGroup": str(getattr(order, "ocaGroup", "")),
        "ocaType": int(getattr(order, "ocaType", 0)),
        "tif": str(getattr(order, "tif", "")),
        "outsideRth": bool(getattr(order, "outsideRth", False)),
    }


def read_confirmation(path):
    from vibe.trading_bot.core.azure_session import _reject_constant, _unique

    try:
        path.lstat()
    except FileNotFoundError:
        return None
    return json.loads(
        read_regular_file(path, 131072, expected_uid=0, forbidden_write_bits=0o227),
        object_pairs_hook=_unique, parse_constant=_reject_constant,
    )


class CarryoverRecovery:
    """A process-bound, finite, explicitly reviewed inventory and its execution deltas."""

    def __init__(self, runtime, broker, confirmation_path, review_path):
        self.runtime, self.broker = runtime, broker
        self.confirmation_path, self.review_path = confirmation_path, review_path
        self.review = None
        self.confirmation_sha = None
        self.owned_contracts = {}
        self.orders = {}
        self.lifetimes = {}
        self.original_order_ids = set()
        self.original_executions = {}
        self.observation = None
        self.inventory = None
        self.task = None
        self.permission = None
        self.uncertain_send = False
        self.pending_submission = None
        self.attempted_symbols = set()
        self.protection_attempted_symbols = set()
        self.settled = False
        self.owner = None
        self.expiry_monotonic = None
        self.revoked_reason = None

    def now(self):
        return datetime.now(timezone.utc)

    def _base(self):
        return {
            "schema": 1, "identity_sha": self.runtime.identity.sha,
            "grant_id": self.runtime._binding["grant_id"], "account_id": self.broker.account_id,
        }

    def _executions(self):
        return {
            row["execution_id"]: row
            for row in dedupe_corrections(self.broker.list_durable_executions())
        }

    async def confirm(self) -> None:
        base = self._base()
        if await self.runtime._off_loop(read_confirmation, self.confirmation_path) is not None:
            raise LifecycleBlocked("A previous private confirmation cannot authorize a new process")
        if (
            self.broker.readonly or not self.runtime.session.eligible
            or self.now() >= self.runtime.session.opens
        ):
            raise LifecycleBlocked("First-owner confirmation must begin before regular market open")
        observation = await self.broker.get_fresh_carryover_observation()
        self.broker.assert_management_observation_current(observation)
        if observation.unresolved_commissions:
            raise LifecycleBlocked("Unsettled executions cannot be confirmed for carryover recovery")
        inventory = json.loads(observation.inventory_json)
        self.original_executions = self._executions()
        self.review = {
            **base, "runtime_nonce": uuid.uuid4().hex,
            "connection_generation": observation.connection_generation,
            "client_id": self.broker.client_id,
            "account_base_currency": self.broker.account_base_currency,
            "inventory": inventory, "journal_sha": observation.journal_sha,
            "created_at": self.now().isoformat(),
            "expires_at": (self.runtime.session.opens + timedelta(minutes=10)).isoformat(),
        }
        self.expiry_monotonic = asyncio.get_running_loop().time() + (
            aware(datetime.fromisoformat(self.review["expires_at"])) - self.now()
        ).total_seconds()
        await self.runtime._off_loop(
            atomic_write_durable, self.review_path,
            json.dumps(self.review, sort_keys=True, allow_nan=False).encode(),
        )
        logger.warning(
            "Private exact-cutover review is available in /tmp/carryover-review.json; "
            "initialization is waiting for root confirmation, not order authority",
        )
        # Waiting does not start execution producers or extend the session clock.
        deadline = asyncio.get_running_loop().time() + min(
            600, max(0, (self.runtime.session.opens - self.now()).total_seconds()),
        )
        while True:
            confirmation = await self.runtime._off_loop(read_confirmation, self.confirmation_path)
            if confirmation is not None:
                break
            if asyncio.get_running_loop().time() >= deadline or self.now() >= self.runtime.session.opens:
                raise LifecycleBlocked("Private cutover confirmation was not supplied before its bounded deadline")
            await asyncio.sleep(1)
        if (
            not isinstance(confirmation, dict)
            or type(confirmation.get("schema")) is not int
            or set(confirmation) != set(base) | {
                "intent", "review_sha", "bot_positions", "bot_orders", "prior_session",
                "unrelated_positions", "unrelated_orders",
            }
            or any(confirmation[key] != value for key, value in base.items())
            or confirmation["intent"] != "confirm"
            or confirmation["review_sha"] != digest(self.review)
            or not isinstance(confirmation["prior_session"], str)
            or date.fromisoformat(confirmation["prior_session"]) >= date.fromisoformat(self.runtime.session.day)
        ):
            raise LifecycleBlocked("Private confirmation does not bind this exact prior-session cutover review")
        for field in ("bot_positions", "bot_orders", "unrelated_positions", "unrelated_orders"):
            values = confirmation[field]
            expected_type = int if field.endswith("positions") else str
            if (
                not isinstance(values, list) or any(type(value) is not expected_type for value in values)
                or len(set(values)) != len(values)
            ):
                raise LifecycleBlocked("Explicit unique bot position/order attribution is required")
        position_ids = confirmation["bot_positions"]
        order_ids = confirmation["bot_orders"]
        for selected, other, actual in (
            (position_ids, confirmation["unrelated_positions"],
             [row["contract"]["conId"] for row in inventory["positions"]]),
            (order_ids, confirmation["unrelated_orders"], [row["permId"] for row in inventory["orders"]]),
        ):
            if set(selected) & set(other) or sorted(selected + other) != sorted(actual):
                raise LifecycleBlocked("Every exact inventory row must be explicitly classified; unknown ownership blocks")
        if not position_ids and not order_ids:
            raise LifecycleBlocked("At least one exact bot position or order must be confirmed")
        for row in inventory["positions"]:
            contract = row["contract"]
            if contract["conId"] in position_ids:
                quantity = row["quantity"]
                if (
                    not math.isfinite(quantity) or quantity == 0 or int(quantity) != quantity
                    or contract["secType"] != "STK" or contract["currency"] != "USD"
                    or contract["symbol"] not in SYMBOLS
                    or contract["symbol"] in self.owned_contracts
                ):
                    raise LifecycleBlocked("Confirmed positions must be whole-share five-symbol USD stocks")
                self.owned_contracts[contract["symbol"]] = contract
        if sorted(position_ids) != sorted(row["conId"] for row in self.owned_contracts.values()):
            raise LifecycleBlocked("Confirmed stock contracts are absent or ambiguous")
        for row in inventory["orders"]:
            if row["permId"] not in order_ids:
                continue
            stored = self.broker.execution_store.get_submitted_order(
                account_id=self.broker.account_id, permanent_order_id=row["permId"],
            )
            symbol = row["contract"]["symbol"]
            if (
                not stored or not str(stored.get("order_identity", "")).startswith("sl:")
                or stored.get("order_identity") != row["orderRef"]
                or stored.get("client_id") != self.broker.client_id or row["clientId"] != self.broker.client_id
                or stored.get("order_role") not in {"entry", "exit", "eod", "protective_stop"}
                or row["action"] not in {"BUY", "SELL"}
                or row["orderType"] != {"market": "MKT", "limit": "LMT", "stop": "STP"}.get(stored.get("order_type"))
                or stored.get("symbol") != symbol or row["contract"]["secType"] != "STK"
                or row["contract"]["currency"] != "USD" or symbol not in SYMBOLS
                or stored.get("quantity") != row["quantity"]
                or int(row["quantity"]) != row["quantity"] or int(row["filled"]) != row["filled"]
                or stored.get("side") != ("buy" if row["action"] == "BUY" else "sell")
                or not stored.get("submitted_at")
                or aware(datetime.fromisoformat(stored["submitted_at"])).date()
                >= date.fromisoformat(self.runtime.session.day)
            ):
                raise LifecycleBlocked("Confirmed orders require supported prior-session durable bot lifetimes")
            self.owned_contracts.setdefault(symbol, row["contract"])
            if self.owned_contracts[symbol] != row["contract"]:
                raise LifecycleBlocked("A symbol cannot select multiple stock contracts")
            self.orders[row["permId"]] = {**row, "role": stored["order_role"]}
            self.lifetimes[row["permId"]] = self._lifetime(stored)
        self.original_order_ids = set(self.orders)
        if sorted(order_ids) != sorted(self.orders):
            raise LifecycleBlocked("Confirmed associated orders are missing")
        if any(
            row["contract"]["symbol"] in self.owned_contracts and (
                row["contract"] != self.owned_contracts[row["contract"]["symbol"]]
                or row["contract"]["conId"] not in position_ids
            )
            for row in inventory["positions"]
        ) or any(
            row["contract"]["symbol"] in self.owned_contracts and row["permId"] not in self.orders
            for row in inventory["orders"]
        ):
            raise LifecycleBlocked("Mixed/unknown ownership for a selected symbol blocks recovery")
        for contract in self.owned_contracts.values():
            reducing = [
                row for row in self.orders.values()
                if row["contract"] == contract and row["role"] != "entry"
            ]
            if len(reducing) > 1:
                raise LifecycleBlocked("Multiple existing reducing orders require separate reconciliation")
            position = next((row for row in inventory["positions"] if row["contract"] == contract), None)
            if position is not None and any(
                row["action"] != ("SELL" if position["quantity"] > 0 else "BUY")
                or row["quantity"] - row["filled"] > abs(position["quantity"])
                for row in reducing
            ):
                raise LifecycleBlocked("Existing exit/protection can reverse the confirmed stock exposure")
        self.confirmation_sha = digest(confirmation)
        await self.refresh(initial=True)
        # Replayed identical fills can update submission audit timestamps. The
        # refreshed durable readback and exact execution/lifetime comparison,
        # not equality of those physical journal hashes, establish continuity.
        if self.inventory != inventory:
            raise LifecycleBlocked("The reviewed snapshot changed before confirmation consumption")
        await self.runtime._off_loop(
            self.runtime.fence.consume_carryover, self.runtime.identity, self.now(),
            digest(self.review), self.confirmation_sha,
        )
        self.broker.assert_management_observation_current(self.observation)

    @staticmethod
    def _lifetime(stored):
        if not isinstance(stored, dict) or not stored.get("order_identity"):
            raise LifecycleBlocked("The durable order lifetime is unavailable")
        return {key: value for key, value in stored.items() if key not in {"created_at", "updated_at"}}

    def revoke(self, reason: str) -> None:
        self.revoked_reason = self.revoked_reason or reason

    def require_current(self, *, check_owner=True):
        if (
            self.review is None or self.confirmation_sha is None
            or self.review["identity_sha"] != self.runtime.identity.sha
            or self.review["grant_id"] != self.runtime._binding["grant_id"]
            or self.review["account_id"] != self.broker.account_id
            or self.review["client_id"] != self.broker.client_id
            or self.review["account_base_currency"] != self.broker.account_base_currency
            or self.broker is not self.runtime._carryover.broker
            or self.broker.carryover_guard is not self
            or self.broker._connection_generation != self.review["connection_generation"]
            or self.broker.entry_guard is not self.runtime.entry_guard
            or self.runtime._stopping or self.runtime._entry_close_requested
            or self.expiry_monotonic is None
            or asyncio.get_running_loop().time() >= self.expiry_monotonic
            or not aware(datetime.fromisoformat(self.review["created_at"])) <= self.now()
            < aware(datetime.fromisoformat(self.review["expires_at"]))
            or self.uncertain_send
            or self.revoked_reason is not None
        ):
            raise LifecycleBlocked("Carryover proof expired/changed; fresh private confirmation is required")
        confirmation = read_confirmation(self.confirmation_path)
        if confirmation is None or digest(confirmation) != self.confirmation_sha:
            raise LifecycleBlocked("The original private confirmation is absent or changed")
        if check_owner:
            self.runtime._verify_owner_binding(self.owner, self.now())
        self.broker.validate_expected_account()

    async def refresh(self, *, initial=False):
        if not initial:
            self.require_current(check_owner=False)
        self.owner = await self.runtime.read_owner()
        observation = await self.broker.get_fresh_carryover_observation()
        self.broker.assert_management_observation_current(observation)
        if observation.connection_generation != self.review["connection_generation"]:
            raise LifecycleBlocked("Carryover confirmation cannot cross a broker generation")
        if self.pending_submission is not None:
            order_id, identity = self.pending_submission
            submitted = self.broker.get_submitted_order(order_id)
            if submitted is None or submitted.order_identity != identity or not submitted.permanent_order_id:
                raise LifecycleBlocked("Close acknowledgement is unresolved; never submit a duplicate")
            self.record_submission(submitted, self.broker._trades[order_id].contract)
        executions = self._executions()
        for permanent, expected in self.lifetimes.items():
            stored = self.broker.execution_store.get_submitted_order(
                account_id=self.broker.account_id, permanent_order_id=permanent,
            )
            if stored is None or self._lifetime(stored) != expected:
                raise LifecycleBlocked("Confirmed durable order lifetime changed")
        if any(executions.get(key) != row for key, row in self.original_executions.items()):
            raise LifecycleBlocked("Reviewed durable execution history changed")
        delta = {symbol: 0.0 for symbol in self.owned_contracts}
        for key, row in executions.items():
            if key in self.original_executions:
                continue
            order = self.orders.get(str(row.get("permanent_order_id")))
            if (
                order is None or row.get("account_id") != self.broker.account_id
                or row.get("symbol") != order["contract"]["symbol"]
                or row.get("side") != ("buy" if order["action"] == "BUY" else "sell")
                or row.get("trade_currency") != "USD" or not math.isfinite(row["quantity"])
                or row["quantity"] <= 0 or int(row["quantity"]) != row["quantity"]
            ):
                raise LifecycleBlocked("Unattributed execution blocks carryover management")
            delta[row["symbol"]] += row["quantity"] * (1 if row["side"] == "buy" else -1)
        inventory = json.loads(observation.inventory_json)
        original_positions = {row["contract"]["conId"]: row for row in self.review["inventory"]["positions"]}
        current_positions = {row["contract"]["conId"]: row for row in inventory["positions"]}
        if len(current_positions) != len(inventory["positions"]):
            raise LifecycleBlocked("Ambiguous stock position rows")
        for contract in self.owned_contracts.values():
            key = contract["conId"]
            initial_quantity = original_positions.get(key, {}).get("quantity", 0)
            expected = initial_quantity + delta[contract["symbol"]]
            actual = current_positions.get(key, {}).get("quantity", 0)
            if expected != actual:
                raise LifecycleBlocked("Broker position disagrees with confirmed inventory/execution deltas")
            if actual and current_positions[key]["contract"] != contract:
                raise LifecycleBlocked("Confirmed stock contract changed")
            original_positions.pop(key, None)
            current_positions.pop(key, None)
        if original_positions != current_positions:
            raise LifecycleBlocked("Unrelated holdings changed; carryover automation blocked")
        original_foreign = [
            row for row in self.review["inventory"]["orders"] if row["permId"] not in self.orders
        ]
        current_foreign = [row for row in inventory["orders"] if row["permId"] not in self.orders]
        if original_foreign != current_foreign:
            raise LifecycleBlocked("Unknown/foreign orders changed; carryover automation blocked")
        current_orders = {row["permId"]: row for row in inventory["orders"]}
        for permanent, expected in self.orders.items():
            actual = current_orders.get(permanent)
            if actual is None:
                if self.broker.order_status_snapshot(expected["orderId"]) not in TERMINAL:
                    raise LifecycleBlocked("A confirmed order disappeared without terminal acknowledgement")
                actual = order_inventory(self.broker._trades[expected["orderId"]])
            if any(actual[key] != value for key, value in expected.items() if key not in {"role", "filled", "status"}):
                raise LifecycleBlocked("A confirmed order's terms changed")
            filled = sum(
                row["quantity"] for row in executions.values()
                if str(row.get("permanent_order_id")) == permanent
                and row.get("account_id") == self.broker.account_id
            )
            if (
                actual["filled"] != filled or filled > expected["quantity"]
                or actual["status"] not in {"Submitted", "PreSubmitted", "PendingCancel"} | TERMINAL
                or (actual["status"] == "Filled" and filled != expected["quantity"])
            ):
                raise LifecycleBlocked("Partial executions/order state are unreconciled")
        self.observation, self.inventory = observation, inventory
        self.require_current()

    def _authority(self):
        self.require_current()
        if self.task is not asyncio.current_task() or not (
            self.runtime.session.opens <= self.now() < self.runtime.session.closes
        ):
            raise LifecycleBlocked("Only the confirmed regular-session recovery operation may change orders")

    async def prepare_cancel(self, order_id):
        self._authority()
        await self.refresh()
        if order_id not in {row["orderId"] for row in self.orders.values()}:
            raise LifecycleBlocked("Cancellation is outside the confirmed bot order lifetimes")
        self.permission = ("cancel", order_id)

    def assert_cancel_current(self, order_id):
        self._authority()
        self.broker.assert_management_observation_current(self.observation)
        if self.permission != ("cancel", order_id):
            raise LifecycleBlocked("No exact carryover cancellation permission")
        self.permission = None

    async def prepare_submission(self, order, contract):
        self._authority()
        await self.refresh()
        expected = self.owned_contracts.get(order.symbol)
        positions = {row["contract"]["conId"]: row["quantity"] for row in self.inventory["positions"]}
        quantity = positions.get(expected["conId"], 0) if expected is not None else 0
        live = [row for row in self.inventory["orders"] if row["contract"]["symbol"] == order.symbol]
        protective_prices = {
            row["stop"] for row in self.orders.values()
            if row["contract"] == expected and row["role"] == "protective_stop"
        }
        protection = (
            order.order_role == "protective_stop" and order.order_type == "stop"
            and order.stop_price in protective_prices
            and order.symbol not in self.protection_attempted_symbols
        )
        close = (
            order.order_type == "market" and order.order_role == "exit"
            and order.exit_reason == "carryover_recovery" and order.symbol not in self.attempted_symbols
        )
        if (
            expected is None or contract_identity(contract) != expected or quantity == 0 or live
            or order.quantity != abs(quantity) or order.side != ("sell" if quantity > 0 else "buy")
            or not (protection or close)
        ):
            raise LifecycleBlocked("Only one exact reducing close after settled order cancellation is allowed")
        if order.oca_group or order.parent_order_id or order.parent_order_identity:
            raise LifecycleBlocked("Recovery cannot create new linked order lifetimes")
        self.permission = self._submission_key(order, contract)

    @staticmethod
    def _submission_key(order, contract):
        return (
            contract_identity(contract), order.symbol, order.side, order.quantity, order.order_type,
            order.stop_price, order.limit_price, order.order_role, order.exit_reason,
            order.oca_group, order.parent_order_id, order.parent_order_identity,
        )

    def assert_submission_current(self, order, contract):
        self._authority()
        self.broker.assert_management_observation_current(self.observation)
        expected = self.owned_contracts.get(order.symbol)
        if (
            expected is None or contract_identity(contract) != expected
            or order.account_id != self.broker.account_id or order.client_id != self.broker.client_id
            or self.permission != self._submission_key(order, contract)
        ):
            raise LifecycleBlocked("No exact carryover close permission")
        self.permission = None
        self.uncertain_send = True
        if order.order_role == "exit":
            self.attempted_symbols.add(order.symbol)
        else:
            self.protection_attempted_symbols.add(order.symbol)

    def record_submission(self, order, contract):
        if not order.permanent_order_id:
            self.pending_submission = order.broker_order_id, order.order_identity
            self.uncertain_send = False
            return
        trade = self.broker._trades[order.broker_order_id]
        self.orders[order.permanent_order_id] = {**order_inventory(trade), "role": order.order_role}
        self.lifetimes[order.permanent_order_id] = self._lifetime(
            self.broker.execution_store.get_submitted_order(
                account_id=self.broker.account_id, permanent_order_id=order.permanent_order_id,
            ),
        )
        self.pending_submission = None
        self.uncertain_send = False

    async def manage(self, orchestrator):
        if self.task is not None:
            raise LifecycleBlocked("A carryover recovery operation is already in flight")
        self.task = asyncio.current_task()
        try:
            await self.refresh()
            if self.now() < self.runtime.session.opens:
                return False
            executor, exchange = orchestrator.trade_executor, orchestrator.exchange
            # Restoring contexts starts no monitors and cannot resubmit expired entries.
            confirmed_refs = {row["orderRef"] for row in self.orders.values()}
            open_orders = [row for row in exchange.list_open_orders() if row.order_id in confirmed_refs]
            executor.restore_pending_entries([
                row for row in open_orders if row.order_role == "protective_stop"
            ])
            for row in tuple(self.inventory["orders"]):
                confirmed = self.orders.get(row["permId"])
                if (
                    confirmed is not None and row["permId"] in self.original_order_ids
                    and confirmed["role"] in {"entry", "exit", "eod"}
                ):
                    await exchange.cancel_order(confirmed["orderRef"])
                    await self.refresh()
            for symbol, contract in self.owned_contracts.items():
                await self.refresh()
                position = next((
                    row for row in self.inventory["positions"] if row["contract"] == contract
                ), None)
                working = [
                    row for row in self.inventory["orders"]
                    if row["permId"] in self.orders and row["contract"] == contract
                ]
                if position is None:
                    for row in working:
                        await exchange.cancel_order(row["orderRef"])
                    continue
                if any(self.orders[row["permId"]]["role"] == "exit" for row in working):
                    continue
                if symbol in self.attempted_symbols:
                    if not working:
                        stop = next((
                            row for row in self.orders.values()
                            if row["contract"] == contract and row["role"] == "protective_stop"
                        ), None)
                        if stop is not None:
                            await executor._place_standalone_protective(
                                symbol, "sell" if position["quantity"] > 0 else "buy",
                                abs(position["quantity"]), stop["stop"], "ORB",
                            )
                    raise LifecycleBlocked("A prior close ended with residual exposure; re-confirmation required")
                result = await executor._close_position(
                    symbol, exit_reason="carryover_recovery", cancel_after_seconds=360,
                )
                if not result.success and not result.order_id:
                    raise LifecycleBlocked("Confirmed carryover close failed; safety reconciliation is required")
            await self.refresh()
            self.settled = not any(
                row["contract"] in self.owned_contracts.values()
                for row in self.inventory["positions"]
            ) and not any(row["permId"] in self.orders for row in self.inventory["orders"])
            return self.settled and self.observation.unresolved_commissions == 0
        except (RuntimeError, ValueError, OSError) as error:
            logger.error("Exact-cutover recovery blocked (%s)", type(error).__name__, exc_info=True)
            await orchestrator._send_operator_alert(
                "Carryover recovery blocked",
                "Exact cutover recovery could not safely proceed; entries remain fenced and "
                "existing orders/history are retained. Fresh private review may be required.",
            )
            raise LifecycleBlocked("Carryover recovery blocked; retain protection and review current evidence") from error
        finally:
            self.permission = None
            self.task = None
