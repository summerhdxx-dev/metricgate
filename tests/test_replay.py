from metricgate import Gate, run_replay
from metricgate.demo import build_demo_db, duckdb_run_query


def test_replay_all_green(registry, gate):
    report = run_replay(registry, gate)
    assert report.ok, report.render()
    assert report.passed == 6  # 3 + 2 + 1 golden cases; deprecated metric skipped


def test_replay_detects_drift(registry):
    conn = build_demo_db()
    # Simulate upstream drift: a batch of confirmed orders silently disappears.
    conn.execute("DELETE FROM orders WHERE status = 'confirmed' AND order_id % 50 = 0")
    gate = Gate(registry, run_query=duckdb_run_query(conn))
    report = run_replay(registry, gate)
    assert not report.ok
    assert report.drifted > 0
    assert any("%" in r.detail for r in report.results if r.status == "drift")


def test_replay_single_metric_filter(registry, gate):
    report = run_replay(registry, gate, only_metric="orders_count")
    assert {r.metric for r in report.results} == {"orders_count"}
    assert report.ok
