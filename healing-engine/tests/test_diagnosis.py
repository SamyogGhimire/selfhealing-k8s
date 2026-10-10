from app import config, diagnosis


def snap(service, **overrides):
    base = {
        "service": service,
        "has_data": True,
        "cpu_pct": 5.0,
        "mem_mb": 50.0,
        "mem_leak_mb": 0.0,
        "restarts_5m": 0.0,
        "error_rate": 0.0,
        "p95_latency_ms": 100.0,
        "request_rate": 5.0,
    }
    base.update(overrides)
    return base


def healthy_all():
    return {s: snap(s) for s in config.SERVICES}


def test_no_anomaly_returns_none():
    assert diagnosis.diagnose(healthy_all(), {}, {}) is None


def test_cpu_spike_targets_the_loaded_service():
    snaps = healthy_all()
    snaps["gateway"] = snap("gateway", cpu_pct=95.0)
    d = diagnosis.diagnose(snaps, {}, {})
    assert (d["fault_type"], d["target"]) == ("cpu_spike", "gateway")


def test_memory_leak_detected_from_memory_growth():
    snaps = healthy_all()
    snaps["orders"] = snap("orders", mem_mb=260.0, mem_leak_mb=120.0)
    d = diagnosis.diagnose(snaps, {}, {})
    assert (d["fault_type"], d["target"]) == ("mem_leak", "orders")


def test_dependency_failure_points_at_deepest_failing_dependency():
    snaps = healthy_all()
    snaps["gateway"] = snap("gateway", error_rate=0.6, p95_latency_ms=4000.0)
    snaps["orders"] = snap("orders", error_rate=0.6, p95_latency_ms=4000.0)
    snaps["dbsvc"] = snap("dbsvc", error_rate=1.0, p95_latency_ms=4000.0)
    d = diagnosis.diagnose(snaps, {}, {})
    assert (d["fault_type"], d["target"]) == ("dep_down", "dbsvc")


def test_bad_rollout_that_cannot_become_ready_is_bad_config():
    snaps = healthy_all()
    snaps["payments"] = snap("payments", restarts_5m=3.0)
    d = diagnosis.diagnose(snaps, {"payments": {"replicas": 1, "ready_replicas": 0}}, {"payments": True})
    assert (d["fault_type"], d["target"]) == ("bad_config", "payments")


def test_restart_without_rollout_is_pod_crash():
    snaps = healthy_all()
    snaps["orders"] = snap("orders", restarts_5m=1.0)
    d = diagnosis.diagnose(snaps, {}, {})
    assert d["fault_type"] == "pod_crash"


def test_missing_data_is_not_treated_as_an_anomaly():
    snaps = healthy_all()
    snaps["gateway"] = snap("gateway", has_data=False)
    assert diagnosis.diagnose(snaps, {}, {}) is None


def test_crash_looping_pod_is_seen_even_without_metrics():
    snaps = healthy_all()
    snaps["payments"] = snap("payments", has_data=False)
    d = diagnosis.diagnose(snaps, {"payments": {"replicas": 1, "ready_replicas": 0}}, {"payments": True})
    assert (d["fault_type"], d["target"]) == ("bad_config", "payments")
