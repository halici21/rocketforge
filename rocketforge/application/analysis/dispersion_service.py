"""Flight Dispersion presentation (AER-6c): rows, histogram, scatter, convergence.

Every number here was computed by ``engineering.vehicle.dispersion``; this
module turns it into display units and plot points. No physics, no
statistics beyond binning for the histogram and the running mean the
convergence chart draws (both arithmetic on the stored values).
"""

from __future__ import annotations

import math

from rocketforge.engineering.vehicle.dispersion import (
    COARSE_QUANTILE_RUNS,
    ELLIPSE_95,
    Dispersion,
    DispersionRun,
    DispersionSummary,
    binomial_error,
    ellipse,
)

__all__ = [
    "ILLUSTRATIVE",
    "QUANTITY_DISPLAY",
    "assumptions",
    "convergence",
    "equations",
    "fraction_rows",
    "histogram",
    "paths",
    "scatter",
    "spread_rows",
]

#: H1: the illustrative set, in display units. Not sourced; the page says so.
ILLUSTRATIVE = {"thrust_pct": 2.0, "drag_pct": 5.0, "dry_mass_pct": 1.0, "dry_cg_mm": 5.0,
                "elevation_deg": 0.5, "azimuth_deg": 1.0, "wind_speed": 1.0,
                "wind_direction_deg": 15.0}

#: key -> (label, unit, factor from SI, digits)
QUANTITY_DISPLAY = {
    "apogee": ("Apogee above the site", "m", 1.0, 5),
    "apogee_downrange": ("Downrange at apogee", "m", 1.0, 4),
    "apogee_crossrange": ("Crossrange at apogee", "m", 1.0, 4),
    "apogee_time": ("Time to apogee", "s", 1.0, 4),
    "max_q": ("Maximum dynamic pressure", "kPa", 1e-3, 4),
    "max_mach": ("Maximum Mach", "", 1.0, 4),
    "rail_exit_speed": ("Rail exit speed", "m/s", 1.0, 4),
    "min_margin": ("Least static margin", "cal", 1.0, 3),
    "max_alpha": ("Largest |α| in flight", "°", 180.0 / math.pi, 3),
}


def _fmt(value, digits: int) -> str:
    if value is None:
        return "—"
    return f"{0.0 if abs(value) < 1e-9 else value:.{digits}g}"


def spread_rows(summary: DispersionSummary | None) -> list[dict]:
    if summary is None:
        return []
    rows = []
    for s in summary.spreads:
        label, unit, k, digits = QUANTITY_DISPLAY[s.key]
        rows.append({
            "key": s.key, "label": label, "unit": unit,
            "nominal": _fmt(None if s.nominal is None else k * s.nominal, digits),
            "mean": _fmt(k * s.mean, digits),
            "deviation": _fmt(k * s.deviation, 3),
            "standardError": _fmt(k * s.standard_error, 2),
            "p05": _fmt(k * s.p05, digits), "p50": _fmt(k * s.p50, digits),
            "p95": _fmt(k * s.p95, digits),
            "minimum": _fmt(k * s.minimum, digits), "maximum": _fmt(k * s.maximum, digits)})
    return rows


def fraction_rows(summary: DispersionSummary | None, d: Dispersion) -> list[dict]:
    if summary is None:
        return []
    n = summary.runs

    def share(count: int, of: int, key: str, label: str, note: str = "") -> dict:
        p = count / of if of else 0.0
        return {"key": key, "label": label, "rowValue": f"{count} of {of}",
                "unit": f"{100 * p:.3g} % ± {100 * binomial_error(p, of):.2g}" if of else "",
                "note": note}

    rows = [
        share(summary.reached, n, "reached", "Reached apogee"),
        share(summary.stopped, n, "stopped", "Stopped at the aerodynamic domain edge",
              "their apogee is not in the statistics"),
        share(summary.refused, n, "refused", "Refused by the flight model"),
        share(summary.clipped, n, "clipped", "Elevation drawn above 90°, clipped",
              "H2"),
    ]
    if summary.low_margin is not None:
        k = round(summary.low_margin * summary.margin_runs)
        rows.append(share(k, summary.margin_runs, "low_margin", "Least margin below 1 calibre",
                          "a stopped run counts up to its stop" if summary.stopped else ""))
    if summary.low_rail_speed is not None and d.min_rail_speed is not None:
        k = round(summary.low_rail_speed * summary.rail_runs)
        rows.append(share(k, summary.rail_runs, "low_rail",
                          f"Rail exit speed below {d.min_rail_speed:g} m/s"))
    return rows


def histogram(runs: list[DispersionRun], summary: DispersionSummary | None) -> dict:
    """The apogee histogram as a step outline, with the nominal and quantile guides."""
    values = [r.flight.apogee for r in runs if r.reached_apogee]
    if len(values) < 2 or summary is None:
        return {"series": [], "guides": [], "bins": 0}
    lo, hi = min(values), max(values)
    bins = max(5, min(30, math.ceil(math.sqrt(len(values)))))
    if hi - lo < 1e-9:
        lo, hi = lo - 0.5, hi + 0.5
    width = (hi - lo) / bins
    counts = [0] * bins
    for v in values:
        counts[min(bins - 1, int((v - lo) / width))] += 1
    outline = [{"x": lo, "y": 0}]
    for i, c in enumerate(counts):
        outline += [{"x": lo + i * width, "y": c}, {"x": lo + (i + 1) * width, "y": c}]
    outline.append({"x": hi, "y": 0})
    s = summary.spread("apogee")
    # Two lines closer than 8 % of the span share one label, so they do not overprint.
    near = s.nominal is not None and abs(s.nominal - s.p50) < 0.08 * (hi - lo)
    guides = [{"value": s.p05, "axis": "x", "label": "5 %"},
              {"value": s.p50, "axis": "x", "label": "" if near else "50 %"},
              {"value": s.p95, "axis": "x", "label": "95 %"}]
    if s.nominal is not None:
        guides.append({"value": s.nominal, "axis": "x",
                       "label": "nominal · 50 % beside" if near else "nominal"})
    return {"series": [{"points": outline, "label": "runs per bin", "dashed": False}],
            "guides": guides, "bins": bins, "width": width}


def scatter(runs: list[DispersionRun], summary: DispersionSummary | None,
            six_dof: bool) -> dict:
    """Apogee positions: crossrange against downrange (6-DOF) or apogee against downrange."""
    done = [r.flight for r in runs if r.reached_apogee]
    if not done or summary is None:
        return {"points": [], "series": [], "markers": []}
    if six_dof:
        points = [{"x": f.apogee_downrange, "y": f.apogee_crossrange} for f in done]
    else:
        points = [{"x": f.apogee_downrange, "y": f.apogee} for f in done]
    series = []
    if six_dof and summary.covariance is not None and len(done) > 2:
        mx = summary.spread("apogee_downrange").mean
        my = summary.spread("apogee_crossrange").mean
        _, outline = ellipse(summary.covariance, ELLIPSE_95)
        series.append({"points": [{"x": mx + u, "y": my + v} for u, v in outline],
                       "label": "95 % ellipse", "dashed": True})
    markers = []
    nd = summary.spread("apogee_downrange")
    other = summary.spread("apogee_crossrange" if six_dof else "apogee")
    if nd is not None and other is not None and nd.nominal is not None and other.nominal is not None:
        markers.append({"x": nd.nominal, "y": other.nominal, "label": "nominal"})
    return {"points": points, "series": series, "markers": markers}


def paths(runs: list[DispersionRun], six_dof: bool, limit: int = 60) -> list[dict]:
    """Up to ``limit`` run paths: altitude against downrange, or the ground track."""
    out = []
    for r in runs[:limit]:
        if not r.path:
            continue
        if six_dof:
            pts = [{"x": x, "y": y} for x, y, _ in r.path]
        else:
            pts = [{"x": x, "y": z} for x, _, z in r.path]
        out.append({"points": pts, "label": "", "dashed": False})
    return out


def convergence(runs: list[DispersionRun]) -> list[dict]:
    """The running mean of the apogee with +-2 standard errors, against the run count."""
    values, mean, upper, lower = [], [], [], []
    total = total2 = 0.0
    for r in runs:
        if not r.reached_apogee:
            continue
        v = r.flight.apogee
        values.append(v)
        total += v
        total2 += v * v
        n = len(values)
        m = total / n
        mean.append({"x": n, "y": m})
        if n > 1:
            var = max(0.0, (total2 - n * m * m) / (n - 1))
            se = math.sqrt(var / n)
            upper.append({"x": n, "y": m + 2 * se})
            lower.append({"x": n, "y": m - 2 * se})
    if not mean:
        return []
    return [{"points": mean, "label": "running mean", "dashed": False},
            {"points": upper, "label": "± 2 standard errors", "dashed": True},
            {"points": lower, "label": "", "dashed": True}]


def equations(summary: DispersionSummary | None) -> list[dict]:
    n = 0 if summary is None else summary.reached
    s = None if summary is None else summary.spread("apogee")
    out = [
        {"title": "A run's inputs",
         "equation": "k_T = 1 + σ_T z₁,  k_D = 1 + σ_D z₂,  k_m = 1 + σ_m z₃,  "
                     "Δx_cg = σ_cg z₄,  e = e₀ + σ_e z₅,  ψ = ψ₀ + σ_ψ z₆,  U = U₀ + σ_U z₇, ...",
         "source": "AER-6c H1/H3: independent standard normal z from SplitMix64 + Box–Muller, "
                   "drawn in a fixed order",
         "substituted": f"{summary.runs if summary else 0} runs flown"},
        {"title": "Mean and deviation",
         "equation": "h̄ = Σ hᵢ / n,   s = √( Σ (hᵢ − h̄)² / (n − 1) )",
         "source": "sample statistics over the runs that reached apogee",
         "substituted": (f"n = {n}, h̄ = {s.mean:.5g} m, s = {s.deviation:.4g} m"
                         if s else "not run")},
        {"title": "How well n runs pin the mean",
         "equation": "SE = s / √n",
         "source": "standard error of the mean; the convergence chart shows h̄ ± 2 SE",
         "substituted": f"SE = {s.standard_error:.3g} m" if s else "not run"},
        {"title": "Quantiles",
         "equation": "Q(p) = x₍ⱼ₎ + (h − j)(x₍ⱼ₊₁₎ − x₍ⱼ₎),  h = (n − 1) p,  j = ⌊h⌋",
         "source": "linear interpolation between order statistics (inclusive, type 7)",
         "substituted": (f"5 % {s.p05:.5g} m · 50 % {s.p50:.5g} m · 95 % {s.p95:.5g} m"
                         + (f" (coarse below {COARSE_QUANTILE_RUNS} runs)" if summary.coarse
                            else "")) if s else "not run"},
        {"title": "95 % ellipse of the apogee position (6-DOF)",
         "equation": "semi-axes k √λ₁, k √λ₂ of the 2×2 covariance, k = √(−2 ln 0.05) = 2.448",
         "source": "a bivariate normal's squared Mahalanobis distance is χ² with 2 degrees "
                   "of freedom",
         "substituted": ("covariance not available" if summary is None or summary.covariance is None
                         else "σ_x² {0:.4g}, σ_xy {1:.4g}, σ_y² {2:.4g} m²".format(
                             *summary.covariance))},
        {"title": "A fraction and its uncertainty",
         "equation": "p̂ = k / n,   SE = √( p̂ (1 − p̂) / n )",
         "source": "binomial standard error",
         "substituted": f"n = {n}"},
    ]
    return out


def assumptions() -> list[dict]:
    return [
        {"text": "Every varied input is normal and independent of the others.",
         "consequence": "A heavier vehicle with an aft CG, or a hot motor on a hot day, is not "
                        "drawn more often than chance; correlated tolerances need stated "
                        "joint data."},
        {"text": "The illustrative deviations are not sourced.",
         "consequence": "They show the method; a motor's certification spread or a build "
                        "tolerance stated by the user replaces them."},
        {"text": "The thrust scale multiplies the whole curve; burn time and propellant mass "
                 "stay nominal.",
         "consequence": "A motor whose burn time varies, or whose impulse varies with "
                        "temperature, is represented only by its impulse spread."},
        {"text": "The dry mass scale keeps the dry CG; the CG shift moves it.",
         "consequence": "Both act on the whole dry vehicle, not on one part."},
        {"text": "Each run is the Flight Simulation model with its decisions (AER-6a, AER-6b).",
         "consequence": "A run that leaves the aerodynamic domain stops and is counted, not "
                        "extrapolated."},
        {"text": "Statistics use only the runs that reached apogee.",
         "consequence": "If many runs stop or are refused, the spread describes the survivors; "
                        "the fractions say how many."},
    ]
