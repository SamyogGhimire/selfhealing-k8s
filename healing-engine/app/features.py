from . import config


def is_anomalous(snap: dict) -> bool:
    """Resource or traffic anomaly. Restarts are excluded on purpose: a
    successful recovery must not be judged as failed because of a restart that
    happened before the fix. Restarts are read separately via restarted()."""
    return (
        snap["cpu_pct"] >= config.CPU_ANOMALY_PCT
        or snap["mem_mb"] >= config.MEM_ANOMALY_MB
        or snap["error_rate"] >= config.ERROR_RATE_ANOMALY_THRESHOLD
        or snap["p95_latency_ms"] >= config.LATENCY_P95_ANOMALY_MS
        or snap["mem_leak_mb"] >= config.LEAK_ANOMALY_MB
    )


def ml_flagged(snap: dict) -> bool:
    """The forest flagged this service AND a metric is at least half way to its limit."""
    if not snap.get("ml_outlier"):
        return False
    return (
        snap["cpu_pct"] >= config.CPU_ANOMALY_PCT / 2
        or snap["mem_mb"] >= config.MEM_ANOMALY_MB / 2
        or snap["error_rate"] >= config.ERROR_RATE_ANOMALY_THRESHOLD / 2
        or snap["p95_latency_ms"] >= config.LATENCY_P95_ANOMALY_MS / 2
    )


def restarted(snap: dict) -> bool:
    return snap["restarts_5m"] >= config.RESTART_ANOMALY_DELTA


def to_vector(snap: dict) -> list:
    """Numeric feature vector for an ML diagnosis classifier."""
    return [
        snap["cpu_pct"],
        snap["mem_mb"],
        snap["mem_leak_mb"],
        snap["error_rate"] * 100.0,
        snap["p95_latency_ms"],
        snap["restarts_5m"],
        snap["request_rate"],
    ]


VECTOR_COLUMNS = [
    "cpu_pct",
    "mem_mb",
    "mem_leak_mb",
    "error_rate_pct",
    "p95_latency_ms",
    "restarts_5m",
    "request_rate",
]
