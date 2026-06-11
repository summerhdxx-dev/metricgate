from conftest import Q1

from metricgate import Gate, Policy, Refused, Resolved


def test_verified_metric_resolves_scalar(gate, analyst):
    out = gate.resolve("revenue_confirmed", {"date_range": Q1}, principal=analyst)
    assert isinstance(out, Resolved)
    assert out.value == 130395.00
    assert out.trust.value == "verified"
    assert out.badge is None


def test_alias_resolves_to_canonical_metric(gate, analyst):
    out = gate.resolve("confirmed sales", {"date_range": Q1}, principal=analyst)
    assert isinstance(out, Resolved)
    assert out.metric == "revenue_confirmed"


def test_draft_metric_carries_badge(gate, analyst):
    out = gate.resolve("avg_order_value", {"date_range": Q1}, principal=analyst)
    assert isinstance(out, Resolved)
    assert out.badge and "draft" in out.badge


def test_draft_refused_under_strict_policy(gate, analyst):
    strict = Gate(gate.registry, run_query=gate.run_query, policy=Policy(allow_draft=False))
    out = strict.resolve("avg_order_value", {"date_range": Q1}, principal=analyst)
    assert isinstance(out, Refused) and out.reason == "draft_not_allowed"


def test_deprecated_refuses_with_successor(gate, analyst):
    out = gate.resolve("revenue_legacy", {"date_range": Q1}, principal=analyst)
    assert isinstance(out, Refused)
    assert out.reason == "deprecated"
    assert out.suggestions == ["revenue_confirmed"]


def test_unknown_metric_refuses_with_suggestions(gate, analyst):
    out = gate.resolve("revenu", {"date_range": Q1}, principal=analyst)
    assert isinstance(out, Refused)
    assert out.reason == "no_governed_metric"
    assert "revenue_confirmed" in out.suggestions


def test_missing_required_param_refused(gate, analyst):
    out = gate.resolve("revenue_confirmed", {}, principal=analyst)
    assert isinstance(out, Refused) and out.reason == "missing_param"


def test_invalid_enum_param_refused(gate, analyst):
    out = gate.resolve(
        "revenue_confirmed", {"date_range": Q1, "region": "MARS"}, principal=analyst
    )
    assert isinstance(out, Refused) and out.reason == "invalid_param"


def test_unknown_param_refused(gate, analyst):
    out = gate.resolve(
        "revenue_confirmed", {"date_range": Q1, "limit": 10}, principal=analyst
    )
    assert isinstance(out, Refused) and out.reason == "invalid_param"
