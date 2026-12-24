# VAL-3 — the concept chain beside the F-1 and the SSME: compared, never judged

Status: IMPLEMENTED (2026-12-22). The owner asked for this phase on 2026-12-22. §1-§6 were written before the code.
One scratch run of the drive-gas relation had been looked at earlier the same day, to choose the engines; §7 is the
first run of the code described here, and nothing in §2-§6 was chosen to improve it.

VAL-1 set the chain beside an expander, the RL10A-3-3A. This phase does the same for the two other cycles that have
printed machines: a gas generator (LIQ-8) and staged combustion (LIQ-10). It changes no model. The rules are VAL-1's:
nothing passes or fails, no test holds a computed value of a real comparison, and no coefficient is tuned.

## 1. The source

A. J. Sobin and W. R. Bissell, *Turbopump Systems for Liquid Rocket Engines*, NASA SP-8107, August 1974,
[NTRS 19750012398](https://ntrs.nasa.gov/citations/19750012398). Tables I, II and III are printed pp. 3-5, which are
PDF pp. 17-19. The scan's text layer shifts their columns, so every value was read from the page images.

The tables are "based on the best available data as of mid-1973", for "a turbopump operational system". They say
neither that a value was measured nor how it was found. The SSME rows are marked "not operational, but presented for
comparative purposes": they are the design of 1973 at emergency power level, not the engine that flew.

Two values come from elsewhere, because SP-8107 does not print them:

| Value | Source |
|---|---|
| F-1 area ratio 16 | [NTRS 20100027316](https://ntrs.nasa.gov/citations/20100027316), PDF p. 16; already in the evidence corpus |
| SSME area ratio 77.5 | [NTRS 19860012108](https://ntrs.nasa.gov/citations/19860012108), p. 8; already in the evidence corpus, for the later engine |
| SSME engine O/F 6 | NASA CR-189072, [NTRS 19920012253](https://ntrs.nasa.gov/citations/19920012253), PDF p. 19 |

### 1.1 Why the F-1

It has one turbine on one shaft with both pumps, which is LIQ-8's model exactly. The J-2 has two turbines in series
and the H-1 a gear train; LIQ-8 has neither. The J-2's two turbines also print different flows, 7.0 and 5.0 lb/s.

### 1.2 What the print cannot tell

- **The O/F of the drive gas.** Only its temperature is printed. §4.2 finds the O/F at which the program's own
  equilibrium gas has that temperature. That is an inference, and it is reported as one.
- **The split of a pump's pressure rise** into lines, valves, jacket and injector.
- **The jacket heat.** The hydrogen of the SSME reaches the preburners warm; this phase leaves that heat out and says so.
- **The SSME's oxidiser flow to the chamber.** Its main oxidiser pump passes 1137 lb/s against 160.5 lb/s of hydrogen, a
  ratio of 7.1, while the engine runs at 6. The pump's flow therefore holds more than the chamber's share. It is used
  for the pump and compared with nothing.
- **The flow of the SSME's second oxidiser stage.** 120 lb/s is printed beside 633 gpm, which is 99 lb/s. The printed power
  of the shaft fits 99 (27 360 hp) better than 120 (27 740 hp). The printed 120 is used, and the row's note says this.

## 2. Classification

`SourceKind.INDEPENDENT_CODE`, imported, for both engines: differences and no verdict. The tables do not state a code
or a measurement. `NASA_PUBLISHED` would allow a verdict that the source does not support, and `EXPERIMENT` would claim
a test that it does not name. The case's `code` field says "not stated".

## 3. What is recorded

`rocketforge/comparison/sp8107_1974.py` holds the rows of both engines and the two cases. It reaches no solver.
`units.py` gains the mechanical horsepower, 550 ft lbf/s, which is exact.

| Key | F-1 | SSME | What it tests |
|---|---|---|---|
| `pump_head:oxidiser`, `:fuel` | 3097, 5168 ft | 9640, 193 900 ft | LIQ-8, and LIQ-16's real propellant |
| `pump_head:oxidiser_second_stage` | — | 7100 ft | the same |
| `pump_power:oxidiser`, `:fuel` | 30 200, 22 100 hp | 27 400, 76 400 hp | the same, at the printed flow and efficiency |
| `turbine_power` | 52 900 hp | 103 800 hp, the sum; `:oxidiser` 27 400, `:fuel` 76 400 hp | the drive gas and its expansion |
| `turbine_flow` | 171.8 lb/s | — | LIQ-8's closed balance |
| `pump_flow:oxidiser`, `:fuel` | 4070, 1715 lb/s | `:fuel` 160.5 lb/s | the record's flows |
| `turbine_inlet_pressure:oxidiser`, `:fuel` | — | 5880, 5820 psia | LIQ-10's two-shaft loop |
| `pump_discharge_pressure:oxidiser_second_stage`, `:fuel` | — | 8491, 6981 psia | the same |
| `preburner_oxidiser_flow` | — | 120 lb/s | the inferred O/F of §4.2 |

## 4. The steps

Each step is kept apart, so that an upstream error cannot reach a row unseen.

### 4.1 Pumps

LIQ-8's constant-density pump on the printed density, pressures, flow and efficiency. Then LIQ-16's real propellant
between the same pressures. The inlet temperature is not printed, so it is the temperature at which the property
provider gives the printed density at the printed inlet pressure. RP-1 has no fluid model, so its real head is refused.

### 4.2 The drive gas

The gas is the program's equilibrium gas, through the function that LIQ-8 and LIQ-10 call, at the printed inlet pressure.
Pump work is in its enthalpy, as in the record. Its O/F is the root at which its temperature is the printed one, between
0.05 and 2 for the F-1 and 0.3 and 2 for the SSME, where the temperature rises with the O/F and the provider converges. cp and gamma are the frozen ones.

Its expansion at the printed pressure ratio and efficiency gives the power at the printed flow. For the F-1, LIQ-8's
balance then gives the drive flow that carries both pumps. For the SSME, the O/F and the turbine flows give the oxidiser
that the preburners burn, beside the second stage's flow: the only check the print offers on the inferred O/F.

### 4.3 The loop of the SSME

LIQ-10's `solve_loop` with two shafts: each turbine with its own gas, flow, efficiency and printed exit pressure. The
hydrogen pump must reach the higher demand of the two preburners, and the oxidiser second stage must reach both. Each
demand is a turbine inlet pressure plus the printed loss between them. The first oxidiser stage stays at its printed
pressures.

After the first run, one variant was added, because the loop did not close (§7.3): the same loop with each pump's
constant density replaced by the one that gives its real head of §4.1. It is a separate comparison, `real_loop`.

### 4.4 The record

LIQ-2 to LIQ-10 run as the page runs them, on the stated inputs of §5, and their rows are read from the record.

A step that cannot run says why in `refused` and gives nothing. The step does not stop the others.

## 5. The stated inputs of the record

| Input | F-1 | SSME |
|---|---|---|
| Thrust | 1 522 000 lbf at sea level | 512 300 lbf in vacuum |
| Chamber pressure | 1122 psia | 3237 psia |
| O/F | the chamber's: pump flows less the drive gas of §4.2 | 6 |
| Pump inlets, efficiencies | Table II | Table II, first stage |
| Turbine | Table III | one turbine: η is total power over total ideal power |
| Drive O/F | §4.2 | the two preburners' together, §4.2 |
| Mechanical efficiency | pump power over turbine power, 0.989 | 1: the print gives a pump and its turbine one power |
| Injector drop | pump discharge less chamber | hydrogen: turbine exit less chamber; oxygen: as the F-1 |
| Preburner drop | — | hydrogen pump discharge less turbine inlet, over turbine inlet |
| Share through the preburners | — | their hydrogen (§4.2) over the pump's |
| Hydrogen pump inlet temperature (since T2) | — | that of §4.1; no stages, because the printed efficiency is the whole pump's |

LIQ-10 has one preburner and one turbine; the SSME has two of each. The record therefore gets one mean machine, and §4.3
is the closer test. The whole pressure loss is put in one term, because the print does not split it, and no compared row
reads the split. LIQ-5 needs a characteristic length, a contraction ratio and an angle. Neither engine's are printed, and
round values are stated: 2 m, 3 and 30°. A test shows that no compared row moves with them.

## 6. What this does not do

- It adds no engine to the catalogue and no evidence record.
- It has no page: like VAL-1, it is called from Python.
- It does not repair a model that differs. A finding goes to the owner with its number.

## 7. The first readings

NASA CEA 3.3.4 and CoolProp 8.1.0, 2026-12-22. Differences are the program less the print, over the print. They are readings of that
day; no test holds them. The F-1 rows of §7.2 and §7.4 were read again on 2026-12-24, after a defect of the program was
fixed (§7.7).

### 7.1 Pumps

| Row | Print | Constant density (LIQ-8) | Real propellant (LIQ-16) |
|---|---|---|---|
| F-1 oxidiser head, power | 3097 ft, 30 200 hp | 0.0 %, +1.7 % | -0.6 %, +1.1 % |
| F-1 fuel head, power | 5168 ft, 22 100 hp | -0.1 %, +0.4 % | no fluid model for RP-1 |
| SSME oxidiser head, first stage | 9640 ft | +1.7 % | 0.0 % |
| SSME oxidiser head, second stage | 7100 ft | +2.3 % | +1.1 % |
| SSME oxidiser power, both stages | 27 400 hp | +3.1 % | +1.4 % |
| **SSME hydrogen head, power** | 193 900 ft, 76 400 hp | **+15.2 %, +15.1 %** | **-0.1 %, -0.1 %** |

Hydrogen at 480 bar is compressed, and a constant density overstates its pump by 15 %. The real propellant gives the
printed head. LIQ-10 closes its loop with the constant density; LIQ-16 shows the other number beside it and does not
feed it back.

### 7.2 Drive gas

| Row | Print | Program |
|---|---|---|
| F-1 turbine power at the printed flow | 52 900 hp | **+8 %** (+49 % before §7.7) |
| F-1 drive flow that closes LIQ-8's balance | 171.8 lb/s | **-7 %** (-33 % before §7.7) |
| SSME turbine power, oxidiser and fuel side | 27 400, 76 400 hp | -12 %, -10 % |
| SSME oxygen burnt in the preburners | 120 lb/s (99 by its volume flow) | 107 lb/s, -10 % |

*F-1.* The equilibrium gas reaches 1450 °F at O/F 0.19, with 47 % of its mass as solid carbon, cp 3114 J/(kg K) and
gamma 1.130. It gives 8 % more work than the print's turbine took from its own. LIQ-8's row says that a cool, rich gas
may not reach equilibrium; how much of the 8 % that is, is unknown.

*SSME.* The inferred O/F is 0.82 on the oxidiser side and 0.99 on the fuel side. Warm hydrogen from the jacket is left out, and
it would lower both: at the printed temperature, an O/F lower by 0.1 gives 5 to 6 % more power. Whether that is the
whole difference is unknown, because the jacket heat is not printed.

### 7.3 The loop of the SSME

With constant density **the loop has no solution**. The turbines are still short of power at pressure ratios 2.68 and 1.83, and
a higher ratio costs the pumps more than it gives. With the real heads (`real_loop`) it closes:

| Row | Print | Program |
|---|---|---|
| Turbine inlet pressure, oxidiser and fuel side | 5880, 5820 psia | +9 %, +11 % |
| Oxidiser second-stage and hydrogen pump discharge | 8491, 6981 psia | +8 %, +9 % |

What is left has the sign that §7.2's weaker drive gas gives.

### 7.4 The record

| Row | F-1 | SSME |
|---|---|---|
| Pump flow, oxidiser and fuel | -4 %, -5 % | hydrogen +0.2 % |
| Pump power, oxidiser and fuel | -2.6 %, -4.4 % | hydrogen +43 % |
| Turbine power | -3 % | +28 % |
| Turbine flow | -11 % (-36 % before §7.7) | — |
| Turbine inlet pressure, hydrogen pump discharge | — | +23 %, +23 % |
| Oxygen to the preburner | — | -10 % |

The F-1's flows are below the print's because the record's impulse is ideal, and because its drive flow is small.
The SSME's one mean machine closes, but 23 % above the printed pressure: the constant-density hydrogen pump and the drive
gas act together. Its hydrogen pump power is 43 % high for the same reason.

### 7.5 Findings for the owner

1. **Feed LIQ-16's real head back into LIQ-10's loop, for hydrogen at least.** VAL-3 answers a question LIQ-16 left open.
   At RL10 pressures the choice hardly matters; at SSME pressures it decides whether the loop closes.
2. *Withdrawn on 2026-12-24.* It said that the equilibrium gas is wrong for a kerosene gas generator, by about half in
   power. Most of that was the program's own defect (§7.7); 8 % is left.
3. **The jacket heat matters to a hydrogen preburner.** LIQ-13 already adds it when a jacket is stated; no source here
   prints the SSME's of 1973.

### 7.6 After T2

The owner took finding 1 for hydrogen, and the record's hydrogen pump is now the real one
([T2_REAL_HYDROGEN_PUMP_WORK.md](T2_REAL_HYDROGEN_PUMP_WORK.md)). §7.4 is the reading before it. The SSME's record after it:

| Row | Before | After |
|---|---|---|
| Hydrogen pump power | +43 % | +7.0 % |
| Turbine power | +28 % | +1.1 % |
| Turbine inlet pressure, hydrogen pump discharge | +23 %, +23 % | +7.4 %, +7.4 % |

Hydrogen flow and preburner oxygen did not move, and neither did any row of the F-1 or of §7.1 to §7.3.

### 7.7 After the audit of 2026-12

The first reading put the F-1's gap down to a gas that is not in equilibrium. It was mostly wrong. The provider's
product list held graphite among the gases, and NASA CEA then counted soot as a gas
([CEA_PROVIDER_CONTRACT.md](../CEA_PROVIDER_CONTRACT.md) §8). With provider v1.2 the state is CEA's own:

| F-1 | Before | After |
|---|---|---|
| Solid carbon in the gas, by mass | 28 % | 47 % |
| Turbine power at the printed flow | +49 % | +8 % |
| Drive flow that closes LIQ-8's balance | -33 % | -7 % |
| Turbine flow of the record | -36 % | -11 % |

No row of the SSME moved: its gas holds no carbon and no condensed water.

## 8. Tests

`tests/comparison/test_sp8107_1974.py` holds the print to itself: head, flow, power and speed of each row, and the two
rows that do not agree with themselves (the hydrogen head, and the second stage's flow).

`tests/application/test_sp8107_comparison.py` runs each step on a burner and a liquid with closed forms, and checks it
against a second calculation in the test. One test runs the real comparison when both providers are installed, and
asserts structure only.

30 faults were planted one at a time. The first tests caught 26; three tests were added or widened, and the other four
are now caught.
