# Troubleshooting

Each entry gives the cause first, then how to confirm it, then the fix.

## Pods stuck Pending or CrashLoopBackOff

**Cause.** Usually one of: the image is missing from minikube's Docker daemon (`ImagePullBackOff`
or `ErrImageNeverPull`), the `chaos-token` Secret does not exist (pods fail to start with
`secret "chaos-token" not found`), or a bad rollout is intentionally in progress (`bad_config`).

**Confirm.**
```bash
kubectl --context minikube -n selfheal-demo get pods
kubectl --context minikube -n selfheal-demo describe pod <name> | tail -20
minikube -p minikube image ls | grep selfheal
```

**Fix.** Missing image: `make setup` rebuilds the images. Missing secret: rerun `make setup`.
Intentional `bad_config`: clear the fault from the dashboard, or `POST /api/simulate/clear`.

## Prometheus is not scraping

**Cause.** The ServiceMonitors are not selected, or the port-forward has died (it does after
a cluster restart).

**Confirm.** Open http://127.0.0.1:9091/targets. Each `selfheal-demo` target should be `UP`.
If the page does not load, the port-forward is dead.

**Fix.** `./scripts/start.sh` restarts the port-forward. If targets are missing,
`kubectl -n selfheal-demo get servicemonitor` should list four; reapply `k8s/` if not.

## Grafana panels are empty

**Cause.** The time range is wrong, or Grafana's Prometheus datasource points at the wrong
service. The dashboard reads the default datasource.

**Confirm.** Set the range to "Last 15 minutes" and check the panel query returns data in
Explore. Then check the Prometheus URL under Connections > Data sources.

**Fix.** Reprovision with `make dashboard`. If the datasource is wrong, set it to the
kube-prometheus-stack Prometheus, not an external one.

## Ollama out of memory or very slow

**Cause.** The model needs about 2.5 GB of RAM. On an 8 GB laptop with the cluster running,
it can swap, and the summary then takes longer than the 25-second timeout.

**Confirm.** `ollama ps` shows the model loaded. A slow summary appears in the engine log
as `summary_fallback` with `reason=ReadTimeout`.

**Fix.** Nothing breaks: the template summary is used and recorded as `template`. To
improve it, raise `OLLAMA_TIMEOUT_S`, or stop other workloads, or pick a smaller model
such as `qwen2.5:1.5b` and set `OLLAMA_MODEL`.

## RBAC errors: `Forbidden`

**Cause.** The engine is using a kubeconfig whose token is expired (tokens last 24 hours) or
whose Role lacks a verb. Recent examples: `pods/exec` needs both `get` and `create`.

**Confirm.** The engine log shows `403` or `Forbidden`. Check directly:
```bash
KUBECONFIG=healing-engine/.kube/engine.kubeconfig kubectl auth can-i patch deployments -n selfheal-demo
```

**Fix.** Expired token: `make kubeconfig`. Missing verb: edit `k8s/20-engine-rbac.yaml`,
then `kubectl apply -f k8s/20-engine-rbac.yaml`.

## Chaos endpoints return 403

**Cause.** This is intended. The chaos endpoints require the pod's `CHAOS_TOKEN`. A direct
request without the header is refused.

**Confirm.** `kubectl -n selfheal-demo exec deploy/gateway -- python3 -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/chaos/state')"`
fails with 403. Adding the header succeeds.

**Fix.** Do not disable the check. Inject faults through the engine API, which sends the token from inside the pod.

## Fault will not clear, or a service stays degraded after a reset

**Cause.** A reset that reports `error` for one step, typically an exec step that failed.

**Confirm.** `POST /api/simulate/clear` returns `ok: false` with a `failed` map listing the step.

**Fix.** Read the step's error in the engine log, then rerun the clear. If the pod is
missing, `kubectl -n selfheal-demo rollout restart deploy/<service>`.

## Engine does not start, or the dashboard shows "backend unreachable"

**Cause.** The engine takes about 10 seconds to start (it rebuilds the bandit from history and
loads the model). The dashboard's first poll can also take a moment, because the status call
runs about 30 Prometheus queries.

**Confirm.** `curl http://127.0.0.1:8088/healthz` returns `{"status":"ok"}`. Check `.run/engine.log`.

**Fix.** Wait 15 seconds and reload. If the engine log shows a database error, check
`docker ps | grep selfheal-kb-postgres`.

## Incidents show "unattributed"

**Cause.** An anomaly appeared that no injected fault explains, typically during a rollout or a
pod restart. This is recorded honestly rather than hidden.

**Confirm.** The incident has no `fault_injected`. Check the time against your last action.

**Fix.** Not a fault. If it happens often, raise the thresholds in `app/config.py` or retrain the model.

## Structured logs

Every service writes JSON lines, so you can filter them:

```bash
grep '"event"' .run/engine.log | tail -20
grep '"event": "action_blocked"' .run/engine.log    # cooldown or rate limit
grep '"event": "approval_requested"' .run/engine.log
```
