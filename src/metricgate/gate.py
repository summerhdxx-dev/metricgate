"""The Gate: refuse-by-default resolution of metric proposals.

The LLM never decides whether execution happens. It proposes a metric name
and params; the gate validates against the registry, applies trust policy and
the permission ceiling, executes the resolver, and extracts the number in
code. The LLM words the answer; it never produces the number.
"""

from __future__ import annotations

import importlib
from dataclasses import dataclass, field
from typing import Any, Callable, Optional, Union

from pydantic import BaseModel

from .ceiling import Principal, apply_ceiling
from .registry import Registry
from .spec import MetricSpec, Trust

# run_query(sql, params) -> rows as list of dicts. Bring your own database:
# any DB-API/SQLAlchemy/duckdb connection wraps into this in a few lines.
RunQuery = Callable[[str, dict[str, Any]], list[dict[str, Any]]]


class Policy(BaseModel):
    allow_draft: bool = True
    badge_draft: bool = True
    allow_deprecated: bool = False


@dataclass
class Resolved:
    metric: str
    trust: Trust
    value: Optional[float]  # scalar when the resolver returns one row/one column
    rows: list[dict[str, Any]] = field(default_factory=list)
    scope_applied: Optional[str] = None
    badge: Optional[str] = None  # e.g. "draft definition — not yet verified"

    @property
    def refused(self) -> bool:
        return False


@dataclass
class Refused:
    reason: str  # no_governed_metric | deprecated | draft_not_allowed | missing_param |
    #              invalid_param | principal_required | no_scope | scope_exceeded |
    #              scope_required | resolver_error
    message: str
    suggestions: list[str] = field(default_factory=list)

    @property
    def refused(self) -> bool:
        return True


Outcome = Union[Resolved, Refused]


class Gate:
    def __init__(
        self,
        registry: Registry,
        run_query: Optional[RunQuery] = None,
        policy: Optional[Policy] = None,
    ):
        self.registry = registry
        self.run_query = run_query
        self.policy = policy or Policy()

    def resolve(
        self,
        metric: str,
        params: Optional[dict[str, Any]] = None,
        principal: Optional[Principal] = None,
    ) -> Outcome:
        params = dict(params or {})

        spec = self.registry.get(metric)
        if spec is None:
            return Refused(
                reason="no_governed_metric",
                message=f"no governed metric named {metric!r}",
                suggestions=self.registry.suggest(metric),
            )

        gated = self._check_trust(spec)
        if gated is not None:
            return gated

        bad = self._check_params(spec, params)
        if bad is not None:
            return bad

        decision = apply_ceiling(spec, params, principal)
        if not decision.ok:
            return Refused(reason=decision.reason or "ceiling", message=decision.message)

        try:
            rows = self._execute(spec, decision.params, principal)
        except Exception as e:
            return Refused(reason="resolver_error", message=f"{spec.name}: {e}")

        badge = None
        if spec.trust == Trust.DRAFT and self.policy.badge_draft:
            badge = "draft definition — not yet verified"

        return Resolved(
            metric=spec.name,
            trust=spec.trust,
            value=_scalar(rows),
            rows=rows,
            scope_applied=decision.scope_applied,
            badge=badge,
        )

    # -- internals ----------------------------------------------------------

    def _check_trust(self, spec: MetricSpec) -> Optional[Refused]:
        if spec.trust == Trust.DEPRECATED and not self.policy.allow_deprecated:
            hint = f"; use {spec.successor!r} instead" if spec.successor else ""
            return Refused(
                reason="deprecated",
                message=f"metric {spec.name!r} is deprecated{hint}",
                suggestions=[spec.successor] if spec.successor else [],
            )
        if spec.trust == Trust.DRAFT and not self.policy.allow_draft:
            return Refused(
                reason="draft_not_allowed",
                message=f"metric {spec.name!r} is a draft and this gate only serves verified metrics",
            )
        return None

    def _check_params(self, spec: MetricSpec, params: dict[str, Any]) -> Optional[Refused]:
        for p in spec.params:
            if p.required and params.get(p.name) is None:
                return Refused(
                    reason="missing_param",
                    message=f"metric {spec.name!r} requires param {p.name!r} ({p.type})",
                )
            value = params.get(p.name)
            if value is not None and p.type == "enum" and p.values and value not in p.values:
                return Refused(
                    reason="invalid_param",
                    message=f"param {p.name!r} must be one of {p.values}, got {value!r}",
                )
        unknown = set(params) - {p.name for p in spec.params}
        if unknown:
            return Refused(
                reason="invalid_param",
                message=f"unknown params for {spec.name!r}: {sorted(unknown)}",
            )
        return None

    def _execute(
        self, spec: MetricSpec, params: dict[str, Any], principal: Optional[Principal]
    ) -> list[dict[str, Any]]:
        if spec.resolver.kind == "sql":
            if self.run_query is None:
                raise RuntimeError("gate has no run_query; SQL resolvers need one")
            bound = _bind_params(spec, params)
            assert spec.resolver.template is not None
            return self.run_query(spec.resolver.template, bound)
        # python resolver
        assert spec.resolver.entrypoint is not None
        module_name, _, func_name = spec.resolver.entrypoint.partition(":")
        fn = getattr(importlib.import_module(module_name), func_name)
        rows = fn(params=params, principal=principal)
        return list(rows)


def _bind_params(spec: MetricSpec, params: dict[str, Any]) -> dict[str, Any]:
    """Flatten declared params for SQL binding.

    daterange params expand to <name>_start / <name>_end; every declared param
    is present in the binding (None when absent) so templates can use the
    `(:p IS NULL OR col = :p)` idiom.
    """
    bound: dict[str, Any] = {}
    for p in spec.params:
        value = params.get(p.name)
        if p.type == "daterange":
            start, end = (value if value is not None else (None, None))
            bound[f"{p.name}_start"] = start
            bound[f"{p.name}_end"] = end
        else:
            bound[p.name] = value
    return bound


def _scalar(rows: list[dict[str, Any]]) -> Optional[float]:
    if len(rows) == 1 and len(rows[0]) == 1:
        v = next(iter(rows[0].values()))
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return float(v)
    return None
