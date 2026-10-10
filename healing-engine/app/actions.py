import time

from . import config, k8s_client, pod_http


def no_op(target: str) -> dict:
    return {"action": "no_op", "target": target, "detail": "no action taken"}


def restart_pod(target: str) -> dict:
    pod_name = k8s_client.restart_pod(target)
    ready = k8s_client.wait_for_rollout(target, timeout_s=40)
    return {"action": "restart_pod", "target": target, "detail": pod_name, "rollout_ready": ready}


def scale_out(target: str, replicas: int = None) -> dict:
    replicas = replicas or config.SCALE_OUT_REPLICAS
    k8s_client.scale_deployment(target, replicas)
    ready = k8s_client.wait_for_rollout(target, timeout_s=40)
    return {"action": "scale_out", "target": target, "detail": f"replicas={replicas}", "rollout_ready": ready}


def scale_in(target: str, replicas: int = 1) -> dict:
    k8s_client.scale_deployment(target, replicas)
    return {"action": "scale_in", "target": target, "detail": f"replicas={replicas}"}


def enable_circuit_breaker(target: str) -> dict:
    """`target` is the failing dependency; the breaker is actually set on its direct callers."""
    callers = config.CALLERS.get(target, [])
    results = []
    for caller in callers:
        try:
            pod_http.call(caller, "/resilience/circuit_breaker", {"enable": True})
            results.append(caller)
        except Exception as exc:
            results.append(f"{caller}:error:{exc}")
    return {"action": "enable_circuit_breaker", "target": target, "detail": f"callers={results}"}


def disable_circuit_breaker(target: str) -> dict:
    callers = config.CALLERS.get(target, [])
    results = []
    for caller in callers:
        try:
            pod_http.call(caller, "/resilience/circuit_breaker", {"enable": False})
            results.append(caller)
        except Exception as exc:
            results.append(f"{caller}:error:{exc}")
    return {"action": "disable_circuit_breaker", "target": target, "detail": f"callers={results}"}


def rollback_deployment(target: str) -> dict:
    ok = k8s_client.rollback_deployment(target)
    if ok:
        k8s_client.wait_for_rollout(target, timeout_s=40)
    return {"action": "rollback_deployment", "target": target, "detail": "rolled back" if ok else "no_prior_revision"}


EXECUTORS = {
    "no_op": no_op,
    "restart_pod": restart_pod,
    "scale_out": scale_out,
    "enable_circuit_breaker": enable_circuit_breaker,
    "rollback_deployment": rollback_deployment,
}


def execute(action_name: str, target: str) -> dict:
    fn = EXECUTORS.get(action_name)
    if fn is None:
        raise ValueError(f"unknown action {action_name}")
    start = time.time()
    result = fn(target)
    result["duration_s"] = round(time.time() - start, 2)
    return result
