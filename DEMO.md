# Demonstration Script (about 12 minutes)

Each recovery attempt takes close to a minute, because verification waits for metrics
that are entirely post-action. Plan the timing around that.

## 0. Before the demo

```bash
make start       # cluster, port-forwards, engine, dashboard, background traffic
```

Confirm:

- http://127.0.0.1:5173 shows all four services HEALTHY within about 10 seconds.
  The first poll is slow because the status call runs about 30 Prometheus queries.
- The policy toggle has **Adaptive Bandit** highlighted.
- `curl -s http://127.0.0.1:8088/api/settings` shows `dry_run: false` and `auto_approve: false`.
- Ollama is running (`ollama list` shows `llama3.2:3b`). If it is not, summaries use the
  template and are labelled as such, so the demo still works.

For a clean incident history before a rehearsal (this only removes demo rows):

```bash
docker exec selfheal-kb-postgres psql -U selfheal -d selfheal -c "TRUNCATE incidents RESTART IDENTITY;"
```

## 1. Walk the screen (2 minutes)

Point out:

- **Service topology** with live CPU, memory, error rate and p95 latency.
- **Fault injection** buttons per service. Dependency Down appears only on `dbsvc`.
- **Incident timeline**: the injected fault (ground truth, shown for the demo), what the
  engine diagnosed, the actions in order, the MTTR, and the summary.
- **Adaptive learning** panels.

Say: *"The fault label is shown only because this is a controlled demo. The engine never
reads it. It diagnoses from the metrics."*

## 2. Security: the chaos endpoints need a token (1 minute)

```bash
kubectl --context minikube -n selfheal-demo exec deploy/orders -- \
  python3 -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/chaos/state')"
```

This fails with `403`. Chaos endpoints are disabled unless the request carries the
pod's token, which lives only in a Kubernetes Secret. The engine sends the token from
inside the pod, so it never holds it.

Say: *"Anyone who can reach the service over HTTP cannot inject faults. The engine itself
runs with a token that cannot read Secrets."*

## 3. Baseline: Kubernetes default (2 minutes)

Select **Off**. The engine diagnoses and records, but never acts.

Inject **CPU Spike** on `gateway`. Diagnosis is `cpu_spike`, the attempt is `no_op`, and it
fails. Kubernetes does not see a CPU fault, because the process is alive and only slow.

Say: *"This is the gap the project addresses."*

Select **Adaptive Bandit**, then click **Clear faults** on `gateway`.

## 4. Adaptive recovery with learning (3 minutes)

Inject **Dependency Down** on `dbsvc`. The engine diagnoses `dep_down` with `dbsvc` as the root.
Early attempts are guesses. The bandit learns that enable_circuit_breaker on the
callers is the right action for this fault, and once it has learned it, recovery takes
about 25 seconds.

Say: *"The bandit was never told the mapping. It learned it from reward. The early
failures are the exploration cost, and the learning panel shows them."*

Show that the first attempts failed and the summary explains the outcome in plain English.
Note the `summary_source` value: `llm` means the local model wrote it, and `template`
means the fallback was used.

## 5. Safety: rollback needs a human (3 minutes)

Inject **Bad Config** on `payments`.

The engine diagnoses `bad_config`, because the rollout created a new revision and the
pods cannot become ready. Rollback is the right action, but it needs approval, so the
engine stops at the gate:

```bash
curl -s http://127.0.0.1:8088/api/approvals
```

The pending request shows the target, the action and the fault class. Approve it:

```bash
curl -s -X POST http://127.0.0.1:8088/api/approvals/<incident_id>/approve
```

The engine rolls back on its next tick. Watch the timeline record the rollback and the recovery.

Say: *"The model proposes, the rules gate it, and a human approves anything that changes
the release. The AI never executes an action."*

If time is short, reject the request instead (`/reject`). The incident then closes as failed.

Clear the faults on `payments` afterwards.

## 6. Dry run: observe without acting (1 minute)

```bash
curl -s -X POST http://127.0.0.1:8088/api/settings -H 'Content-Type: application/json' -d '{"dry_run": true}'
```

Inject a fault. The timeline records the proposal as `dry_run` and nothing changes in the
cluster. Turn it back off:

```bash
curl -s -X POST http://127.0.0.1:8088/api/settings -H 'Content-Type: application/json' -d '{"dry_run": false}'
```

## 7. Unnecessary actions (1 minute)

Inject **Pod Crash** on `orders`. The container exits once and Kubernetes restarts it.
The correct action is `no_op`. A policy that acts anyway is counted as making an
unnecessary action in the results.

## 8. Grafana (1 minute)

Open the Grafana port-forward from the README and go to the dashboard "Self-Healing
Platform: Service Health". It is provisioned from `monitoring/grafana`, not built by hand.
Show CPU, error rate and latency rising during a fault and falling after recovery.

## 9. Results (2 minutes to show, several hours to run)

The live demo shows single trials. The claim rests on repeated trials:

```bash
make experiments
```

Open `experiments/results/mttr_by_policy.png`, `success_by_policy.png` and
`bandit_learning_curve.png`. Read success rate first, then MTTR among successful
recoveries, then unnecessary actions in `summary.csv`. Give the spread as well as the
mean, and say the numbers are indicative with the trial count you ran.

## 10. Shut down

```bash
make stop        # processes stop; cluster and data are kept
make stop-all    # also stop the database and the cluster
```

## Likely questions

| Question | Answer |
|---|---|
| Is this just Kubernetes self-healing? | No. Kubernetes restarts containers. It does not see CPU saturation or a dead dependency, and it cannot choose among remediations. Step 3 shows this directly. |
| How do false positives get handled? | Three layers: a two-tick debounce, the Isolation Forest only nominating services that are also near their limits, and the safety gate's cooldown and rate limit. Unknown faults are alert-only. |
| Why an Isolation Forest? | It needs no labelled anomalies, learns normal traffic from data, and is fast and explainable enough to train on a laptop. The threshold rules remain as the safety net. |
| Why not let the AI decide? | The decision is small and discrete, and the ground truth is known, so a learned policy is easier to evaluate. A language model would add cost and non-determinism without a measured gain. The model only explains. |
| Why does a human approve rollback? | A rollback changes what users run. The brief asks for that, and the gate enforces it. |
| What happens if Ollama is down? | The template summary is used and labelled `template`. Nothing else changes. |
| How does this scale? | Not tested beyond one node. The detector and gate are per service and stateless apart from the incident history, so they would scale horizontally; the Prometheus query load would need caching. |
| Why minikube and not k3s? | k3s is not installed here, and minikube holds the working cluster. The same manifests run on k3s; the Oracle VM route is future work. |
