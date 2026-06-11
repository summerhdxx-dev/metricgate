"""Permission ceiling: parse intent first, then cap by the principal's data scope.

The ordering is the point. The requested slice is compared against the
principal's allowed scope *after* intent is fully known, and an out-of-scope
ask is refused explicitly — a silently shrunken number is just another silent
wrong number.

Fail-closed: if a metric declares a scope_dimension and the principal carries
no scope for it, the request is refused.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional, Union

from .spec import MetricSpec

ALL = "*"  # unrestricted scope


@dataclass
class Principal:
    id: str
    # dimension -> set of allowed values, or ALL for unrestricted
    scopes: dict[str, Union[set[str], str]] = field(default_factory=dict)

    def allowed(self, dimension: str) -> Optional[Union[set[str], str]]:
        return self.scopes.get(dimension)


@dataclass
class CeilingDecision:
    ok: bool
    params: dict[str, Any] = field(default_factory=dict)  # params with any cap applied
    scope_applied: Optional[str] = None  # human-readable note, e.g. "region=EMEA (your access level)"
    reason: Optional[str] = None  # refusal reason code when not ok
    message: str = ""


def apply_ceiling(
    spec: MetricSpec, params: dict[str, Any], principal: Optional[Principal]
) -> CeilingDecision:
    dim = spec.scope_dimension
    if not dim:
        return CeilingDecision(ok=True, params=params)

    if principal is None:
        return CeilingDecision(
            ok=False,
            reason="principal_required",
            message=f"metric {spec.name!r} is scoped by {dim!r}; a principal is required",
        )

    allowed = principal.allowed(dim)
    if allowed is None:
        return CeilingDecision(
            ok=False,
            reason="no_scope",
            message=f"{principal.id} has no {dim!r} access (fail-closed)",
        )

    requested = params.get(dim)

    if allowed == ALL:
        return CeilingDecision(ok=True, params=params)

    assert isinstance(allowed, set)

    if requested is not None:
        requested_set = set(requested) if isinstance(requested, (list, tuple, set)) else {requested}
        excess = requested_set - allowed
        if excess:
            return CeilingDecision(
                ok=False,
                reason="scope_exceeded",
                message=(
                    f"{principal.id} asked for {dim}={sorted(requested_set)} but is "
                    f"limited to {dim} in {sorted(allowed)}"
                ),
            )
        return CeilingDecision(ok=True, params=params)

    # Unspecified scope: cap to the ceiling — and say so.
    if len(allowed) == 1:
        value = next(iter(allowed))
        capped = dict(params)
        capped[dim] = value
        return CeilingDecision(
            ok=True,
            params=capped,
            scope_applied=f"{dim}={value} (your access level)",
        )

    # Multiple allowed values and no requested slice: refuse loudly rather than
    # guess. (v0.2: multi-value injection into resolvers.)
    return CeilingDecision(
        ok=False,
        reason="scope_required",
        message=(
            f"{principal.id} may query {dim} in {sorted(allowed)}; "
            f"specify one {dim!r} value"
        ),
    )
