import collections
import time

from . import config


class SafetyGate:
    """Operational guardrails between the policy's choice and the cluster.

    The policy proposes an action; the gate decides whether it may run now.
    Nothing here learns: it only limits how often and how risky actions are.
    """

    def __init__(self):
        self.dry_run = config.DRY_RUN
        self.auto_approve = config.AUTO_APPROVE
        self.cooldown_s = config.COOLDOWN_S
        self.max_actions_per_hour = config.MAX_ACTIONS_PER_HOUR
        self.last_action_at: dict[str, float] = {}
        self.action_times: collections.deque = collections.deque()
        self.pending: dict[int, dict] = {}

    def check(self, incident_id: int, target: str, action: str) -> str:
        if action == "no_op":
            return "allowed"
        if action in config.APPROVAL_REQUIRED and not self.auto_approve:
            if not self.pending.get(incident_id, {}).get("approved"):
                return "awaiting_approval"
        now = time.time()
        last = self.last_action_at.get(target)
        if last is not None and now - last < self.cooldown_s:
            return "cooldown"
        while self.action_times and now - self.action_times[0] > 3600:
            self.action_times.popleft()
        if len(self.action_times) >= self.max_actions_per_hour:
            return "rate_limited"
        return "allowed"

    def request_approval(self, incident_id: int, target: str, action: str, fault_type: str) -> bool:
        if incident_id in self.pending:
            return False
        self.pending[incident_id] = {
            "incident_id": incident_id,
            "target": target,
            "action": action,
            "fault_type": fault_type,
            "requested_at": time.time(),
            "approved": False,
        }
        return True

    def approve(self, incident_id: int) -> bool:
        if incident_id not in self.pending:
            return False
        self.pending[incident_id]["approved"] = True
        return True

    def reject(self, incident_id: int) -> bool:
        return self.pending.pop(incident_id, None) is not None

    def note_executed(self, incident_id: int, target: str):
        now = time.time()
        self.last_action_at[target] = now
        self.action_times.append(now)
        self.pending.pop(incident_id, None)

    def settings(self) -> dict:
        return {
            "dry_run": self.dry_run,
            "auto_approve": self.auto_approve,
            "cooldown_s": self.cooldown_s,
            "max_actions_per_hour": self.max_actions_per_hour,
            "approval_required": sorted(config.APPROVAL_REQUIRED),
        }

    def update(self, values: dict):
        for key in ("dry_run", "auto_approve"):
            if key in values:
                setattr(self, key, bool(values[key]))
        for key in ("cooldown_s", "max_actions_per_hour"):
            if key in values:
                setattr(self, key, type(getattr(self, key))(values[key]))
