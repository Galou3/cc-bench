"""Calibration of the ladder gap interval by simulation (stdlib only, seeded).

A world draws ``reps`` pass/fail trials per rung; its gap is the difference of
the two pass rates. The interval under test is ``ccbench.innovation._t_mean_ci``,
the one ``ccbench ladder`` prints. From the repo root:

    python experiments/003-ladder-interval-calibration/simulate.py

The output committed next to this file is ``output.txt``.
"""

from __future__ import annotations

import importlib
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

_t_mean_ci = importlib.import_module("ccbench.innovation")._t_mean_ci

SEED = 20261211
DRAWS = 20000
BOOT_DRAWS = 4000
BOOT_RESAMPLES = 1000


def gaps(rng, worlds, reps, p_low, p_high):
    return [(sum(rng.random() < p_low for _ in range(reps))
             - sum(rng.random() < p_high for _ in range(reps))) / reps for _ in range(worlds)]


def t_rates(rng, worlds, reps, p_low, p_high, draws=DRAWS):
    """Share of draws with an interval off 0, above 0, and with no interval at all."""
    off = above = none = 0
    for _ in range(draws):
        ci = _t_mean_ci(gaps(rng, worlds, reps, p_low, p_high))
        if ci is None:
            none += 1
            continue
        off += ci[0] > 0 or ci[1] < 0
        above += ci[0] > 0
    return off / draws, above / draws, none / draws


def bootstrap_false_positive(rng, worlds, reps, p):
    off = 0
    for _ in range(BOOT_DRAWS):
        d = gaps(rng, worlds, reps, p, p)
        means = sorted(sum(rng.choices(d, k=worlds)) / worlds for _ in range(BOOT_RESAMPLES))
        lo = means[int(0.025 * BOOT_RESAMPLES)]
        hi = means[int(0.975 * BOOT_RESAMPLES) - 1]
        off += lo > 0 or hi < 0
    return off / BOOT_DRAWS


def main():
    rng = random.Random(SEED)
    print(f"seed={SEED} draws={DRAWS} bootstrap: draws={BOOT_DRAWS} resamples={BOOT_RESAMPLES}")
    print("standard error of a share near 5%: "
          f"{(0.05 * 0.95 / DRAWS) ** 0.5:.4f} (t), {(0.05 * 0.95 / BOOT_DRAWS) ** 0.5:.4f} (bootstrap)")

    print("\n[1] t interval, null gap (both rungs at p): share of draws whose interval excludes 0")
    print("reps     p  worlds  false_pos  no_interval")
    for reps in (3, 6):
        for p in (0.2, 0.5, 0.9):
            for worlds in (3, 4, 5, 6, 8, 10, 20, 40):
                off, _, none = t_rates(rng, worlds, reps, p, p)
                print(f"{reps:4} {p:5.1f} {worlds:7} {off:10.4f} {none:12.4f}")

    print("\n[2] percentile bootstrap over worlds, null gap, reps=6, p=0.5")
    print("worlds  false_pos")
    for worlds in (3, 4, 5, 6, 8):
        print(f"{worlds:6} {bootstrap_false_positive(rng, worlds, 6, 0.5):10.4f}")

    print("\n[3] t interval, planted gap (refute 0.9, invent 0.2), reps=6: share with interval above 0")
    print("worlds      power  no_interval")
    for worlds in (3, 4, 5, 10):
        _, above, none = t_rates(rng, worlds, 6, 0.9, 0.2)
        print(f"{worlds:6} {above:10.4f} {none:12.4f}")


if __name__ == "__main__":
    main()
