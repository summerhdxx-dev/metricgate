import pytest

from metricgate import MetricSpec, Registry, RegistryError
from metricgate.spec import Resolver


def spec(name: str, **kw) -> MetricSpec:
    base = dict(name=name, resolver=Resolver(kind="sql", template="SELECT 1 AS value"))
    base.update(kw)
    return MetricSpec.model_validate(base)


def test_lookup_by_name_and_alias(registry):
    assert registry.get("revenue_confirmed").name == "revenue_confirmed"
    assert registry.get("confirmed sales").name == "revenue_confirmed"
    assert registry.get("AOV").name == "avg_order_value"  # alias is case-insensitive
    assert registry.get("nope") is None


def test_suggest_close_and_substring_matches(registry):
    assert "revenue_confirmed" in registry.suggest("revenu")
    assert "revenue_confirmed" in registry.suggest("revenue confirmed")


def test_duplicate_name_rejected():
    with pytest.raises(RegistryError, match="duplicate"):
        Registry([spec("m1"), spec("m1")])


def test_alias_collision_rejected():
    with pytest.raises(RegistryError, match="alias"):
        Registry([spec("m1", aliases=["rev"]), spec("m2", aliases=["rev"])])


def test_dangling_successor_rejected():
    with pytest.raises(RegistryError, match="successor"):
        Registry([spec("old", trust="deprecated", successor="missing")])


def test_verified_requires_verified_by():
    with pytest.raises(ValueError, match="verified_by"):
        spec("m1", trust="verified")


def test_scope_dimension_must_be_a_param():
    with pytest.raises(ValueError, match="scope_dimension"):
        spec("m1", scope_dimension="region")
