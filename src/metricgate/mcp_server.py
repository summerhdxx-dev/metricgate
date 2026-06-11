"""MCP server: expose the gate to any MCP client.

Notably absent: any execute_sql tool. That absence is the product.
"""

from __future__ import annotations

from typing import Any, Optional

from .ceiling import Principal
from .gate import Gate, Refused
from .registry import Registry
from .spec import Trust


def build_server(registry: Registry, gate: Gate, principal: Optional[Principal] = None):
    from mcp.server.fastmcp import FastMCP

    server = FastMCP(
        "metricgate",
        instructions=(
            "Governed metric gateway. Discover metrics with list_metrics / "
            "describe_metric, then answer ONLY via query_metric. Never compute "
            "or estimate numbers yourself; report refusals to the user honestly."
        ),
    )

    @server.tool()
    def list_metrics() -> list[dict[str, Any]]:
        """List all governed metrics with trust badges and parameters."""
        return [
            {
                "name": s.name,
                "title": s.title,
                "trust": s.trust.value,
                "aliases": s.aliases,
                "params": [p.model_dump() for p in s.params],
                "deprecated": s.trust == Trust.DEPRECATED,
            }
            for s in registry
        ]

    @server.tool()
    def describe_metric(name: str) -> dict[str, Any]:
        """Full definition of one metric, including caveats and ownership."""
        spec = registry.get(name)
        if spec is None:
            return {"error": "no_governed_metric", "suggestions": registry.suggest(name)}
        return spec.model_dump(exclude={"resolver"})  # definitions, not internals

    @server.tool()
    def query_metric(name: str, params: dict[str, Any]) -> dict[str, Any]:
        """Execute a governed metric. The only path to data — there is no SQL tool."""
        outcome = gate.resolve(name, params, principal=principal)
        if isinstance(outcome, Refused):
            return {
                "refused": True,
                "reason": outcome.reason,
                "message": outcome.message,
                "suggestions": outcome.suggestions,
            }
        return {
            "refused": False,
            "metric": outcome.metric,
            "value": outcome.value,
            "rows": outcome.rows,
            "trust": outcome.trust.value,
            "scope_applied": outcome.scope_applied,
            "badge": outcome.badge,
        }

    @server.tool()
    def suggest_metrics(query: str) -> list[str]:
        """Nearest governed metrics for a vague or failed ask."""
        return registry.suggest(query, n=5)

    return server
