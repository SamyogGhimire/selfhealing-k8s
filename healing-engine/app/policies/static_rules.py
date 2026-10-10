# Fixed, non-adaptive recovery table -- representative of common fixed ops
# automation ("if it's slow, scale it; if it's crashing, restart it") that
# does not distinguish *why* a service looks unhealthy. Intentionally not
# told about circuit breakers or rollbacks as remediation concepts: that
# causal reasoning is exactly what the adaptive bandit has to discover.
RULES = {
    "cpu_spike": "scale_out",
    "mem_leak": "scale_out",
    "dep_down": "scale_out",
    "bad_config": "restart_pod",
    "pod_crash": "scale_out",
    "unknown": "restart_pod",
}


def select(fault_type: str) -> str:
    return RULES.get(fault_type, "restart_pod")
