# VAL-2 — LIQ-9's heat flux beside NASA's measurements: compared, never judged

Status: IMPLEMENTED (2026-12-16). The owner approved the roadmap on 2026-12-16. §1-§6 were written before the code and before
any flux of this comparison was computed; the passages marked *added* came after the first run. §7 is that run.

LIQ-9 takes its gas-side heat flux from Bartz's closed form with the constant 0.026. VAL-1 set the total heat of one
engine beside another model. This phase sets the local flux beside thermocouples, at five places along a hydrogen-oxygen
chamber and at six places around it.

What this does not do: it passes or fails nothing, pins no computed value in a test, tunes no coefficient, and changes
no model or page.

## 1. The sources

Both were read as page images on 2026-12-16; the scans have no text layer.

| | Report | Read |
|---|---|---|
| [65] | R. L. Schacht, R. J. Quentmeyer and W. L. Jones, *Experimental Investigation of Hot-Gas Side Heat-Transfer Rates for a Hydrogen-Oxygen Rocket*, NASA TN D-2832, June 1965, [NTRS 19650016811](https://ntrs.nasa.gov/citations/19650016811) | pp. 1-20; PDF page = printed + 4 |
| [71] | R. L. Schacht and R. J. Quentmeyer, *Axial and Circumferential Variations of Hot-Gas-Side Heat-Transfer Rates in a Hydrogen-Oxygen Rocket*, NASA TN D-6396, July 1971, [NTRS 19710021262](https://ntrs.nasa.gov/citations/19710021262) | pp. 1-28; PDF page = printed + 2 |

**The chamber** is the same in both: copper, uncooled, throat 5.00 in, chamber 10.77 in, contraction and expansion
ratio 4.64, 30° and 15° cones, a wall radius of 2.5 in at the throat, 14.5 in from injector to throat ([65] pp. 2-4,
Figs. 1 and 3; [71] Fig. 1, p. 3). Gaseous hydrogen and liquid oxygen enter through a 234-element coaxial injector.

**The measurement.** Thermocouples in insulated copper rods give a transient. The surface temperature and the heat
flux follow from it; h follows from q = h (T_aw − T_w) with a *computed* T_aw ([65] pp. 8-13, 20). [71] p. 15 says so
itself: what the rods measure is q. An error of 5 % in the rod's temperature ratio is 6 % in h ([65] p. 10). Radiation is
in the measurement, and is an order of magnitude below convection ([65] p. 8).

**What the reports conclude.** In St\* Pr\*^0.7 = C Re_d\*^−0.2, with properties at a reference enthalpy, C is 0.0257 in
the chamber and 0.0151 at the throat, 42 % below the usual 0.026 ([65] pp. 1, 17). Six probes around one station differ
by up to 38 % in the chamber and 27 % at the throat ([71] p. 1).

### 1.1 What the print gets wrong, and how each reading was settled

| Print | Reading | Settled by |
|---|---|---|
| [71] Table I, pp. 15-16: reading 24, O/F 5.934 | 5.394 | 15.64 % hydrogen gives 5.394, and so does [71] Fig. 5 |
| [71] Table I: reading 30, chamber T_aw 3396.3 K | 6011.4 °R, 3339.7 K | Both columns are printed; only the second satisfies q = h (T_aw − T_w) in its six rows |
| [71] Table I: a reading number blurred in the scan | 34 | [71] Fig. 5 and Fig. 10(b) list runs 24, 27, 30 and 34 |
| [71] Table I: reading 37, chamber, 285°, C 0.02490 | Kept as printed | h/C there is 3 % off the five other probes; about 0.0240 would fit. No flux depends on it |
| [71] Table I: reading 24, chamber, 345°, T_w 538.8 K and 968.0 °R | 538.8 K | 1 K apart; no effect |
| [65] Fig. 3: station 1 at −8.774 in, [71] Fig. 1: −8.744 in | Not used | The station is in the cylinder, where the flux depends on the area ratio alone |

The mixture ratio is therefore taken from the percentage of hydrogen, never from the O/F column.

## 2. Classification

`SourceKind.EXPERIMENT`, imported, both cases: differences only. `benchmark_class` "B", a mechanism check.

## 3. What is recorded

`rocketforge/comparison/schacht_quentmeyer.py` holds the printed data and reaches no solver.

**Case 1, along the chamber** ([65] Fig. 8, p. 13): one run, 967 psia, 16.5 % hydrogen, 0.462 s. Five stations with
T_w, q and h, read from the graph. The grid and the markers were located to one pixel at 300 dpi, where a pixel is 3.4 °R,
0.085 Btu/(s in²) and 0.000017 Btu/(s in² °R). The markers are 15 pixels wide. The allowance carried is three pixels:
10 °R, 0.25 and 0.00005.

| Station | A/A\* | T_w, °R | q, Btu/(s in²) | h, Btu/(s in² °R) |
|---|---|---|---|---|
| 1, chamber | 4.64 | 1126 | 10.23 | 0.00201 |
| 2, converging | 1.78 | 1786 | 20.07 | 0.00467 |
| 3, throat | 1.00 | 1630 | 17.68 | 0.00409 |
| 4, diverging | 1.27 | 1470 | 15.17 | 0.00352 |
| 5, diverging | 3.33 | 948 | 7.14 | 0.00165 |

**Case 2, around the chamber** ([71] Table I, pp. 10-11): readings 24, 27, 30, 34 and 37, near 300 psia and 15 to 20 %
hydrogen, three injectors. Six probes at A/A\* 4.64 and six at the throat in each: q, h and T_w per probe, T_aw per
station. All printed numbers. 60 probes.

The printed constant C of each probe is recorded too (*added*), for the check in §4. Figures 9 and 10 of [65] and 4 to
10 of [71] plot only C or St\* and are not recorded.

## 4. What is compared

Every row uses `bartz.heat_flux`, `heat_transfer_coefficient` and `adiabatic_wall_temperature` as LIQ-9 does, at the
Mach number of the station's area ratio, and **at the wall temperature that was measured there**. The wall
temperature is therefore not a source of difference.

| Key | What it tests |
|---|---|
| `heat_flux:…` | The local flux. This is the measurement, and the row to read |
| `heat_transfer_coefficient:…` | The coefficient. Its measured side rests on the reports' computed T_aw |
| `adiabatic_wall_temperature:…` (case 2) | The driving temperature: two computed values |

Keys end in `station_1` … `station_5`, or in `reading_24:chamber:105` with the probe's angle in degrees.

For case 2 a second table gives each section's six probes together: the sum of the computed fluxes over the sum of the
measured ones, and the smallest and largest single difference. The spread around the wall is information about the engine
that no axisymmetric correlation can follow.

*Added:* the same table sets the program's coefficient beside the reports' own relation with 0.026 in it, which is the
printed h times 0.026/C. Both sides then have the same constant, so a difference is one of gas properties or arithmetic.

## 5. The gas

| Input | Value | Why this one |
|---|---|---|
| Chamber pressure | as printed per run | |
| O/F | (100 − f)/f, f the printed percentage of hydrogen | §1.1 |
| Oxygen | liquid, 90.17 K | The program's LOX |
| Hydrogen | gas, **298.15 K** | **Assumed.** The reports say "gaseous" and print no temperature. The rods stand at 269 to 297 K before each run (Table I, T_0), so nothing was chilled. The T_aw rows test this |
| Temperature, γ, c\*, μ, cp, Pr | the LIQ-3, LIQ-4 and LIQ-9 chain: NASA CEA at the chamber, frozen γ, single-gamma ideal c\* | What a user of the program gets |
| Combustion efficiency | none | The program's hot gas has none. Case 2 prints 0.9885 to 1.00 per run, and the reports lower the gas temperature by its square |
| Wall radius at the throat | 2.5 in, r_c/R_t = 1 | Printed |

The catalogue has no gaseous hydrogen. The runner holds its own definition of it, mapped to CEA's `H2`; the catalogue
does not change. With the program's LH2 in its place the runner must return exactly LIQ-9's hot gas. A test holds that.

## 6. Rules

Those of VAL-1 §6: no verdict; no computed value or difference in a test; no coefficient changes because of this page; a
step that cannot run says so and gives nothing.

## 7. First run: readings, not results to hold

`run_heat_flux_comparison()` in `rocketforge/application/analysis/heat_flux_comparison.py`, on `bb1b8ba` plus this phase,
with NASA CEA 3.3.4. Differences are RocketForge over the measurement, minus one.

**Along the chamber, 967 psia** (heat flux in MW/m²):

| Station | A/A\* | Measured | RocketForge | Flux | Coefficient |
|---|---|---|---|---|---|
| 1, chamber | 4.64 | 16.7 | 19.9 | +18.9 % | +21.5 % |
| 2, converging | 1.78 | 32.8 | 38.3 | +16.8 % | +16.4 % |
| 3, throat | 1.00 | 28.9 | 65.3 | **+125.7 %** | +121.3 % |
| 4, diverging | 1.27 | 24.8 | 52.6 | +111.9 % | +103.4 % |
| 5, diverging | 3.33 | 11.7 | 23.8 | +104.2 % | +81.3 % |

**Around the chamber, near 300 psia** (flux; six probes together, then the smallest and largest of them):

| Reading | Chamber | Throat |
|---|---|---|
| 24 | +19.4 % (-5.8 to +39.2) | +43.8 % (+19.3 to +61.7) |
| 27 | +9.0 % (-7.4 to +26.1) | +22.7 % (+10.8 to +33.5) |
| 30 | +10.3 % (-1.3 to +20.8) | +17.6 % (-2.7 to +34.3) |
| 34 | +26.2 % (+6.3 to +42.2) | +60.9 % (+44.0 to +82.7) |
| 37 | +32.5 % (+3.1 to +50.8) | +66.0 % (+49.7 to +82.2) |
| all five | +18.9 % | +40.2 % |

Driving temperature: -7 to +16 K in the chamber and +33 to +46 K at the throat; reading 34, the one with combustion
efficiency 0.9885, is +70 and +105 K.

### 7.1 What the readings say

1. **The program's throat flux is high in this engine, and the constant is most of why.** Near 300 psia the program's
   coefficient lies between -10.6 and +12.1 % of the reports' own relation with 0.026, at all 60 probes: its gas and its
   arithmetic are the reports' to that degree. What differs is the measured constant, 0.0184 at the throat in [71].
   §7.2 has the same check at 967 psia, where more is left over.
2. **The chamber is fair.** +9 to +33 % per ring, where the constant of one ring's probes differs by 19 to 38 %.
3. **The throat gets worse with pressure.** From about 300 psia (readings 24 to 34) to 967 psia the measured
   coefficient rises 2.44 times in the chamber and 1.58 times at the throat; p^0.8 is 2.53. [71] p. 17 sees the same at
   the throat. Two test series and different injectors stand behind this, so it is a trend and not an exponent.
4. **Everything behind the throat is as high as the throat.** Stations 4 and 5 are twice the measurement.
5. **The peak is in the wrong place.** Station 2 is hotter than the throat in [65], and the dashed curve of Figure 8 peaks
   between the two. Bartz peaks at the throat.
6. **The assumed hydrogen temperature does not matter.** 250 K or 320 K in place of 298.15 K moves the mean throat flux by
   less than 1 point. An efficiency of 0.98 lowers it from +40 to +33 %, and station 3 from +126 to +116 %.
7. **VAL-1 does not contradict this.** There the total heat of a tube wall comes out 8 to 12 % *low* since LIQ-14. Tubes
   expose more area than the smooth wall the program sums over, and NASA's model of that engine used 0.028
   (TM-107318 pp. 120, 123). A total near the mark is no evidence for the local flux.

The reports warn that their constants are not universal ([65] p. 18). Nothing here is a reason to put 0.015 in place of
0.026, and no constant was changed.

### 7.2 The same check at 967 psia, by hand (*added*)

Figure 8 prints no C, but Figure 10 of [65] (pp. 15-16) plots the 966 psia run twice at each station, for its last two
instants, beside the line 0.026 Re_d\*^-0.2. The gap between marker and line is the part of the difference that is the
constant. It was read at 300 dpi, where 3 pixels are about 1.5 %. Figure 8 is taken to be an instant of the same run.

| Station | Line over marker | Program over Figure 8 | Left to the program |
|---|---|---|---|
| 1, chamber | 1.01 and 1.13 | 1.21 | +7 to +21 % |
| 2, converging | 1.06 and 1.17 | 1.16 | -1 to +10 % |
| 3, throat | 1.90 and 2.11 | 2.21 | +5 to +16 % |
| 4, diverging | 1.76 and 1.84 | 2.03 | +11 to +16 % |
| 5, diverging | 1.42 and 1.50 | 1.81 | +21 to +28 % |

At the throat the constant carries a factor of about 2 out of 2.2. Near the exit 21 to 28 % is the program's own. One
known difference is that its properties stay at the chamber while the reports take them at a reference enthalpy of the
station; nothing here shows that this is the cause. This run lies below the report's own fit at the throat, so even the
fitted 0.0148 would leave the program 26 % high there.

### 7.3 For LIQ-15

LIQ-15 will compute the wall temperature from this flux. At the throat it would inherit an error that is on the safe side
for the wall and on the costly side for the jacket pressure loss. Its design has to say whether the designer may state the
gas-side constant, with 0.026 named as Bartz's and the values above as the evidence.

It says so (`LIQ15_COOLING_CHANNEL.md` §3.1, K7): the designer may state a factor on the correlation, the record shows it, and
the program proposes none.

## 8. Tests

`tests/comparison/test_schacht_quentmeyer.py` pins the print and checks it against itself: the two unit systems of Table
I, q = h (T_aw - T_w) at 60 probes, the printed means and spreads of C, and one falling driving temperature from the three
curves of Figure 8. `tests/application/test_heat_flux_comparison.py` works every row by hand on a made-up gas. 46 faults
were planted, one at a time; 45 were caught, and the missed one (the chamber's area ratio) got its own check and is caught
now. The readings of §7.2 are not in the module and no test holds them.
