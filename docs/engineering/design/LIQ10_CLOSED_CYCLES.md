# LIQ-10 — Expander and staged-combustion balance

**Status: IMPLEMENTED (2026-12-15), merged into `master` (2026-12-16).**
The owner delegated the decisions on 2026-12-13 ("kararları sen alıp iteratif
ilerle"). Each decision taken is in §9 and can be reopened.

LIQ-8 balances the gas generator, whose turbine exhaust is dumped. LIQ-10
balances the three cycles whose turbine exhaust **enters the main chamber**:
expander, staged combustion and full-flow staged combustion. They share one
difference from LIQ-8: the turbine is in series with the chamber, so its
pressure drop is added to the pump discharge.

It builds on [ENGINE_CONCEPT_DESIGN_SCOPE.md](ENGINE_CONCEPT_DESIGN_SCOPE.md)
(D3, D4), [LIQ8_POWER_BALANCE.md](LIQ8_POWER_BALANCE.md) and
[LIQ9_REGENERATIVE_COOLING.md](LIQ9_REGENERATIVE_COOLING.md).

## 1. Where it lives

| Part | Location |
| --- | --- |
| Pressure loop of one or two shafts | `rocketforge/engineering/power_cycle/closed_cycle.py` |
| Turbine expansion of a real coolant | `rocketforge/engineering/power_cycle/expansion.py` |
| Stated inputs | `rocketforge/engine/power.py` |
| Row tables, record version | `rocketforge/engine/concept.py` |
| Rows, drive gas, warnings | `rocketforge/application/analysis/engine_closed_cycle_service.py` |
| Inputs on the page | `ui/pages/EngineConceptPage.qml` (the LIQ-8 section) |

No new page. Record concept is the only action that computes. The LIQ-8 input
section is shown for every modelled cycle, with the fields that cycle uses.

## 2. Inputs

Nothing has a default. A missing input leaves the rows that need it
Unresolved and names it.

| Input | Expander | Staged | Full-flow |
| --- | --- | --- | --- |
| Pump inlet pressure and efficiency, per branch | yes | yes | yes |
| Mechanical efficiency | yes | yes | yes, both shafts |
| Turbine efficiency | yes | yes | one per turbine |
| Turbine-inlet temperature limit (optional) | yes | yes | yes |
| Preburner O/F | | one | fuel-rich and oxidiser-rich |
| Share y of the rich branch through the preburner, (0, 1] | | yes | all, by definition |
| Preburner injector drop over preburner pressure φ, (0, 1] | | yes | yes, both |
| Stated drive gas T, cp, γ (optional) | | yes | no |

The expander takes its turbine inlet from the LIQ-9 rows: jacket outlet
temperature and pressure, coolant flow.

Read from the chain as in LIQ-8 §2.1, and the injector drop of each branch
from LIQ-6.

## 3. Models

SI units. Sources, read as pages on 2026-12-15:

- **[L25]** M. Martinez-Sanchez, MIT 16.512 Rocket Propulsion, Lecture 25,
  pp. 1-11, Eqs. (1)-(3), (8)-(16).
- **[SP]** NASA SP-8107, *Turbopump Systems for Liquid Rocket Engines*, 1974
  (NTRS 19750012398), §2.1.1.4, §2.2.3, §3.1.1.1.

### 3.1 Pressures

Let p_c be the chamber pressure, Δp_i,b the LIQ-6 injector drop of branch b,
p_req,b LIQ-6's required upstream pressure, and L_b the sum of that branch's
LIQ-6 loss terms:

    L_b = p_req,b − (p_c + Δp_i,b)
    p_out = p_c + Δp_i,d            d: the branch that carries the turbine exhaust

**Every LIQ-6 loss term is read as upstream of the turbine** (Q2). No duct loss
is modelled between preburner and turbine, or between turbine and injector.
[SP] §3.1.1.1 adds preburner injector, turbine and line losses to the pump
discharge requirement in the same way.

### 3.2 Turbine gas with a constant cp

    P_t = ṁ_t η_t cp T [1 − (p_out/p_in)^((γ−1)/γ)]             [L25] Eqs. (2), (3), (8), (15)

### 3.3 Staged combustion

The preburner O/F r decides the rich side by comparison with the chamber O/F:
below it the gas is fuel-rich and the drive branch is the fuel; above it the
drive branch is the oxidiser. Equal is refused.

    fuel-rich:      ṁ_pb,f = y ṁ_f,    ṁ_pb,ox = r ṁ_pb,f
    oxidiser-rich:  ṁ_pb,ox = y ṁ_ox,  ṁ_pb,f = ṁ_pb,ox / r
    ṁ_t = ṁ_pb,ox + ṁ_pb,f

Pumps, as in [L25] Eqs. (12), (13) and Fig. 5:

- The drive branch's pump raises its **whole** flow to the preburner feed
  pressure, p_d,d = L_d + (1+φ) p_pb.
- The other branch's main pump raises its whole flow to p_req.
- A **kick pump** raises only the other branch's preburner flow from p_req to
  L_o + (1+φ) p_pb. It uses that branch's stated pump efficiency.

One equivalent turbine carries all pumps:

    η_m P_t(p_pb) = P_ox(p_pb) + P_f(p_pb) + P_kick(p_pb)

The only unknown is the preburner pressure p_pb. The turbine pressure ratio,
the pump discharges and all powers follow from it.

### 3.4 Full-flow staged combustion

Two preburners burn all the propellant. With r_f < O/F < r_o:

    ṁ_f = f + o₂/r_o,   ṁ_ox = r_f f + o₂
    f = (ṁ_f − ṁ_ox/r_o)/(1 − r_f/r_o),   o₂ = ṁ_ox − r_f f

The fuel-rich gas drives the fuel pump and exhausts into the fuel side of the
main injector; the oxidiser-rich gas drives the oxidiser pump and exhausts
into the oxidiser side. Each pump delivers its whole flow at the **higher** of
the two preburner feed pressures, so the two shafts are coupled:

    p_d,b = L_b + (1+φ) max(p_pb,f, p_pb,ox)

Two unknowns, two shaft balances. There are no kick pumps.

### 3.5 Solving the pressure loop

Write g_i(p) = η_m P_t,i − P_pumps,i. Each g_i is concave: turbine power is
concave in its own inlet pressure, and the pump powers are convex (linear, or
a maximum of linear terms). Raising the other shaft's pressure can only lower
g_i. At p = p_out every g_i ≤ 0.

For such a system Newton's method started from p = p_out rises monotonically
to the **lowest** solution. At an iterate below it, concavity gives
J d ≥ −g > 0 for the step d ≥ 0 to the solution, so J is an M-matrix there.
Therefore, if J stops being one, **no solution exists**. This gives a proof of
"does not close", not a failed search. A hydrogen pump with the real
propellant's work is slightly concave in p;
[T2_REAL_HYDROGEN_PUMP_WORK.md](T2_REAL_HYDROGEN_PUMP_WORK.md) §4.2 makes the
argument again for one shaft, and tests it for two.

The lowest solution is the design one: [SP] §2.2.3 minimises the turbine
pressure ratio to minimise pump discharge pressure. The other solution, at a
higher pressure, gives the same engine with more pump work.

**The limit is real.** [L25] p. 4 finds the same bound for an expander: below
ψ = 17.76, at p_in/p_out = 2.68, no solution exists.

### 3.6 Preburner gas

NASA CEA at r and p_pb with the trade's pair and inlet temperatures, frozen cp
and γ, as LIQ-8 §3.5. p_pb is an output, so the gas and the loop are repeated
until p_pb changes by less than 0.1 %; that takes two or three CEA calls
because the gas hardly depends on pressure:

| Pair, O/F | T at 200 / 500 bar | cp frozen | γ frozen | Condensed |
| --- | --- | --- | --- | --- |
| O₂/H₂, 0.9 | 884.4 / 884.4 K | 8 083 | 1.367 | 0 |
| O₂/H₂, 90 | 1 071.0 / 1 071.0 K | 1 223 | 1.297 | 0 |
| O₂/CH₄, 0.3 | 938.0 / 958.9 K | 3 646 / 3 685 | 1.155 / 1.149 | 1.1 % / 0.5 % |
| O₂/CH₄, 60 | 700.3 / 700.3 K | 1 074 | 1.326 | 0 |
| O₂/RP-1, 50 | 746.1 / 746.1 K | 1 075 | 1.320 | 0 |

The gateway refuses O/F above 100.

**Pump work and jacket heat.** [L25] Eq. (14) also puts both into the preburner.
LIQ-10 left them out and said so on the page. **Since LIQ-13** they are in
(`LIQ13_ENERGY_CLOSURE.md` §3.3): CEA is called at the trade's inlet
temperatures plus the enthalpy the propellants have gained. A term that is not
known is still left out, and the page names it. The table above is the gas
without them. The designer may state a gas instead.

### 3.7 Expander

The turbine inlet is the LIQ-9 jacket outlet. Its pressure is already fixed by
the coolant inlet pressure the designer stated there, so this balance has no
pressure loop: the unknown is the turbine flow, and the rest of the coolant
bypasses the turbine.

    p_in = LIQ-9 coolant outlet pressure,   p_out = p_c + Δp_i,d
    d: the coolant's branch
    p_d,d = LIQ-9 coolant inlet pressure + (L_d − jacket loss)
    ṁ_t = (P_ox + P_f)/(η_m w),   bypass = 1 − ṁ_t/ṁ_coolant

The drive branch's pump raises its whole flow to p_d,d. When ṁ_t exceeds the
coolant flow the cycle does not close at that pressure, and the rows say how
much it needs and has.

**Real gas.** Near a jacket outlet the coolant is far from an ideal gas, so
the expansion uses the fluid model. Along an isentrope dh = dp/ρ:

    w_s = ∫ dp/ρ from p_out to p_in at constant entropy,   w = η_t w_s
    h(T_out, p_out) = h(T_in, p_in) − w

The integral needs density and enthalpy only, which the fluid gateway has;
the frozen fluid contract gets no new property. A coolant without a fluid
model, a liquid turbine inlet and a two-phase exhaust are refused.

The model is the **closed** expander. A bleed expander, whose exhaust is
dumped, has no model here; LIQ-2 does not tell them apart.

### 3.8 What does not change

The chamber flow is the engine flow: nothing is dumped, so there is no Isp
penalty. Pump work and jacket heat return to the chamber with the propellant;
LIQ-4's chamber temperature and Isp do not count them (LIQ-9 §3.5). LIQ-6
sized the drive branch's orifices for the density stated there, while in these
cycles that stream arrives as a gas; the page says this under the turbine exit
pressure. **Since LIQ-13** rows of their own show the chamber with that energy
and the density of that stream; LIQ-4 and LIQ-6 still keep their values.

## 4. Ledger rows

Group **Cycle and power**, source gate LIQ-10. The keys of LIQ-7 and LIQ-8
keep their meaning. S = Stated, C = Computed. "B" = one value per branch.

| Row | Expander | Staged | Full-flow |
| --- | --- | --- | --- |
| Pump inlet pressure S, discharge C, rise C, head C, efficiency S, flow C, power C | B | B | B |
| Kick pump flow, pressure rise, power C | | B; Not applicable on the drive branch | |
| Mechanical efficiency S | 1 | 1 | 1 |
| Preburner O/F S | | 1 | B |
| Share of the rich branch through the preburner S | | 1 | |
| Preburner injector drop S | | 1 | 1 |
| Turbine inlet pressure C (staged: preburner pressure) | 1 | 1 | B |
| Turbine gas temperature C | 1 | 1, or S | B |
| Turbine gas cp, γ, condensed fraction C | | 1 (cp, γ or S) | B |
| Turbine-inlet temperature limit S | 1 | 1 | 1 |
| Turbine efficiency S | 1 | 1 | B |
| Turbine pressure ratio, exit pressure, exit temperature, power, flow, share of the engine flow C | 1 | 1 | B |
| Coolant that bypasses the turbine C | 1 | | |
| Engine flow C | 1 | 1 | 1 |
| Isp penalty of dumped exhaust | Not applicable | Not applicable | Not applicable |

## 5. Checks

Reasons that stop a value, in its row:

| Condition | Effect |
| --- | --- |
| LIQ-6 required pressure unresolved | pumps of that branch and the balance Unresolved |
| pump inlet not below the discharge | as LIQ-8 |
| preburner O/F equal to the chamber O/F, or not on its own side in full-flow | balance Unresolved |
| the loop has no solution (§3.5) | balance Unresolved, with the last pressure ratio tried |
| expander: jacket outlet not above p_out | no turbine pressure ratio, balance Unresolved |
| expander: turbine flow above the coolant flow | balance Unresolved, with both flows |

Warnings, from the record's own rows: `TURBINE_TEMPERATURE_OVER_LIMIT`,
`TURBINE_LIMIT_NOT_STATED`, `DRIVE_GAS_CONDENSED` as in LIQ-8, per turbine,
and

| Code | Condition |
| --- | --- |
| `COOLANT_INLET_ABOVE_DISCHARGE` | staged or full-flow: LIQ-9's coolant inlet pressure is above the computed discharge of that branch's pump. Since 2026-12-24 also for a gas generator (LIQ-8), whose pump delivers LIQ-6's required pressure |

## 6. The record

A record with LIQ-10 rows is **version 4**. Versions 1 to 3 are written and
read as before. Inputs the cycle does not use are kept on the page and left
out of the record.

## 7. Vehicle side (AER-6d)

The motor adds LIQ-8's drive flow to the chamber flow. In these cycles the
turbine flow is part of the chamber flow, so nothing is added and no "drive
flow missing" warning is given.

## 8. Verification

1. **Against the source**: [L25] Eq. (10) with its printed numbers. Solved
   here outside the code with γ = 1.4: minimum ψ = 17.764 at 2.681; printed
   17.76 at 2.68. The loop must close just above that ψ and refuse just below.
2. **By hand**: staged and full-flow balances recomputed from the rows.
3. **Lowest root**: compared with a scan of the pressure ratio.
4. **Expansion**: the work equals h(p_in) − h(s, p_out) from CoolProp's own
   entropy, which the code does not use; an ideal-gas stub gives §3.2.
5. **Flows**: oxidiser and fuel through the two preburners add up to the
   chamber's.
6. **Rows**: each missing input, with its reason; nothing is zero.
7. **Record**: versions 1 to 4 round-trip. **Vehicle**: no double count.
8. **Runtime**: typing solves nothing.
9. **No pinning** against a reference engine.

## 9. Decisions taken under delegation (2026-12-15)

| # | Decision | Alternative not taken |
| --- | --- | --- |
| Q1 | all three closed cycles in this phase (scope D3) | leave full-flow without a model |
| Q2 | every LIQ-6 loss is upstream of the turbine | ask which side each term is on |
| Q3 | staged: preburner pressure is the output | state it and solve for the flow |
| Q4 | expander: turbine flow and bypass are the output, the pressure comes from LIQ-9 | solve a second coolant pressure that could contradict LIQ-9 |
| Q5 | the lowest root of the loop | report both |
| Q6 | a kick pump for the minor preburner flow | pump the whole minor branch to preburner pressure |
| Q7 | full-flow: each pump at the higher feed pressure, no kick pumps | two discharges per pump |
| Q8 | one equivalent turbine for staged combustion | two turbines with a split, as in the SSME |
| Q9 | the rich side follows from the two O/F values | a separate choice |
| Q10 | preburner reactants at the trade's temperatures, said on the page. **Replaced by LIQ-13 T3**: the known terms are in | feed pump work and jacket heat into CEA |
| Q11 | coolant expansion by ∫dp/ρ | add entropy to the frozen fluid contract, or use an ideal gas |
| Q12 | closed expander only | guess between closed and bleed |
| Q13 | record version 4 when LIQ-10 rows are present | change the meaning of version 2 |
| Q14 | no stated gas for full-flow | a second set of three inputs |

## 10. Not in LIQ-10

Bleed expander, tap-off, dual expander and split expander cycles; separate
preburners per pump in staged combustion; boost pumps; duct losses and valves
around the turbine; control margin; pump speed and cavitation; turbine staging
and cooling; start transients and stability; preburner sizing; the effect of
the gas on LIQ-6's main injector.

**For the owner.** [L25] and [SP] now give a source for the pump and turbine
relations that LIQ-8 §3.6 left to Sutton ch. 10. The Sutton citation
was closed by V3 (2026-12-27; LIQ-8 §3.6). The two questions of LIQ-8 §10 (cycle schematic, Engine Design
canvas) are still open.

## 11. Implementation (2026-12-15)

The files are those of §1, plus `engine_power_service.py` (the gas, the
collector and the turbine warnings are shared with LIQ-8),
`engine_concept_service.py` and `engine_concept_controller.py` (the record, the
page's inputs per cycle), `concept_motor.py` and `vehicle_stability_service.py`
(§7), the LIQ-2 cycle notes and the navigation note.

Choices the design left open:

- The cooling rows are computed before the cycle rows, because the expander
  reads them. Their order in the ledger is unchanged.
- The preburner gas is shown also when the loop does not close: its
  temperature may be the reason.
- LIQ-2's cycle options now say that Engine Concept computes the balance;
  they said "no cycle model in this build".

| Check | File |
| --- | --- |
| [L25]'s printed bound, lowest root against a bisection for one and two shafts, flows, expansion against CoolProp's entropy, refusals | `tests/engineering/test_closed_cycle_balance.py` |
| Rows by hand for the three cycles, each missing input, warnings, version 4, the vehicle motor, the real providers | `tests/application/test_engine_closed_cycle.py` |
| The page: another cycle shows its own inputs, typing solves nothing | `tests/application/test_engine_concept_runtime.py` |

**Mutations.** 45 faults were put into the source one at a time. The tests
caught 43. One survivor left the coupling of the two shafts out of the Newton
step: the answer is the same, but 0.1 % below the closing limit that version
calls a loop open that closes. A test was added and catches it. The other
removed a guard that could never act, because a closed cycle's turbine exhausts
above the chamber pressure; the guard was removed instead.

**Full suite** (2026-12-15, PySide6 6.12.0 with NASA CEA and CoolProp):
10 791 passed, 4 skipped, 0 failed.

**Worked examples with NASA CEA and CoolProp** (no reference engine; every
input is a made-up design choice). O₂/H₂; pump efficiencies 0.75 (oxidiser) and
0.72 (fuel), mechanical 0.98, turbines 0.75 (oxidiser-side in full flow 0.70),
preburner injector drop 15 %; LIQ-6 losses as stated on that page.

| Quantity | Staged, 1 MN, 100 bar | Full-flow, 1 MN, 100 bar |
| --- | --- | --- |
| preburner O/F | 0.8, 80 % of the fuel | 0.8 and 90 |
| preburner pressure | 146.4 bar | 134.8 bar (fuel-rich), 134.5 bar (oxidiser-rich) |
| gas temperature | 789 K | 789 K, 1 071 K |
| turbine pressure ratio | 1.273 | 1.172, 1.121 |
| fuel pump discharge | 198.9 bar | 185.5 bar |
| turbine power | 25.9 MW | 20.7 MW, 4.4 MW |

The **expander** at 1 MN and 100 bar does not close: at a coolant inlet of
200 bar the turbine needs 176.9 kg/s and the jacket gives 56.7 kg/s; at
320 bar it still needs 117.7 kg/s. At 70 kN and 30 bar, cooled to A/A_t 30 with
a 700 K wall, it closes from a coolant inlet of 90 bar:

| Coolant inlet | Turbine inlet | Pressure ratio | Turbine flow of 11.35 kg/s | Bypass |
| --- | --- | --- | --- | --- |
| 80 bar | 174.9 K | 1.33 | needs 14.88 | does not close |
| 90 bar | 175.5 K | 1.56 | 10.84 | 4.5 % |
| 100 bar | 176.1 K | 1.78 | 9.20 | 18.9 % |
| 150 bar | 179.0 K | 2.89 | 7.36 | 35.1 % |

These are outputs of §3 and were compared with no engine.
