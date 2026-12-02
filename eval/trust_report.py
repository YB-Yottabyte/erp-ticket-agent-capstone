"""Trust report: can you rely on the answers a system gives without a human?

Reads recorded evaluation results (no model calls) and reports, per system:
  * autonomy        - supported tickets answered without escalating
  * silent errors   - answers given without escalating that were wrong
  * error bound     - 95% upper bound on the silent-error rate (exact binomial,
                      so "0 errors" is reported with its statistical uncertainty)
  * escalation mix  - escalated supported tickets where the cause was already right
  * cost per resolved ticket - tokens, seconds, and lookups per fully resolved ticket

usage:
    python3 -B -m eval.trust_report
    python3 -B -m eval.trust_report --results path/to/results.jsonl[.gz]
"""

import argparse
import gzip
import json
from collections import defaultdict

DEFAULT = "reports/section3-with-fixed-baseline-2026-11-08/results.jsonl.gz"
NAMES = {"b0": "B0 keyword rules", "b1": "B1 ticket text only",
         "fixed": "B1-DB fixed lookups", "agent": "Adaptive agent"}


def upper_bound(errors, n, level=0.95):
    """Exact one-sided Clopper-Pearson upper bound for a binomial error rate."""
    if n == 0:
        return 1.0
    if errors == 0:
        return 1 - (1 - level) ** (1 / n)
    low, high = errors / n, 1.0
    target = 1 - level
    for _ in range(60):  # bisection on P(X <= errors | p) = 1 - level
        mid = (low + high) / 2
        p_le, term = 0.0, (1 - mid) ** n
        for k in range(errors + 1):
            p_le += term
            term *= (n - k) / (k + 1) * mid / (1 - mid) if mid < 1 else 0
        low, high = (mid, high) if p_le > target else (low, mid)
    return high


def load(path):
    opener = gzip.open if path.endswith(".gz") else open
    with opener(path, "rt") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--results", default=DEFAULT)
    args = parser.parse_args()
    systems = defaultdict(list)
    for row in load(args.results):
        systems[row["score"]["system"]].append(row["score"])

    print(f"Trust report for {args.results}\n")
    header = f"{'System':22} {'Autonomy':>11} {'Silent errors':>14} {'95% bound':>10} {'Escalated but right':>20}"
    print(header)
    print("-" * len(header))
    for system in [s for s in NAMES if s in systems] + [s for s in systems if s not in NAMES]:
        rows = systems[system]
        supported = [r for r in rows if r["supported"]]
        answered = [r for r in rows if not r["escalated"]]
        silent = [r for r in answered if not (r["code_ok"] and r["action_ok"])]
        autonomous = [r for r in supported if not r["escalated"]]
        cautious = [r for r in supported if r["escalated"] and r["code_ok"]]
        escalated = [r for r in supported if r["escalated"]]
        bound = upper_bound(len(silent), len(answered)) if answered else None
        print(
            f"{NAMES.get(system, system):22} {len(autonomous):>4}/{len(supported):<6}"
            f" {len(silent):>6}/{len(answered):<7}"
            f" {('%.1f%%' % (100 * bound)) if bound is not None else 'n/a':>10}"
            f" {len(cautious):>12}/{len(escalated):<7}"
        )

    print("\nCost per fully resolved supported ticket")
    for system in [s for s in ("fixed", "agent") if s in systems]:
        supported = [r for r in systems[system] if r["supported"]]
        resolved = sum(r["resolved"] for r in supported)
        if not resolved:
            continue
        tokens = sum(r.get("total_tokens") or 0 for r in supported) / resolved
        seconds = sum(r.get("latency_seconds") or 0 for r in supported) / resolved
        lookups = sum(r.get("tool_calls") or 0 for r in supported) / resolved
        print(f"  {NAMES[system]:22} {resolved}/{len(supported)} resolved | "
              f"{tokens:,.0f} tokens | {seconds:.1f}s | {lookups:.1f} lookups per resolved ticket")
    print(
        "\nAutonomy: supported tickets answered without a human. Silent errors: answers given"
        "\nwithout escalating that had the wrong cause or fix. 95% bound: with this many answers,"
        "\nthe true silent-error rate is below this value with 95% confidence."
    )


if __name__ == "__main__":
    main()
