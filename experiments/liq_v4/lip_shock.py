"""LIQ verification V4: when is the wall pressure of a nozzle not resolved?

A weak shock from the throat corner can reach the wall near the lip. The lip pressure, and the lowest
pressure just ahead of the shock, then follow the shock's place on the grid, and a finer grid moves it.

First rule tried, written before its run: 60 cells against 30, flagged above 1 %. It missed 6 of the 17
cases that were wrong by more than 1 %, and was dropped. The rule here, 120 cells against 60 with a limit
of 0.5 %, was chosen on those 241 cases. This script tests it on cases drawn afterwards:
no unflagged pressure may be more than 1 % from 240 cells.
"""

from __future__ import annotations

import random
from concurrent.futures import ProcessPoolExecutor

from grid_study import nozzle_run

LIMIT, ALLOWED = 0.005, 0.01


def drawn(count: int = 100, seed: int = 43):
    rng = random.Random(seed)
    for n in range(count):
        angle, ratio = rng.uniform(11, 21), rng.uniform(4, 25)
        gamma, rd = rng.uniform(1.12, 1.32), rng.uniform(0.1, 1.2)
        yield f"#{n} cone {angle:.1f} A/At {ratio:.1f} g {gamma:.3f} Rd {rd:.2f}", "cone", ratio, gamma, rd, (angle,), None


def main() -> None:
    cases = list(drawn())
    with ProcessPoolExecutor(11) as pool:
        out = list(pool.map(nozzle_run, [(c, n) for n in (240, 120, 60) for c in cases]))
    n = len(cases)
    print(f"efficiency: largest difference {max(abs(out[i]['divergence_efficiency'] - out[i + n]['divergence_efficiency']) for i in range(n)):.1e}")
    for key in ("exit_wall_pressure", "lowest_wall_pressure"):
        rows = [(abs(out[i + n][key] / out[i][key] - 1.0), abs(out[i + 2 * n][key] / out[i + n][key] - 1.0), c[0])
                for i, c in enumerate(cases)]
        for error, guard, name in rows:
            if error > ALLOWED and guard <= LIMIT:
                print(f"  MISSED {name}: error {error:.2e}, guard {guard:.2e}")
        print(f"{key}: {n} cases, {sum(e > ALLOWED for e, _g, _n in rows)} over 1 %, "
              f"{sum(g > LIMIT for _e, g, _n in rows)} flagged, largest unflagged error "
              f"{max(e for e, g, _n in rows if g <= LIMIT):.1e}")


if __name__ == "__main__":
    main()
