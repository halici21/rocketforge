# V4: numerical error

Status: ordered by the owner on 2027-01-02, on the local branch `feat/liq-v4-numerics`. It starts from the measurements in
[V3_V4_PREPARATION.md](V3_V4_PREPARATION.md) section 2. The roadmap is [LIQ_VERIFICATION_ROADMAP.md](LIQ_VERIFICATION_ROADMAP.md).

**Criterion, written before the first run:** the numerical error of a row is no larger than one unit of the last digit that
the page shows. The error is the distance from a grid four times finer, or from CoolProp's own saturation line and isentropes.
It says nothing about the error of the models, which is much larger (10 to 20 % for a wall temperature).

Scripts: `experiments/liq_v4/`. Random cases have fixed seeds.

## 1. What changed

| No. | Finding | Change |
| --- | --- | --- |
| N1 | Channel rows showed digits that the grid does not carry: up to 790 units of the last digit in the pressure loss | 32 nodes for 16, and fewer digits |
| N2 | The heat balance of a film-equation coolant near its critical pressure can have three wall temperatures. Which one was given depended on where the search began | the hottest, always |
| N3 | The wall pressure of a nozzle can follow the grid where a weak shock meets the wall: up to 7.7 % on 60 cells | 120 cells, a second grid as a check, two digits |
| N4 | A turbine expansion that ends near the critical pressure was refused as two-phase although it is dry | the search for the temperature has a closing bracket |
| N5 | The wall search gave up when the wall was within 0.1 K of the end of the fluid model | 0.001 K |

## 2. The channel

36 random channels (hydrogen, methane, a stated liquid; 25 to 150 bar; three routes), against 128 nodes. Units of the last
digit shown, worst case:

| Row | Before: 16 nodes | After: 32 nodes | Shown now |
| --- | --- | --- | --- |
| Highest wall, gas side | 2.9 | 0.20 | 1 K |
| Highest wall, coolant side | 31 | 0.77 | 1 K |
| Throat walls | 3.0 | 0.11 | 1 K |
| Coolant-side coefficient | 51 | 0.15 | 0.1 kW/(m²·K) |
| Pressure loss | 791 | 0.91 | three digits |
| Coolant outlet pressure, computed | 791 | 0.19 | 0.1 bar |
| Highest velocity | 1.1 | 0.31 | 0.1 m/s |
| Lowest Reynolds number | 5536 | 0.14 | two digits |
| Heat load | 3.0 | 0.94 | four digits, as before |
| Coolant outlet temperature | 1.2 | 0.26 | 0.1 K, as before |
| Mach number, throat and chamber flux | 0.93 | 0.41 | as before |

Both grids gave the same verdict, solved or refused, in all 36. A stated outlet pressure keeps the digits it was stated with.

## 3. More than one wall temperature

The gas gives less heat to a hotter wall. A second balance therefore needs a coolant that takes less heat from a hotter wall.

* **Hydrogen and methane: no.** Their equation has the bulk state and a factor (T_wc/T_c)^-n with n at most 0.57, so h falls
  more slowly than (T_wc - T_c) rises, and the fin efficiency falls no faster than h rises. The scan over 20 to 250 bar found no
  falling heat. The double roots of the preparation note belonged to methane with the old film equation.
* **Oxygen: yes.** It is the only coolant with a fluid model that still has the film equation. Its heat falls by up to 46 % at
  60 bar, 18 % at 80 and 4 % at 100 bar, and not at all from 130 bar up.

The hottest balance is given because it is the cautious one. That is a choice, and not a statement about which one a real
wall takes: this is the region of deteriorated heat transfer, where the equation itself is weak. Where the hotter wall would lie
behind a vapour film below the critical pressure, the cooler one stays, because there is no boiling model. The record's note
speaks of a second wall when the search met one; it may miss one, so silence does not show that there is none. The search ends
where the film is a gas; on 15 oxygen channels it gave the same stations as a search over the whole range.

## 4. The nozzle

The divergence efficiency moves by at most 5e-5 from 120 to 240 cells, on 30 random nozzles and 100 random cones. It is shown
to 1e-4.

**The wall pressure.** A cone's throat corner sends out a weak shock, which can reach the wall near the lip. The lip pressure
then follows the shock's place on the grid: 1.085, 1.064 and 1.011 % of the chamber pressure on 60, 120 and 240 cells in the
worst case. A finer grid moves the fault and does not remove it, so the program has to notice it.

1. First rule, written before its run: 60 cells against 30, limit 1 %. **It failed**: of 17 lip pressures that were wrong by more
   than 1 % it missed 6. It was dropped.
2. Second rule: 120 cells against 60, limit 0.5 %. It was chosen on those same 241 cases, so it was tested on 100 cones drawn
   afterwards: all 3 wrong lip pressures and all 8 wrong lowest pressures were flagged. The largest error without a flag was
   0.8 %, below one unit of the second digit.

A flagged pressure is Unresolved, and the reason gives both numbers. In 100 random cones that is 8 lip and 10 lowest pressures.
The 240-cell runs are the reference and are themselves not exact where a shock is near the lip.

## 5. Pumps, turbines and the vapour pressure

Hydrogen, methane and oxygen, against CoolProp's own isentropes and saturation line:

| Quantity | Largest error | Shown |
| --- | --- | --- |
| Turbine work, 1.02 to 2 T_c, 1.2 to 4 p_c | 4e-7 kJ/kg | 0.1 |
| Pump work, 0.7 to 0.995 T_c, to 10 p_c | 2e-4 kJ/kg | 0.1 |
| Vapour pressure, 10 to 0.001 K below T_c | 5e-5 bar | 1e-4 |

The vapour pressure is refused at and above the critical temperature, and for oxygen within 0.01 K of it, where CoolProp has no
density. Expansions into the dome are refused.

**N4.** Of 192 expansions from 2 p_c to between 0.95 and 1.1 p_c, 37 were refused although their entropy lies outside the dome.
cp peaks there, and Newton's steps went to and fro across the peak until the 40 were used up. None is refused now.

## 6. What a reader of old records will see

A record keeps its own numbers. The analysis package solves the nozzle again and compares. For a record made before V4 the wall
pressure comes out slightly different, so `nozzle_wall_pressure.csv` is withheld with the reason that it does not reproduce the
record. Recording again brings it back.

## 7. Not covered

- the constant-γ, frozen and equilibrium expansions, which belong to the frozen physics packages;
- channels with other wall materials, ribs and roughnesses than one set;
- oxygen's rows against the criterion of section 1: near a jump from one wall temperature to another the grid decides which
  station jumps;
- the error of CoolProp itself.

## 8. Tests

`tests/engineering/test_v4_numerics.py` and `tests/application/test_v4_digits.py`. Eight faults were planted in copies. Seven
were caught. The eighth, a search for the hotter wall that ends too early, got a case of its own and is caught now.
