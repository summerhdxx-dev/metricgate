"""metricgate CLI: validate | replay | demo."""

from __future__ import annotations

import argparse
import sys
from typing import Any, Optional

from .gate import Gate
from .registry import Registry, RegistryError
from .replay import run_replay


def _duckdb_runner(db_path: str):
    import re

    import duckdb

    conn = duckdb.connect(db_path, read_only=True)

    def run_query(sql: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        # MetricGate templates use :name placeholders; duckdb uses $name.
        duck_sql = re.sub(r"(?<!:):([a-zA-Z_][a-zA-Z0-9_]*)", r"$\1", sql)
        cur = conn.execute(duck_sql, params)
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, row)) for row in cur.fetchall()]

    return run_query


def cmd_validate(args: argparse.Namespace) -> int:
    try:
        registry = Registry.from_dir(args.metrics_dir)
    except RegistryError as e:
        print(f"INVALID: {e}", file=sys.stderr)
        return 1
    by_trust: dict[str, int] = {}
    for spec in registry:
        by_trust[spec.trust.value] = by_trust.get(spec.trust.value, 0) + 1
    golden_total = sum(len(s.golden) for s in registry)
    summary = ", ".join(f"{v} {k}" for k, v in sorted(by_trust.items()))
    print(f"OK: {len(registry)} metrics ({summary}), {golden_total} golden cases")
    no_golden = [s.name for s in registry if not s.golden and s.trust.value == "verified"]
    if no_golden:
        print(f"warning: verified metrics without golden cases: {no_golden}")
    return 0


def cmd_replay(args: argparse.Namespace) -> int:
    try:
        registry = Registry.from_dir(args.metrics_dir)
    except RegistryError as e:
        print(f"INVALID: {e}", file=sys.stderr)
        return 1
    run_query = _duckdb_runner(args.duckdb) if args.duckdb else None
    gate = Gate(registry, run_query=run_query)
    report = run_replay(registry, gate, only_metric=args.metric)
    print(report.render())
    return 0 if report.ok else 1


def cmd_demo(args: argparse.Namespace) -> int:
    from .demo import run_demo

    return run_demo()


def cmd_serve(args: argparse.Namespace) -> int:
    try:
        from .mcp_server import build_server
    except ImportError:
        print("MCP extra not installed: pip install 'metricgate[mcp]'", file=sys.stderr)
        return 1
    registry = Registry.from_dir(args.metrics_dir)
    run_query = _duckdb_runner(args.duckdb) if args.duckdb else None
    gate = Gate(registry, run_query=run_query)
    server = build_server(registry, gate)
    server.run()
    return 0


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="metricgate", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("validate", help="validate a metrics directory")
    p.add_argument("metrics_dir")
    p.set_defaults(fn=cmd_validate)

    p = sub.add_parser("replay", help="run golden cases against the live gate")
    p.add_argument("metrics_dir")
    p.add_argument("--duckdb", help="path to a DuckDB database for SQL resolvers")
    p.add_argument("--metric", help="replay a single metric")
    p.set_defaults(fn=cmd_replay)

    p = sub.add_parser("demo", help="run the bundled retail demo (needs the demo extra)")
    p.set_defaults(fn=cmd_demo)

    p = sub.add_parser("serve", help="serve the gate over MCP (needs the mcp extra)")
    p.add_argument("metrics_dir")
    p.add_argument("--duckdb", help="path to a DuckDB database for SQL resolvers")
    p.set_defaults(fn=cmd_serve)

    args = parser.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
