"""Methane measured in heated tubes against the coolant-side equations of the cooling channel.

NASA CR-171051 (Rocketdyne, 1984), appendix, PDF pp. 24-48: an electrically heated tube of 0.0730 in,
liquefied natural gas with 92.5 % methane, 196 to 334 bar, bulk 193 to 274 K, wall up to 640 K. Every run
is here whose heat balance closes within the report's own 8 % (p. 10), and every station far from the inlet.
Numbers as printed. The rule for the choice was written before the comparison
(``docs/engineering/design/METHANE_COOLANT_SIDE.md``).
"""

from __future__ import annotations

import statistics

import pytest

from rocketforge.engineering.heat_transfer.channel import (
    CoolantState,
    colburn_coefficient,
    heated_tube_coefficient,
)

STATIONS = (26.2, 57.0, 68.8, 83.6, 93.7)               # x/D
#: run, heat balance error in %, then per station: Re/10^6, Pr, T_bulk/T_wall, Nu, 1000 St.
RUNS = (
    ("5-17-3B", 2.58, ".8311 .8540 .8733 .8883 .9002",
     "1.210 1.203 1.197 1.195 1.192",
     ".833 .838 .835 .838 .834",
     "1061 1114 1107 1142 1125",
     "1.055 1.084 1.059 1.076 1.048"),
    ("5-17-3C", 5.45, ".8464 .8724 .8944 .9117 .9256",
     "1.194 1.191 1.181 1.180 1.170",
     ".832 .837 .833 .837 .834",
     "1099 1162 1151 1193 1181",
     "1.087 1.118 1.090 1.109 1.090"),
    ("5-17-3D", 6.09, ".9145 .9764 1.031 1.075 1.111",
     "1.181 1.165 1.156 1.149 1.144",
     ".713 .724 .719 .722 .721",
     "1183 1287 1313 1372 1404",
     "1.095 1.132 1.102 1.111 1.105"),
    ("5-18-1A", 1.4, ".8918 .9332 .9678 .9953 1.018",
     "1.219 1.236 1.225 1.218 1.216",
     ".753 .763 .758 .762 .753",
     "1146 1233 1235 1280 1250",
     "1.055 1.069 1.042 1.056 1.010"),
    ("5-18-1B", 2.7, ".9416 1.026 1.103 1.166 1.217",
     "1.228 1.204 1.192 1.183 1.174",
     ".615 .611 .606 .609 .605",
     "1096 1145 1192 1255 1283",
     ".9479 .9273 .9075 .9103 .8978"),
    ("5-18-3B", 5.06, "1.381 1.484 1.578 1.657 1.724",
     "1.294 1.301 1.305 1.307 1.307",
     ".621 .655 .622 .616 .613",
     "1573 1837 1753 1792 1832",
     ".8795 .9512 .8511 .8276 .8134"),
    ("5-18-3C", 4.14, "1.433 1.566 1.688 1.795 1.887",
     "1.298 1.307 1.310 1.311 1.304",
     ".565 .600 .560 .548 .540",
     "1541 1812 1735 1771 1802",
     ".8287 .8857 .7841 .7528 .7319"),
    ("5-18-4A", 4.89, "1.530 1.641 1.743 1.830 1.903",
     "1.296 1.297 1.306 1.312 1.314",
     ".638 .679 .635 .633 .639",
     "1810 2172 1993 2064 2165",
     ".9125 1.021 .8754 .8602 .8654"),
    ("5-18-4B", 2.59, "1.611 1.762 1.902 2.027 2.133",
     "1.294 1.304 1.314 1.315 1.311",
     ".577 .624 .570 .563 .565",
     "1818 2217 2045 2112 2201",
     ".8719 .9648 .8185 .7924 .7871"),
    ("5-21-1B", 6.37, "1.737 1.908 2.070 2.214 2.336",
     "1.307 1.315 1.327 1.334 1.336",
     ".568 .611 .555 .544 .536",
     "1912 2298 2126 2190 2244",
     ".8424 .9159 .7741 .7419 .7189"),
    ("5-21-2A", 6.25, "1.852 1.856 1.964 2.054 2.130",
     "1.231 1.322 1.322 1.329 1.336",
     ".684 .719 .680 .681 .678",
     "2124 2553 2310 2414 2457",
     ".9314 1.040 .8900 .8840 .8633"),
    ("5-21-2B", 2.82, "1.740 1.894 2.037 2.162 2.268",
     "1.318 1.316 1.326 1.336 1.344",
     ".613 .657 .607 .604 .599",
     "2074 2508 2298 2396 2466",
     ".9040 1.006 .8508 .8298 .8090"),
    ("5-21-3A", 6.49, "1.802 1.954 2.095 2.217 2.320",
     "1.317 1.317 1.327 1.337 1.345",
     ".624 .667 .621 .618 .615",
     "2100 2537 2335 2428 2501",
     ".8850 .9859 .8401 .8192 .8013"),
    ("5-21-3B", 3.26, "1.783 1.990 2.189 2.371 2.531",
     "1.308 1.321 1.334 1.335 1.338",
     ".527 .568 .508 .490 .468",
     "1908 2300 2160 2209 2229",
     ".8184 .8748 .7398 .6976 .6579"),
    ("5-21-4B.1", 3.09, "1.826 2.064 2.294 2.509 2.703",
     "1.330 1.337 1.361 1.377 1.386",
     ".505 .544 .476 .452 .420",
     "1910 2286 2145 2195 2192",
     ".7864 .8280 .6871 .6352 .5849"),
    ("5-21-4B.2", 7.36, "1.868 2.112 2.348 2.568 2.765",
     "1.334 1.345 1.368 1.386 1.397",
     ".503 .541 .474 .451 .419",
     "1901 2274 2137 2189 2187",
     ".7631 .8007 .6651 .6152 .5663"),
    ("5-21-4C", 2.7, "1.874 2.178 2.484 2.770 3.012",
     "1.336 1.363 1.385 1.399 1.399",
     ".452 .464 .396 .391 .395",
     "1825 2105 2049 2222 2405",
     ".7290 .7093 .5957 .5736 .5706"),
    ("5-24-2A", 2.86, "2.227 2.618 3.012 3.352 3.640",
     "1.325 1.356 1.381 1.403 1.408",
     ".434 .437 .436 .456 .457",
     "2084 2389 2672 3056 3287",
     ".7062 .6728 .6425 .6497 .6412"),
    ("5-24-2B", 7.58, "2.236 2.679 3.117 3.490 3.800",
     "1.327 1.353 1.372 1.372 1.345",
     ".394 .417 .420 .439 .439",
     "2039 2461 2802 3213 3467",
     ".6872 .6790 .6549 .6709 .6782"),
)
POINTS = [(run, x, 1.0e6 * re, pr, 1.0 / ratio, nu, 1.0e-3 * st)
          for run, _balance, *columns in RUNS
          for x, re, pr, ratio, nu, st in zip(STATIONS, *([float(v) for v in c.split()] for c in columns),
                                              strict=True)]


def _unit_tube(prandtl: float) -> CoolantState:
    """k = mu = 1, so with D = 1 the mass flux is Re and the coefficient is Nu."""
    return CoolantState(density=1.0, enthalpy=0.0, cp=prandtl, viscosity=1.0, conductivity=1.0)


def test_the_numbers_were_copied_right():
    """The report prints St beside Nu, Re and Pr: St = Nu/(Re Pr), to the rounding of the print."""
    assert len(POINTS) == 95 and all(balance <= 8.0 for _run, balance, *_ in RUNS)
    for _run, _x, re, pr, _ratio, nu, stanton in POINTS:
        assert nu / (re * pr) == pytest.approx(stanton, rel=0.012)


def test_the_heated_tube_equation_holds_for_methane():
    ratios = [heated_tube_coefficient(_unit_tube(pr), re, 1.0, ratio, x) / nu
              for _run, x, re, pr, ratio, nu, _st in POINTS]
    assert statistics.median(ratios) == pytest.approx(1.0, abs=0.02)
    assert min(ratios) > 0.84 and max(ratios) < 1.17
    hot = [r for r, point in zip(ratios, POINTS, strict=True) if point[4] >= 1.9]
    assert len(hot) == 26 and statistics.median(hot) == pytest.approx(1.0, abs=0.03)


def test_without_the_wall_ratio_it_does_not():
    """Dittus-Boelter's bulk form: 1.3 times the measurements, and 1.5 on the hottest walls."""
    ratios = [(ratio, colburn_coefficient(_unit_tube(pr), re, 1.0) / nu)
              for _run, _x, re, pr, ratio, nu, _st in POINTS]
    assert statistics.median(r for _w, r in ratios) == pytest.approx(1.31, abs=0.02)
    assert statistics.median(r for w, r in ratios if w >= 1.9) == pytest.approx(1.48, abs=0.02)
