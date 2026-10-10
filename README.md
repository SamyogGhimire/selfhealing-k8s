# Adaptive Self-Healing Kubernetes Platform

A recovery layer above Kubernetes. It injects controlled faults into a small
microservice system, detects anomalies with a statistical model plus threshold
rules, diagnoses the cause, chooses a recovery action with an online learning
policy, passes that choice through safety guardrails, verifies the result, and
records and explains each incident. It also runs repeated-trial experiments that
compare three policies: Kubernetes default, fixed rules, and an adaptive UCB1 bandit.

Everything runs locally with free, open-source software: minikube (Docker driver),
Prometheus and Grafana (Helm), PostgreSQL (Docker), FastAPI, scikit-learn, Ollama
with a small local language model, and a Vite/React dashboard. No paid APIs.

## Architecture

```
 chaos control (token-protected, disabled unless a token is set)
        │
 demo app:  gateway ─► orders ─► { payments, dbsvc }      fault ConfigMaps, rollouts
        │ /metrics (every 5 s)
 Prometheus ─────────► Grafana (dashboard provisioned from monitoring/grafana)
        │
 DETECTOR   threshold rules (safety net) + Isolation Forest (trained on normal traffic)
        │  anomaly + diagnosis (rules pick the fault class and root service)
 DECISION   UCB1 bandit proposes an action (static rules / no-op as baselines)
        │
 SAFETY GATE   two-tick confirmation · cooldown · max actions per hour ·
        │       approval for rollback · dry-run mode · alert-only for unknown faults
 REMEDIATOR   Kubernetes API with a least-privilege ServiceAccount, then verification
        │       (judged only on post-action metrics; a leak still growing is not "fixed")
 SUMMARISER   local Ollama model writes the incident summary; template fallback
        │       (explains only; never decides or acts)
 NOTIFIER     Discord or Telegram if configured, otherwise the structured log
        │
 incident history (PostgreSQL) ──► React dashboard + experiment charts
```

### Folder layout (mapped to the brief)

| Brief folder | This repo | Contents |
|---|---|---|
| `/app` | `demo-app/`, `healing-engine/app/` | Demo services; the detector, policy, safety gate and remediator |
| `/detector` | `healing-engine/app/ml_detector.py`, `train_detector.py` | Isolation Forest model and training script |
| `/k8s` | `k8s/` | Deployments, Services, ServiceMonitors, fault ConfigMaps, RBAC |
| `/monitoring` | `monitoring/grafana/` | Provisioned Grafana dashboard |
| `/loadtest` | `experiments/load_generator.py` | Steady checkout traffic |
| `/docs` | `DEMO.md`, `TROUBLESHOOTING.md` | Demo script and debugging guide |
| `/.github/workflows` | `.github/workflows/ci.yml` | Lint and test; image build and push to GHCR |

## What each piece does

### Faults and the action each one needs

| Fault | How it is injected | Correct action | Why |
|---|---|---|---|
| `cpu_spike` | `CPU_COST_MS` in the service's fault ConfigMap | `scale_out` | Load saturates the pod; more replicas split it |
| `mem_leak` | Process leaks 5 MB/s | `restart_pod` | Only a restart frees leaked memory |
| `dep_down` | `DEP_DOWN=true` on `dbsvc` | `enable_circuit_breaker` on callers | The dependency is down, so callers must fail fast |
| `bad_config` | `BAD_CONFIG=true` in the Deployment template | `rollback_deployment` (needs approval) | A rollback reverts the bad revision |
| `pod_crash` | In-container `os._exit(1)` | `no_op` | Kubernetes already restarts the container |

Persistent faults live in a ConfigMap, so a restart keeps them and a rollback does
not revert them. That keeps the "correct action" meaningful. The control loop never
reads the correct action; it is used only for scoring.

### Detection

- **Threshold rules** on CPU, memory, memory leak, error rate, p95 latency and restarts.
- **Isolation Forest** trained on normal traffic (`train_detector.py`). A service is
  nominated only when the forest flags it *and* a metric is at least half way to its
  limit. A statistical blip alone cannot trigger an action.
- **Debounce:** an anomaly must persist for two consecutive ticks (about 10 seconds).

### Decision and safety

- The **bandit** learns which action works for each fault class (UCB1, one per class).
- The **safety gate** sits between the decision and the cluster:
  - cooldown per service (default 60 s)
  - at most 12 actions per hour (default)
  - rollback needs a human approval (`POST /api/approvals/{id}/approve`)
  - dry-run mode records the proposal without acting
  - an `unknown` fault class is alert-only, with no action
- A cooldown or rate limit defers the decision. It is never counted as a failed attempt.

### Verification

Recovery is judged only from metrics taken entirely after the action, because the
rate windows are 20 seconds wide. The engine waits for the window to refresh and then
requires two consecutive healthy readings. Missing data counts as "not yet verified".

### Summaries and notifications

- A local **Ollama** model (`llama3.2:3b`) writes a three-sentence incident summary.
  It has a 25-second timeout. If Ollama is down, slow, or returns garbage, a template
  summary is used instead, and the source is recorded (`llm` or `template`).
- The **notifier** posts to Discord (`DISCORD_WEBHOOK_URL`) and/or Telegram
  (`TELEGRAM_BOT_TOKEN` + `TELEGRAM_CHAT_ID`). If neither is set, it writes to the log.

### Security

- **Chaos endpoints** require the header `X-Chaos-Token`. The token is generated at
  setup, stored only in a Kubernetes Secret (`chaos-token`), and disabled if absent.
- **Least privilege:** the engine uses the `selfheal-engine` ServiceAccount. Its Role
  allows only the operations it needs. It can patch the four fault ConfigMaps by name,
  cannot read Secrets, cannot delete namespaces, and cannot touch other workloads.
  Its kubeconfig is written to `healing-engine/.kube/` (git-ignored).

## Requirements

- Linux or macOS with Docker running
- `minikube`, `kubectl`, `helm` 3, `ollama`
- Python 3.12, Node 20+ and npm
- About 6 GB free RAM and 20 GB disk

## Setup, start and stop

```bash
make setup        # one time: cluster, monitoring, images, token, RBAC, dependencies, dashboard
make train        # one time: learn normal traffic (needs load running; takes about 6 minutes)
make start        # every session: cluster (if stopped), port-forwards, engine, dashboard, traffic
make stop         # stop the processes; cluster and database keep their data
make stop-all     # also stop the cluster and database
```

Without `make`, the same steps are `./scripts/setup.sh`, `./scripts/make-engine-kubeconfig.sh`,
`./monitoring/grafana/dashboard-configmap.sh`, `./scripts/start.sh` and `./scripts/stop.sh [--all]`.

Once started:

- Dashboard: http://127.0.0.1:5173
- Engine API docs: http://127.0.0.1:8088/docs
- Prometheus: http://127.0.0.1:9091
- Grafana: `kubectl --context minikube -n monitoring port-forward svc/kps-grafana 3001:80`, then http://127.0.0.1:3001 (user `admin`, password `prom-operator`). The dashboard is "Self-Healing Platform: Service Health".

Data is kept across stops: the incident history, the learned bandit state (rebuilt from
history), the trained model, and the cluster state.

### Configuration

Environment variables for the engine (all optional):

| Variable | Default | Meaning |
|---|---|---|
| `SELFHEAL_DRY_RUN` | `false` | Record proposals without acting |
| `SELFHEAL_AUTO_APPROVE` | `false` | Skip the human approval for rollback (experiments only) |
| `SELFHEAL_COOLDOWN_S` | `60` | Minimum seconds between actions on one service |
| `SELFHEAL_MAX_ACTIONS_PER_HOUR` | `12` | Action budget |
| `DISCORD_WEBHOOK_URL` | unset | Discord notifications |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | unset | Telegram notifications |
| `OLLAMA_URL`, `OLLAMA_MODEL`, `OLLAMA_TIMEOUT_S` | `127.0.0.1:11434`, `llama3.2:3b`, `25` | Summary model |

Copy `.env.example` to `.env` to set these. `.env` is git-ignored.

## Running the experiments

The trial runner turns the safety gate's cooldown and approval off, so that it
measures policy quality rather than operational limits. Document this when reporting results.

```bash
make experiments     # 3 trials per cell: about 3 hours
```

Or a quick check: `healing-engine/.venv/bin/python experiments/run_experiments.py --trials 1 --faults cpu_spike`.

Outputs in `experiments/results/`: `trials.csv`, `summary.csv`, `mttr_by_policy.png`,
`success_by_policy.png`, `bandit_learning_curve.png`.

Metrics: MTTR (mean and spread), success rate, detection latency, first-action
accuracy, unnecessary actions, and the bandit's learning curve.

## Tests

```bash
make test    # unit tests, no cluster needed (diagnosis, bandit, safety gate, summariser fallback, features)
make lint    # ruff: errors and undefined names
```

The failure cases covered: Ollama down, slow, or garbage output; cooldown and rate
limits; rollback approval; missing Prometheus data; a leak still growing after a
"fix"; a restart not counted as unhealthy; and the bandit converging on the rewarded action.

Not yet automated: a full end-to-end chaos test inside CI, because CI has no cluster.
The end-to-end runs were done by hand, as described in `DEMO.md`.

## Known limitations

- **Single-node cluster and single-replica baseline.** Results describe this topology.
- **Diagnosis is rule-based.** The Isolation Forest only nominates services; it does not name the fault class.
- **The CPU fault is modelled as a per-request cost.** A Python busy loop saturates one core per pod, limited by the CPU limit.
- **Measurement windows are 20 seconds**, so verification waits 20 seconds before judging. Kubelet metrics scrape too sparsely for windows this short, so the engine uses application-exported process metrics.
- **Liveness probes are relaxed** (24 failures, 3 s timeout) so Kubernetes' own restart does not confound the comparison.
- **The bandit cold-starts slowly.** Early trials spend attempts on wrong actions; this is the exploration cost the learning curve shows.
- **Experiments run with the safety gate's limits off**, so they compare policies, not operations.
- **The Isolation Forest is trained on one traffic profile** and can flag a real traffic change. Retrain with `make train` after a change in load.
- **CI builds images but does not deploy.** Deploying needs a cluster reachable from GitHub, which this laptop setup does not provide.

## Engineering notes

These bugs were found and fixed while building it. Each affected result.

- A short rate window reads zero on a freshly started pod. Treating missing data as healthy produced false recoveries.
- A still-growing leak was judged "fixed" because memory was still under the alarm threshold. The verifier now counts the leak gauge itself.
- Mutating a JSON column in place does not persist in SQLAlchemy, so attempt records were silently lost.
- Releasing an incident's tracking must check that the incident is still the current one, or an injected fault is orphaned.
- Rollbacks revert Deployment-template changes, so persistent faults live in ConfigMaps instead.
- The reset reported success while its exec calls failed silently. It now returns each step's result.
- The engine's exec calls need the `get` verb on `pods/exec`, not just `create`. Least-privilege RBAC caught this only when tested with the scoped credentials.
- A memory leak reached the container's 256 Mi limit inside the verification window. Kubernetes restarted the container, and the verifier credited `no_op`. The demo limit is now 512 Mi, so the window ends before an out-of-memory kill.
- The exec helper picked the first "Running" pod, which can be terminating. A fault could land on a pod that was about to disappear. It now targets ready pods only, and refuses to report success unless the endpoint confirms it.
- A crash-looping pod stops serving `/metrics`, so the app-level detector saw "no data" and never flagged it. An unavailable deployment (ready replicas below desired) is now treated as an anomaly in its own right, independent of metrics.
- `rollback_deployment` copied the previous template with `.to_dict()`, which produces snake_case keys the API server silently ignores. The rollback ran but changed nothing. It now serializes through the client's own serializer.
- A revision-change window of 20 seconds was too short: by the time `bad_config` was confirmed, the window had closed and diagnosis flipped to a cascading symptom on a caller. The window is now 5 minutes.
- A pod restarting briefly uses CPU during startup. `cpu_spike` was checked before `pod_crash`, so a single crash could be misread as sustained load. Restart evidence is now checked first.
- An `unknown` diagnosis with no debounce re-fired every tick for the same lingering condition. A 60-second grace period now applies after an alert-only closure.
