# V2: do the tests test the right thing?

Phase V2 of the [LIQ verification roadmap](LIQ_VERIFICATION_ROADMAP.md). Measured on 2026-12-26 and 2026-12-27, starting
from `ef57da7`. The subject is the 53 public functions of the six LIQ packages under `rocketforge/engineering`
(`chamber_geometry`, `heat_transfer`, `injector`, `nozzle_contour`, `power_cycle`, `turbomachinery`) and the public
methods of their records. The roadmap's count of 56 included three functions that are methods.

## 1. Result

**V2 is finished.** The full suite on this branch, on 2026-12-27: 13 900 tests, 13 875 passed, 25 skipped, none failed (five
processes, 647 s). `test_liq_file_identity.py` was written during that run and passes on its own. In the environment without NASA CEA and CoolProp the
eleven new files pass too, with 4 skipped.

- Physics: every function has a test of class A, B or C, counting the unit check. Of 2306 faults the tests now catch 2162
  (93.8 %, 86.5 % before). The other 144 are explained in section 4.
- Three defects found and fixed (section 6). None changes a value of a valid design.
- Services and records: 2218 of 2395 faults are caught (92.6 %, 84.1 % before). The other 177 are explained in
  section 4. No defect was found there.
- 591 new test cases in eleven new files.

## 2. Where each expected value comes from

| Class | Meaning |
| --- | --- |
| **A** | an independent second method, or a second source with another equation |
| **B** | an example or a table printed in a source |
| **C** | a conservation law, a closed form or a limit that does not use the function's own equation |
| D | the function's own equation, worked again in the test |
| E | a recorded value |
| F | behaviour only: refusals, order, direction |

D finds a slip in the code. It cannot find a wrong equation, so it does not count as evidence for the physics; that is
V3's question. The roadmap had no separate class for it.

| Function | Class | Test that carries it |
| --- | --- | --- |
| `conical_nozzle_length` | C | walk the cone, land on the exit radius |
| `bell_nozzle_length` | A | NASA TM X-53053 Eq. (3.0b), within 9 % |
| `combustion_pressure_ratio` | A, B | heated flow in a duct; NASA TM-100785 Table III |
| `conical_frustum_volume` | A, C | Huzel & Huang's closed form; cylinder and cone limits |
| `converging_length` | C | the slope of the cone |
| `cylindrical_conical_chamber` | A, C | Huzel & Huang; volume and area close at machine precision |
| `property_correction` | A | through `heat_transfer_coefficient`: NASA TM-X-61900 Eq. (15) at five Mach numbers |
| `adiabatic_wall_temperature` | C | Pr = 1 recovers the total temperature at every Mach number; so does gas at rest |
| `heat_transfer_coefficient` | A | NASA TM-X-61900 Eq. (15), the local form |
| `heat_flux` | D | throat by hand: the coefficient times the temperature difference |
| `wall_heat` | A | 20 000 rings summed over the radius, with a bisection for the Mach number |
| `contour_heat` | A | the cone's integral in Mach number against the integral along the wall |
| `sound_speed` | C | closed form of an ideal gas |
| `channel_width` | D | the pitch at the channel's floor less the rib |
| `fin_efficiency` | A | the fin's differential equation, integrated |
| `colburn_coefficient` | D | one station by hand. **No independent source** |
| `march_channel` | A, C | an independent Runge-Kutta integration of an ideal gas; Darcy-Weisbach; energy and area close |
| `coolant_fluid` | F | a table lookup |
| `coolant_heat_ceiling` | C | closed form of a constant-cp liquid |
| `coolant_outlet` | C | the same closed form, wherever the fluid model ends |
| `channel_passes` | C | the cells' area is the wall's; order and count on every route |
| `orifice_sizing` | C, B | Bernoulli; Sutton's example (its printed areas are too large by √2) |
| `holes_from_count`, `holes_from_diameter` | C | each undoes the other for 1 to 199 holes |
| `dynamic_head` | D | by hand |
| `branch_budget` | C | the sum of its terms |
| `march_nozzle` | A, B, C | exact point-source flow, second order; NASA SP-8120 Fig. 7; momentum balance |
| `wall_segments`, `wall_points` | A | the points lie on the wall; volume and area against the wall's own |
| `conical_wall`, `bell_wall` | A, C | area by revolving radius(x); ends, tangents and the 45 degree arc by hand |
| `converging_wall` | A | the volume of its profile, integrated |
| `solve_loop` | A, B | bisection on a log grid for one and two shafts; MIT 16.512 Lecture 25 |
| `staged_split`, `full_flow_split` | C | all the propellant at the two ratios |
| `fluid_compression` | A, C | CoolProp's entropy; closed form of a stiff liquid |
| `PumpCurve` | C, A | closed form c² ln ρ; the direct integration of real hydrogen |
| `chamber_enthalpy_gain`, `mixed_enthalpy_gain` | D | first law, by hand |
| `fluid_expansion` | A, C | CoolProp's entropy; closed form of an ideal gas |
| `turbine_expansion` | A | v dp integrated through an ideal gas's states |
| `pump_head` | D | by hand, inside one balance |
| `close_balance` | C | the turbine carries both pumps in 400 random balances |
| `dumped_exhaust_impulse` | C | a mass-weighted mean and its limits |
| `net_positive_suction_head` | D, C | by hand; zero where the inlet boils |
| `specific_speed`, `suction_specific_speed` | D | by hand in the sources' units |
| `specific_speed_si` | C | its ratio to the other is a constant of the units |
| `speed_at_suction_limit` | C | undoes `suction_specific_speed` |
| `tip_speed`, `impeller_diameter`, `pitch_line_velocity`, `spouting_velocity` | D | definitions, by hand |
| `vapour_pressure` | A, C | CoolProp's saturation line; closed form of a stub |

**The unit check of section 5 is a C check of every function in the table**: it needs no reference value, and a missing
length, a pressure taken for a density or a hidden unit fails it.

**What stays weak.** Thirteen functions have a hand calculation (D) as their only value check apart from the units:
`heat_flux`, `channel_width`, `colburn_coefficient`, `dynamic_head`, `chamber_enthalpy_gain`, `mixed_enthalpy_gain`,
`pump_head`, `specific_speed`, `suction_specific_speed`, `tip_speed`, `impeller_diameter`, `pitch_line_velocity` and
`spouting_velocity`. Twelve are definitions, where a second method would repeat the first. The other is
`colburn_coefficient`, an empirical correlation. Its form and its constant 0.023 need a second source in V3, and its error
against measurements is a question for V5.

## 3. Coverage

Measured with Python's own `sys.monitoring`, because `coverage` is not installed (decision R3). The tests are the LIQ files of
`tests/engineering`, `tests/engine` and `tests/application`: 1623 tests before V2. A branch counts once for each of its two
outcomes. A condition with several parts has a branch for each part.

| | Lines before | Lines after | Branches before | Branches after |
| --- | --- | --- | --- | --- |
| six engineering packages | 97.7 % | 99.1 % (1293 of 1305) | 89.0 % | 93.5 % (810 of 866) |
| services and records | 95.8 % | 96.6 % (4438 of 4595) | 87.9 % | 89.7 % (3473 of 3872) |

Most of the physics branches that stay open guard against a fluid model that answers one call and fails the next.

## 4. Faults put into the code

A script changed one operator, comparison, constant or condition at a time: `+` to `-`, `*` to `/`, `<` to `<=`, `and` to
`or`, a number by 5 %, 0 to 0.05, a sign, a `not`, a `sqrt`. Every test that runs the changed statement then ran.

| Packages | Faults | Caught before V2 | Caught now |
| --- | --- | --- | --- |
| six engineering packages | 2306 | 1994 (86.5 %) | 2162 (93.8 %) |
| their module constants | 57 | not measured | 30 |
| services and records | 2395 | 2015 (84.1 %) | 2218 (92.6 %) |
| their module tables, properties and constants | 502 | not measured | 430 |

Seven of the 2162 make a search run for ever; the run's time limit stopped them.

### What was not caught, and is now

- **The limits of the inputs.** The refusals had tests, but most used a value far outside. A guard that moved from 1 to 1.05
  passed. [test_liq_input_domains.py](../../../tests/engineering/test_liq_input_domains.py) states the domain of every input
  in one table, and tries just inside and just outside of each limit.
- **The paths of the solvers.** The wall-temperature search, the coolant outlet beside the fluid model's last state, the
  station where a channel is narrowest, the two-shaft balance and the turn of the characteristics had only runs that converge
  at once. [test_liq_solver_paths.py](../../../tests/engineering/test_liq_solver_paths.py) reaches them on purpose, and
  compares with closed forms.
- **One test checked half of what it says.** `test_the_exact_boundary_is_not_refused_by_rounding` names both signs of the
  rounding residual and only ever met one.
- **The typical L\* range.** Its two limits, 0.8 m and 3.0 m, could move without a failure.

In the services the gaps were of another kind: the numbers had tests, the words around them had none. A unit, a note, the
reason of an open row or the order of a table could change without a failure. The new files, by theme:

| File in `tests/` | What it checks |
| --- | --- |
| `engine/test_liq_record_domains.py` | the domain of every number a concept record holds, stated by hand |
| `application/test_liq_service_limits.py` | the limits of the inputs and records of LIQ-3 to LIQ-7 |
| `application/test_liq_display_tables.py` | unit, scale, group and step of every input and row on the pages |
| `application/test_liq_ledger_words.py` | which rows, reasons, notes and warnings the ledger shows |
| `application/test_liq_cycle_details.py` | loops, reasons and notes of the cycles, the turbines and the closure |
| `application/test_liq_wall_details.py` | the drawn and the exported wall, its channel, the analysis package |
| `application/test_liq_study_details.py` | the sensitivity study's slopes, ends, bars and progress |
| `application/test_liq_file_identity.py` | how the identity of a saved record is made; another way would make every old file look changed |

### What is still not caught: physics

144 of the 2306, and 27 of the 57 constants. None is a gap:

| Group | Number | Why it is no gap |
| --- | --- | --- |
| compared with the real code on random cases | 115 | 45 channels, 120 coolant outlets, 480 pump, turbine and balance cases, 237 walls: the same refusals, and values within 2e-6. Two exceptions are below |
| the marched nozzle flow | 25 | numerical choices of the scheme. They move the efficiency by at most 4.4e-5 and the exit wall pressure by at most 0.9 %. The grid itself, 60 against 120 cells, moves them by 8e-5 and 2.2 % |
| by reasoning | 4 | `<` against `<=` where one number decides, and the Mach number 1 that the search also finds at A/At = 1 |
| constants | 27 | tolerances, iteration limits, numbers of steps and nodes, changed by 5 % or by one |

The two exceptions place the intervals of `PumpCurve` elsewhere. With an ideal gas compressed up to 60 times, the interpolated
work then moves by up to 2e-3. For real liquids the interpolation is within 3e-7 of the direct integral: hydrogen at 21 and
28 K and methane at 112 K, from 40 to 450 bar.

### What is still not caught: services and records

177 of the 2395. They were classed by reading the code, not by a random comparison as in the physics. None changes what a
page or a file says for a record that can exist:

| Group | Number | Why it is no gap |
| --- | --- | --- |
| `<` against `<=` between two computed numbers | 51 | they differ only where both numbers are equal to the last digit |
| a condition inside an `assert` | 45 | the assert repeats, for the type checker, what the lines above it have made sure of |
| the form of the JSON text | 22 | indent, the escaping of letters that no record content has, and `allow_nan` where a record refuses such a number before |
| a case that cannot occur | 24 | for example "the throat area or the throat diameter is missing": both are there or neither is |
| the same result by another way | 24 | for example `x * side` against `x / side` where `side` is 1 or -1 |
| a number that has no weight there | 11 | for example a limit of 0.05 Pa in place of 0 for a pump's pressure rise |

Of the 502 module faults, 58 change only the step of an input box by 5 %, and 14 change a tolerance, an iteration limit or a
default value that no code uses.

### Two errors of the tool itself

- **Records kept between faults.** A helper of the tests, `test_engine_package.once()`, keeps finished records to save time.
  The first runs did not empty it between two faults. A record made with the good code then hid a fault, and one made with a
  fault could make the next fault look caught. Every result that could depend on it was repeated: six physics faults counted
  as caught were not. All six are choices of the marched nozzle flow, in the group above. The count before V2 did not change
  (234 results repeated).
- **One fault that changed a comment.** In `engine_cooling_service.py`, line 460, the script replaced the letters "or" inside a
  comment. The real change was made by hand, and a test catches it. The syntax trees of all other service faults were
  compared with the real code: each of them differs.

## 5. Units

[test_liq_unit_scaling.py](../../../tests/engineering/test_liq_unit_scaling.py) states one case of each function in SI and in
seven other systems, with other sizes of the metre, kilogram, second and kelvin. Every result has to change by its own
dimension and by nothing else, within 1e-6. All pass. The file also fails when a new public function has no case.
`combustion_pressure_ratio`, `march_nozzle` and `coolant_fluid` have no dimensional input.

One limit: `STANDARD_GRAVITY`, the rpm, the gallon and the foot are numbers in the code. The heads are therefore scaled as
energy per mass.

## 6. Defects found

Each was reproduced first, and each fix is a commit of its own.

| Defect | Effect | Commit |
| --- | --- | --- |
| the narrowest channel station was chosen without the wall thickness | with the rib between 2.6298 and 2.6389 mm, a channel with no room was refused as "two-phase region near 0.0 K" | `860e137` |
| a cooled area ratio that is not a number was accepted | it was answered as a wall cooled only to the throat | `edbee46` |
| a hole exactly as large as needed gave a warning | 528 of 2000 flows: "One hole of this diameter is 1 times the required area" | `f953ffb` |

None changes a value of a valid design.

**Seen, not changed.** With a coolant of constant properties and a channel a few micrometres wide, the refusal names a
two-phase region. The cause is that the coolant would need more than its enthalpy as speed. With a real fluid the message is
"no single-phase state".

