"""SQLite-based metrics storage."""

import sqlite3
from typing import TYPE_CHECKING, Optional, List, Dict, Any
from datetime import datetime, timezone
from enum import Enum
from vibe.trading_bot.storage.sqlite_store import SQLiteFileBinding, SQLiteStore

if TYPE_CHECKING:
    from vibe.trading_bot.storage.dashboard_store import PublishOutboxEvent


class MetricType(str, Enum):
    """Types of metrics."""

    TRADE = "trade"
    PERFORMANCE = "performance"
    HEALTH = "health"


class MetricsStore(SQLiteStore):
    """Thread-safe SQLite store for metrics."""

    def __init__(self, db_path: str = "./data/metrics.db", *, file_binding: SQLiteFileBinding | None = None):
        """Initialize metrics store.

        Args:
            db_path: Path to SQLite database file
        """
        super().__init__(db_path, file_binding=file_binding, busy_timeout_ms=None)

    def _init_schema(self) -> None:
        """Initialize database schema."""
        conn = self._get_connection()
        cursor = conn.cursor()

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS metrics (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                metric_type TEXT NOT NULL,
                metric_name TEXT NOT NULL,
                metric_value REAL NOT NULL,
                dimensions TEXT,
                idempotency_key TEXT,
                timestamp TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)

        # Create indexes
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_metric_type ON metrics(metric_type)
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_metric_name ON metrics(metric_name)
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_timestamp ON metrics(timestamp)
        """)
        columns = {row["name"] for row in cursor.execute("PRAGMA table_info(metrics)")}
        if "idempotency_key" not in columns:
            cursor.execute("ALTER TABLE metrics ADD COLUMN idempotency_key TEXT")
        cursor.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS idx_metrics_idempotency_key
            ON metrics(idempotency_key)
        """)

        conn.commit()

    def record_metric(
        self,
        metric_type: str,
        metric_name: str,
        metric_value: float,
        dimensions: Optional[Dict[str, str]] = None,
        timestamp: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> int:
        """Record a metric.

        Args:
            metric_type: Type of metric (trade, performance, health)
            metric_name: Name of the metric (e.g., 'pnl', 'win_rate')
            metric_value: Numeric value of the metric
            dimensions: Optional dictionary of dimensions (e.g., {'symbol': 'AAPL'})
            timestamp: Optional timestamp (ISO format), defaults to now

        Returns:
            Metric ID

        Raises:
            sqlite3.Error: If database operation fails
        """
        import json

        with self._lock:
            conn = self._get_connection()
            cursor = conn.cursor()

            now = datetime.now(timezone.utc).isoformat()
            if timestamp is None:
                timestamp = now

            dimensions_json = json.dumps(dimensions) if dimensions else None

            cursor.execute("""
                INSERT INTO metrics (
                    metric_type, metric_name, metric_value, dimensions, idempotency_key,
                    timestamp, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(idempotency_key) DO UPDATE SET
                    metric_type = excluded.metric_type,
                    metric_name = excluded.metric_name,
                    metric_value = excluded.metric_value,
                    dimensions = excluded.dimensions,
                    timestamp = excluded.timestamp
            """, (
                metric_type,
                metric_name,
                metric_value,
                dimensions_json,
                idempotency_key,
                timestamp,
                now,
            ))

            conn.commit()
            if idempotency_key:
                row = conn.execute(
                    "SELECT id FROM metrics WHERE idempotency_key = ?",
                    (idempotency_key,),
                ).fetchone()
                return int(row["id"])
            return cursor.lastrowid

    def iter_publish_events(self, trading_day: Any = None) -> List["PublishOutboxEvent"]:
        """Reconstruct identified metrics only; legacy rows remain local/unverified."""
        import json
        from vibe.trading_bot.storage.dashboard_store import PublishOutboxEvent

        rows = self._get_connection().execute(
            "SELECT * FROM metrics WHERE idempotency_key IS NOT NULL AND idempotency_key != '' "
            "ORDER BY timestamp, id"
        ).fetchall()
        events = []
        for row in rows:
            dimensions = json.loads(row["dimensions"]) if row["dimensions"] is not None else {}
            if not isinstance(dimensions, dict):
                raise ValueError("Durable metric publication dimensions must be an object")
            identity = row["idempotency_key"]
            events.append(PublishOutboxEvent(
                event_id=f"metric:{identity}", event_type="upsert", aggregate_type="metric",
                aggregate_id=identity, destination="supabase",
                payload={
                    "metric_id": identity, "metric_name": row["metric_name"],
                    "metric_value": row["metric_value"], "dimensions": dimensions,
                    "timestamp": row["timestamp"],
                },
                original_event_timestamp=row["timestamp"],
            ))
        return events

    def unidentified_publication_rows(self) -> int:
        """Count preserved metrics with no independently retained remote identity."""
        return self._get_connection().execute(
            "SELECT COUNT(*) FROM metrics WHERE idempotency_key IS NULL OR idempotency_key = ''"
        ).fetchone()[0]

    def get_metrics(
        self,
        metric_type: Optional[str] = None,
        metric_name: Optional[str] = None,
        start_time: Optional[str] = None,
        end_time: Optional[str] = None,
        limit: int = 1000,
    ) -> List[Dict[str, Any]]:
        """Get metrics with optional filtering.

        Args:
            metric_type: Filter by metric type
            metric_name: Filter by metric name
            start_time: Filter by start time (ISO format)
            end_time: Filter by end time (ISO format)
            limit: Maximum number of metrics to return

        Returns:
            List of metric dictionaries
        """
        import json

        conn = self._get_connection()
        cursor = conn.cursor()

        query = "SELECT * FROM metrics WHERE 1=1"
        params = []

        if metric_type:
            query += " AND metric_type = ?"
            params.append(metric_type)

        if metric_name:
            query += " AND metric_name = ?"
            params.append(metric_name)

        if start_time:
            query += " AND timestamp >= ?"
            params.append(start_time)

        if end_time:
            query += " AND timestamp <= ?"
            params.append(end_time)

        query += " ORDER BY timestamp DESC LIMIT ?"
        params.append(limit)

        cursor.execute(query, params)
        rows = cursor.fetchall()

        results = []
        for row in rows:
            result = dict(row)
            if result['dimensions']:
                result['dimensions'] = json.loads(result['dimensions'])
            else:
                result['dimensions'] = {}
            results.append(result)

        return results

    def aggregate_metrics(
        self,
        metric_type: str,
        metric_name: str,
        aggregation: str = "sum",
        start_time: Optional[str] = None,
        end_time: Optional[str] = None,
    ) -> Optional[float]:
        """Aggregate metrics over a time range.

        Args:
            metric_type: Type of metric to aggregate
            metric_name: Name of metric to aggregate
            aggregation: Aggregation function (sum, avg, count, min, max)
            start_time: Start time (ISO format)
            end_time: End time (ISO format)

        Returns:
            Aggregated value or None if no matching metrics
        """
        conn = self._get_connection()
        cursor = conn.cursor()

        # Map aggregation names to SQL functions
        agg_map = {
            "sum": "SUM",
            "avg": "AVG",
            "count": "COUNT",
            "min": "MIN",
            "max": "MAX",
        }

        agg_func = agg_map.get(aggregation.lower(), "SUM")

        query = f"""
            SELECT {agg_func}(metric_value) FROM metrics
            WHERE metric_type = ? AND metric_name = ?
        """
        params = [metric_type, metric_name]

        if start_time:
            query += " AND timestamp >= ?"
            params.append(start_time)

        if end_time:
            query += " AND timestamp <= ?"
            params.append(end_time)

        cursor.execute(query, params)
        result = cursor.fetchone()

        return result[0] if result and result[0] is not None else None

    def get_metric_stats(
        self,
        metric_type: str,
        metric_name: str,
        start_time: Optional[str] = None,
        end_time: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Get statistics for a metric.

        Args:
            metric_type: Type of metric
            metric_name: Name of metric
            start_time: Start time (ISO format)
            end_time: End time (ISO format)

        Returns:
            Dictionary with count, sum, avg, min, max
        """
        conn = self._get_connection()
        cursor = conn.cursor()

        query = """
            SELECT
                COUNT(*) as count,
                SUM(metric_value) as sum,
                AVG(metric_value) as avg,
                MIN(metric_value) as min,
                MAX(metric_value) as max
            FROM metrics
            WHERE metric_type = ? AND metric_name = ?
        """
        params = [metric_type, metric_name]

        if start_time:
            query += " AND timestamp >= ?"
            params.append(start_time)

        if end_time:
            query += " AND timestamp <= ?"
            params.append(end_time)

        cursor.execute(query, params)
        row = cursor.fetchone()

        if not row or row[0] == 0:
            return {
                'count': 0,
                'sum': 0.0,
                'avg': 0.0,
                'min': 0.0,
                'max': 0.0,
            }

        count, total, avg, min_val, max_val = row
        return {
            'count': count,
            'sum': total or 0.0,
            'avg': avg or 0.0,
            'min': min_val or 0.0,
            'max': max_val or 0.0,
        }

    def delete_metrics(
        self,
        metric_type: Optional[str] = None,
        before_time: Optional[str] = None,
    ) -> int:
        """Delete metrics matching criteria.

        Args:
            metric_type: Delete only this metric type (optional)
            before_time: Delete metrics before this time (optional)

        Returns:
            Number of deleted metrics
        """
        with self._lock:
            conn = self._get_connection()
            cursor = conn.cursor()

            query = "DELETE FROM metrics WHERE 1=1"
            params = []

            if metric_type:
                query += " AND metric_type = ?"
                params.append(metric_type)

            if before_time:
                query += " AND timestamp < ?"
                params.append(before_time)

            cursor.execute(query, params)
            conn.commit()

            return cursor.rowcount
