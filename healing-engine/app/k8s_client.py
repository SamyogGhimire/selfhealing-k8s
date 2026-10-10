import time

from kubernetes import client, config as kube_config

from . import config

_apps_v1 = None
_core_v1 = None


def _ensure_loaded():
    global _apps_v1, _core_v1
    if _apps_v1 is None:
        kube_config.load_kube_config(config_file=config.KUBECONFIG)
        _apps_v1 = client.AppsV1Api()
        _core_v1 = client.CoreV1Api()
    return _apps_v1, _core_v1


def get_deployment(service: str):
    apps_v1, _ = _ensure_loaded()
    return apps_v1.read_namespaced_deployment(service, config.NAMESPACE)


def get_deployment_status(service: str) -> dict:
    dep = get_deployment(service)
    status = dep.status
    return {
        "replicas": status.replicas or 0,
        "ready_replicas": status.ready_replicas or 0,
        "updated_replicas": status.updated_replicas or 0,
        "observed_generation": status.observed_generation or 0,
        "generation": dep.metadata.generation or 0,
        "revision": dep.metadata.annotations.get(
            "deployment.kubernetes.io/revision", "unknown"
        ),
    }


def list_pods(service: str):
    _, core_v1 = _ensure_loaded()
    pods = core_v1.list_namespaced_pod(
        config.NAMESPACE, label_selector=f"app={service}"
    )
    return pods.items


def delete_pod(pod_name: str):
    _, core_v1 = _ensure_loaded()
    core_v1.delete_namespaced_pod(pod_name, config.NAMESPACE)


def restart_pod(service: str) -> str:
    """Delete one running pod of the service; the Deployment/ReplicaSet recreates it."""
    pods = [p for p in list_pods(service) if p.status.phase in ("Running", "Pending")]
    if not pods:
        return "no_pod_found"
    target = pods[0]
    delete_pod(target.metadata.name)
    return target.metadata.name


def scale_deployment(service: str, replicas: int):
    apps_v1, _ = _ensure_loaded()
    apps_v1.patch_namespaced_deployment_scale(
        service, config.NAMESPACE, {"spec": {"replicas": replicas}}
    )


def patch_deployment_env(service: str, env: dict):
    """Patch container env vars, triggering a new ReplicaSet revision (real rollout)."""
    apps_v1, _ = _ensure_loaded()
    patch = {
        "spec": {
            "template": {
                "spec": {
                    "containers": [
                        {
                            "name": service,
                            "env": [{"name": k, "value": v} for k, v in env.items()],
                        }
                    ]
                }
            }
        }
    }
    apps_v1.patch_namespaced_deployment(service, config.NAMESPACE, patch)


def patch_fault_config(service: str, data: dict):
    """Write fault settings to the service's ConfigMap (read via envFrom at pod start).
    Lives outside the Deployment template, so rollbacks do not revert it and restarts keep it."""
    _, core_v1 = _ensure_loaded()
    core_v1.patch_namespaced_config_map(f"{service}-faults", config.NAMESPACE, {"data": data})


def rollout_restart(service: str):
    apps_v1, _ = _ensure_loaded()
    stamp = str(time.time())
    patch = {"spec": {"template": {"metadata": {"annotations": {"selfheal/restartedAt": stamp}}}}}
    apps_v1.patch_namespaced_deployment(service, config.NAMESPACE, patch)


def rollback_deployment(service: str) -> bool:
    """Equivalent of `kubectl rollout undo`: revert to the previous ReplicaSet's pod template."""
    apps_v1, _ = _ensure_loaded()
    replicasets = apps_v1.list_namespaced_replica_set(
        config.NAMESPACE, label_selector=f"app={service}"
    ).items
    if len(replicasets) < 2:
        return False

    def revision(rs):
        return int(rs.metadata.annotations.get("deployment.kubernetes.io/revision", "0"))

    replicasets.sort(key=revision, reverse=True)
    previous = replicasets[1]
    template = apps_v1.api_client.sanitize_for_serialization(previous.spec.template)
    apps_v1.patch_namespaced_deployment(service, config.NAMESPACE, {"spec": {"template": template}})
    return True


def wait_for_rollout(service: str, timeout_s: int = 60) -> bool:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        status = get_deployment_status(service)
        if (
            status["observed_generation"] >= status["generation"]
            and status["replicas"] > 0
            and status["ready_replicas"] == status["replicas"]
            and status["updated_replicas"] == status["replicas"]
        ):
            return True
        time.sleep(2)
    return False
