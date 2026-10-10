from . import config, k8s_client, pod_http


def _apply_fault_config(target: str, data: dict) -> None:
    k8s_client.patch_fault_config(target, data)
    k8s_client.rollout_restart(target)
    if not k8s_client.wait_for_rollout(target, timeout_s=90):
        raise RuntimeError(f"rollout of {target} did not complete")


def inject_cpu_spike(target: str) -> dict:
    _apply_fault_config(target, {"CPU_COST_MS": "120"})
    return {"detail": "CPU_COST_MS=120 (per-request CPU cost) applied"}


def inject_mem_leak(target: str) -> dict:
    pod_http.call(target, "/chaos/mem_leak", {"enable": True})
    return {"detail": "mem_leak enabled"}


def inject_dep_down(target: str) -> dict:
    if target != "dbsvc":
        raise ValueError("dep_down is only meaningful on dbsvc")
    _apply_fault_config(target, {"DEP_DOWN": "true"})
    return {"detail": "DEP_DOWN=true applied on dbsvc"}


def inject_bad_config(target: str) -> dict:
    k8s_client.patch_deployment_env(target, {"BAD_CONFIG": "true"})
    return {"detail": "patched BAD_CONFIG=true, new rollout triggered"}


def inject_pod_crash(target: str) -> dict:
    pod_http.call(target, "/chaos/crash", {})
    return {"detail": "container crashed in place (exit 1)"}


INJECTORS = {
    "cpu_spike": inject_cpu_spike,
    "mem_leak": inject_mem_leak,
    "dep_down": inject_dep_down,
    "bad_config": inject_bad_config,
    "pod_crash": inject_pod_crash,
}


def inject(fault_type: str, target: str) -> dict:
    fn = INJECTORS.get(fault_type)
    if fn is None:
        raise ValueError(f"unknown fault_type {fault_type}")
    return fn(target)


def clear(target: str) -> dict:
    """Reset a service to a clean baseline: stop all chaos flags, disable any
    circuit breaker, revert BAD_CONFIG, and hard-restart so leaked memory and
    crash-loop state don't leak into the next trial."""
    results = {}
    try:
        pod_http.call(target, "/chaos/mem_leak", {"enable": False})
        results["/chaos/mem_leak"] = "ok"
    except Exception as exc:
        results["/chaos/mem_leak"] = f"error:{exc}"

    for svc in [target] + config.CALLERS.get(target, []):
        try:
            pod_http.call(svc, "/resilience/circuit_breaker", {"enable": False})
            results[f"breaker:{svc}"] = "ok"
        except Exception as exc:
            results[f"breaker:{svc}"] = f"error:{exc}"

    try:
        k8s_client.patch_deployment_env(target, {"BAD_CONFIG": "false"})
        k8s_client.patch_fault_config(target, {"CPU_COST_MS": "0", "DEP_DOWN": "false"})
        results["fault_config_reset"] = "ok"
    except Exception as exc:
        results["fault_config_reset"] = f"error:{exc}"

    try:
        k8s_client.scale_deployment(target, 1)
    except Exception as exc:
        results["scale_reset"] = f"error:{exc}"

    try:
        k8s_client.rollout_restart(target)
        ready = k8s_client.wait_for_rollout(target, timeout_s=90)
        results["pod_reset"] = "ok" if ready else "timeout"
    except Exception as exc:
        results["pod_reset"] = f"error:{exc}"

    return results


def clear_all(services) -> dict:
    return {svc: clear(svc) for svc in services}
