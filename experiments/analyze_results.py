"""Summarise experiments/results/trials.csv into tables and charts.

Usage: python experiments/analyze_results.py
Writes summary.csv and PNG charts to experiments/results/.
"""

import pathlib

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

RESULTS_DIR = pathlib.Path(__file__).parent / "results"
POLICY_ORDER = ["off", "static", "bandit"]
POLICY_LABEL = {"off": "K8s default (off)", "static": "Static rules", "bandit": "Adaptive UCB1"}
FAULT_ORDER = ["cpu_spike", "mem_leak", "dep_down", "bad_config", "pod_crash"]


def load() -> pd.DataFrame:
    df = pd.read_csv(RESULTS_DIR / "trials.csv")
    df["success"] = df["success"].fillna(False).astype(bool)
    df["timed_out"] = df["timed_out"].astype(bool)
    return df


def summarise(df: pd.DataFrame) -> pd.DataFrame:
    grouped = df.groupby(["policy", "fault"])
    summary = grouped.agg(
        trials=("incident_id", "count"),
        success_rate=("success", "mean"),
        mttr_mean_s=("mttr_s", "mean"),
        mttr_std_s=("mttr_s", "std"),
        detection_latency_mean_s=("detection_latency_s", "mean"),
        mean_attempts=("attempts", "mean"),
        first_action_optimal_rate=("chose_optimal_first", "mean"),
        unnecessary_actions_mean=("unnecessary_actions", "mean"),
    ).reset_index()
    summary["policy"] = pd.Categorical(summary["policy"], POLICY_ORDER, ordered=True)
    summary["fault"] = pd.Categorical(summary["fault"], FAULT_ORDER, ordered=True)
    return summary.sort_values(["fault", "policy"]).round(3)


def plot_mttr(df: pd.DataFrame):
    fig, ax = plt.subplots(figsize=(10, 5))
    width = 0.25
    x = range(len(FAULT_ORDER))
    for i, policy in enumerate(POLICY_ORDER):
        means, errs = [], []
        for fault in FAULT_ORDER:
            vals = df[(df.policy == policy) & (df.fault == fault) & df.success]["mttr_s"]
            means.append(vals.mean() if len(vals) else 0)
            errs.append(vals.std() if len(vals) > 1 else 0)
        pos = [xi + (i - 1) * width for xi in x]
        ax.bar(pos, means, width, yerr=errs, capsize=3, label=POLICY_LABEL[policy])
    ax.set_xticks(list(x))
    ax.set_xticklabels(FAULT_ORDER)
    ax.set_ylabel("MTTR (s), successful recoveries only")
    ax.set_title("Mean time to recovery by policy and fault class")
    ax.legend()
    fig.tight_layout()
    fig.savefig(RESULTS_DIR / "mttr_by_policy.png", dpi=130)
    plt.close(fig)


def plot_success(df: pd.DataFrame):
    fig, ax = plt.subplots(figsize=(10, 5))
    width = 0.25
    x = range(len(FAULT_ORDER))
    for i, policy in enumerate(POLICY_ORDER):
        rates = []
        for fault in FAULT_ORDER:
            sub = df[(df.policy == policy) & (df.fault == fault)]
            rates.append(sub["success"].mean() if len(sub) else 0)
        pos = [xi + (i - 1) * width for xi in x]
        ax.bar(pos, rates, width, label=POLICY_LABEL[policy])
    ax.set_xticks(list(x))
    ax.set_xticklabels(FAULT_ORDER)
    ax.set_ylim(0, 1.05)
    ax.set_ylabel("Recovery success rate")
    ax.set_title("Recovery success rate by policy and fault class")
    ax.legend()
    fig.tight_layout()
    fig.savefig(RESULTS_DIR / "success_by_policy.png", dpi=130)
    plt.close(fig)


def plot_learning(df: pd.DataFrame):
    bandit = df[df.policy == "bandit"].sort_values("incident_id").copy()
    if bandit.empty:
        return
    fig, ax = plt.subplots(figsize=(10, 5))
    for fault in FAULT_ORDER:
        sub = bandit[bandit.fault == fault].copy()
        if sub.empty:
            continue
        sub["optimal_hit"] = sub["chose_optimal_first"].astype(float)
        sub["rolling_optimal_rate"] = sub["optimal_hit"].expanding().mean()
        ax.plot(range(1, len(sub) + 1), sub["rolling_optimal_rate"], marker="o", label=fault)
    ax.set_xlabel("Trial number (per fault class)")
    ax.set_ylabel("Cumulative rate of choosing the optimal first action")
    ax.set_ylim(0, 1.05)
    ax.set_title("Adaptive policy learning curve")
    ax.legend()
    fig.tight_layout()
    fig.savefig(RESULTS_DIR / "bandit_learning_curve.png", dpi=130)
    plt.close(fig)


def main():
    df = load()
    summary = summarise(df)
    summary.to_csv(RESULTS_DIR / "summary.csv", index=False)
    print(summary.to_string(index=False))
    plot_mttr(df)
    plot_success(df)
    plot_learning(df)
    print(f"charts written to {RESULTS_DIR}")


if __name__ == "__main__":
    main()
