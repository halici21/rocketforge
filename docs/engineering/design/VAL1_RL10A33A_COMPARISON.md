# VAL-1 — the concept chain beside NASA's model of the RL10A-3-3A: compared, never judged

Status: IMPLEMENTED (2026-12-16). The owner approved the roadmap this phase opens on 2026-12-16. The rules in §2-§6 were
written before the code. Some of the values had been looked at earlier that day, with scratch scripts, to write the
roadmap; §7 is the first run of the code described here, and nothing in §2-§6 was chosen to improve it.

LIQ-8 to LIQ-11 were verified against hand calculations, textbook examples and second methods. None of them had been
set beside an engine. This phase does that for one engine, and changes no model.

What this does not do: it passes or fails nothing, pins no computed value in a test, tunes no coefficient, and adds no
engine evidence or catalogue entry.

## 1. The source

M. Binder, T. Tomsik and J. P. Veres, *RL10A-3-3A Rocket Engine Modeling Project*, NASA TM-107318, January 1997,
[NTRS 19970010379](https://ntrs.nasa.gov/citations/19970010379). Printed page *n* is PDF page *n* + 6.

The RL10A-3-3A is a hydrogen-oxygen closed expander: the program's `EXPANDER` cycle. Table 6.1.1 (p. 37) is the steady
output of NASA's system model at full thrust, for every station from the tanks to the chamber. It is a model, not a
measurement. Its makers compared it with ten ground tests and found all 90 values within 10 %, most within 4 % (p. 25). Engines of this type differ from one another by about 10 % in jacket heat (p. 123), and 10 to 20 % is the
accepted accuracy of a heat-transfer prediction (pp. 13, 123).

Figure 4.2.3 (p. 57) and Figure D8 (p. 133) plot the jacket heat inferred from engine tests at five mixture ratios.
That is test data, and a separate case.

### 1.1 What the print gets wrong, and how each reading was settled

| Print | Reading | Settled by |
|---|---|---|
| Table 2.5.1: "Throat Diameter 2.47 in", "Chamber Diameter 5.13 in" | Both are radii | The throat area is 19.19 in² (p. 16), which is π 2.47²; Figure E1 plots the radii |
| Table 2.5.1: c* "7824 in/sec" | ft/s | Table 6.1.1 prints 93885 in/sec, which is 7824 ft/s |
| Table 6.1.1, oxidiser density "lb/cu.in" | lb/ft³ | 69.07 is liquid oxygen in lb/ft³; the fuel column says lb/ft³ |
| p. 16: static pressure factor (1 + M_inj)/(1 + γ M_n²) | Not used here | The momentum balance gives (1 + γ M_inj²); LIQ-13 reads a second source |

Section 2 of the report tabulates another operating point (O/F 5.26, 482.0 psia, 7994 Btu/s). Only Table 6.1.1's point
(O/F 5.055 in the chamber, 475.5 psia) is used here, with the geometry, which does not change.

## 2. Classification

`SourceKind.INDEPENDENT_CODE`, imported, for Table 6.1.1: differences, no verdict, by the precedent of DB-4C. The code
is "NASA Lewis RL10A-3-3A system model, on ROCETS"; its version is not stated. Its hydrogen properties are tables that
agree with GASP (p. 122); its combustion properties come from CET93 (p. 135).

`SourceKind.EXPERIMENT`, imported, for the five heat readings, with a graph-reading allowance of ±40 Btu/s (two
figures, read apart, gave the same five values within 12 Btu/s). The chamber pressure of each test is not printed.

## 3. What is recorded

`rocketforge/comparison/rl10a33a_1997.py` holds the printed data: all stations, both pumps, the turbine, the jacket,
Table E1's contour nodes (p. 139), and the two cases. It reaches no solver.

The compared quantities, all of Table 6.1.1 unless a page is given:

| Key | Printed | What it tests |
|---|---|---|
| `pump_torque:fuel_stage_1`, `:fuel_stage_2`, `:oxidiser` | 645.5, 700.7, 529.1 lbf·in | LIQ-8 pump work |
| `turbine_specific_work`, `turbine_exit_temperature` | 92.02 Btu/lb, 360.9 R | LIQ-10 real-gas expansion |
| `turbine_torque` | 1577.8 lbf·in | the same, at the printed flow and speed |
| `turbine_inlet_pressure`, `pump_discharge_pressure:fuel` | 813.8, 1067.3 psia | LIQ-10 pressure loop |
| `jacket_exit_temperature` | 384.2 R | LIQ-9 coolant enthalpy balance |
| `jacket_heat` | 7714.2 Btu/s | LIQ-9 Bartz heat load |
| `jacket_pressure_drop`, `maximum_wall_temperature` | 195.7 psi, 1500.8 R | since LIQ-15, its cooling channel |
| `pump_head:fuel_stage_1`, `:fuel_stage_2`, `:oxidiser` | 16858, 17901, 1212 ft | since LIQ-16, the real propellant's isentropic head. The printed head is `Δp/ρ` at each inlet, so this is not like for like |
| `pump_work:` the same three | 36.89, 40.37, 2.42 Btu/lb | since LIQ-16, the enthalpy rise of the printed stations |
| `pump_exit_temperature:` the same three | 47.65, 57.63, 178.6 R | since LIQ-16, the discharge temperature |
| `chamber_temperature`, `characteristic_velocity` | 5816 R, 93885 in/s | LIQ-3 equilibrium chamber; since LIQ-13 also its heated chamber, in step A |
| `nozzle_stagnation_pressure` | 473.5 psia | LIQ-13 pressure loss of burning, from the printed face pressure |
| `vacuum_specific_impulse` | 445.6 s | LIQ-4 ideal nozzle |
| `fuel_flow`, `oxidiser_flow`, `throat_area` | 6.082, 30.75 lb/s; 19.19 in² (p. 16) | LIQ-4 sizing |
| `turbine_flow` | 6.056 lb/s | LIQ-10 power balance |

Three of them are not like for like, and the case says so:

- The report multiplies CET93's temperature by the c* efficiency, T_c = η_c* (T_c)_ideal (p. 16). 5816 R may carry that
  factor. Table 6.1.1 does not say.
- 445.6 s is thrust over flow with every loss. RocketForge's is ideal.
- 19.19 in² is the physical throat. The report passes its flow through a discharge coefficient of 0.975 (p. 16).

## 4. The steps, never mixed

**A. Each relation on the report's own inputs.** Every input of a relation is the printed value, so an upstream error
cannot reach it. It calls the functions the program calls: `PumpBranch`, `fluid_expansion`, `coolant_outlet`,
`wall_heat`, `solve_loop`. The hydrogen is whatever fluid the program uses for LH2.

**B. The jacket heat over the printed contour.** The same local heat flux, summed over Table E1's sixteen nodes plus
the throat as conical frustums, out to the last node at A/At 56.1. LIQ-9 sums over a cylinder and two straight cones. The step separates the
error of the wall shape from the error of the correlation. Since LIQ-14, step A and the test points sum over the LIQ-14
wall of §5 and not over two cones.

**C. The recorded concept.** LIQ-2 to LIQ-10, and since then LIQ-13 and LIQ-14, run as the page runs them, on one set
of stated inputs, and the rows are read from the record. Upstream differences do propagate. This is what a designer would see.

**The channel, since LIQ-15.** The cooling channel on the report's printed coolant and tubes, with LIQ-3's gas. It runs
twice, because the report's tube heights and its coolant volume contradict each other, and step C is recorded once more
with that channel (`LIQ15_COOLING_CHANNEL.md` §8).

**The pumps, since LIQ-16.** Each pump stage compressed through the fluid model from its own printed inlet station to
its own printed exit pressure, at its printed efficiency (`LIQ16_TURBOPUMP.md` §10). Step C states the turbopump of §5
and reads the head, the discharge temperatures and the torques from its rows.

Then the five test points: LIQ-9's heat at each mixture ratio, all at Table 6.1.1's chamber pressure.

## 5. The stated inputs of step C

All from Table 6.1.1 unless noted. The program asks for a burn time that no compared row uses; it is stated as 1 s.

| Input | Value | Why this one |
|---|---|---|
| Thrust, ambient | 16412 lbf, vacuum | Printed. The table's ambient is 0.01 psia |
| Chamber pressure | 475.5 psia | At the injector face. The program has one chamber pressure |
| O/F | 5.055 | In the chamber |
| Area ratio | 61.0 | Table 2.5.1 |
| Contraction ratio | 4.27 | Table E1, the node nearest the injector |
| Converging half-angle | 20.3° | The straight line from the throat to Table E1's node at -6.068 in |
| L* | from the same contour | A 12.00 in chamber: the last node |
| Diverging half-angle, until LIQ-14 | 21.0° | The straight line from the throat to the node at 41.84 in |
| Nozzle, since LIQ-14 | a bell of 73.7 %, 32.5° at the start | 46.3 in from throat to exit: NASA SP-8120 Table I (pp. 5-6), for the RL10A-3-3. The 3-3A has the same tubes |
| Exit wall angle, since LIQ-14 | 9.2° | SP-8120 Fig. 5 (p. 15) for that bell, to about 1° |
| Wall radii at the throat, since LIQ-14 | 1.36 ahead, 0 behind | r_c/R_t below; the silver insert's sharp edge (pp. 135-136) |
| Throat r_c/R_t | 1.36 | The circle through the throat and the node at -2.018 in. The node at -0.500 in gives 0.41. Bartz's factor is (D/r_c)^0.1, so the two readings differ by 13 % in heat |
| Gas-side wall | 1500.8 R | The only wall temperature printed in the table, its maximum |
| Pump efficiencies | 0.577 fuel, 0.6408 oxidiser | The fuel pump's two stages joined by their printed heads |
| Pump density | 4.337, 69.07 lb/ft³ | At the pump inlet. LIQ-6 holds one density per branch |
| Mechanical efficiency | 0.987 | Printed torques: pumps over turbine, at their own speeds |
| Turbine efficiency | 0.7353 | Printed |
| Injector drop | 105.1 psi fuel, 63.8 psi oxidiser | Fuel: turbine exit to chamber, so that LIQ-10's turbine exhausts to the printed 580.6 psia |
| Jacket loss | 212.8 psi | Jacket and venturi, so that LIQ-10's turbine inlet is the printed 813.8 psia |
| Other losses | 40.7 psi fuel, 81.8 psi oxidiser | Pump discharge to jacket inlet; pump discharge to plenum |
| Pump speeds and stages, since LIQ-16 | 31494 rpm and 2 fuel; 12598 rpm and 1 oxidiser | Printed |
| Pump inlet temperatures, since LIQ-16 | 38.6 R fuel, 174.7 R oxidiser | The pump inlet stations |
| Head coefficients ψ = g·H/u², since LIQ-16 | 0.5942 fuel, 0.7296 oxidiser | Tables 2.2.1 and 2.3.1 (pp. 4-5), at O/F 5.26; the fuel's is the mean of its two stages on one diameter |
| Turbine speed and mean diameter, since LIQ-16 | 31494 rpm, 5.90 in | Printed; Table 2.2.1 (p. 4) |
| Suction specific speed limit, since LIQ-16 | not stated | The report prints none |

The pressures of step C are therefore inputs. Its pump discharges agree with the report by construction and are not
compared there. Step A's loop computes them.

## 6. Rules

1. No verdict, whatever the size of a difference.
2. No test holds a computed difference or a computed value.
3. No coefficient in any model changes because of this page. A change of model needs its own reason and source.
4. A step that cannot run (no CEA, no fluid model) says so and gives nothing.
5. Every later LIQ phase reruns this comparison and states its before and after.

## 7. First run, before LIQ-13: readings, not results to hold

`run_rl10_comparison()` in `rocketforge/application/analysis/rl10_comparison.py`, on `50c50b8` plus this phase, with
NASA CEA 3.3.4 and CoolProp 8.1.0. Differences are RocketForge over the report, minus one.

| Quantity | A: relations | C: record |
|---|---|---|
| Pump torques, three | -0.02 % each | |
| Fuel pump discharge pressure, from the loop | +0.9 % | |
| Turbine inlet pressure, from the loop | +1.3 % | |
| Turbine specific work | +0.3 % | +6.3 % |
| Turbine exit temperature | -1.2 % (-2.4 K) | +4.8 % |
| Turbine flow | | -8.6 % |
| Jacket exit temperature | **+13.0 % (+27.7 K)** | +6.0 % (+12.8 K) |
| Jacket heat | -4.1 %; contour (step B) -10.1 % | -8.6 % |
| Chamber temperature | | +0.2 % |
| Characteristic velocity, ideal | | **-2.7 %** |
| Vacuum specific impulse, ideal against delivered | | +1.5 % |
| Propellant flows | | -1.5 % |
| Throat area | | -5.9 % |

Heat against the engine tests, O/F 4.72 to 5.71: -6.8, -6.6, -8.1, -9.4, -9.6 %.

### 7.1 What the readings say

1. **The cycle arithmetic is right.** Pumps, turbine and loop repeat the report's machine when given its inputs. The
   efficiencies and pressure losses are the report's, so this says nothing about predicting them.
2. **Normal hydrogen is the wrong fluid for LH2.** The jacket exit is 27.7 K too hot on the report's own heat. The
   report's tables agree with GASP, and liquid hydrogen from a tank is parahydrogen. LIQ-13 corrects the fluid.
3. **Two errors cancel in the record.** Its heat is 8.6 % low and its hydrogen is the wrong one, so its jacket exit is
   only 6.0 % high. A correct fluid alone will make that row look worse, and that is the honest outcome.
4. **The c\* difference has two parts.** CEA's own ideal c* for these liquids is 2358.9 m/s, 1.1 % below the report,
   because the report's hydrogen enters the chamber at 359 R and not as a liquid. The other 1.6 % is LIQ-4's single
   gamma at the chamber (2321.2 m/s). The throat area and the flows carry both, and the discharge coefficient.
5. **The ideal Isp is not close to the truth, only to the number.** 452.5 s (LIQ-4) lies between CEA's frozen 444.0 s
   and equilibrium 461.7 s for the same propellants, and 445.6 s was delivered.
6. **LIQ-9's heat is in the report's range, and hangs on the stated wall temperature.** 1500.8 R gives 0.96 of the
   printed heat, 1000 R gives 1.15 and 500 R gives 1.38. With the wall temperatures of Figure D5 read off the graph
   (about ±50 R) and the printed contour, the same local flux sums to 1.03 of it, and peaks at 21 Btu/(s in²) where
   Figure D4 shows 19 to 21. One wall temperature for the whole wall is the weak point, not the correlation.
7. **The trend with mixture ratio is weaker than the tests'.** The heat rises 3.1 % over the test range, and the tests
   rise 6.3 %. The report met the same thing and went over to an enthalpy-driven flux (p. 123).

This corrects the roadmap of the same day, which gave LIQ-9's heat as 1.07 to 1.51 of the report's and put most of the
spread on an assumed cone angle. Table E1 fixes the angle; the rest is the wall temperature.

Not explained: Table 2.4.1 prints an effective hot-gas surface of 7200 in². The smooth wall of Table E1 is about
4200 in² out to the exit plane. Tubes exposed over 112° (p. 123) would add 18 %. The report does not define the area.

### 7.2 After LIQ-13

Rule 5. The full before-and-after table is `LIQ13_ENERGY_CLOSURE.md` §9. In short:

- Reading 2 is settled. With parahydrogen the jacket exit is +0.02 % on the report's own heat, from +13.0 %.
- Reading 4 is settled for its first part. With the printed heat and shaft work in the propellants, CEA's c* is
  +0.20 %, from -1.1 %. LIQ-4's own -2.7 % stands.
- Reading 3 came true. The record's jacket exit is now 6.1 % low, the same size as before with the other sign, and the
  expander falls 3.4 % short of the coolant it needs. The record says so and gives no turbine flow, and the comparison
  lists that quantity as not observed.

### 7.3 After LIQ-14

The full table is `LIQ14_NOZZLE_CONTOUR.md` §12. In short:

- The jacket heat goes from -4.1 to -8.1 % in step A and from -8.6 to -12.3 % in the record. Over the part of the nozzle
  that step B covers, the program's wall and the printed one agree to 0.5 %. The cones took 5.3 % more.
- Reading 6 stands alone now: the wall shape no longer hides what one wall temperature leaves out.
- The expander falls 7.1 % short of the coolant it needs, from 3.4 %.

### 7.4 After LIQ-15

The full table is `LIQ15_COOLING_CHANNEL.md` §10. In short:

- Reading 6 is answered: the missing heat was the wall temperature. With it computed, the heat is +3.7 % on the printed
  inputs and -0.8 % in the record, from -8.1 and -12.3 %. With the tubes scaled to the printed coolant volume it is +12.9 %.
- The highest wall temperature is 2138 R. The table prints 1500.8 R, and three codes in Figure D5 reach 1870 to 2060 R.
- The jacket loss is 13.1 psi against 195.7. The report prints no passage area, and the tube heights of its Figure D1
  contradict its coolant volume. The loss stays open.
- In the record the expander now closes, on a turbine inlet pressure that this loss makes 200 psi too high.

### 7.5 After LIQ-16

The full table is `LIQ16_TURBOPUMP.md` §10. No row that existed before moved. In short:

- The real hydrogen's isentropic head is 2.0 % and 1.9 % below the printed stage heads, because the printed heads are
  `Δp/ρ` at each inlet. The work, the enthalpy rise of the stations, is 1.7 % lower; for oxygen it is 0.1 % higher.
- The discharge temperatures agree to 0.4 % or better.
- In the record the oxidiser pump's torque is 1.6 % low, and with the channel the turbine's is 2.8 % low.
- The power balance's constant-density head is 1.3 % high for the hydrogen pump and 0.26 % for the oxygen pump.

### 7.6 After T2

The record's hydrogen pump now takes the real propellant's work (`T2_REAL_HYDROGEN_PUMP_WORK.md` §7). Two of the 66 rows
moved, both on the record with the channel: turbine torque -2.8 % to -3.9 %, turbine flow -40.6 % to -41.3 %.

## 8. Tests

`tests/comparison/test_rl10a33a_1997.py` pins the print and checks it against itself: each pump row is one machine, the
jacket heat is its stations' enthalpy rise, the turbine torque is its work, the impulse is thrust over flow.
`tests/application/test_rl10_comparison.py` checks the runner by hand with an ideal fluid and runs the real one for
structure only. 25 faults were planted, one at a time; 24 were caught, and the missed one (the jacket's outlet
pressure) got its own check and is caught now.
