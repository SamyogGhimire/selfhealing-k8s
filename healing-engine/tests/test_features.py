from app import features
from app.metrics import _query  # noqa: F401  (import check)


def base(**kw):
    s = {"cpu_pct": 0, "mem_mb": 0, "mem_leak_mb": 0, "error_rate": 0, "p95_latency_ms": 0,
         "restarts_5m": 0, "request_rate": 0, "has_data": True}
    s.update(kw)
    return s


def test_restart_not_counted_as_unhealthy_for_verification():
    assert not features.is_anomalous(base(restarts_5m=2))
    assert features.restarted(base(restarts_5m=2))


def test_ml_outlier_alone_does_not_flag_a_healthy_service():
    assert not features.ml_flagged(dict(base(cpu_pct=5), ml_outlier=True))


def test_ml_outlier_near_limits_is_flagged():
    assert features.ml_flagged(dict(base(cpu_pct=40), ml_outlier=True))


def test_a_leak_still_growing_counts_as_unhealthy():
    assert features.is_anomalous(base(mem_leak_mb=60.0))
    assert not features.is_anomalous(base(mem_leak_mb=0.0))
