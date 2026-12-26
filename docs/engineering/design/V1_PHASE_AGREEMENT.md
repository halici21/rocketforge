# V1: agreement between the phases of one record

Status: IMPLEMENTED on a local branch (2026-12-24). First phase of `LIQ_VERIFICATION_ROADMAP.md`, approved by the owner
the same day.

## 1. The question

Each phase from LIQ-6 to LIQ-18 takes its own stated inputs. One physical quantity can therefore stand in one record twice,
with two values. Findings C3, C5, C6 and C7 of the audit were of that kind, and the tests of the single phases could not
see them.

## 2. The balances

`audit()` in `tests/application/test_engine_agreement.py` recomputes the balances of a whole record from its rows. It calls
no RocketForge relation. It checks chamber mass, mixture ratio, chamber pressure from `m c* / A_t`, engine mass, the
pressure across each pump, pump work, shaft power, torque, pump volume flow, orifice flow, jacket mass and pressure, the
jacket outlet against the expander's turbine inlet, and the energy that reaches the chamber.

Grid of 2026-12-24, with NASA CEA and CoolProp: LOX with methane, hydrogen and RP-1, and NTO/MMH; 30, 100 and 200 bar;
1 kN, 100 kN and 2 MN; gas generator, staged, full flow, expander and pressure-fed.

| Result | Value |
| --- | --- |
| Records | 160; LIQ-5 refuses the geometry of the 20 at 30 bar and 2 MN |
| Largest error of a balance | 3·10⁻¹⁴; 2.9·10⁻⁸ in the staged hydrogen loop, which iterates on the real density |
| Expander in the grid | does not close at the grid's jacket pressure of 1.6 p_c; one that closes (75 kN, 30 bar, jacket at 3 p_c) is a test |

So the phases are joined correctly. What was missing is a check on the values the designer states.

## 3. The register

Every stated input has one class.

- **Compared**: another phase holds the same quantity, and a contradiction gives a warning or a refusal.
- **Replaces**: the input takes the place of a model on purpose, and its row says "Stated".
- **Different**: it looks like another quantity and is not the same one.
- **Alone**: no other phase holds it.

| Input | Class | Against |
| --- | --- | --- |
| LIQ-6 density, per branch | Compared, new | LIQ-16's density at the pump inlet, or the density as stored |
| LIQ-6 cooling-jacket loss | Compared | the channel's own loss, `JACKET_LOSS_DIFFERS` |
| `power.oxidiser_inlet_pressure` `power.fuel_inlet_pressure` | Compared, new | the vapour pressure of the propellant; refused at or above the discharge |
| `power.drive_pressure` | Compared | the pump discharges; refused when it is not below them |
| `power.turbine_pressure_ratio` | Compared | the design ambient, `TURBINE_EXIT_BELOW_AMBIENT` |
| `power.exhaust_impulse` | Compared, new | the heat left in the turbine exhaust |
| `power.temperature_limit` | Compared | the drive gas |
| `power.gas_temperature` `power.gas_cp` `power.gas_gamma` | Replaces | NASA CEA's gas at the drive O/F |
| `power.drive_mixture_ratio` `power.oxidiser_mixture_ratio` | Compared | the chamber O/F; a wrong side is refused |
| `power.oxidiser_pump_efficiency` `power.fuel_pump_efficiency` `power.mechanical_efficiency` `power.turbine_efficiency` `power.oxidiser_turbine_efficiency` `power.preburner_share` `power.preburner_drop` | Alone | |
| `turbopump.oxidiser_inlet_temperature` `turbopump.fuel_inlet_temperature` | Compared, new | the storage temperature of the trade |
| `turbopump.oxidiser_suction_limit` `turbopump.fuel_suction_limit` | Compared | the suction specific speed |
| `turbopump.turbine_speed` `turbopump.oxidiser_turbine_speed` | Different | the pump speeds: a gear may stand between, and its ratio is a row |
| `turbopump.oxidiser_speed` `turbopump.fuel_speed` `turbopump.oxidiser_stages` `turbopump.fuel_stages` `turbopump.oxidiser_head_coefficient` `turbopump.fuel_head_coefficient` `turbopump.turbine_diameter` `turbopump.oxidiser_turbine_diameter` | Alone | |
| `cooling.wall_temperature` | Compared | the adiabatic wall temperature and the coolant; replaced by a cooling channel |
| `cooling.throat_curvature` | Compared | the contour's wall radii |
| `cooling.cooled_area_ratio` | Compared | the nozzle exit; refused beyond it |
| `cooling.diverging_half_angle` | Compared | the half-angle of a conical nozzle |
| `cooling.coolant` | Compared | the branch that has a jacket loss in LIQ-6 |
| `cooling.coolant_share` | Different | it is a share of the chamber flow; a gas generator's pump moves more |
| `cooling.inlet_temperature` | Compared, extended | the pump discharge, and now the storage temperature when that is unknown |
| `cooling.inlet_pressure` | Compared, extended | the pump discharge, and now LIQ-6's supply when no pump exists |
| `cooling.temperature_limit` | Compared | the coolant outlet |
| `cooling.coolant_cp` | Replaces | the fluid model |
| `cooling.bartz_factor` | Alone | |
| `channel.wall_limit` | Compared | the hottest gas-side wall |
| `channel.coolant_density` `channel.coolant_viscosity` `channel.coolant_conductivity` | Replaces | the fluid model |
| `channel.inlet_area_ratio` `channel.route` `channel.channels` `channel.rib` `channel.chamber_depth` `channel.throat_depth` `channel.end_depth` `channel.wall_thickness` `channel.wall_conductivity` `channel.roughness` | Alone | |
| `contour.upstream_radius` `contour.downstream_radius` | Compared | the throat curvature of the cooling estimate |
| `contour.initial_angle` `contour.exit_angle` | Compared | the wall pressure along the nozzle and the stated η_CF |
| `envelope.nozzle_half_angle` | Compared | the cone of the cooling estimate |
| `envelope.shape` `envelope.bell_fraction` `envelope.forward_length` `envelope.radial_allowance` | Alone | |

Computed values that look alike and differ by definition:

| Pair | Why | Seen in the grid |
| --- | --- | --- |
| Ideal Isp of LIQ-4 and the equilibrium Isp of LIQ-13 | LIQ-4 holds the frozen chamber γ | up to 3.3 % with hydrogen; up to 12.8 % with the others, at 30 bar in sea-level air, where the back pressure takes most of the thrust; 3 to 4 % there at 200 bar |
| c* of LIQ-4 and LIQ-13 | the same | up to 1.0 % with hydrogen, 2.5 % with NTO/MMH |
| Chamber pressure of LIQ-4 and the injector-face pressure | the gas loses total pressure by burning | LIQ-13 §4 |
| Density at the pump inlet and at the orifice | LIQ-6 has one density per branch | see §6 |

## 4. New rows

In the group "Energy and pressure at the injector", for each branch. A record without them still loads.

| Row | Meaning |
| --- | --- |
| `stored_vapour_pressure` | at the trade's storage temperature, by bisection on the fluid model's phase (LIQ-16's relation) |
| `stored_density` | at that temperature and the supply pressure: the pump inlet, or LIQ-6's required pressure without a pump |

Both need a fluid model: oxygen, methane and hydrogen (as parahydrogen). For other propellants they are Unresolved and
nothing is compared.

## 5. New warnings

None of them changes a result or stops a record. The limits were fixed before the checks ran.

| Code | When |
| --- | --- |
| `DENSITY_DIFFERS_FROM_FLUID_MODEL` | LIQ-6's density is more than 5 % from the model. A constant-density pump's power goes with 1/density. A pressure-fed coolant may be stated as it is injected |
| `PUMP_INLET_NOT_LIQUID` | the propellant is a gas at the pump: LIQ-16 refuses it at the stated inlet temperature, or, without that input, the inlet pressure is below the vapour pressure as stored |
| `PUMP_INLET_BELOW_STORAGE_TEMPERATURE` | the pump inlet is more than 1 K colder than the storage |
| `COOLANT_INLET_BELOW_STORAGE_TEMPERATURE` | the coolant inlet is, and the pump discharge temperature is not known |
| `COOLANT_INLET_ABOVE_SUPPLY` | pressure-fed, and the coolant enters above the pressure LIQ-6 asks from the tank |
| `EXHAUST_IMPULSE_ABOVE_ENERGY_LIMIT` | the stated Isp of the dumped exhaust is above `(2 cp T_exit)^½ / g₀`: all its heat turned into speed, with constant cp |

A pump inlet warmer than the storage is not reported. NASA TM-107318 prints one: the RL10A-3-3A takes its oxygen at 97 K.

What they show, on the LOX/methane gas generator of the tests (1 MN, 100 bar):

| Stated | Before | Now |
| --- | --- | --- |
| Methane at 900 kg/m³ (real 421) | fuel pump 2.27 MW in place of 4.99 MW, silent | warning |
| Fuel pump inlet at 0.2 bar (boils at 1.0 bar) | a liquid pump of 5.10 MW, silent | warning |
| Exhaust at 500 s | the engine gains 9.0 s by dumping gas, silent | warning, limit 243 s |

The records of the RL10A-3-3A, the F-1 and the SSME get no new warning.

## 6. Left open

- **One density per branch.** A pump inlet and an orifice at high pressure do not have the same density. For hydrogen
  stored at 20.27 K the model gives 71.1 kg/m³ at 3 bar and 81.0 kg/m³ at 120 bar, 14 % more; for methane at 111.6 K it
  is 422.6 and 432.6 kg/m³. LIQ-6 would need two densities.
- **Stated replacements** (`coolant_cp`, the drive gas, the channel's properties) are not compared with the model they
  replace.
- **Propellants without a fluid model** (RP-1, MMH, NTO and the others) are compared with nothing.
- A bell nozzle whose contour is not stated is cooled as a cone (LIQ-9).
