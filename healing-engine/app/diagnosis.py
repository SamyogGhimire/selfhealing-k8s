from . import config, features


def _diag(fault_type, target, evidence, confidence, anomalous):
    return {
        "fault_type": fault_type,
        "target": target,
        "evidence_service": evidence,
        "confidence": confidence,
        "anomalous_services": anomalous,
    }


def _downstream_closure(service):
    frontier = list(config.DEPENDENCIES.get(service, []))
    seen = set()
    chain = []
    while frontier:
        dep = frontier.pop(0)
        if dep in seen:
            continue
        seen.add(dep)
        chain.append(dep)
        frontier.extend(config.DEPENDENCIES.get(dep, []))
    return chain


def _is_failing(snap):
    return (
        snap["error_rate"] >= config.ERROR_RATE_ANOMALY_THRESHOLD
        or snap["p95_latency_ms"] >= config.LATENCY_P95_ANOMALY_MS
    )


def _root_dependency(svc, all_snaps):
    """Deepest failing service downstream of svc: the one whose own dependencies are healthy."""
    failing = {d for d in _downstream_closure(svc) if all_snaps.get(d) and _is_failing(all_snaps[d])}
    for dep in failing:
        own_deps = set(config.DEPENDENCIES.get(dep, []))
        if not (own_deps & failing):
            return dep
    return None


def diagnose(all_snaps: dict, dep_statuses: dict, revision_bumped: dict):
    """Rule-based root-cause diagnosis over the current metrics snapshot.

    Returns None if nothing is anomalous, otherwise a dict with fault_type,
    target (the service the recovery action should act on), evidence_service
    (where the anomaly was observed), confidence, and the full anomalous set.
    """
    anomalous = {
        s: snap
        for s, snap in all_snaps.items()
        if features.is_anomalous(snap) or features.restarted(snap) or features.ml_flagged(snap)
    }
    for svc, st in dep_statuses.items():
        if st.get("replicas", 0) > st.get("ready_replicas", 0) and svc not in anomalous:
            anomalous[svc] = all_snaps.get(svc) or {"service": svc, "has_data": False}
    if not anomalous:
        return None
    anomalous_list = list(anomalous)

    # 1. bad_config: a new rollout landed and the deployment can't get ready -> crash-loop.
    for svc in anomalous:
        st = dep_statuses.get(svc, {})
        ready_deficit = st.get("replicas", 0) - st.get("ready_replicas", 0)
        if revision_bumped.get(svc) and ready_deficit > 0:
            return _diag("bad_config", svc, svc, 0.9, anomalous_list)

    # 2. mem_leak: high/growing memory. Checked before pod_crash because a leak that
    #    reaches the memory limit also produces a restart (OOM) and should stay mem_leak.
    for svc, snap in anomalous.items():
        if snap["mem_mb"] >= config.MEM_ANOMALY_MB or snap["mem_leak_mb"] > 20:
            return _diag("mem_leak", svc, svc, 0.85, anomalous_list)

    # 3. pod_crash: a restart not explained by a leak or a rollout -> transient crash.
    #    Checked before cpu_spike because pod startup itself briefly uses CPU, which
    #    must not be mistaken for sustained load.
    for svc, snap in anomalous.items():
        if features.restarted(snap) and not revision_bumped.get(svc):
            return _diag("pod_crash", svc, svc, 0.75, anomalous_list)

    # 4. cpu_spike: sustained high CPU on the service itself.
    for svc, snap in anomalous.items():
        if snap["cpu_pct"] >= config.CPU_ANOMALY_PCT:
            return _diag("cpu_spike", svc, svc, 0.85, anomalous_list)

    # 5. dep_down: service's own resources look normal but it is failing because a
    #    downstream dependency is failing; the root cause is the deepest failing dependency.
    for svc, snap in anomalous.items():
        own_resource_normal = (
            snap["cpu_pct"] < config.CPU_ANOMALY_PCT and snap["mem_mb"] < config.MEM_ANOMALY_MB
        )
        if not own_resource_normal:
            continue
        root = _root_dependency(svc, all_snaps)
        if root is not None:
            return _diag("dep_down", root, svc, 0.85, anomalous_list)

    first = anomalous_list[0]
    return _diag("unknown", first, first, 0.3, anomalous_list)
