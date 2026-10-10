import time

from app import config
from app.policies import static_rules
from app.policies.bandit import UCB1Bandit
from app.safety import SafetyGate
from app.verifier import compute_reward


def test_bandit_tries_every_action_before_repeating():
    b = UCB1Bandit()
    seen = []
    for _ in range(len(config.ACTIONS)):
        a = b.select("cpu_spike")
        seen.append(a)
        b.update("cpu_spike", a, 0.0)
    assert sorted(seen) == sorted(config.ACTIONS)


def test_bandit_converges_on_the_rewarded_action():
    b = UCB1Bandit()
    for _ in range(60):
        a = b.select("dep_down")
        b.update("dep_down", a, 1.0 if a == "enable_circuit_breaker" else -0.3)
    picks = [b.select("dep_down") for _ in range(5)]
    assert picks.count("enable_circuit_breaker") >= 4


def test_static_rules_are_fixed_per_fault():
    assert static_rules.select("dep_down") == "scale_out"
    assert static_rules.select("unknown_fault") == "restart_pod"


def test_reward_penalises_failure_and_cost():
    assert compute_reward("scale_out", True, 5, 50) > compute_reward("scale_out", True, 40, 50)
    assert compute_reward("restart_pod", False, 50, 50) < 0
    assert compute_reward("no_op", True, 10, 50) > compute_reward("scale_out", True, 10, 50)


def test_safety_cooldown_blocks_second_action_on_same_target():
    gate = SafetyGate()
    gate.cooldown_s = 60
    assert gate.check(1, "orders", "restart_pod") == "allowed"
    gate.note_executed(1, "orders")
    assert gate.check(2, "orders", "restart_pod") == "cooldown"
    assert gate.check(3, "gateway", "restart_pod") == "allowed"


def test_safety_rate_limit_caps_actions_per_hour():
    gate = SafetyGate()
    gate.cooldown_s = 0
    gate.max_actions_per_hour = 2
    now = time.time()
    gate.action_times.extend([now, now])
    assert gate.check(1, "orders", "restart_pod") == "rate_limited"


def test_rollback_needs_approval_until_approved():
    gate = SafetyGate()
    gate.auto_approve = False
    assert gate.check(7, "payments", "rollback_deployment") == "awaiting_approval"
    gate.request_approval(7, "payments", "rollback_deployment", "bad_config")
    assert gate.check(7, "payments", "rollback_deployment") == "awaiting_approval"
    assert gate.approve(7)
    assert gate.check(7, "payments", "rollback_deployment") == "allowed"


def test_no_op_never_needs_approval_or_cooldown():
    gate = SafetyGate()
    gate.cooldown_s = 600
    gate.note_executed(1, "orders")
    assert gate.check(2, "orders", "no_op") == "allowed"
