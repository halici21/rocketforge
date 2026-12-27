# V3 and V4: preparation

**Status: preparation only.** The owner has approved V1 and V2 of the [LIQ verification roadmap](LIQ_VERIFICATION_ROADMAP.md),
not V3 or V4. This note records measurements and an inventory made on 2026-12-27, so that both phases can start from numbers.
No code was changed.

## 1. V3: what each function claims as its source

S: a source with a page or equation number. P: first principles, no source needed beyond the derivation. N: no source.
"Metadata" says whether the function carries the `@source` decorator with `review="equation_read"`
([SOURCE_METADATA.md](../SOURCE_METADATA.md)). This table repeats what the code and the design documents say. **No page was
opened for it**; that is V3's own work.

| Function | Class | Claimed source | Metadata |
| --- | --- | --- | --- |
| `bell_nozzle_length` | S | NASA SP-8120 p. 12 | yes |
| `conical_nozzle_length` | P | geometry | |
| `combustion_pressure_ratio` | S | NASA TM-100785 Eq. (4) | no |
| `conical_frustum_volume`, `converging_length` | P | geometry | |
| `cylindrical_conical_chamber` | S | Sutton 9th ed. section 8.2, p. 285, Eq. 8-9 | no |
| `property_correction`, `heat_transfer_coefficient` | S | JPL TR 32-387 p. 30, Eqs. (49), (50) | yes |
| `adiabatic_wall_temperature` | S | JPL TR 32-387 p. 39, Eq. (65) | yes |
| `heat_flux`, `wall_heat`, `contour_heat` | P | definition and integration of the three above | |
| `sound_speed` | P | thermodynamic identity | |
| `channel_width`, `fin_efficiency` | P | geometry; the fin's differential equation | |
| `colburn_coefficient` | S | NASA TM-107318 pp. 120-121, without the curvature factor | yes |
| `march_channel` | S, P | the same for the film; energy and momentum balances; Colebrook-White | no |
| `coolant_fluid` | S | J. Res. NBS 60(3), 1958, p. 221, for parahydrogen | no |
| `coolant_heat_ceiling`, `coolant_outlet` | P | first law | |
| `channel_passes` | S | NASA SP-8087 Table I, p. 5, for the four routes | no |
| `orifice_sizing`, `holes_from_count`, `holes_from_diameter` | S | Sutton 9th ed. section 8.1, Eqs. 8-1, 8-2, 8-5 | no |
| `dynamic_head`, `branch_budget` | S | Sutton 9th ed. Eqs. 10-7, 11-6, 11-7, pp. 377, 423 | no |
| `march_nozzle` | P | Euler equations; checked against SP-8120 Fig. 7 | |
| `conical_wall`, `converging_wall`, `wall_segments`, `wall_points` | P | geometry; the arcs after SP-8120 pp. 9-12 | no |
| `bell_wall` | S | NASA SP-8120 p. 15, Fig. 5(a); the figure prints no equation | yes |
| `solve_loop`, `staged_split`, `full_flow_split`, `close_balance` | P | power and mass balances; MIT 16.512 Lecture 25 for the loop | no |
| `fluid_compression`, `fluid_expansion`, `turbine_expansion`, `PumpCurve` | P | isentropic work | |
| `chamber_enthalpy_gain`, `mixed_enthalpy_gain`, `pump_head` | P | first law; definition | |
| `dumped_exhaust_impulse` | P | momentum balance | |
| `net_positive_suction_head`, `specific_speed`, `suction_specific_speed`, `tip_speed` | S | NASA SP-8109 pp. 88, 6, 11, 8 | yes |
| `specific_speed_si`, `speed_at_suction_limit`, `impeller_diameter`, `pitch_line_velocity` | P | the same relations, rearranged | |
| `spouting_velocity` | S | NASA SP-8107 p. 111, Eq. (24) | yes |
| `vapour_pressure` | P | the phase change of the fluid model | |

**What V3 has to settle**

1. **The Sutton pages.** `relations.py` (LIQ-5), `hydraulics.py` and `pressure_budget.py` (LIQ-6) cite chapters 8, 10 and 11
   of the 9th edition with page numbers. LIQ-15 and LIQ-16 say that chapters 8 and 10 were not read. Both cannot stand. This
   is decision R4 and needs the book.
2. **Seven source rows have no metadata**, although a design document names the page.
3. **`colburn_coefficient` has one source.** V2 found no independent check of its form or of its constant 0.023.

## 2. V4: numerical error, measured

### 2.1 Grids and steps

Relative difference from the finest run. "Shipped" is the program's setting.

| Quantity | Case | Coarser | Shipped | Finer | Finest run |
| --- | --- | --- | --- | --- | --- |
| channel: heat | LH2, one pass | 2.6e-4 (8 nodes) | 7.5e-5 (16) | 1.6e-5 (32) | 64 |
| channel: pressure loss | LH2, one pass | 4.9e-3 | **1.4e-3** | 2.9e-4 | 64 |
| channel: pressure loss | LH2, two passes | 3.5e-3 | 9.5e-4 | 2.0e-4 | 64 |
| channel: highest gas-side wall | LH2, both | 5.7e-5 | 1.6e-5 | 1.2e-5 | 64 |
| channel: highest velocity | LH2, both | 6.8e-4 | 2.7e-4 | 9.3e-5 | 64 |
| nozzle: divergence efficiency | bell, A/A_t 40 | 4.5e-5 (30 cells) | 4.1e-6 (60) | 2.5e-6 (120) | 240 |
| nozzle: divergence efficiency | 15° cone, A/A_t 10 | 2.2e-4 | 9.6e-5 | 1.3e-5 | 240 |
| nozzle: exit wall pressure | bell, A/A_t 40 | 7.7e-4 | 6.6e-5 | 1.9e-5 | 240 |
| nozzle: exit wall pressure | 15° cone, A/A_t 10 | 1.8e-2 | **1.9e-2** | 2.7e-3 | 240 |
| wall heat, cylinder and cones | A/A_t up to 100 | 2.4e-10 (24 nodes) | 4e-15 (48) | 9e-15 (96) | 192 |
| pump work and outlet temperature | LH2, LCH4, to 450 bar | 3.6e-7 (12 steps) | 2.4e-8 (24) | 1.5e-9 (48) | 192 |
| turbine work and exit temperature | LH2, LCH4 | 1.2e-7 | 7e-9 | 5e-10 | 192 |

The pump and turbine integrations fall 16 times for half the step: fourth order, as the method should. The channel falls
between 3 and 5 times: about second order. The cone's exit wall pressure does not fall steadily, because weak shocks from the
throat corner reach the wall near the exit.

**Where the page shows more digits than the numbers carry**

| Row | Shown | Numerical error |
| --- | --- | --- |
| channel pressure loss | 0.0001 bar | about 0.004 bar in a loss of 2.8 bar |
| nozzle exit wall pressure, cone | 0.0001 bar | about 2 % |
| divergence efficiency, cone | 0.0001 | 0.0001 |

### 2.2 A root that is not the only one

The wall temperature of a channel station is where the heat from the gas equals the heat into the coolant. The search assumes
one such temperature. With methane near its critical pressure (46 bar) that is not always so. Colburn's equation takes the
film properties, and they change so fast there that a hotter wall can pass **less** heat to the coolant.

| Chamber | Methane | Inlet | Stations with two answers | Largest difference | Heat, between the runs |
| --- | --- | --- | --- | --- | --- |
| 20 bar | 20 kg/s, 120 K | 60 bar | 2 of 44 | 117 K | 1.4 % |
| 20 bar | 20 kg/s, 120 K | 70 bar | 2 of 44 | 107 K | 0.5 % |
| 20 bar | 30 kg/s, 120 K | 70 bar | 1 of 44 | 70 K | 0.7 % |
| 30 bar | 30 kg/s, 120 K | 80 bar | 2 of 44 | 77 K | 0.1 % |
| 40 and 60 bar | 40 kg/s, 120 K | 100 to 160 bar | none | | |

The station's answer then depends on where the search starts, which is the wall of the station before it. Hydrogen from 40 bar
up shows no second answer. The highest gas-side wall moved by at most 1 K in these cases. The program says nothing about it.

The heat that the coolant takes falls with the wall temperature somewhere for methane between 120 and 180 K at 50 and 60 bar
and between 120 and 150 K at 80 bar, and nowhere at 120 and 200 bar. Hydrogen falls slightly at 20 bar and 30 K. In reality
this is the region of deteriorated heat transfer, where the correlation itself is weak.

**Proposal for V4.** Look for a second root whenever the coolant's heat falls anywhere between the bulk and the wall
temperature, take the hotter wall, and say so in the row's note. This changes values, so it needs the owner's decision.

### 2.3 Tolerances

| Search | Stops at | Refuses when |
| --- | --- | --- |
| channel wall temperature | 1e-7 of the temperature | the bracket leaves the fluid model |
| channel bulk state, cell pressure | 1e-7 | two-phase, no state, or 60 passes |
| coolant outlet | 1e-9 K, then 10 J/kg | two-phase, or beyond the model |
| pump and turbine state | 1e-10 and 1e-9 of c_p T | 40 Newton steps |
| two-shaft loop | 1e-12 of the pressure | no solution exists |

### 2.4 The Mach number of the coolant

The row "Coolant Mach number there" belongs to the fastest station, and its label says so. The highest Mach number of the
channel can lie elsewhere, because the speed of sound changes. In 14 marched cases it was at most 1.3 % higher. The warning
at Mach 0.3 uses the row's value.

## 3. Not measured

- the behaviour at the edges of the fluid model in `vapour_pressure` and `fluid_expansion`, beyond the refusals that V2 tests;
- the nozzle grid with other wall angles, γ and throat radii than the three cases above;
- the constant-γ, frozen and equilibrium expansions, which belong to the frozen physics packages.
