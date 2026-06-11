import pytest

from metricgate import ALL, Gate, Principal, Registry
from metricgate.demo import DEMO_METRICS_DIR, build_demo_db, duckdb_run_query


@pytest.fixture(scope="session")
def registry() -> Registry:
    return Registry.from_dir(DEMO_METRICS_DIR)


@pytest.fixture(scope="session")
def gate(registry) -> Gate:
    conn = build_demo_db()
    return Gate(registry, run_query=duckdb_run_query(conn))


@pytest.fixture
def analyst() -> Principal:
    return Principal(id="analyst", scopes={"region": ALL})


@pytest.fixture
def emea_manager() -> Principal:
    return Principal(id="emea-manager", scopes={"region": {"EMEA"}})


@pytest.fixture
def intern() -> Principal:
    return Principal(id="intern", scopes={})


Q1 = ("2026-01-01", "2026-03-31")
