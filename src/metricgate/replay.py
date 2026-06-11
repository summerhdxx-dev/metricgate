"""Golden replay: re-run every golden case against the live gate, fail on drift.

Three intended invocation modes: pre-merge CI gate, nightly cron (drift radar
for upstream schema/data changes), and post-deploy smoke. The harness is
deliberately thin — the registry already holds the cases; this just runs them.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from .ceiling import ALL, Principal
from .gate import Gate, Resolved
from .registry import Registry
from .spec import Trust


@dataclass
class CaseResult:
    metric: str
    question: str
    status: str  # pass | drift | error
    expected: float
    actual: Optional[float] = None
    detail: str = ""


@dataclass
class ReplayReport:
    results: list[CaseResult] = field(default_factory=list)

    @property
    def passed(self) -> int:
        return sum(1 for r in self.results if r.status == "pass")

    @property
    def drifted(self) -> int:
        return sum(1 for r in self.results if r.status == "drift")

    @property
    def errored(self) -> int:
        return sum(1 for r in self.results if r.status == "error")

    @property
    def ok(self) -> bool:
        return self.drifted == 0 and self.errored == 0

    def render(self) -> str:
        lines = []
        for r in self.results:
            mark = {"pass": "✓", "drift": "✗", "error": "!"}[r.status]
            line = f"{mark} {r.metric:<28} {r.question}"
            if r.status == "drift":
                line += f"  → got {r.actual}, expected {r.expected} ({r.detail})"
            elif r.status == "error":
                line += f"  → {r.detail}"
            lines.append(line)
        metrics = {r.metric for r in self.results}
        lines.append(
            f"{len(metrics)} metrics, {len(self.results)} cases: "
            f"{self.passed} pass, {self.drifted} drift, {self.errored} error"
        )
        return "\n".join(lines)


def replay_principal() -> Principal:
    """Replay runs unscoped: golden cases pin definitions, not permissions."""
    return Principal(id="__replay__", scopes={})


def run_replay(
    registry: Registry,
    gate: Gate,
    only_metric: Optional[str] = None,
    include_deprecated: bool = False,
) -> ReplayReport:
    report = ReplayReport()
    principal = replay_principal()
    for spec in registry:
        if only_metric and spec.name != only_metric:
            continue
        if spec.trust == Trust.DEPRECATED and not include_deprecated:
            continue
        # The replay principal gets unrestricted scope per metric so cases can
        # cover any slice; permissions are tested separately, not via goldens.
        if spec.scope_dimension:
            principal.scopes[spec.scope_dimension] = ALL
        for case in spec.golden:
            outcome = gate.resolve(spec.name, case.params, principal=principal)
            if not isinstance(outcome, Resolved):
                report.results.append(
                    CaseResult(
                        metric=spec.name,
                        question=case.question,
                        status="error",
                        expected=case.expect.value,
                        detail=f"{outcome.reason}: {outcome.message}",
                    )
                )
                continue
            if outcome.value is None:
                report.results.append(
                    CaseResult(
                        metric=spec.name,
                        question=case.question,
                        status="error",
                        expected=case.expect.value,
                        detail="resolver did not return a scalar",
                    )
                )
                continue
            if case.expect.matches(outcome.value):
                status, detail = "pass", ""
            else:
                base = max(abs(case.expect.value), 1e-12)
                pct = (outcome.value - case.expect.value) / base * 100
                status, detail = "drift", f"{pct:+.2f}%"
            report.results.append(
                CaseResult(
                    metric=spec.name,
                    question=case.question,
                    status=status,
                    expected=case.expect.value,
                    actual=outcome.value,
                    detail=detail,
                )
            )
    return report
