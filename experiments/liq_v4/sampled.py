"""LIQ verification V4: the chosen grids and digits on cases nobody picked.

Random channels and nozzles with a fixed seed, the shipped grid against a grid four or more times finer.

    .venv-cea\\Scripts\\python.exe experiments/liq_v4/sampled.py channel|nozzle [--level N] [--count N]
"""

from __future__ import annotations

import argparse
import random
import time
from concurrent.futures import ProcessPoolExecutor

from grid_study import channel_run, last_digit, nozzle_run

FINE = {"channel": 128, "nozzle": 240}


def channels(count: int, seed: int = 41):
    rng = random.Random(seed)
    for n in range(count):
        propellant = rng.choice(("LH2", "LCH4", None))
        pc, rt = rng.uniform(25, 150), rng.uniform(0.04, 0.15)
        mdot = pc * 1e5 * 3.1416 * rt ** 2 / 1800.0
        share = {"LH2": 0.14, "LCH4": 0.22, None: 0.28}[propellant] * rng.uniform(0.8, 1.2)
        depth = rng.uniform(2.5, 5.0) * (1.6 if propellant == "LH2" else 1.0) * (rt / 0.1) ** 0.5
        yield (f"#{n} {propellant} {pc:.0f} bar rt {1e3 * rt:.0f} mm", propellant, pc, rt, mdot * share,
               {"LH2": rng.uniform(30, 60), "LCH4": rng.uniform(115, 200), None: 300.0}[propellant],
               pc * rng.uniform(1.8, 3.0), 2 * int(rt * rng.uniform(900, 1300)),
               (1.3 * depth, depth, 2.0 * depth), rng.choice(("from_nozzle", "from_injector", "pass_and_a_half")),
               rng.choice((8.0, 12.0, 20.0)))


def nozzles(count: int, seed: int = 42):
    rng = random.Random(seed)
    for n in range(count):
        gamma, rd = rng.uniform(1.12, 1.35), rng.uniform(0.3, 1.5)
        if n % 2:
            ratio, angle = rng.uniform(5, 60), rng.uniform(12, 20)
            yield f"#{n} cone {angle:.1f} A/At {ratio:.1f} g {gamma:.3f} Rd {rd:.2f}", "cone", ratio, gamma, rd, (angle,), None
        else:
            ratio = rng.uniform(8, 100)
            yield (f"#{n} bell A/At {ratio:.1f} g {gamma:.3f} Rd {rd:.2f}", "bell", ratio, gamma, rd,
                   (rng.uniform(26, 33), rng.uniform(7, 11)), rng.uniform(0.7, 0.9))


def timed(job):
    what, case, level = job
    start = time.perf_counter()
    try:
        out = (channel_run if what == "channel" else nozzle_run)((case, level))
    except ValueError as error:
        out = {"refused": str(error)}
    return out, time.perf_counter() - start


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("what", choices=("channel", "nozzle"))
    parser.add_argument("--level", type=int, nargs="+", required=True)
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args()
    from rocketforge.engine.concept import CHANNEL_ROWS, CONTOUR_ROWS, COOLING_ROWS

    units = {key: unit for key, _label, unit in (*CHANNEL_ROWS, *CONTOUR_ROWS, *COOLING_ROWS)}
    cases = list((channels if args.what == "channel" else nozzles)(args.count))
    levels = [FINE[args.what], *args.level]
    jobs = [(args.what, case, level) for level in levels for case in cases]
    with ProcessPoolExecutor(args.workers) as pool:
        out = list(pool.map(timed, jobs))
    runs = {level: out[i * len(cases):(i + 1) * len(cases)] for i, level in enumerate(levels)}
    fine = runs[levels[0]]
    print("refused:", [r["refused"][:60] for r, _t in fine if "refused" in r])
    for level in args.level:
        mismatch = sum(("refused" in a) != ("refused" in b) for (a, _), (b, _) in zip(runs[level], fine))
        seconds = sorted(t for _r, t in runs[level])
        print(f"\nlevel {level}: median {seconds[len(seconds) // 2]:.2f} s, longest {seconds[-1]:.2f} s, "
              f"other verdict than the fine grid in {mismatch} cases")
        pairs = [(c[0], a, b) for c, (a, _), (b, _) in zip(cases, runs[level], fine)
                 if "refused" not in a and "refused" not in b]
        print(f"  {len(pairs)} solved cases; key, worst relative, worst absolute (SI), worst in last digits, where")
        for key in pairs[0][2]:
            rows = [(abs(a[key] - b[key]), b[key], name) for name, a, b in pairs if a[key] is not None]
            if rows:
                worst = max(rows, key=lambda r: r[0] / last_digit(key, units[key], r[1]))
                print(f"  {key:28s} {max(e / abs(v) for e, v, _ in rows):9.1e} {max(e for e, _, _ in rows):11.4g} "
                      f"{worst[0] / last_digit(key, units[key], worst[1]):9.2f}  {worst[2]}")


if __name__ == "__main__":
    main()
