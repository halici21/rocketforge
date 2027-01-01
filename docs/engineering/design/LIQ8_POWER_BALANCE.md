# LIQ-8 — Power balance: pressure-fed and gas generator

**Status: IMPLEMENTED (2026-12-15), merged into
`master`.** The implementation and its checks are in §11. The owner delegated the
decisions on 2026-12-13 ("kararları sen alıp iteratif ilerle"). Each decision
taken is in §9 and can be reopened. The textbook equation numbers are still
to be confirmed (§3.6).

LIQ-8 fills the **Cycle and power** group of the LIQ-7 concept ledger. For a
pump-fed engine with a gas-generator cycle it computes the pump head and
power per branch, the turbine drive, the gas-generator flow that closes the
balance, and what dumping that flow costs in specific impulse. For a
pressure-fed engine every row stays Not applicable. Every other cycle stays
Unresolved (scope D3).

It builds on [ENGINE_CONCEPT_DESIGN_SCOPE.md](ENGINE_CONCEPT_DESIGN_SCOPE.md)
(D3, D4, D7) and [LIQ7_ENGINE_CONCEPT_RECORD.md](LIQ7_ENGINE_CONCEPT_RECORD.md).

## 1. Where it lives

| Part | Location |
| --- | --- |
| Relations: head, pump power, turbine work, the closed balance | `rocketforge/engineering/power_cycle/gas_generator.py` |
| Stated inputs, row table, JSON | `rocketforge/engine/concept.py`, `rocketforge/engine/power.py` |
| Turbine gas, rows, warnings | `rocketforge/application/analysis/engine_power_service.py` |
| Inputs on the page | `ui/pages/EngineConceptPage.qml` |

**No new page.** The scope (§3) says later phases fill terms in the existing
ledger. The stated inputs get their own section in the page's Record panel,
shown only when the engine is pump-fed with a gas generator.

**One action.** Record concept computes the balance and records it. It is
the only caller. For a gas-generator engine whose gas-generator O/F and
pressure are both stated it makes one NASA CEA call, even when another input
is missing or the gas is stated (§3.5); in every other case it makes none.
Editing an input computes nothing and marks the concept stale, as in LIQ-7 §7.

## 2. Inputs

### 2.1 Read from the chain

| Quantity | Source |
| --- | --- |
| chamber flow per branch, ṁ_c,b | LIQ-4 |
| ideal Isp at the design ambient | LIQ-4 |
| design ambient pressure | LIQ-4 operating point |
| propellant density, ρ_b | LIQ-6 (stated or CoolProp) |
| required upstream pressure, p_d,b | LIQ-6 ledger |
| reactants and their temperatures | LIQ-3 candidate, LIQ-4 operating point |

**LIQ-6's required upstream pressure is the pump discharge pressure.** LIQ-6
puts that pressure at the branch's own reference point: a pump discharge or
a tank outlet, as the designer's loss terms define it. For a pump-fed engine
this phase reads it as the pump discharge, so the LIQ-6 loss terms must
cover pump discharge to injector. The page says this. When LIQ-6 has an
unresolved loss term there is no required pressure, and the pump rows are
Unresolved with LIQ-6's reason.

### 2.2 Stated on the concept page

Nothing has a default. A missing input leaves the rows that need it
Unresolved and names it.

| Input | Symbol | Domain |
| --- | --- | --- |
| Pump inlet pressure, per branch | p_i,b | > 0 |
| Pump efficiency, per branch | η_p,b | (0, 1] |
| Mechanical efficiency, turbine to pumps | η_m | (0, 1] |
| Turbine efficiency | η_t | (0, 1] |
| Turbine pressure ratio, inlet over outlet | PR | > 1 |
| Gas-generator O/F | r_g | > 0 |
| Gas-generator pressure | p_g | > 0 |
| Turbine-inlet temperature limit (optional) | T_lim | > 0 |
| Exhaust specific impulse (optional) | I_e | ≥ 0 |
| Turbine gas stated instead of CEA (optional): T, cp, γ | T_g, cp, γ | > 0, > 0, > 1; all three or none |

A value outside its domain refuses the record, as η_c\* does in LIQ-7.

## 3. Models

SI units. `b` is a branch, oxidiser or fuel.

### 3.1 Pumps

    Δp_b = p_d,b − p_i,b
    H_b  = Δp_b / (ρ_b g0)
    ṁ_p,b = ṁ_c,b + ṁ_g,b
    P_b  = ṁ_p,b Δp_b / (ρ_b η_p,b)

The gas-generator flow passes through the pumps (scope D3.3). The density is
constant through the pump. That is a good approximation for dense liquids
and a poorer one for liquid hydrogen, whose compressibility is neglected; the
page states this. Since 2026-12-22 a hydrogen pump whose inlet temperature is
stated takes the real propellant's work instead
([T2_REAL_HYDROGEN_PUMP_WORK.md](T2_REAL_HYDROGEN_PUMP_WORK.md)).

### 3.2 Gas generator and turbine

    ṁ_g,ox = ṁ_g r_g/(1 + r_g),   ṁ_g,f = ṁ_g/(1 + r_g)
    w_t = η_t cp T_g [1 − PR^(−(γ−1)/γ)]
    P_t = ṁ_g w_t
    p_exit = p_g / PR
    T_exit = T_g − w_t / cp

The turbine inlet pressure is the gas-generator pressure: no duct loss is
modelled.

### 3.3 The balance, closed in one step

    η_m P_t = P_ox + P_f

With k_b = Δp_b/(ρ_b η_p,b), the power per unit flow of each pump, and x_b
the branch's share of the gas-generator flow:

    ṁ_g = Σ k_b ṁ_c,b / (η_m w_t − Σ k_b x_b)

The balance is linear in ṁ_g, so no iteration is needed. When the
denominator is zero or negative, each kilogram of drive gas costs the pumps
more than it gives the turbine. The balance then has no solution and the rows
are Unresolved with that reason.

### 3.4 What dumping the flow costs

LIQ-4 sizes the chamber to give the target thrust F alone. The
gas-generator flow is added on top:

    ṁ_engine = ṁ_c + ṁ_g
    Isp_engine = (Isp_c ṁ_c + I_e ṁ_g) / (ṁ_c + ṁ_g)
    penalty = Isp_c − Isp_engine

Isp_c is LIQ-4's **ideal** Isp, so Isp_engine is ideal too. I_e is the
exhaust's specific impulse, stated by the designer. Zero is a valid statement
("the exhaust gives no thrust") but is never assumed: without it, the engine
Isp and the penalty are Unresolved.

The chamber is not resized for the exhaust thrust ṁ_g I_e g0. The engine's
total thrust is then above the LIQ-2 target by that amount; the ledger keeps
the chamber as LIQ-4 sized it.

### 3.5 Turbine-drive gas

The gas comes from NASA CEA at r_g and p_g, with the pair and inlet
temperatures the trade used, through the existing gateway. The ledger takes
the **frozen** cp and γ at the gas-generator state (decision P5): the turbine
passage is short, and the frozen pair is what a constant-composition
expansion uses. They satisfy cp − cv = R, which the gateway checks.

The scope required a test that CEA accepts gas-generator mixture ratios.
Measured at 50 bar with the catalogue temperatures, on 2026-12-24 with CEA
provider v1.2 (v1.1 counted soot as gas and gave 26 % – 11 % carbon for
O₂/RP-1; it refused the first three NTO rows):

| Pair | O/F tried | Result |
| --- | --- | --- |
| O₂/H₂ | 0.5 – 1.1 | solved; 495 – 1 069 K; frozen and equilibrium γ agree to 1e-6 |
| O₂/RP-1 | 0.25 – 0.6 | solved; 1 107 – 1 317 K; condensed carbon 45 % – 25 % by mass; cp frozen 3 064 – 2 698, equilibrium 8 716 – 10 038 J/(kg K) |
| O₂/CH₄ | 0.2 – 0.6 | solved; 730 – 1 108 K; condensed carbon 7 % – 14 % by mass |
| NTO/MMH | 0.05, 0.1, 0.3 | solved; 1 205 – 1 349 K; condensed carbon 8 % – 3 % by mass |
| NTO/A-50 | 0.05, 0.1 | solved; 1 208, 1 241 K; condensed carbon 2 % by mass |
| NTO/A-50 | 0.3 | solved; 1 348 K |

Where the gateway refuses, the gas rows are Unresolved with its message and
the designer may state the gas instead. No check was relaxed: R is now the
gas constant of the gas moles.

**Limits of the CEA gas.** CEA assumes chemical equilibrium. A fuel-rich
hydrocarbon gas-generator gas may not reach it; the size of that difference
is not known here and is not claimed. Where CEA reports condensed carbon,
the expansion still treats the mixture as one ideal gas; the page warns and
gives the mass fraction.

**Pump work (since LIQ-13).** The generator is fed from the pump discharge, so
the propellants bring the work of their pumps. CEA is called with that enthalpy
added, the gas row gives its size, and a pump that is not known is left out and
named (`LIQ13_ENERGY_CLOSURE.md` §3.3). The table above is the gas without it.

**Stated gas.** When the designer states T, cp and γ, those rows are Stated
and drive the balance. If r_g and p_g are stated and CEA is available, its
values are shown beside them, as a comparison only.

**Shown at all times** (scope D7): under the three gas rows the page names the
model, the equilibrium assumption and the frozen composition. These lines are
not in a tooltip.

### 3.6 Source: Sutton & Biblarz, 9th ed., ch. 10

Confirmed from the book for V3 (2026-12-27):

| Relation | Place |
| --- | --- |
| turbine power equals the pump powers and the losses | p. 376, Eq. 10-3 |
| pump efficiency = ρ Q ΔH / P_p, in consistent units with g₀ | p. 386, Eq. 10-16 |
| turbine power = η ṁ cp T₁ [1 − (p₂/p₁)^((k−1)/k)] | p. 389, Eqs. 10-17, 10-18 |

The relations also follow from the steady-flow energy balance for an
incompressible pump and an ideal-gas turbine with constant cp.

## 4. Ledger rows

Group **Cycle and power**, source gate LIQ-8. C = Computed, S = Stated.

| Row | Per branch | State when known |
| --- | --- | --- |
| Pump inlet pressure | yes | S |
| Pump pressure rise | yes | C |
| Pump head | yes | C |
| Pump efficiency | yes | S |
| Pump flow | yes | C |
| Pump power | yes | C |
| Mechanical efficiency | | S |
| Gas-generator O/F, pressure | | S |
| Turbine-drive gas temperature, cp, γ | | C (CEA) or S |
| Condensed mass fraction of the drive gas | | C; Not applicable for a stated gas |
| Turbine-inlet temperature limit | | S |
| Turbine efficiency, pressure ratio | | S |
| Turbine exit pressure, temperature | | C |
| Turbine power | | C |
| Turbine-drive flow, its share of the total | | C |
| Engine flow, chamber and turbine drive | | C |
| Exhaust specific impulse | | S |
| Engine Isp with dumped exhaust (ideal) | | C |
| Isp penalty of dumped turbine exhaust | | C |

The eight LIQ-7 row keys keep their names. For pressure-fed, open or
not-yet-modelled cycles, every row takes the state of the LIQ-7 §4.4 table.

## 5. Checks

Reasons that stop the balance appear in the rows:

| Condition | Effect |
| --- | --- |
| p_i,b ≥ p_d,b | no pressure rise: that branch's rows and the balance are Unresolved |
| p_g ≥ a pump's discharge pressure | the pump cannot feed the gas generator: the balance is Unresolved |
| denominator of §3.3 ≤ 0 | the balance has no solution: Unresolved |

Conditions that do not stop it are warnings under the ledger:

| Code | Condition |
| --- | --- |
| `TURBINE_TEMPERATURE_OVER_LIMIT` | T_g > T_lim |
| `TURBINE_LIMIT_NOT_STATED` | the balance is computed and no limit is stated |
| `TURBINE_EXIT_BELOW_AMBIENT` | p_exit < design ambient: the exhaust cannot leave the engine |
| `DRIVE_GAS_CONDENSED` | CEA reports a condensed mass fraction above zero |

The warnings are derived from the record's own rows, so a loaded record
shows the same ones.

## 6. The record

Schema `rocketforge.engine-concept`. A record that holds power inputs is
**version 2**; a record without them is written as version 1, byte for byte
as LIQ-7 writes it. The reader accepts both and refuses a record whose
version does not match its content. The stated inputs are in the record and
in its fingerprint, so an edited input makes the concept stale.

## 7. Vehicle side (AER-6d)

The vehicle motor takes its propellant mass from the concept. A
gas-generator engine also burns the drive flow, so the mass becomes

    m_p = (ṁ_c + ṁ_g) t_b

when the drive flow is known. For a pump-fed concept whose drive flow is
Unresolved, the motor is still built from the chamber flow and the page says
the drive flow is missing. The thrust stays the chamber's: the exhaust thrust
is not added.

SYS-1 (propellant inventory) still loads the chamber flow only. Feeding the
drive flow into it changes an accepted gate and is left for the owner.

## 8. Verification

1. **By hand.** One complete balance worked outside the code, with every
   intermediate value.
2. **Closure.** For random valid inputs, η_m P_t equals the pump power sum,
   and each pump's flow equals chamber plus drive flow.
3. **Limits.** Zero pressure rise needs no drive flow; the drive flow grows
   without bound as the denominator approaches zero, then refuses.
4. **Direction.** More chamber pressure, lower pump or turbine efficiency
   each raise the drive flow; a hotter gas lowers it.
5. **Rows.** One test per missing input: its row and the rows that need it
   are Unresolved and name it; nothing is zero.
6. **CEA** (`.venv-cea`): the §3.5 table's solved and refused points.
7. **Record.** Versions 1 and 2 round-trip; the LIQ-7 fixtures load
   unchanged.
8. **Runtime.** Browsing and editing call no solver; one press of Record
   calls the provider once.
9. **No pinning** against a reference engine.

## 9. Decisions taken under delegation (2026-12-15)

| # | Decision | Alternative not taken |
| --- | --- | --- |
| P1 | no new page; the inputs sit in the concept page's Record panel | a Power Balance page |
| P2 | Record concept computes the balance | a separate Compute action with its own staleness |
| P3 | LIQ-6's required upstream pressure is the pump discharge | a second, stated discharge pressure |
| P4 | a mechanical efficiency is stated apart from the turbine's | fold it into η_t without saying so |
| P5 | frozen cp and γ from CEA | equilibrium values |
| P6 | turbine inlet pressure = gas-generator pressure | a stated duct loss |
| P7 | the exhaust Isp is stated or the penalty is Unresolved | assume zero exhaust thrust |
| P8 | the chamber is not resized for the exhaust thrust | iterate with LIQ-4 |
| P9 | the engine Isp is on the ideal basis only | also apply the LIQ-7 correction factors |
| P10 | stated T, cp and γ come together | let one value override CEA's |
| P11 | a failed check leaves rows Unresolved and the concept still records | refuse the whole record |
| P12 | record version 2 only when power inputs are present | version 2 for every record |
| P13 | the vehicle motor counts the drive flow when it is known | leave AER-6d unchanged |
| P14 | the cp − cv = R check on NTO/hydrazine gas is not relaxed | accept the refused states |
| P15 | no cycle schematic in this phase; the question is in §10 | draw one before the owner has seen the ledger |
| P16 | the Record action, its message and the issue count stay in view below the scrolling inputs | leave them at the end of the inputs, out of view at 1366 × 768 |

## 10. Not in LIQ-8

Expander, staged and tap-off cycles (LIQ-10), boost pumps, pump speed,
specific speed, NPSH and cavitation, turbine staging, gearing, the
gas-generator injector, start transients, turbine-exhaust nozzle design and
turbopump mass.

**For the owner.** Scope D8 asks for two questions now that pumps and a
turbine have a model:

1. Should the concept page show a cycle schematic with these rows on it?
2. Should the Engine Design canvas read the concept? That would remove
   `MockEngineData.qml` from any view that shows concept data.

Neither is started.

## 11. Implementation (2026-12-15)

The files are those of §1, plus `engine_concept_service.py` and
`engine_concept_controller.py` (the record, the page's inputs, staleness),
`engine/concept_motor.py` and `vehicle_stability_service.py` (§7), and the
navigation note.

Choices the design left open:

- Reasons that block the balance are collected in the **turbine-drive flow**
  row. The rows that only follow from it point there.
- Power inputs stay on the page when the engine is changed to another cycle,
  but they are neither checked nor recorded then.
- `DRIVE_GAS_CONDENSED` uses the thermochemistry page's reporting threshold
  (1e-6 by mass), not zero, so a numerical trace does not warn.
- On the vehicle side a missing drive flow raises `CONCEPT_DRIVE_FLOW_MISSING`.

| Check | File |
| --- | --- |
| Balance by hand, closure over 400 seeded cases, limits, directions | `tests/engineering/test_gas_generator_balance.py` |
| Rows by hand from the upstream records, each missing input, warnings, stated gas, versions, staleness, CEA points | `tests/application/test_engine_power.py` |
| Drive flow in the vehicle's propellant mass | `tests/engine/test_concept_motor.py` |
| The page: typing solves nothing, one Record makes one call | `tests/application/test_engine_concept_runtime.py` |

**Mutations.** 23 faults were put into the source one at a time: the head
without g0, pump efficiency on the wrong side, turbine and mechanical
efficiency dropped, swapped O/F shares, the drive gas's own pumping cost
ignored, equilibrium instead of frozen cp and γ, an assumed zero exhaust Isp,
each check inverted or removed, the drive flow left out of the propellant.
The tests caught all 23.

**Full suite** (2026-12-15, PySide6 6.12.0 with NASA CEA and CoolProp):
10 657 passed, 4 skipped, 0 failed.

**Worked example with NASA CEA** (not a reference engine; every input is a
made-up design choice). O₂/H₂, 1 MN, chamber 100 bar, gas generator at O/F 0.9
and 80 bar, turbine pressure ratio 20:

| Quantity | Value |
| --- | --- |
| drive gas | 884.4 K, cp 8 083 J/(kg K), γ 1.3672 |
| pump power, oxidiser / fuel | 3.43 MW / 17.68 MW |
| turbine power | 21.55 MW |
| drive flow | 9.09 kg/s, 3.09 % of the engine flow |
| Isp with the exhaust at a stated 150 s | 351.7 s, a penalty of 6.4 s |
