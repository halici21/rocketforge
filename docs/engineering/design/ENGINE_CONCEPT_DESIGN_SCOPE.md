# Engine concept design — scope and order of work

**Status: ACCEPTED (2026-12-13). Proposed 2026-12-05; the owner reviewed
the nine decisions (§9) one at a time and accepted all nine; §11 records
each answer with its settled sub-questions. Nothing is implemented. The
next step is the LIQ-7 design document (§10).**

This document sets the scope of the next phase: turning the liquid-engine
design chain into an engine concept. It names what a concept is, which
missing models are needed, in what order, and what stays out. It proposes
no equation in detail. Each phase it lists gets its own design document,
like LIQ-2 to LIQ-6, before any code is written.

## 1. Where the chain stands

The application already has two design chains. Each step reads an accepted
upstream result and states what it does not do.

| Step | Page | What it gives | Design document |
| --- | --- | --- | --- |
| LIQ-2 | Engine Requirement | thrust, environment, burn time, pair, Pc, O/F, feed, cycle as **intent** | [LIQ2](LIQ2_ENGINE_REQUIREMENT.md) |
| LIQ-3 | Propellant Trade | the pairs side by side at one operating point; one chosen | [LIQ3](LIQ3_PROPELLANT_TRADE.md) |
| LIQ-4 | Thrust Chamber Sizing | ideal flows, throat and exit areas | [LIQ4](LIQ4_THRUST_CHAMBER_SIZING.md) |
| LIQ-5 | Combustion Chamber Geometry | chamber volume, diameter, L\* | [LIQ5](LIQ5_COMBUSTION_CHAMBER_GEOMETRY.md) |
| LIQ-6 | Injector & Feed Pressure | injector areas and velocities, pressure ledger | [LIQ6](LIQ6_INJECTOR_FEED_PRESSURE.md) |
| SYS-1 | Propellant Inventory | loaded mass per branch | [SYS1](SYS1_PROPELLANT_INVENTORY.md) |
| SYS-2 | Tank Geometry & Packaging | tank volumes and internal geometry | [SYS2](SYS2_TANK_GEOMETRY_PACKAGING.md) |
| SYS-3 | Propellant Management | outlet-management intent, volume books | [SYS3](SYS3_PROPELLANT_MANAGEMENT.md) |
| SYS-4 | Tank Pressurization | regulated and blowdown pressurant | [SYS4](SYS4_TANK_PRESSURIZATION.md) |
| SYS-5 | Feed Network | tank-to-injector hydraulics, closed on LIQ-6 and SYS-4 | [SYS5](SYS5_FEED_NETWORK.md) |

What every step lists as *not* done is the same short list. It is the gap
between a chain of results and an engine concept:

1. **The power cycle.** LIQ-2 records gas generator, expander, staged
   combustion and full-flow staged combustion as intent. No cycle has a
   model, no pump or turbine power is computed, and no gas-generator or
   preburner flow exists. SYS-1 and SYS-4 leave cycle flows and warm-gas
   pressurization open for the same reason.
2. **Cooling.** No heat flux, no coolant temperature rise and no
   cooling-jacket pressure drop is computed. LIQ-6 and SYS-5 carry the jacket
   loss as a stated or unresolved term.
3. **Mass and envelope.** No engine mass, length or diameter beyond the
   thrust chamber's own throat, exit and chamber dimensions.
4. **A concept record.** Nothing reads the accepted steps together and
   says what this engine is, which terms are computed, which are stated and
   which are open.

## 2. What an engine concept is here

A concept is **one closed record** of a liquid engine at its design point.
It references the accepted results of the chain, adds the cycle, cooling
and mass terms, and keeps one ledger in which every term is in exactly one
of four states:

| State | Meaning |
| --- | --- |
| Computed | a model in this build produced it, from inputs that are current |
| Stated | the designer entered it; the record says so |
| Unresolved | needed and not known; never shown as zero |
| Not applicable | the architecture has no such term (a pressure-fed engine has no turbine) |

A concept is not an optimisation, a recommendation or a ranking. It makes
no claim that the engine can be built. It shows what follows from the
inputs and what is still open. This is the rule LIQ-6 already follows:
"Unresolved is never zero."

## 3. Proposed phases

The order follows dependencies. A phase starts only when the owner accepts
its own design document.

| Phase | Name | Needs | Gives |
| --- | --- | --- | --- |
| **LIQ-7** | Engine concept record | LIQ-2…LIQ-6, SYS-5 if present | one ledger; cycle, cooling and mass as explicit open terms; staleness from every upstream record |
| **LIQ-8** | Power balance: pressure-fed and gas generator | LIQ-7, LIQ-6 pressure ledger | pump head and power per branch, turbine power, GG flow, the GG's share of the total flow, and the delivered-Isp penalty of dumping it |
| **LIQ-9** | Regenerative cooling, first order | LIQ-4, LIQ-5, CEA transport properties | throat and chamber heat flux by one stated correlation, total heat load, coolant temperature rise, a check against a stated coolant limit |
| **LIQ-10** | Expander and staged-combustion balance | LIQ-8, LIQ-9 | expander turbine drive from the LIQ-9 heat load; preburner flow and pressure for staged combustion |
| **LIQ-11** | Mass and envelope | LIQ-7…LIQ-10 | engine length and diameter from the sized geometry; mass as stated or by a chosen source (decision D6) |
| **LIQ-12** | Cycle schematic and the Engine Design canvas (asked on 2026-12-16; the questions D8 set aside) | LIQ-7…LIQ-11 | the recorded cycle drawn with its ledger rows; the canvas reading the record instead of sample values |
| **LIQ-13** | Energy and pressure at the injector (roadmap of 2026-12-16, [§11](#11-decision-record) R1) | LIQ-7…LIQ-10, NASA CEA | jacket heat and pump work followed into the chamber and the preburner; CEA's equilibrium and frozen Isp; the pressure the gas loses by burning |
| **LIQ-14** | Nozzle contour (roadmap of 2026-12-16, [§11](#11-decision-record) R1) | LIQ-4, LIQ-5, LIQ-9, LIQ-11 | one wall from the injector face to the exit; its area, length and heat; the divergence efficiency from a two-dimensional flow |
| **LIQ-15** | Cooling channel (roadmap of 2026-12-16, [§11](#11-decision-record) R1) | LIQ-9, LIQ-14 | wall temperature on both sides, coolant temperature and pressure station by station; the jacket loss computed and set beside LIQ-6's |
| **LIQ-16** | Turbopump, first order (roadmap of 2026-12-16, [§11](#11-decision-record) R1) | LIQ-8, LIQ-10, the fluid model | specific speed, impeller tip speed and diameter, NPSH available and suction specific speed per pump; torques; the turbine's velocity ratio; the real propellant's head and discharge temperature set beside the power balance's |
| **LIQ-17** | Sensitivity (roadmap of 2026-12-16, [§11](#11-decision-record) R1) | LIQ-7…LIQ-16 | for any computed row, the elasticity against each stated input of the concept page, checked at two steps; the row at both ends of a range the designer states; the record itself unchanged |
| **VAL-3** | The F-1 and the 1973 SSME beside the chain (roadmap of 2026-12-16, [§11](#11-decision-record) R1) | LIQ-8, LIQ-10, LIQ-16 | every printed pump, turbine and loop value beside the program's, step by step, without a verdict ([VAL3](VAL3_F1_SSME_COMPARISON.md)) |
| **T2** | The real hydrogen head in the power balance (LIQ-16 §9 T2, reopened by the owner on 2026-12-22 after VAL-3) | LIQ-8, LIQ-10, LIQ-16 | every cycle closes by hand on the real work; other propellants keep their rows value for value ([T2](T2_REAL_HYDROGEN_PUMP_WORK.md)) |
| **LIQ-18** | Analysis package (roadmap of 2026-12-16, [§11](#11-decision-record) R1) | LIQ-7…LIQ-15 | wall, edge conditions, gas and cooling channel of a recorded concept as CSV and JSON; every rebuilt table checked against the record; the files read back as the same values ([LIQ18](LIQ18_ANALYSIS_PACKAGE.md)) |

LIQ-7 comes first on purpose. It needs no new physics. It shows a complete
concept at once, with the missing terms marked Unresolved, and every later
phase fills terms in an existing ledger instead of adding a new page.

## 4. Models: what each phase is allowed to use

Every relation is cited to an edition, chapter and equation number in the
phase's own design document. The project's textbook source is Sutton &
Biblarz, *Rocket Propulsion Elements*, 9th ed., already used by LIQ-1 to
LIQ-6 and SYS-4. Chapter numbers below are where the topic is treated. The
phase documents must confirm the equation numbers from the book. *(Done in V3,
2026-12-27: [V3_SOURCES.md](V3_SOURCES.md).)*

| Topic | Source | Rule |
| --- | --- | --- |
| Pump power, head | Sutton & Biblarz 9th ed., ch. 10 | pump efficiency is **stated**, never defaulted |
| Turbine power from gas expansion | same | turbine efficiency and pressure ratio are **stated** |
| Turbine-drive gas (GG, preburner) | NASA CEA through the existing thermochemistry gateway | at a stated GG or preburner O/F and pressure; the turbine-inlet temperature limit is stated |
| Heat flux | one named correlation (Bartz is the usual one), with its stated scope | labelled a correlation; no "accuracy" claim |
| Coolant properties | CoolProp through the existing fluid-property gateway | the coolant state is shown with its source |
| Delivered performance | the LIQ-4 ideal result | see decision D7 |

No model is tuned against a reference engine. The DB-4A result still
holds: the database's delivered engine ratings cannot check an ideal
model.

## 5. The role of the Propulsion Database

The database holds 22 configurations and 195 assertions. Counted from
`rocketforge/data/evidence/engines/reference_engines.json` on 2026-12-05:

| Field | Assertions | Configurations or subjects |
| --- | --- | --- |
| `performance.chamber_pressure` | 13 | 10 |
| `nozzle.area_ratio` | 13 | 12 |
| `performance.thrust_vac` | 10 | 10 |
| `architecture.cycle` | 8 | 8 |
| `mechanical.mass` | 6 | 6 |
| `mechanical.mass_dry_basic` | 3 | 3 |
| `cooling.thrust_chamber` | 3 | 3 |
| `pumps.*.speed_rpm` | 2 + 2 | 2 |

Six masses are too few to fit anything, and they are not on one basis (wet,
dry, dry with accessories). The database can therefore give a concept
**context, never a value**: the reference engines that share the concept's
declared cycle and propellant pair, with their recorded chamber pressure,
thrust and area ratio, each with its locator. No reference value becomes a
default, an input or a check (decision D5).

## 6. The Engine Design canvas

The application's **Engine Design** mode is a topology editor. The R1
audit (`docs/engineering/implementation/CAD_CAE_WORKBENCH_R1_ENGINE_DESIGN_INTEGRATION.md`)
classifies its Injector and Nozzle workspaces as presentation only, driven
by `MockEngineData.qml`, and its other 14 component types as not
implemented. A concept must not appear beside mock data that looks like
results. Decision D8 asks whether the canvas stays apart for this phase.

## 7. Out of scope for the whole concept phase

- Transients: start, shutdown, throttling, water hammer.
- Combustion efficiency, stability, atomization, injector element design.
- Nozzle contour, length optimisation, film or ablative cooling.
- Structural design, wall thickness, materials, life.
- Cavitation and NPSH closure (SYS-5 already excludes them).
- Optimisation or automatic choice of any kind, including cycle choice.
- Vehicle-level work: Δv, staging, trajectory.

**Opened on 2026-12-16** by the owner's approval of the LIQ roadmap (§11, R1),
for three subjects only: the nozzle contour, the gas-side wall temperature, and
NPSH. Each still gets its own design document first. The rest of the list stands.

## 8. Verification, the same for every phase

- Hand-checked cases from the cited textbook's worked examples, with the
  example's inputs and printed results. Where the book prints rounded
  values, the test states the rounding.
- A negative control for every check: a changed input must change the
  checked output.
- No physics in QML; the existing architecture tests apply.
- Browsing a page computes nothing; the runtime test counts solver calls,
  as the LIQ-2 runtime test does.
- No computed value pinned against a reference engine.

## 9. Decisions for the owner

| # | Question | Recommendation | Alternative |
| --- | --- | --- | --- |
| D1 | What is a concept? | One closed record with a four-state ledger (§2) | A summary page that only lists the chain's results |
| D2 | First phase | LIQ-7, the concept record, with no new physics | Start with the power balance (LIQ-8) |
| D3 | First cycles to compute | Pressure-fed (no cycle) and gas generator; expander and staged combustion stay intent until LIQ-9 and LIQ-10 | All four cycles in one phase |
| D4 | Turbine-drive gas | NASA CEA at a stated GG O/F and pressure | Stated gas properties only |
| D5 | Role of the database | Context only: matching engines with locators; no defaults, no checks, no ranking | No database link in this phase |
| D6 | Engine mass | Stated, or Unresolved, until a published mass relation with its stated range of validity is chosen by the owner | Choose a published thrust-to-weight relation now |
| D7 | Delivered performance | Ideal values only, as LIQ-4 gives them; correction factors only as stated, labelled inputs shown beside the ideal value | No correction factors at all |
| D8 | Engine Design canvas | Stays apart; no concept data on it in this phase | Generate its topology from the concept |
| D9 | Where the concept lives | A sixth step on the **Liquid Engine** chain strip | A separate **Concept** family |

## 10. What happens after acceptance

1. Write the LIQ-7 design document with the accepted decisions.
2. Wait for the owner to accept it.
3. Implement LIQ-7 on its own branch, with tests and screenshots.
4. Repeat for LIQ-8 onward, one phase at a time.

## 11. Decision record

The owner reviews the decisions one at a time, so that each choice is
understood and open to criticism before the next. Each entry records the
answer, the sub-questions settled with it, and the reason.

### D1 — What is a concept? (decided 2026-12-13)

**Answer: A.** A concept is one closed record with the four-state ledger of
§2 (Computed, Stated, Unresolved, Not applicable). The summary-page
alternative is rejected.

Settled with it:

1. **Four states, no fifth.** There is no "Assumed" state. A value the
   program would supply by default is a hidden input; it is either Stated by
   the designer or Unresolved.
2. **One operating point.** A concept describes the engine at its design
   point only. Throttle points or off-design operation are out of scope (§7).
3. **Closed means bound to upstream records.** The concept refers to the
   accepted results of the steps it reads. When any of them changes, the
   concept is marked stale: its values stay visible under an explicit stale
   warning and are not recomputed silently.

Reason: LIQ-6 already keeps "Unresolved is never zero" for its pressure
ledger. The concept extends that rule to the whole engine, so a missing
term can never enter a total as zero. LIQ-8 to LIQ-11 then fill rows of one
existing ledger instead of opening new pages.

### D2 — First phase (decided 2026-12-13)

**Answer: A.** LIQ-7, the concept record, comes first. Starting with the
power balance (LIQ-8) is rejected.

Settled with it:

1. **Unresolved rows are shown from the first release.** Cycle, cooling and
   mass rows appear as Unresolved (or Not applicable, such as turbine terms
   for a pressure-fed engine) until a later phase fills them.
2. **Inputs.** LIQ-2 to LIQ-6 are required. SYS-5 is read when present;
   when absent, the rows it would fill stay Unresolved.
3. **No new arithmetic.** LIQ-7 carries upstream values as they are, with
   their source step. It adds no sum, ratio or derived quantity; a value it
   needs must already exist in an upstream result.

Reason: the results of LIQ-8 need a home, and that home is the LIQ-7
record. Building it first makes each later phase a physics-only change that
the owner can review on its own, and avoids a temporary page that would be
rewritten.

### D3 — First cycles to compute (decided 2026-12-13)

**Answer: A.** LIQ-8 computes the pressure-fed engine (no cycle) and the
gas-generator cycle. Expander, staged combustion and full-flow staged
combustion stay intent until LIQ-10. Computing all four in one phase is
rejected.

Settled with it:

1. **"Auto" is not resolved by the program.** When LIQ-2 records the feed
   or the cycle as Auto, the concept's cycle row is Unresolved. The program
   does not choose a cycle (LIQ-2 already excludes automatic selection).
2. **A cycle without a model is Unresolved, not Not applicable.** For an
   expander, staged-combustion or full-flow engine, the power rows are
   Unresolved with the reason "no model in this build". Those terms exist
   in such an engine; Not applicable is kept for terms the architecture
   does not have.
3. **The gas-generator flow passes through the pumps.** LIQ-8 computes pump
   flow as chamber flow plus gas-generator flow, explicitly. The coupling
   is not neglected.

Also recorded: for a pressure-fed engine LIQ-8 adds little. The required
tank-outlet pressure already exists in LIQ-6 and SYS-5; LIQ-8 marks the
pump and turbine rows Not applicable.

Reason: in the gas-generator cycle the turbine exhaust is dumped, so the
turbine does not depend on chamber pressure and the balance solves
directly. The expander cycle needs the LIQ-9 heat load. Staged combustion
closes a pressure loop through the main chamber. Taking them one at a
time keeps each phase to one new subject.

### D4 — Turbine-drive gas (decided 2026-12-13)

**Answer: A.** The gas-generator gas properties (T0, γ, cp, R) come from
NASA CEA through the existing thermochemistry gateway, at a gas-generator
O/F and pressure stated by the designer. Stated gas properties as the only
source are rejected.

Settled with it:

1. **Designer override.** The designer may enter T, γ and cp instead. The
   row is then Stated, and the CEA value, when available, is shown beside it.
2. **Turbine-inlet temperature limit is stated.** The designer enters the
   limit; the program compares the gas temperature with it and warns when it
   is exceeded. There is no default limit.
3. **Frozen or equilibrium γ and cp** for the turbine expansion is chosen in
   the LIQ-8 design document with its source. The page always shows which
   one is used.

Recorded limits, to be handled in the LIQ-8 document:

- CEA assumes chemical equilibrium. A fuel-rich gas-generator gas may not be
  in equilibrium, most of all with hydrocarbon fuels. The size of that
  difference is unknown here and is not claimed; the page states the
  assumption.
- CEA runs only in the `.venv-cea` environment. Without it the gas rows are
  Unresolved with that reason, unless the designer states them.
- Whether the CEA adapter accepts and converges at gas-generator O/F values
  is untested. LIQ-8 must test it before relying on it.

Reason: the program can already derive gas properties from the chosen
propellant pair, with full input provenance. That is more traceable than a
hand-entered value, and the override keeps a measured value usable.

### D5 — Role of the database (decided 2026-12-13)

**Answer: A.** The Propulsion Database gives a concept context only: the
reference engines that match it, each value with its locator. No value
becomes a default, an input or a check, and the list is not ranked. Having
no database link in this phase is rejected.

Settled with it:

1. **Matching rule.** An engine matches when it has the same propellant pair
   and the same cycle as the concept. There is no "nearest engine" by
   thrust or any other quantity, because that would be a ranking. A concept
   with no match shows "no matching engine", not an error.
2. **Place and phase.** The list appears in LIQ-7, in a separate collapsed
   section below the ledger, labelled "Context, not a check". It never
   enters a ledger row.
3. **No difference or percentage.** Concept and reference values sit in
   separate columns. The page computes no difference, ratio or percentage
   between them, since that would read as a check.

Reason: the data already exists with locators and helps the designer see
where a concept sits among flown engines. Showing it, labelled, does not
break the DB-4A result that delivered engine ratings cannot check an ideal
model.

### D6 — Engine mass (decided 2026-12-13)

**Answer: A.** Engine mass is Stated by the designer or Unresolved. A
published mass relation enters the program only when the owner chooses
one, together with its stated range of validity. Choosing a relation now
is rejected.

Settled with it:

1. **A stated mass declares its basis.** The basis is mandatory: dry, wet,
   or dry with accessories, as the database already distinguishes. A mass
   without a basis is not accepted.
2. **Source research belongs to LIQ-11.** The LIQ-11 design document lists
   two or three published mass relations with their source, data basis and
   range of validity. The owner then chooses one or none.
3. **Engine length is asked again in LIQ-11.** Length depends on the nozzle
   length, and the nozzle contour is out of scope (§7). The LIQ-11 document
   puts the rule to the owner, for example a stated conical half-angle
   approximation or Unresolved.

Reason: six database masses on mixed bases cannot support a fitted
relation. An external relation is only meaningful inside the range of
engines it was derived from, so choosing it is an owner decision made with
its sources in view, not a default.

*Closed in LIQ-11 (2026-12-16):* the owner chose no relation; the engine length
follows from a stated nozzle shape. See
[LIQ11_MASS_ENVELOPE.md](LIQ11_MASS_ENVELOPE.md) §3 and §6.

### D7 — Delivered performance (decided 2026-12-13)

**Answer: A.** The concept shows the ideal values as LIQ-4 gives them.
Correction factors enter only as stated, labelled inputs, and the corrected
value is shown beside the ideal one. The program supplies no default
factor. Having no correction factors at all is rejected.

Settled with it:

1. **Two factors only:** the c\* efficiency η_c\* and the thrust-coefficient
   efficiency η_CF. The LIQ-7 design document confirms their definitions
   from Sutton & Biblarz with chapter and equation.
2. **Name.** The corrected value is called "Isp with stated corrections".
   It is never called "delivered Isp" or "actual Isp", which would read as
   a measured value.
3. **Display only; no feedback into sizing.** The corrected value does not
   change LIQ-4. LIQ-4 sizes the flow with the ideal Isp, so the sized flow
   is lower than a corrected sizing would give, by the product of the
   factors (about 5 % with η_c\* = 0.97 and η_CF = 0.98, an illustrative
   pair). The page states this. Feeding the factors back into sizing would
   change accepted LIQ-4 and needs its own owner decision.

The gas-generator exhaust penalty is not a correction factor. LIQ-8
computes it (D3).

Reason: designers apply these factors in preliminary design anyway. Inside
the program they are visible as Stated inputs in the ledger, which is more
traceable than an outside calculation.

### D8 — Engine Design canvas (decided 2026-12-13)

**Answer: A.** The Engine Design canvas stays apart in this phase. The
concept sends it no data and the canvas does not change. Generating its
topology from the concept is rejected for now.

Settled with it:

1. **Revisit after LIQ-8.** Once pumps and turbines have a model, linking
   the canvas to the concept comes back as a separate owner decision. That
   decision includes removing `MockEngineData.qml` from any view that
   would show concept data.
2. **No new note on the canvas.** The R1 work already labels its sample
   values as placeholders; no further change is made.
3. **No schematic in the first LIQ-7 release.** LIQ-7 shows the ledger
   table only. A cycle schematic is put to the owner in the LIQ-8 design
   document, where the cycle is first computed.

Reason: linking the canvas is meaningful only when its components have
real models behind them, which starts with LIQ-8. Until then a concept
result must not appear beside sample numbers that look like results.

**Reopened and settled in LIQ-12 (2026-12-16).** The concept is shown in Engine
Design on a tab of its own, and `MockEngineData.qml` is removed. See
[LIQ12_CYCLE_SCHEMATIC.md](LIQ12_CYCLE_SCHEMATIC.md) §7.

### D9 — Where the concept lives (decided 2026-12-13)

**Answer: A.** The concept is a sixth step on the **Liquid Engine** chain
strip, after Injector & Feed Pressure. A separate Concept family is
rejected.

Settled with it:

1. **Explicit action.** The concept is built only by an explicit "Record
   concept" action, as every other chain step computes only on its own
   action. Recording takes a snapshot bound to the upstream results it
   read; a later upstream change marks it Stale (D1). The page is not
   updated live.
2. **Name.** The page and the chain step are called "Engine Concept".
3. **No link from the Propulsion System strip.** That strip keeps its own
   five steps. The concept page shows SYS-5 as an input row, with a link to
   the Feed Network page.

Reason: the concept's required inputs are LIQ-2 to LIQ-6 (D2) and SYS-5 is
optional, so the concept ends the Liquid Engine chain. The chain strip
then shows its state the same way it shows every other step.

### R1 — The roadmap after LIQ-12 (decided 2026-12-16)

**Answer: approved.** The order is VAL-1, LIQ-13, LIQ-14 nozzle contour, VAL-2
measured heat flux, LIQ-15 cooling channel, LIQ-16 turbopump, LIQ-17
sensitivity, VAL-3 further engines, LIQ-18 export for outside analysis.

Settled with it:

1. **Comparison with real engines, reported and never judged.** VAL-1 sets the
   chain beside NASA's model of the RL10A-3-3A
   ([VAL1](VAL1_RL10A33A_COMPARISON.md)); every later phase reruns it and states
   its before and after. No coefficient is tuned to an engine, and no test holds
   a computed difference, so §8's last rule stands.
2. **§7 opens for three subjects**, named there.
3. **Parahydrogen is added** to the two frozen fluid packages, as v1.1.
4. **LIQ-14 and later are settled on LIQ-13's numbers**, in the owner's hands.

Not given by this approval: a published engine-mass relation, CFD inside the
program, or any merge or push.
