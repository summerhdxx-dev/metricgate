from conftest import Q1

from metricgate import Principal, Refused, Resolved


def test_in_scope_request_passes(gate, emea_manager):
    out = gate.resolve(
        "revenue_confirmed", {"date_range": Q1, "region": "EMEA"}, principal=emea_manager
    )
    assert isinstance(out, Resolved)
    assert out.value == 43634.50


def test_out_of_scope_request_refused_not_shrunk(gate, emea_manager):
    out = gate.resolve(
        "revenue_confirmed", {"date_range": Q1, "region": "APAC"}, principal=emea_manager
    )
    assert isinstance(out, Refused)
    assert out.reason == "scope_exceeded"


def test_unspecified_scope_capped_and_announced(gate, emea_manager):
    out = gate.resolve("revenue_confirmed", {"date_range": Q1}, principal=emea_manager)
    assert isinstance(out, Resolved)
    assert out.value == 43634.50  # EMEA only, not the global number
    assert out.scope_applied and "EMEA" in out.scope_applied


def test_multi_value_scope_requires_explicit_slice(gate):
    two_regions = Principal(id="dual", scopes={"region": {"EMEA", "APAC"}})
    out = gate.resolve("revenue_confirmed", {"date_range": Q1}, principal=two_regions)
    assert isinstance(out, Refused)
    assert out.reason == "scope_required"


def test_no_scope_fails_closed(gate, intern):
    out = gate.resolve("revenue_confirmed", {"date_range": Q1}, principal=intern)
    assert isinstance(out, Refused)
    assert out.reason == "no_scope"


def test_no_principal_on_scoped_metric_refused(gate):
    out = gate.resolve("revenue_confirmed", {"date_range": Q1}, principal=None)
    assert isinstance(out, Refused)
    assert out.reason == "principal_required"
