#!/usr/bin/env python3
"""kofn — how many agreeing seats does a claim actually need?

Sixteen seats agreeing is an observation. This turns it into a statement with an error budget.

With k agreements out of n independent seats, the one-sided Clopper–Pearson lower bound on the true
agreement probability is the p solving  P(X >= k | p) = 1 - confidence. For the unanimous case
(k = n) that has a closed form:

        p_lower = (1 - confidence) ** (1 / n)

so the number of unanimous seats needed to claim p >= target with the given confidence is

        n = ln(1 - confidence) / ln(target)

    python3 kit/kofn.py --n 16                       # what 16/16 actually buys
    python3 kit/kofn.py --target 0.95 --confidence 0.95   # how many seats that claim needs
    python3 kit/kofn.py --table

The point is not to discourage small labs. It is to stop a small lab from reporting a claim its n cannot carry.
"""
import argparse
import math


def lower_bound(k: int, n: int, confidence: float = 0.95) -> float:
    """Exact one-sided Clopper–Pearson lower bound, by bisection on the binomial tail."""
    if k == 0:
        return 0.0
    alpha = 1.0 - confidence
    if k == n:
        return alpha ** (1.0 / n)

    def tail(p: float) -> float:  # P(X >= k)
        return sum(math.comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(k, n + 1))

    lo, hi = 0.0, 1.0
    for _ in range(200):
        mid = (lo + hi) / 2
        if tail(mid) > alpha:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def seats_needed(target: float, confidence: float = 0.95) -> int:
    """Unanimous seats required for a lower bound of `target` at `confidence`."""
    return math.ceil(math.log(1.0 - confidence) / math.log(target))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, help="seats that ran")
    ap.add_argument("--k", type=int, help="seats that agreed (default: all)")
    ap.add_argument("--confidence", type=float, default=0.95)
    ap.add_argument("--target", type=float, help="required lower bound, to compute seats needed")
    ap.add_argument("--table", action="store_true")
    a = ap.parse_args()

    if a.table or (not a.n and not a.target):
        print(f"{'seats':>6} {'all agree':>10} {'95% lower bound':>16}")
        for n in (4, 8, 16, 32, 59, 100):
            print(f"{n:>6} {n:>10} {lower_bound(n, n):>16.3f}")
        print()
        for target in (0.90, 0.95, 0.99):
            print(f"to claim p >= {target:.2f} at 95% confidence, unanimous seats needed: "
                  f"{seats_needed(target)}")
        return 0

    if a.target:
        n = seats_needed(a.target, a.confidence)
        print(f"target={a.target} confidence={a.confidence} -> {n} unanimous seats")
        return 0

    k = a.k if a.k is not None else a.n
    lb = lower_bound(k, a.n, a.confidence)
    print(f"{k}/{a.n} agree -> {a.confidence:.0%} lower bound on true agreement = {lb:.3f}")
    print("RESULT:", "CLAIM SUPPORTED" if lb >= 0.9 else "CLAIM NOT SUPPORTED by this n")
    return 0 if lb >= 0.9 else 1


if __name__ == "__main__":
    raise SystemExit(main())
