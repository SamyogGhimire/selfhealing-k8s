import json

from kubernetes.stream import stream

from . import k8s_client


def _is_serving(pod) -> bool:
    if pod.status.phase != "Running" or pod.metadata.deletion_timestamp is not None:
        return False
    statuses = pod.status.container_statuses or []
    return bool(statuses) and all(s.ready for s in statuses)


def call(service: str, path: str, body: dict | None = None, method: str = "POST") -> str:
    """Call an HTTP endpoint inside a running pod of `service` by exec'ing a tiny
    python one-liner inside the container (avoids needing port-forwards for every
    pod/service pair from outside the cluster)."""
    _, core_v1 = k8s_client._ensure_loaded()
    pods = [p for p in k8s_client.list_pods(service) if _is_serving(p)]
    if not pods:
        raise RuntimeError(f"no ready pod for service {service}")
    pod_name = pods[0].metadata.name

    payload = json.dumps(body or {})
    code = (
        "import urllib.request,json,os;"
        f"req=urllib.request.Request('http://localhost:8000{path}',"
        f"data={payload!r}.encode(),headers={{'Content-Type':'application/json','X-Chaos-Token':os.environ.get('CHAOS_TOKEN','')}},method={method!r});"
        "print(urllib.request.urlopen(req,timeout=5).read().decode())"
    )
    resp = stream(
        core_v1.connect_get_namespaced_pod_exec,
        pod_name,
        k8s_client.config.NAMESPACE,
        command=["python3", "-c", code],
        stderr=True,
        stdin=False,
        stdout=True,
        tty=False,
    )
    if method == "POST" and "'ok': True" not in resp:
        raise RuntimeError(f"{service}{path} refused: {resp.strip()[-300:]}")
    return resp
