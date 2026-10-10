import math

from .. import config


class UCB1Bandit:
    """One independent UCB1 bandit per diagnosed fault-type context.

    Not told the ground-truth optimal action anywhere in this file -- it has
    to discover config.OPTIMAL_ACTION's mapping purely from recovery outcomes.
    """

    def __init__(self, actions=None, c: float = 1.4):
        self.actions = actions or config.ACTIONS
        self.c = c
        self.stats = {}  # {context: {action: {"n": int, "reward_sum": float}}}
        self.episode_log = []  # [{episode, fault_type, reward, rolling_avg_reward}]

    def _ctx(self, context: str) -> dict:
        return self.stats.setdefault(
            context, {a: {"n": 0, "reward_sum": 0.0} for a in self.actions}
        )

    def select(self, context: str) -> str:
        ctx_stats = self._ctx(context)
        untried = [a for a, s in ctx_stats.items() if s["n"] == 0]
        if untried:
            return untried[0]
        total = sum(s["n"] for s in ctx_stats.values())
        best_a, best_score = None, float("-inf")
        for a, s in ctx_stats.items():
            mean = s["reward_sum"] / s["n"]
            bonus = self.c * math.sqrt(math.log(total + 1) / s["n"])
            score = mean + bonus
            if score > best_score:
                best_score, best_a = score, a
        return best_a

    def update(self, context: str, action: str, reward: float):
        s = self._ctx(context)[action]
        s["n"] += 1
        s["reward_sum"] += reward
        count = sum(1 for e in self.episode_log if e["fault_type"] == context)
        prior = [e["reward"] for e in self.episode_log if e["fault_type"] == context][-9:]
        rolling = sum(prior + [reward]) / (len(prior) + 1)
        self.episode_log.append(
            {
                "episode": count + 1,
                "fault_type": context,
                "action": action,
                "reward": reward,
                "rolling_avg_reward": round(rolling, 3),
            }
        )

    def rebuild_from_history(self, incidents):
        for inc in incidents:
            if not inc.diagnosis or not inc.attempts:
                continue
            for att in inc.attempts:
                a, r = att.get("action"), att.get("reward")
                if a is None or r is None or a not in self.actions:
                    continue
                self.update(inc.diagnosis, a, r)

    def stats_snapshot(self) -> dict:
        out = {}
        for ctx, ctx_stats in self.stats.items():
            out[ctx] = {
                "actions": {
                    a: {
                        "pulls": s["n"],
                        "avg_reward": round(s["reward_sum"] / s["n"], 3) if s["n"] else 0.0,
                    }
                    for a, s in ctx_stats.items()
                }
            }
        return out
