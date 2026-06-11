"""Bundled retail demo: synthetic DuckDB dataset + governed metrics + a tour of the gate.

Everything is deterministic (formula-generated, no randomness) so the golden
cases in demo_metrics/ are stable. Run with: `metricgate demo`.
"""

from __future__ import annotations

import datetime as dt
import re
from pathlib import Path
from typing import Any

from .ceiling import ALL, Principal
from .gate import Gate, Refused
from .registry import Registry
from .replay import run_replay

DEMO_METRICS_DIR = Path(__file__).parent / "demo_metrics"

REGIONS = ["EMEA", "APAC", "AMER"]
START = dt.date(2026, 1, 1)
N_ORDERS = 1000


def demo_rows() -> list[tuple[int, dt.date, str, str, float]]:
    rows = []
    for i in range(N_ORDERS):
        order_date = START + dt.timedelta(days=i % 120)
        region = REGIONS[i % 3]
        if i % 5 != 0:
            status = "confirmed"
        elif i % 10 == 0:
            status = "draft"
        else:
            status = "refunded"
        amount = round(50 + (i % 97) * 3.5, 2)
        rows.append((i + 1, order_date, region, status, amount))
    return rows


def build_demo_db(path: str = ":memory:"):
    import duckdb

    conn = duckdb.connect(path)
    conn.execute(
        "CREATE TABLE orders (order_id INTEGER, order_date DATE, "
        "region VARCHAR, status VARCHAR, amount DOUBLE)"
    )
    conn.executemany("INSERT INTO orders VALUES (?, ?, ?, ?, ?)", demo_rows())
    return conn


def duckdb_run_query(conn):
    def run_query(sql: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        duck_sql = re.sub(r"(?<!:):([a-zA-Z_][a-zA-Z0-9_]*)", r"$\1", sql)
        cur = conn.execute(duck_sql, params)
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, row)) for row in cur.fetchall()]

    return run_query


def run_demo() -> int:
    conn = build_demo_db()
    registry = Registry.from_dir(DEMO_METRICS_DIR)
    gate = Gate(registry, run_query=duckdb_run_query(conn))

    analyst = Principal(id="analyst", scopes={"region": ALL})
    emea_manager = Principal(id="emea-manager", scopes={"region": {"EMEA"}})
    intern = Principal(id="intern", scopes={})

    q1 = ("2026-01-01", "2026-03-31")
    scenarios: list[tuple[str, str, dict[str, Any], Principal]] = [
        ("Verified metric, full access",
         "revenue_confirmed", {"date_range": q1}, analyst),
        ("Alias lookup ('confirmed sales')",
         "confirmed sales", {"date_range": q1}, analyst),
        ("Draft metric answers with a badge",
         "avg_order_value", {"date_range": q1}, analyst),
        ("Deprecated metric refuses, points at successor",
         "revenue_legacy", {"date_range": q1}, analyst),
        ("Unknown metric refuses with suggestions",
         "revenu", {"date_range": q1}, analyst),
        ("Unspecified scope is capped to the user's ceiling",
         "revenue_confirmed", {"date_range": q1}, emea_manager),
        ("Out-of-scope ask is refused explicitly",
         "revenue_confirmed", {"date_range": q1, "region": "APAC"}, emea_manager),
        ("No scope at all: fail-closed",
         "revenue_confirmed", {"date_range": q1}, intern),
    ]

    print("=== MetricGate retail demo ===\n")
    for title, metric, params, principal in scenarios:
        outcome = gate.resolve(metric, params, principal=principal)
        print(f"• {title}")
        print(f"  ask: {metric} {params}  as {principal.id}")
        if isinstance(outcome, Refused):
            line = f"  → REFUSED [{outcome.reason}] {outcome.message}"
            if outcome.suggestions:
                line += f"  suggestions: {outcome.suggestions}"
            print(line)
        else:
            line = f"  → {outcome.value:,.2f}  (trust={outcome.trust.value}"
            if outcome.scope_applied:
                line += f", scope: {outcome.scope_applied}"
            if outcome.badge:
                line += f", badge: {outcome.badge}"
            print(line + ")")
        print()

    print("=== golden replay (drift radar) ===\n")
    report = run_replay(registry, gate)
    print(report.render())
    return 0 if report.ok else 1
