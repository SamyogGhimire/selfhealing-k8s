"""Repeated-trial comparison of recovery policies under controlled, labelled faults.

For each policy (off = Kubernetes-default baseline, static = fixed rules,
bandit = adaptive UCB1) and each fault class, inject the fault, wait for the
healing loop to resolve it (or time out), record the outcome, and clear the
service back to baseline before the next trial.

Results are appended to experiments/results/trials.csv.
"""

import argparse
import csv
import datetime as dt
import pathlib
import time

import httpx

API = "http://127.0.0.1:8088"

FAULT_TARGETS = {
    "cpu_spike": "gateway",
    "mem_leak": "orders",
    "dep_down": "dbsvc",
    "bad_config": "payments",
    "pod_crash": "orders",
}
OPTIMAL = {
    "cpu_spike": "scale_out",
    "mem_leak": "restart_pod",
    "dep_down": "enable_circuit_breaker",
    "bad_config": "rollback_deployment",
    "pod_crash": "no_op",
}
RESULTS = pathlib.Path(__file__).parent / "results" / "trials.csv"
FIELDS = [
    "run_at", "policy", "fault", "target", "trial", "incident_id",
    "detection_latency_s", "resolved", "success", "mttr_s", "attempts",
    "first_action", "final_action", "optimal_action", "chose_optimal_first",
    "unnecessary_actions", "timed_out",
]


def steady_state(client: httpx.Client, timeout_s: int = 240) -> bool:
    """Wait until all services are healthy and no unresolved incidents remain."""
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        status = client.get(f"{API}/api/status").json()["services"]
        incidents = client.get(f"{API}/api/incidents", params={"limit": 5}).json()
        open_inc = [i for i in incidents if i["resolved_at"] is None]
        if all(s["state"] == "healthy" for s in status) and not open_inc:
            return True
        time.sleep(5)
    return False


def get_incident(client: httpx.Client, incident_id: int) -> dict | None:
    for inc in client.get(f"{API}/api/incidents", params={"limit": 100}).json():
        if inc["id"] == incident_id:
            return inc
    return None


def incidents_for_fault(client: httpx.Client, target: str, first_id: int) -> list:
    """Incidents on `target` from the injected one onward, oldest first.

    A fault can outlive one incident (after an attempt budget is spent the engine
    re-detects it), so a trial is scored over the whole chain."""
    rows = client.get(f"{API}/api/incidents", params={"limit": 200}).json()
    chain = [r for r in rows if r["target"] == target and r["id"] >= first_id]
    return sorted(chain, key=lambda r: r["id"])


def run_trial(client, policy, fault, target, trial, timeout_s):
    client.post(f"{API}/api/policy", json={"active": policy})
    client.post(f"{API}/api/simulate/clear", json={"target": target})
    if not steady_state(client):
        print(f"  [skip] {policy}/{fault} trial {trial}: baseline never became steady")
        return None

    resp = client.post(
        f"{API}/api/simulate", json={"fault_type": fault, "target": target}, timeout=300
    )
    incident_id = resp.json()["incident_id"]
    injected_at = time.time()

    chain = []
    recovery = None
    deadline = injected_at + timeout_s
    while time.time() < deadline:
        chain = incidents_for_fault(client, target, incident_id)
        recovery = next((i for i in chain if i["success"]), None)
        if recovery:
            break
        time.sleep(3)

    chain = incidents_for_fault(client, target, incident_id)
    origin = chain[0] if chain else {}
    scored = [i for i in chain if recovery is None or i["id"] <= recovery["id"]]
    attempts = [a for inc in scored for a in (inc.get("attempts") or [])]
    actions = [a["action"] for a in attempts]

    detection_latency = None
    if origin.get("detected_at") and origin.get("created_at"):
        detection_latency = round(
            (dt.datetime.fromisoformat(origin["detected_at"])
             - dt.datetime.fromisoformat(origin["created_at"])).total_seconds(), 1
        )

    mttr = None
    if recovery:
        mttr = round(
            (dt.datetime.fromisoformat(recovery["resolved_at"])
             - dt.datetime.fromisoformat(origin["created_at"])).total_seconds(), 1
        )

    optimal = OPTIMAL[fault]
    if optimal == "no_op":
        unnecessary = sum(1 for a in actions if a != "no_op")
    else:
        unnecessary = sum(1 for a in actions if a != optimal)
    row = {
        "run_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "policy": policy,
        "fault": fault,
        "target": target,
        "trial": trial,
        "incident_id": incident_id,
        "detection_latency_s": detection_latency,
        "resolved": recovery is not None,
        "success": recovery is not None,
        "mttr_s": mttr,
        "attempts": len(actions),
        "first_action": actions[0] if actions else None,
        "final_action": actions[-1] if actions else None,
        "optimal_action": optimal,
        "chose_optimal_first": (actions[0] == optimal) if actions else False,
        "unnecessary_actions": unnecessary,
        "timed_out": recovery is None,
    }
    client.post(f"{API}/api/simulate/clear", json={"target": target})
    return row


EXPERIMENT_SETTINGS = {"auto_approve": True, "cooldown_s": 0, "max_actions_per_hour": 100000}
DEMO_SETTINGS = {"auto_approve": False, "cooldown_s": 60, "max_actions_per_hour": 12}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--trials", type=int, default=3)
    parser.add_argument("--policies", default="off,static,bandit")
    parser.add_argument("--faults", default=",".join(FAULT_TARGETS))
    parser.add_argument("--timeout", type=int, default=240, help="per-trial resolution timeout (s)")
    parser.add_argument("--append", action="store_true")
    args = parser.parse_args()

    RESULTS.parent.mkdir(parents=True, exist_ok=True)
    mode = "a" if args.append and RESULTS.exists() else "w"
    with RESULTS.open(mode, newline="") as fh, httpx.Client(timeout=60) as client:
        client.post(f"{API}/api/settings", json=EXPERIMENT_SETTINGS)
        writer = csv.DictWriter(fh, fieldnames=FIELDS)
        if mode == "w":
            writer.writeheader()
        for policy in args.policies.split(","):
            for fault in args.faults.split(","):
                target = FAULT_TARGETS[fault]
                for trial in range(1, args.trials + 1):
                    print(f"[{policy}] {fault} on {target} trial {trial}/{args.trials}")
                    row = run_trial(client, policy, fault, target, trial, args.timeout)
                    if row:
                        writer.writerow(row)
                        fh.flush()
                        print(
                            f"  -> success={row['success']} mttr={row['mttr_s']} "
                            f"attempts={row['attempts']} actions={row['first_action']}..{row['final_action']}"
                        )
    client.post(f"{API}/api/settings", json=DEMO_SETTINGS)
    print(f"results: {RESULTS}")


if __name__ == "__main__":
    main()
