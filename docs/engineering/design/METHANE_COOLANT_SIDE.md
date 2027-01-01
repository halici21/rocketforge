# The coolant side for methane

Status: 2026-12-31, on a local branch; merge waits for the owner. Closes the open item on methane in
[V3_SOURCES.md](V3_SOURCES.md) §4 and §6.

## 1. Question

Hydrogen has NASA TN D-4332's heated-tube equation since 2026-12-27. Methane kept the film equation, because no
measurement was at hand. Which of the two is nearer to measured methane?

**Rule, written before the comparison.** Data: the runs of NASA CR-171051 whose heat balance closes within the report's own
8 %, at x/D ≥ 26. Methane gets TN D-4332's equation only if (a) its median ratio to the measurements is nearer 1 than the
film equation's, and (b) at least 80 % of the points lie within 25 % of it.

## 2. Measurements

[NASA CR-171051](https://ntrs.nasa.gov/citations/19840020949) (Rocketdyne, June 1984): an electrically heated tube of
0.0730 in, liquefied natural gas with 92.5 % methane, 25 runs. 19 runs pass the 8 % (p. 10), which gives 95 points: 196 to
334 bar, bulk 193 to 274 K, wall up to 640 K, wall-to-bulk ratio 1.2 to 2.5. The numbers were read from the page images.
Two redundancies of the print (Stanton number, temperature ratio) hold on all 133 rows.

| Equation over measurement, 95 points | Median | Within 25 % | Within 15 % | Highest |
| --- | --- | --- | --- | --- |
| Film equation (the program until now) | 1.27 | 45 % | 5 % | 1.60 |
| **TN D-4332** | **0.99** | **100 %** | 98 % | 1.16 |
| The report's own preliminary fit | 1.07 | 100 % | | |

At ratios of 1.9 to 2.6 the film equation's median is 1.38, and none of its points lies within 25 %. Near the inlet
(x/D < 26) TN D-4332 has a median of 1.09, with 95 % within 25 %. With CoolProp's pure methane instead of the printed
properties its median is 1.02. **Both parts of the rule are met.**

## 3. A second source, at lower pressure

[NASA CR-168277](https://ntrs.nasa.gov/citations/19840004157) (United Technologies, 1983) gives a correlation of 130 natural
gas points, 97 % of them within 30 % (Table XII), at 73 to 143 bar. Its points are not printed, so its correlation stands in
for them. It was evaluated at the test conditions of Table VIII, with walls up to 620 K.

| Equation over the report's correlation, median | Warm inlet (289 to 296 K) | Cold inlet (133 to 173 K) |
| --- | --- | --- |
| Film equation | 1.63 to 1.70 | 1.40 to 1.44 |
| TN D-4332 | 1.00 to 1.04 | 0.88 to 0.92 |

Single conditions run from 0.51 to 1.49 with TN D-4332. The extremes lie at the lowest Reynolds number and near the
pseudo-critical temperature.

## 4. What changed

- `coolant_equation("LCH4")` is the heated-tube equation. RP-1, oxygen and the others keep the film equation.
- `hydrogen_coefficient` is now `heated_tube_coefficient`, and `CoolantEquation.HYDROGEN` is `HEATED_TUBE`: the name says
  the experiment, not one fluid.
- `COOLANT_SIDE_UNTESTED` also appears for methane that enters below 289 K and below 130 bar. No measurement was found there,
  and other published forms give about half of this coefficient near the critical point (46 bar, 191 K).
- **A defect found on the way.** A wall hotter than the fluid model (625 K for methane) was called boiling, even above the
  critical pressure, where nothing boils. Such a wall is now judged by the hottest state on the way that the model has.
- `tests/engineering/test_methane_tubes.py` keeps the 95 points.

**Effect.** One chamber as an example (throat 120 mm, 90 channels, copper alloy wall of 0.8 mm, methane at 120 K):

| Chamber, coolant inlet | Highest wall: film | TN D-4332 | Heat: film | TN D-4332 |
| --- | --- | --- | --- | --- |
| 100 bar, 200 bar | 987 K | 1464 K | 13.9 MW | 10.8 MW |
| 50 bar, 130 bar | 896 K | 1348 K | 8.2 MW | 6.5 MW |

The old numbers were on the unsafe side: they showed the wall several hundred kelvin too cold.

## 5. Limits

- The largest measured wall-to-bulk ratio is 2.5. The example above needs about 8. For hydrogen the equation was tested to
  27.6; for methane the range from 2.5 up is an extrapolation.
- Inlets below 133 K, and below 73 bar at any temperature, are outside both reports.
- The tubes were smooth, straight and round, heated all around. A channel is heated from one side and is curved at the throat.
- For RP-1, CR-168277 (Table XII) gives a coefficient above the film equation's. The film equation stays: it errs on the safe
  side there. This was read, not worked through.
