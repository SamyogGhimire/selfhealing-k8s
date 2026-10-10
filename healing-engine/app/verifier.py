import asyncio
import time

import httpx

from . import config, features, metrics

ACTION_COST = {
    "no_op": 0.0,
    "restart_pod": 0.05,
    "enable_circuit_breaker": 0.03,
    "rollback_deployment": 0.05,
    "scale_out": 0.10,
}


async def verify(
    evidence_service: str,
    action_end: float,
    timeout_s: int = config.VERIFICATION_WINDOW_S,
    poll_interval_s: int = config.VERIFICATION_POLL_INTERVAL_S,
) -> dict:
    """Judge recovery only from metrics that are entirely post-action.

    Rate windows are RATE_WINDOW_S wide, so readings taken earlier still contain
    pre-action samples and must not count as recovery."""
    start = action_end
    healthy_streak = 0
    async with httpx.AsyncClient() as client:
        while time.time() - start < timeout_s:
            snap = await metrics.snapshot(evidence_service, client)
            settled = time.time() - action_end >= metrics.RATE_WINDOW_S
            if settled and snap["has_data"] and not features.is_anomalous(snap):
                healthy_streak += 1
                if healthy_streak >= config.VERIFICATION_STABLE_POLLS:
                    return {
                        "success": True,
                        "time_to_recover_s": round(time.time() - start, 1),
                        "final_snapshot": snap,
                    }
            else:
                healthy_streak = 0
            await asyncio.sleep(poll_interval_s)
        snap = await metrics.snapshot(evidence_service, client)
        return {
            "success": False,
            "time_to_recover_s": round(time.time() - start, 1),
            "final_snapshot": snap,
        }


def compute_reward(action: str, success: bool, time_to_recover_s: float, window_s: int) -> float:
    cost = ACTION_COST.get(action, 0.05)
    time_frac = min(time_to_recover_s / window_s, 1.0)
    if success:
        return round(max(0.1, 1.0 - 0.5 * time_frac) - cost, 3)
    return round(-0.3 - cost, 3)
