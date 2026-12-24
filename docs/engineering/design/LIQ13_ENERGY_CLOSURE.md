# LIQ-13: energy and pressure at the injector

Status: IMPLEMENTED (2026-12-16). Approved with the LIQ roadmap of the same day.

LIQ-3 burns the propellants as they are stored. In a real engine they reach the injector with the heat of the cooling
jacket and the work of the pumps. LIQ-13 follows that energy into the chamber, the preburner and the gas generator,
corrects the hydrogen the jacket heats, and puts the pressure the gas loses while it burns on the ledger. VAL-1 gives
the numbers this phase must move: the jacket exit of the RL10A-3-3A is 27.7 K too hot, and the ideal c* 2.7 % low.
§9 gives them after it.

LIQ-4's sizing does not change. Every new number is its own row and says which model it comes from.

## 1. Sources, as read

| | Source | Used for |
| --- | --- | --- |
| [GM] | S. Gordon and B. J. McBride, *Finite Area Combustor Theoretical Rocket Performance*, NASA TM-100785, April 1988, pp. 2-4 (Eqs. 1-6), p. 6 (sample cases), p. 13 (Table III) | pressure loss of burning in a finite area |
| [NBS] | D. H. Weitzel, W. V. Loebenstein, J. W. Draper and O. E. Park, *Ortho-Para Catalysis in Liquid-Hydrogen Production*, J. Res. NBS 60(3), March 1958, p. 221 | stored liquid hydrogen is parahydrogen |
| [VAL-1] | NASA TM-107318, as recorded in `VAL1_RL10A33A_COMPARISON.md` | the engine to compare with |

The energy balance is the first law for steady flow. It needs no source.

## 2. Parahydrogen

Freshly liquefied hydrogen is a 3:1 ortho-para mixture. It converts slowly and gives off more heat than it takes to
boil it, so an unconverted tank loses about 18 % in its first day. The answer is to convert it to the para form before
it reaches the storage vessel ([NBS] p. 221, which reports 90 to 97 % para in production). Nothing in a feed line or a
jacket converts it back in the milliseconds it spends there: conversion needs a catalyst.

Liquid hydrogen in an engine is therefore parahydrogen, at the composition it left the tank with. LIQ-9 used
CoolProp's normal hydrogen. Their enthalpy rises differ by 16 to 36 K of outlet temperature at 2 to 6 MJ/kg and
100 bar; at 20 K and 1 atm their densities differ by 0.2 %.

NASA CEA agrees. Its H2(L) reactant is at -9012 J/mol. CoolProp's normal hydrogen gives -7926 J/mol between 298.15 K
and the liquid; with the conversion heat of [NBS] (254 cal/mol) that is -8989 J/mol. The chemistry already burned
parahydrogen and only the coolant did not.

`PARAHYDROGEN` is a new fluid of the fluid domain, and the CoolProp adapter maps it to `ParaHydrogen`. `HYDROGEN` keeps
its definition and its behaviour. Both packages are frozen, so each gets a v1.1 manifest and keeps the v1.0 one as a
record, as the CEA provider did. The propellant-to-fluid table is frozen too and is not touched: LIQ-6's fluid-model
density stays as it was (0.2 %). `engineering.heat_transfer.coolant_fluid` names the fluid that a jacket heats, and
LIQ-9, the LIQ-10 expander and the VAL-1 runner all ask it.

## 3. The energy the propellants bring

### 3.1 The chamber

Take the engine between the pump inlets and the injector face. Per second:

    H_injector = H_stored + Q_jacket + sum P_pump - sum P_turbine,      dh = (Q_jacket + P_shaft)/mdot_chamber

* **Closed cycle.** The turbines take their work out of the same propellants. With eta_m P_t = sum P_pump the shaft
  term is -(1/eta_m - 1) sum P_pump: what the bearings lose. It is small and negative.
* **Gas generator.** The turbine gas is dumped, so the chamber flow keeps the work of its own pumping:
  sum over the branches of mdot_chamber (p_d - p_s)/(rho eta_p).
* **Pressure-fed.** No shaft. The tank pressure's own v dp is left out; it is below 0.05 MJ/kg of hydrogen at 30 bar.

Any propellant can be followed this way, with or without a fluid model, because only heat and work enter.

NASA CEA then solves the chamber at the reactants' own enthalpy plus dh. The frozen provider's input record already
carries such an increment; `providers.cea_liquid` adds the two calls that set it. An independent check: H2(L) plus its
own 4.471 MJ/kg gives c* 2404.548 m/s, and CEA's gaseous H2 at 298.15 K, whose enthalpy is zero, gives 2404.546.

### 3.2 What the gain is not

**The jacket takes its heat from the same gas.** The heat returns at the injector, and the gas loses it again along the
wall. So the chamber temperature and c* "as injected" are those of the gas that fills the chamber, the convention of
the report and of a measured eta_c*; the wall loss belongs to the efficiencies. An Isp "as injected" has counted the
gain and not the loss, so it is an upper limit, and the row says so.

The lower limit is the Isp "as stored". Heat dq taken at the local temperature T and returned at T_c changes the
kinetic energy at the exit by, to first order,

    dq (1 - T_e/T_c) - dq (1 - T_e/T) = dq T_e (1/T - 1/T_c) >= 0

because T <= T_c. On the RL10 point with LIQ-9's own flux along the wall the gross gain is 7.3 s and the net gain 2.2 s.
**This corrects the roadmap**, which gave the gross 8 s as the effect of the returned heat.

### 3.3 The preburner and the gas generator

LIQ-8 and LIQ-10 burned the turbine gas with stored propellants and said on the page that the real gas is hotter. Now

    dh = sum over the branches of mdot_b,burner (w_b + x_b Q/mdot_b) / sum mdot_b,burner

with w_b the work per kilogram of the pumps that branch passes, main and kick, and x_b = 1 for the coolant's branch.

* **Preburner.** Both terms. LIQ-10 already reads the jacket as upstream of the turbine. The coolant is taken as mixed
  with the rest of its branch. Pump work depends on the preburner pressure, so it is part of the gas-and-loop
  iteration of LIQ-10 §3.6.
* **Gas generator.** Pump work only: LIQ-8 feeds it from the pump discharge.

When the heat load or a pump is not known, that term is left out and the gas row says which. A stated gas stays stated.

### 3.4 The streams at the injector

LIQ-6 sized its orifices for the density recorded there. Two streams arrive otherwise:

* **The coolant's branch** arrives heated: h = h(T_in, p_in) + (Q - P_turbine)/mdot_b, where the turbine term is there
  only when that branch drives an expander. Temperature and density come from the fluid model at chamber pressure plus
  the injector drop. The part that does not cool the wall is taken at the jacket-inlet state.
* **A turbine exhaust** arrives as the gas LIQ-10 gives: rho = p gamma/(cp (gamma - 1) T). When part of the rich branch
  bypasses the preburner the mixture has no model, and the row is Unresolved.

The third row is the orifice area that passes that flow at LIQ-6's drop and Cd, with LIQ-6's own incompressible
relation. LIQ-6's result is not changed.

## 4. Two ideal expansions

LIQ-4 holds gamma constant. The ledger now also shows NASA CEA's equilibrium expansion and its expansion frozen at the
chamber, for the stored propellants, at LIQ-4's area ratio and design ambient:

    Isp(p_a) = Isp_vac - epsilon (p_a/p_c) c*/g0

They are NASA CEA's numbers and are labelled so. They bracket what finite-rate chemistry can do, and no sizing reads
them. This opens `performance_oracle`'s rule on purpose: no RocketForge field is assigned from them.

## 5. Pressure loss of burning in a finite area

[GM] Eq. 4, with negligible velocity at the injector face: p_inj = (p + rho u^2) at the end of the chamber. From there
the nozzle flow is isentropic from a total pressure p_inf. For a perfect gas, with M the subsonic Mach number at the
contraction ratio,

    p_inf/p_inj = [1 + (gamma-1)/2 M^2]^(gamma/(gamma-1)) / (1 + gamma M^2)

| A_c/A_t | gamma 1.14 | gamma 1.2 |
| --- | --- | --- |
| 1.58 | 0.9221 | 0.9194 |
| 2 | 0.9507 | 0.9489 |
| 3 | 0.9778 | 0.9769 |
| 4.27 | 0.9890 | 0.9885 |
| 6 | 0.9944 | 0.9942 |

[GM] Table III prints 0.92182 for O2/H2 at 1.58 with gamma 1.1447; the relation gives 0.92187. NASA CEA's own
finite-area solver gives 0.92187. [GM] Eq. 6 is not used: the report calls it a first estimate from three points of a
curve, and it tends to 0.974 for a large chamber where the loss must vanish.

LIQ-2's chamber pressure is what LIQ-4 sizes the throat with, so it is p_inf. The injector face then needs
p_c/(p_inf/p_inj). LIQ-6 and the pumps start from p_c, so their pressures are that difference too low. The row says
this; carrying it into LIQ-6 is a change of LIQ-6 and is not made here.

## 6. Ledger rows

New group **Energy and pressure at the injector**, after Cooling, source gate LIQ-13. All are Computed when known.

| Row | Per branch | When it does not exist |
| --- | --- | --- |
| Heat the coolant brings to the injector | | Not applicable when LIQ-6 declares no jacket on either branch and no coolant is stated. Unresolved unless LIQ-9 shows that the coolant can take the heat (LIQ-9 §3.4) |
| Shaft work left in the propellants | | Not applicable, pressure-fed |
| Enthalpy gain, storage to injector | | |
| Temperature and density at the injector, orifice area at that density | B | Not applicable when neither jacket heat nor turbine exhaust enters the branch |
| Nozzle total pressure / injector-face pressure; injector-face pressure | | |
| As stored: c*; Isp equilibrium; Isp frozen | | |
| As injected: chamber temperature; c*; Isp equilibrium, upper limit | | |

The group is always there, because the expansion and pressure rows need no new input. A record that holds it is
version 6; older records read as before. There are no new inputs.

**A cycle that does not close has no steady engine.** When LIQ-10 finds no turbine flow or no pressure, the shaft, the
gain and every "as injected" row are Unresolved and carry LIQ-10's reason. The "as stored" rows and the pressure rows
stay. A gas generator is different: the chamber flow's own pumping is known before the drive flow is, so its gain does
not wait for the turbine.

## 7. Decisions

| | Decision | Instead of |
| --- | --- | --- |
| T1 | The chamber's energy from heat and work | the coolant's temperature, which needs a fluid model and a gas reactant in CEA |
| T2 | Isp as injected shown as an upper limit, beside the lower one | one Isp that counts the heat twice, or a wall-loss model |
| T3 | Turbine gas of LIQ-8 and LIQ-10 now carries the known terms | a second set of cycle rows |
| T4 | An unknown term is left out of the turbine gas and named; in the chamber gain it makes the row Unresolved | a blocked cycle balance for want of the cooling inputs |
| T5 | LIQ-9's hot gas stays the stored-propellant gas | an outer iteration worth 2 % in T_c, inside a correlation good to tens of percent |
| T6 | Injector-face pressure as a row | a change of LIQ-6's pressures |
| T7 | No energy rows for a cycle that does not close | the jacket heat alone, as if the shaft were zero: it would describe an engine that cannot run |

## 8. Limits

Adiabatic outside the jacket; no tank heating; no v dp for a pressure-fed tank; kinetic energy neglected; the coolant
mixed with its branch; perfect gas in the pressure loss; equilibrium chemistry in a cool, rich preburner, as LIQ-8
§3.5 already warns.

## 9. The RL10A-3-3A, before and after

`run_rl10_comparison()`, NASA CEA 3.3.4 and CoolProp 8.1.0; RocketForge over NASA TM-107318, minus one. "Before" is the
first run in `VAL1_RL10A33A_COMPARISON.md` §7. No coefficient was changed for these numbers.

**Each relation on the report's own inputs:**

| Quantity | Before | After | Why |
| --- | --- | --- | --- |
| Jacket exit temperature | +12.97 % (+27.7 K) | **+0.02 % (+0.05 K)** | parahydrogen |
| Turbine exit temperature | -1.18 % | -0.12 % | parahydrogen |
| Turbine specific work | +0.30 % | +1.01 % | parahydrogen |
| Turbine torque | +0.31 % | +1.02 % | parahydrogen |
| Turbine inlet pressure, from the loop | +1.25 % | +0.92 % | parahydrogen |
| Fuel pump discharge, from the loop | +0.95 % | +0.70 % | parahydrogen |
| Ideal c*, propellants as stored | -1.1 % | -1.1 % | NASA CEA |
| Ideal c*, with the printed heat and shaft work | not computed | **+0.20 %** | §3.1 |
| Nozzle total pressure, from the printed face pressure | not computed | -0.73 % | §5 |

The chamber temperature with the printed energy is 2.0 % above the print (3296 against 3231 K). The report multiplies
that temperature by its c* efficiency of 0.9892 in its model; whether the printed 5816 R carries the factor is not
stated, so the difference is not explained here.

**The recorded concept looks worse, as VAL-1 §7.1 said it would:**

| Quantity | Before | After |
| --- | --- | --- |
| Jacket exit temperature | +6.0 % | -6.1 % (200.5 against 213.4 K) |
| Turbine exit temperature | +4.8 % | -6.1 % |
| Turbine flow | -8.6 % | **does not close**: the turbine needs 2.811 kg/s of coolant and the jacket passes 2.717 |

LIQ-9's heat is 8.6 % low on one wall temperature and two straight cones. The old fluid ran 13 % hot and hid it. With
the right fluid the expander is 3.4 % short of coolant, so its record has no turbine flow and, by T7, no energy rows.
The report's engine runs 2.747 kg/s through the turbine, so the margin is thin in the real engine as well. Nothing was
tuned to close it. The heat load is what LIQ-14 (the contour) and LIQ-15 (the wall temperature) are for. LIQ-14 has run
since: the true wall takes less heat than the cones, and the shortfall is 7.1 % (`LIQ14_NOZZLE_CONTOUR.md` §12).

## 10. What the numbers say about the roadmap

* The returned heat is worth about 2 s of Isp on this engine and not 8 (§3.2).
* The next error in line is LIQ-9's heat load. It decides now whether an expander closes at all.
* LIQ-4's single gamma is the larger part of the c* difference: -1.6 % of the -2.7 %. No phase of the roadmap removes it;
  the ledger shows CEA's values beside it.

## 11. Tests

| File | What it holds |
| --- | --- |
| `tests/engineering/test_injector_closure.py` | the two energy relations by hand; the pressure ratio against [GM] Table III, the Rayleigh line and its limits |
| `tests/providers/cea_liquid/test_heated.py` | a zero gain gives the frozen solver's numbers bit for bit; the gaseous-hydrogen check of §3.1; CEA's finite-area solver against §5 |
| `tests/application/test_engine_closure.py` | every cycle by hand with the stub provider; each missing term and its reason; the preburner's share; the streams; the rows that must not move; version 6 |
| `tests/application/test_engine_closed_cycle.py`, `test_engine_power.py` | the hand balances with the pump work in the gas |
| `tests/providers/fluid_properties/test_coolprop_provider.py` | parahydrogen is its own equation of state |
| `tests/acceptance/test_propulsion_freeze.py` | the two v1.1 manifests, and the v1.0 ones as history |

47 faults were planted, one at a time. 42 were caught at once. The five that were not (the coolant's outlet pressure,
CEA's answer that it did not converge, the order of the groups in the record, and the two new VAL-1 relations) each got
a check of their own, and all 47 are caught now.

Full suite under `.venv-qt612-prod`: 11 070 passed, 24 skipped. In the base environment, without NASA CEA and CoolProp,
the files this phase touches give 710 passed and 203 skipped.

The Engine Concept page was looked at in 1366, 1920 and 2560 px, light and dark, with six records. One defect was found
and corrected: when one branch of a row has a value and the other a reason, the page dropped the note of the first.

