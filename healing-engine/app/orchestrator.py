import asyncio
import datetime as dt
import time

from . import actions, config, diagnosis, features, k8s_client, metrics, ml_detector, simulate, storage, verifier
from .policies import static_rules
from .policies.bandit import UCB1Bandit
from .log import log
from . import notifier, summarizer
from .safety import SafetyGate
from .storage import Incident


class Orchestrator:
    def __init__(self):
        self.policy = "bandit"
        self.open_incidents: dict[str, int] = {}
        self.last_revision: dict[str, str] = {}
        self.revision_bump_ticks: dict[str, int] = {}
        self.bandit = UCB1Bandit()
        self.safety = SafetyGate()
        self.detector = ml_detector.MLDetector()
        self.anomaly_streak: dict = {}
        self.busy: set[str] = set()
        self.grace_until: dict[str, float] = {}
        self._running = False

    def rebuild_bandit_from_history(self):
        session = storage.get_session()
        try:
            history = session.query(Incident).filter(Incident.diagnosis.isnot(None)).all()
            self.bandit.rebuild_from_history(history)
        finally:
            session.close()

    def _collect_dep_statuses(self) -> dict:
        out = {}
        for svc in config.SERVICES:
            try:
                out[svc] = k8s_client.get_deployment_status(svc)
            except Exception:
                out[svc] = {"replicas": 0, "ready_replicas": 0, "revision": "unknown"}
        return out

    def _update_revision_bumps(self, dep_statuses: dict):
        for svc, st in dep_statuses.items():
            rev = st.get("revision")
            if svc not in self.last_revision:
                self.last_revision[svc] = rev
                continue
            if rev != self.last_revision[svc]:
                self.revision_bump_ticks[svc] = config.REVISION_BUMP_TICKS
                self.last_revision[svc] = rev

    def _revision_bumped_view(self) -> dict:
        view = {svc: ticks > 0 for svc, ticks in self.revision_bump_ticks.items()}
        for svc in list(self.revision_bump_ticks):
            if self.revision_bump_ticks[svc] > 0:
                self.revision_bump_ticks[svc] -= 1
        return view

    async def inject_fault(self, fault_type: str, target: str) -> int:
        self.busy.add(target)
        try:
            await asyncio.to_thread(simulate.inject, fault_type, target)
            session = storage.get_session()
            try:
                inc = Incident(policy=self.policy, fault_injected=fault_type, target=target)
                session.add(inc)
                session.commit()
                incident_id = inc.id
            finally:
                session.close()
            self.open_incidents[target] = incident_id
        finally:
            self.busy.discard(target)
        return incident_id

    def _close_if_current(self, target: str, incident_id: int):
        if self.open_incidents.get(target) == incident_id:
            self.open_incidents.pop(target, None)

    async def clear_fault(self, target: str):
        self.busy.add(target)
        try:
            results = await asyncio.to_thread(simulate.clear, target)
            self.open_incidents.pop(target, None)
            self.grace_until[target] = time.time() + config.POST_CLEAR_GRACE_S
            return results
        finally:
            self.busy.discard(target)

    async def set_policy(self, policy: str):
        if policy not in ("off", "static", "bandit"):
            raise ValueError("policy must be off|static|bandit")
        self.policy = policy

    async def status(self) -> dict:
        all_snaps = await metrics.snapshot_all(config.SERVICES)
        dep_statuses = await asyncio.to_thread(self._collect_dep_statuses)
        out = []
        for svc in config.SERVICES:
            snap = all_snaps[svc]
            dep = dep_statuses[svc]
            if dep.get("ready_replicas", 0) == 0:
                state = "down"
            elif features.is_anomalous(snap):
                state = "degraded"
            else:
                state = "healthy"
            out.append(
                {
                    "name": svc,
                    "replicas": dep.get("replicas", 0),
                    "ready_replicas": dep.get("ready_replicas", 0),
                    "cpu_pct": snap["cpu_pct"],
                    "mem_mb": snap["mem_mb"],
                    "error_rate": snap["error_rate"],
                    "p95_latency_ms": snap["p95_latency_ms"],
                    "state": state,
                }
            )
        return {"services": out, "cluster_time": dt.datetime.utcnow().isoformat()}

    def incidents(self, limit: int = 50) -> list:
        session = storage.get_session()
        try:
            rows = (
                session.query(Incident)
                .order_by(Incident.created_at.desc())
                .limit(limit)
                .all()
            )
            return [
                {
                    "id": r.id,
                    "created_at": r.created_at.isoformat() if r.created_at else None,
                    "fault_injected": r.fault_injected,
                    "target": r.target,
                    "detected_at": r.detected_at.isoformat() if r.detected_at else None,
                    "diagnosis": r.diagnosis,
                    "diagnosis_confidence": r.diagnosis_confidence,
                    "strategy": (r.attempts or [{}])[-1].get("action") if r.attempts else None,
                    "attempts": r.attempts or [],
                    "resolved_at": r.resolved_at.isoformat() if r.resolved_at else None,
                    "mttr_s": r.mttr_s,
                    "success": r.success,
                    "summary": r.summary,
                    "summary_source": r.summary_source,
                }
                for r in rows
            ]
        finally:
            session.close()

    def stats(self) -> dict:
        per_fault_type = self.bandit.stats_snapshot()
        return {
            "bandit": {"per_fault_type": per_fault_type},
            "learning_curve": self.bandit.episode_log,
        }

    async def tick(self):
        all_snaps = self.detector.annotate(await metrics.snapshot_all(config.SERVICES))
        dep_statuses = await asyncio.to_thread(self._collect_dep_statuses)
        self._update_revision_bumps(dep_statuses)
        bumped = self._revision_bumped_view()

        diag = diagnosis.diagnose(all_snaps, dep_statuses, bumped)
        if diag is None:
            self.anomaly_streak = {}
            return

        signature = (diag["target"], diag["fault_type"])
        self.anomaly_streak = {signature: self.anomaly_streak.get(signature, 0) + 1}
        if self.anomaly_streak[signature] < config.CONFIRM_TICKS:
            return

        target = diag["target"]
        if target in self.busy or time.time() < self.grace_until.get(target, 0):
            return
        incident_id = self.open_incidents.get(target)
        session = storage.get_session()
        try:
            if incident_id is None:
                inc = Incident(policy=self.policy, fault_injected=None, target=target)
                session.add(inc)
                session.commit()
                incident_id = inc.id
                self.open_incidents[target] = incident_id

            inc = session.get(Incident, incident_id)
            if inc is None or inc.resolved_at is not None:
                return

            if inc.detected_at is None:
                inc.detected_at = dt.datetime.utcnow()
                inc.diagnosis = diag["fault_type"]
                inc.diagnosis_confidence = diag["confidence"]
                inc.evidence_service = diag["evidence_service"]
                session.commit()

            attempts = inc.attempts or []
            if len(attempts) >= config.MAX_RECOVERY_ATTEMPTS:
                inc.resolved_at = dt.datetime.utcnow()
                inc.success = False
                inc.mttr_s = (inc.resolved_at - inc.created_at).total_seconds()
                session.commit()
                self._close_if_current(target, incident_id)
                self._schedule_finish(incident_id)
                return

            fault_type = diag["fault_type"]
            evidence_service = diag["evidence_service"]

            if fault_type == "unknown":
                inc.resolved_at = dt.datetime.utcnow()
                inc.success = None
                inc.mttr_s = None
                session.commit()
                self._close_if_current(target, incident_id)
                self.grace_until[target] = time.time() + config.ALERT_ONLY_GRACE_S
                self._schedule_finish(incident_id)
                log("alert_only", incident_id=incident_id, target=target, reason="unknown_fault_class")
                return

            if self.policy == "off":
                action = "no_op"
            elif self.policy == "static":
                action = static_rules.select(fault_type)
            else:
                action = self.bandit.select(fault_type)
            if incident_id in self.safety.pending:
                action = self.safety.pending[incident_id]["action"]
        finally:
            session.close()

        gate = self.safety.check(incident_id, target, action)
        if gate == "awaiting_approval":
            if self.safety.request_approval(incident_id, target, action, fault_type):
                log("approval_requested", incident_id=incident_id, target=target, action=action)
            return
        if gate != "allowed":
            log("action_blocked", incident_id=incident_id, target=target, action=action, reason=gate)
            return
        if self.safety.dry_run:
            self._record_dry_run(incident_id, target, action, fault_type)
            return

        log("action_started", incident_id=incident_id, target=target, action=action, policy=self.policy)
        self.safety.note_executed(incident_id, target)
        exec_result = await asyncio.to_thread(actions.execute, action, target)
        action_end = time.time()
        verify_result = await verifier.verify(evidence_service, action_end)
        reward = verifier.compute_reward(
            action, verify_result["success"], verify_result["time_to_recover_s"], config.VERIFICATION_WINDOW_S
        )
        if self.policy == "bandit":
            self.bandit.update(fault_type, action, reward)
        log(
            "action_verified",
            incident_id=incident_id,
            target=target,
            action=action,
            success=verify_result["success"],
            time_to_recover_s=verify_result["time_to_recover_s"],
            reward=reward,
        )

        session = storage.get_session()
        try:
            inc = session.get(Incident, incident_id)
            attempts = list(inc.attempts or [])
            attempts.append(
                {
                    "action": action,
                    "outcome": "success" if verify_result["success"] else "failed",
                    "duration_s": exec_result.get("duration_s", 0),
                    "time_to_recover_s": verify_result["time_to_recover_s"],
                    "reward": reward,
                }
            )
            inc.attempts = attempts
            optimal = config.OPTIMAL_ACTION.get(fault_type)
            if action != optimal:
                inc.unnecessary_action = True

            if verify_result["success"]:
                inc.resolved_at = dt.datetime.utcnow()
                inc.success = True
                inc.mttr_s = (inc.resolved_at - inc.created_at).total_seconds()
                self._close_if_current(target, incident_id)
            session.commit()
        finally:
            session.close()
        if verify_result["success"]:
            self._schedule_finish(incident_id)

    def _schedule_finish(self, incident_id: int):
        try:
            asyncio.get_running_loop().create_task(self._finish_incident(incident_id))
        except RuntimeError:
            log("finish_skipped", incident_id=incident_id, reason="no_event_loop")

    async def _finish_incident(self, incident_id: int):
        session = storage.get_session()
        try:
            r = session.get(Incident, incident_id)
            inc = {
                "id": r.id,
                "target": r.target,
                "fault_injected": r.fault_injected,
                "diagnosis": r.diagnosis,
                "diagnosis_confidence": r.diagnosis_confidence,
                "attempts": r.attempts or [],
                "success": r.success,
                "mttr_s": r.mttr_s,
            }
        finally:
            session.close()
        text, source = await summarizer.summarize(inc)
        session = storage.get_session()
        try:
            r = session.get(Incident, incident_id)
            r.summary = text
            r.summary_source = source
            session.commit()
        finally:
            session.close()
        channel = await notifier.notify(f"Incident #{incident_id} ({inc['target']}): {text}")
        log("incident_closed", incident_id=incident_id, success=inc["success"], summary_source=source, channel=channel)

    def _record_dry_run(self, incident_id: int, target: str, action: str, fault_type: str):
        session = storage.get_session()
        try:
            inc = session.get(Incident, incident_id)
            inc.attempts = list(inc.attempts or []) + [
                {"action": action, "outcome": "dry_run", "duration_s": 0, "time_to_recover_s": None, "reward": None}
            ]
            session.commit()
        finally:
            session.close()
        self._close_if_current(target, incident_id)
        self._schedule_finish(incident_id)
        log("dry_run_proposal", incident_id=incident_id, target=target, action=action, fault_type=fault_type)

    def approvals(self) -> list:
        return list(self.safety.pending.values())

    def approve(self, incident_id: int) -> bool:
        ok = self.safety.approve(incident_id)
        log("approval_granted" if ok else "approval_unknown", incident_id=incident_id)
        return ok

    def reject(self, incident_id: int) -> bool:
        ok = self.safety.reject(incident_id)
        if ok:
            session = storage.get_session()
            try:
                inc = session.get(Incident, incident_id)
                inc.resolved_at = dt.datetime.utcnow()
                inc.success = False
                inc.mttr_s = (inc.resolved_at - inc.created_at).total_seconds()
                session.commit()
                target = inc.target
            finally:
                session.close()
            self._close_if_current(target, incident_id)
            self._schedule_finish(incident_id)
        log("approval_rejected" if ok else "approval_unknown", incident_id=incident_id)
        return ok

    async def run_forever(self):
        self._running = True
        while self._running:
            try:
                await self.tick()
            except Exception as exc:
                log("tick_error", error=str(exc))
            await asyncio.sleep(config.DETECTION_POLL_INTERVAL_S)

    def stop(self):
        self._running = False
