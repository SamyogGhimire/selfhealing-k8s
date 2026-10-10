import pathlib
import os

NAMESPACE = os.environ.get("SELFHEAL_NAMESPACE", "selfheal-demo")
KUBE_CONTEXT = os.environ.get("SELFHEAL_KUBE_CONTEXT", "minikube")

PROMETHEUS_URL = os.environ.get("PROMETHEUS_URL", "http://localhost:9091")

DB_HOST = os.environ.get("SELFHEAL_DB_HOST", "localhost")
DB_PORT = os.environ.get("SELFHEAL_DB_PORT", "5544")
DB_NAME = os.environ.get("SELFHEAL_DB_NAME", "selfheal")
DB_USER = os.environ.get("SELFHEAL_DB_USER", "selfheal")
DB_PASSWORD = os.environ.get("SELFHEAL_DB_PASSWORD", "selfheal")
DATABASE_URL = (
    f"postgresql+psycopg2://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}"
)

SERVICES = ["gateway", "orders", "payments", "dbsvc"]

# Static dependency graph: who each service calls directly.
DEPENDENCIES = {
    "gateway": ["orders"],
    "orders": ["dbsvc", "payments"],
    "payments": ["dbsvc"],
    "dbsvc": [],
}

# Reverse graph: direct callers of each service.
CALLERS = {svc: [] for svc in SERVICES}
for svc, deps in DEPENDENCIES.items():
    for dep in deps:
        CALLERS[dep].append(svc)

FAULT_TYPES = ["cpu_spike", "mem_leak", "dep_down", "bad_config", "pod_crash"]
ACTIONS = ["no_op", "restart_pod", "scale_out", "enable_circuit_breaker", "rollback_deployment"]

# Ground-truth oracle (used ONLY for scoring/regret calculation in experiments,
# never consulted by the detection/diagnosis/policy code at decision time).
OPTIMAL_ACTION = {
    "cpu_spike": "scale_out",
    "mem_leak": "restart_pod",
    "dep_down": "enable_circuit_breaker",
    "bad_config": "rollback_deployment",
    "pod_crash": "no_op",
}

DETECTION_POLL_INTERVAL_S = 5
CONFIRM_TICKS = 2
POST_CLEAR_GRACE_S = 30
VERIFICATION_WINDOW_S = 50
VERIFICATION_POLL_INTERVAL_S = 3
VERIFICATION_STABLE_POLLS = 2
MAX_RECOVERY_ATTEMPTS = 3
SCALE_OUT_REPLICAS = 2
ERROR_RATE_ANOMALY_THRESHOLD = 0.15
LATENCY_P95_ANOMALY_MS = 1500
CPU_ANOMALY_PCT = 70.0
MEM_ANOMALY_MB = 180.0
LEAK_ANOMALY_MB = 20.0
RESTART_ANOMALY_DELTA = 1

DRY_RUN = os.environ.get("SELFHEAL_DRY_RUN", "false").lower() == "true"
AUTO_APPROVE = os.environ.get("SELFHEAL_AUTO_APPROVE", "false").lower() == "true"
COOLDOWN_S = float(os.environ.get("SELFHEAL_COOLDOWN_S", "60"))
MAX_ACTIONS_PER_HOUR = int(os.environ.get("SELFHEAL_MAX_ACTIONS_PER_HOUR", "12"))
APPROVAL_REQUIRED = {"rollback_deployment"}

KUBECONFIG = os.environ.get(
    "SELFHEAL_KUBECONFIG",
    str(pathlib.Path(__file__).resolve().parent.parent / ".kube" / "engine.kubeconfig"),
)
REVISION_BUMP_TICKS = 60
ALERT_ONLY_GRACE_S = 60
