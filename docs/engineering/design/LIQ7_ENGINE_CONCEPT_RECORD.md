# LIQ-7 — Engine concept record

**Status: IMPLEMENTED (2026-12-14), on branch `design/engine-concept-scope`;
not merged.** The implementation and its checks are in §11. §1–§5 were
accepted by the owner section by section (2026-12-13). On 2026-12-13 the
owner delegated the remaining decisions ("kararları sen alıp iteratif
ilerle"); §6–§9 were accepted under that delegation on 2026-12-14, and each
decision taken is recorded in §10. §5's Sutton citation is still to be
confirmed (§5.1).

LIQ-7 reads the accepted results of the Liquid Engine chain and records them
as one engine concept at its design point. It keeps one ledger in which every
term is Computed, Stated, Unresolved or Not applicable. It adds no physics and
no arithmetic: every value in the ledger already exists in an upstream result,
or the designer states it, or it is Unresolved.

The decisions behind it are in
[ENGINE_CONCEPT_DESIGN_SCOPE.md](ENGINE_CONCEPT_DESIGN_SCOPE.md) §11
(D1–D9, accepted 2026-12-13).

## 1. Where it lives

LIQ-7 follows the layering and file pattern of LIQ-4 to LIQ-6.

| Part | Location |
| --- | --- |
| Upstream identities, ledger rows, definition, result, JSON record | `rocketforge/engine/concept.py` |
| Basis resolution, consistency check, recording, presentation | `rocketforge/application/analysis/engine_concept_service.py` |
| QML singleton `EngineConcept` | `rocketforge/application/analysis/engine_concept_controller.py` |
| Page (Liquid Engine family, after Injector & Feed Pressure) | `ui/pages/EngineConceptPage.qml` |

- **Name.** The page and the chain step are called "Engine Concept" (D9).
- **Navigation.** A sixth member of the `liquidengine` family in
  `ui/data/Navigation.qml`, and a sixth step in `RFDesignChainStrip.qml`'s
  Liquid Engine chain. The Propulsion System strip does not change (D9).
- **Wiring.** `main.build_engine()` constructs the controller with the
  trade, sizing, geometry, injector and feed-network controllers it reads,
  as `FeedNetworkController` is built from its two upstream controllers.
- **Tests that must learn the new singleton.** `CONTROLLER_SINGLETONS` in
  `tests/test_line_architecture.py`, and the Liquid Engine family
  assertions in `tests/application/test_engine_requirement_runtime.py` and
  `tests/application/test_injector_runtime.py`.
- **Upstream identity.** Each upstream result is recorded as
  gate + definition fingerprint + status. The propulsion-system records
  already have this shape (`Upstream` in
  `rocketforge/engine/propulsion_system/records.py`); LIQ-7 uses the same
  shape.

## 2. Inputs

| Gate | Read from | Required | What the concept takes |
| --- | --- | --- | --- |
| LIQ-2 | the requirement snapshot held by the LIQ-3 trade | yes | thrust target, design environment, burn time, feed architecture, cycle, design priority |
| LIQ-3 | the trade result | yes | the selected candidate: pair, O/F, chamber pressure, stream temperatures, gamma basis, and the source of each |
| LIQ-4 | the sizing result | yes | flows (total, oxidiser, fuel), throat and exit area and diameter, Ae/At and its source, ideal c\*, Cf, c_eff and Isp at the design ambient, flow regime |
| LIQ-5 | the geometry result | yes | chamber volume, diameter and lengths, L\*, Ac/At, convergent half-angle |
| LIQ-6 | the injector result | yes | per branch: orifice area, injection velocity, Δp, Δp/p1, density and its source, the pressure ledger with each term's status, the required upstream pressure or its unresolved reason |
| SYS-5 | the feed-network result | no | per branch: required tank pressure, margin, network pressure drop, or their unresolved reasons |

**The requirement comes from the trade's snapshot, not from the live LIQ-2
page.** The LIQ-3 trade holds the full requirement it answered, including
feed and cycle, and LIQ-4 records that requirement's fingerprint. Reading
the snapshot ties the cycle to the requirement that produced the sizing. If
the live requirement has changed since, the trade is stale, and the
consistency rule in §3 refuses the concept.

**Not read directly.** SYS-1 to SYS-4. SYS-5's own basis already carries the
SYS-4 identity it was computed from.

**Carried verbatim.** Each value keeps its unit, its source gate and, where
the upstream result recorded one, its own status and reason. A value that is
unresolved upstream stays Unresolved here with the upstream reason. LIQ-7
does not re-derive or round anything.

## 3. Consistency: one concept, one sizing

A concept is one engine. Every result it reads must describe the same
design point. The service checks this before recording and refuses when it
does not hold.

**The rule.** The LIQ-4 sizing is the anchor. The LIQ-5 geometry and the
LIQ-6 injector must each record the anchor's sizing fingerprint. A SYS-5
result, when used, must record the same sizing fingerprint, and the LIQ-6
injector it was built on must be the one the concept reads.

**Required inputs.** Each refuses with a stated reason:

| State | Code |
| --- | --- |
| no sizing | `NO_SIZING` |
| sizing stale (the trade or requirement changed) | `SIZING_STALE` |
| sizing refused | `SIZING_REFUSED` |
| sizing without flows | `SIZING_INCOMPLETE` |
| no geometry | `NO_GEOMETRY` |
| geometry stale | `GEOMETRY_STALE` |
| geometry refused | `GEOMETRY_REFUSED` |
| geometry on another sizing | `GEOMETRY_MISMATCH` |
| no injector study | `NO_INJECTOR` |
| injector stale | `INJECTOR_STALE` |
| injector refused | `INJECTOR_REFUSED` |
| injector on another sizing | `INJECTOR_MISMATCH` |

The four sizing codes are the ones LIQ-5 and LIQ-6 already use.

Apart from a sizing without flows, a required result that is computed but
incomplete is **not** refused. For
example, a LIQ-6 ledger with an unresolved term has no required upstream
pressure. The concept records that row as Unresolved with LIQ-6's reason.

**The optional input (SYS-5).** SYS-5 never refuses the concept:

| SYS-5 state | Concept rows that SYS-5 would fill |
| --- | --- |
| no study | Unresolved: "no SYS-5 feed network" |
| stale | Unresolved: "SYS-5 feed network is stale" |
| refused | Unresolved: "SYS-5 feed network was refused", with its reason |
| on another sizing or injector | Unresolved: "SYS-5 feed network belongs to another design point" |
| current and consistent | carried, as in §2 |

The rows are not hidden in any of these states, and no other input fills
them.

## 4. The ledger rows

The ledger has six groups. Every row has a value or a reason, a unit, a
state and a source gate. Per-branch rows have an oxidiser column and a fuel
column. The row keys are the upstream quantity keys, so a row can be traced
to the record it came from.

**Design quantities only.** The concept carries the quantities that define
the engine. It does not carry an upstream page's closures and diagnostics
(for example `thrust_closure`, `mass_flow_closure`, `hole_area_closure`) or
its injector hole layout (`hole_count`, `hole_diameter`, whole-hole values).
Those stay on their own page, and each group links to it.

### 4.1 Requirement and choice

| Row | Source | State |
| --- | --- | --- |
| Target thrust | LIQ-2 (trade snapshot) | Stated |
| Design ambient pressure | LIQ-2 (trade snapshot) | Stated |
| Burn time | LIQ-2 (trade snapshot) | Stated, or Unresolved: "burn time not stated in LIQ-2" |
| Feed architecture | LIQ-2 (trade snapshot) | Stated, or Unresolved when Auto: "feed architecture open in LIQ-2" |
| Power cycle | LIQ-2 (trade snapshot) | Stated; Unresolved when Auto: "cycle open in LIQ-2"; Not applicable for a pressure-fed engine |
| Design priority | LIQ-2 (trade snapshot) | Stated, or Not applicable when not stated |
| Propellant pair | LIQ-3 selection | Stated |
| O/F, and its source | LIQ-3 selection | Stated |
| Chamber pressure p1, and its source | LIQ-3 selection | Stated |
| Oxidiser and fuel inlet temperature | LIQ-3 selection | Stated |
| Gamma basis | LIQ-3 selection | Stated |
| Chamber temperature T0 | LIQ-3 metric (NASA CEA) | Computed |
| Molar mass | LIQ-3 metric (NASA CEA) | Computed |

### 4.2 Thrust chamber and nozzle

| Row | Source | State |
| --- | --- | --- |
| Propellant, oxidiser and fuel mass flow | LIQ-4 | Computed |
| Throat area and diameter | LIQ-4 | Computed |
| Expansion ratio Ae/At, and its source | LIQ-4 | Stated |
| Exit area and diameter | LIQ-4 | Computed |
| c\*, Cf, c_eff, Isp at the design ambient | LIQ-4 | Computed (ideal; §5) |
| Exit pressure, Mach, temperature | LIQ-4 | Computed |
| Flow regime at the design ambient | LIQ-4 | Computed |
| L\*, Ac/At, convergent half-angle | LIQ-5 | Stated |
| Chamber volume, diameter | LIQ-5 | Computed |
| Cylinder length, convergent length, injector-to-throat length | LIQ-5 | Computed |

### 4.3 Injector and feed pressure (per branch)

| Row | Source | State |
| --- | --- | --- |
| Injector Δp, Cd | LIQ-6 | Stated |
| Density, and its source | LIQ-6 | Stated, or Computed (CoolProp) |
| Total orifice area, injection velocity, Δp/p1 | LIQ-6 | Computed |
| Each pressure-ledger term (feed line, valves, cooling jacket, dynamic head, other, margin) | LIQ-6 | as LIQ-6 recorded it: Stated, Not applicable or Unresolved |
| Minimum known upstream pressure | LIQ-6 | Computed |
| Required upstream pressure | LIQ-6 | Computed, or Unresolved with LIQ-6's list of unresolved terms |
| Network pressure drop | SYS-5 | Computed, or Unresolved (§3) |
| Required tank pressure | SYS-5 | Computed, or Unresolved (§3) |
| Tank-pressure margin (regulated; or blowdown start and end) | SYS-5 | Computed, or Unresolved (§3) |

### 4.4 Cycle and power

These rows are filled by LIQ-8 (gas generator) and LIQ-10 (expander,
staged combustion). In LIQ-7 none is Computed.

**Since LIQ-8** the gas-generator rows are computed, more rows are in the
group, and a record with power inputs is version 2
([LIQ8_POWER_BALANCE.md](LIQ8_POWER_BALANCE.md) §4, §6). The table below is
LIQ-7's own state.

Rows: pump pressure rise (per branch), pump power (per branch), turbine
power, turbine-drive flow, turbine-drive flow as a share of the total,
turbine-drive gas temperature, turbine pressure ratio, and the Isp penalty
of dumped turbine exhaust.

| Feed | Cycle | State of every cycle row |
| --- | --- | --- |
| pressure-fed | none | Not applicable |
| Auto | — | Unresolved: "feed architecture open in LIQ-2" |
| pump-fed | Auto | Unresolved: "cycle open in LIQ-2" |
| pump-fed | gas generator, expander, staged, full-flow staged | Unresolved: "no cycle model in this build" |

One exception: the **dumped-exhaust penalty** is Not applicable for staged
and full-flow staged combustion, whose turbine exhaust enters the main
chamber. It stays Unresolved for the gas generator and for the expander,
because LIQ-2 does not record whether an expander is closed or bleed.

### 4.5 Cooling

Rows: throat heat flux, total heat load, coolant, coolant temperature rise.
All are Unresolved: "no cooling model in this build". LIQ-9 fills them. The
cooling-jacket pressure loss is already a LIQ-6 ledger term (§4.3) and is
not repeated here.

*Since LIQ-9 (2026-12-15)* this group has 23 rows and is computed on Record
from stated cooling inputs; see
[LIQ9_REGENERATIVE_COOLING.md](LIQ9_REGENERATIVE_COOLING.md) §4.

### 4.6 Mass and envelope

| Row | State |
| --- | --- |
| Engine mass, and its basis | Stated (dry, wet, or dry with accessories; the basis is mandatory, D6), or Unresolved: "no mass stated" |
| Engine length | Unresolved: "engine length rule not chosen (LIQ-11)" |
| Envelope diameter | Unresolved: "engine envelope not modelled (LIQ-11)" |

The chamber and exit diameters in §4.2 are component dimensions, not the
engine envelope. No ratio such as thrust-to-weight is formed: LIQ-7 adds no
arithmetic (D2).

*Since LIQ-11 (2026-12-16)* this group has 12 rows when a LIQ-11 input is
stated, with the engine length, the envelope and the thrust-to-weight of a
stated mass; see [LIQ11_MASS_ENVELOPE.md](LIQ11_MASS_ENVELOPE.md) §4. The two
reasons above now name the missing input.

**New inputs on the LIQ-7 page.** Only two kinds: the stated engine mass
with its basis (this section) and the two correction factors (§5). Every
other value comes from an upstream record.

## 5. Correction factors

### 5.1 Definitions

The ideal values come from LIQ-4. A real engine delivers less, and two
stated factors express that (D7):

    η_c*  = c*_real / c*_ideal        (combustion: the chamber)
    η_CF  = CF_real / CF_ideal        (expansion: the nozzle)

    Isp with stated corrections = η_c* · η_CF · Isp_ideal

The product follows from Isp = c\*·CF/g0, which LIQ-4 already uses.

**Source status: to confirm.** D7 requires the definitions to be confirmed
from Sutton & Biblarz, 9th ed., with chapter and equation. That has not been
done: no copy of the book was available when this section was written.
Sutton's own treatment of real nozzles uses correction factors written ζ
(velocity, discharge and thrust corrections) rather than the η_c\*/η_CF
split; the mapping between the two, if it holds, would make
η_c\*·η_CF the velocity correction factor. Both the chapter and equation
numbers and that mapping are unconfirmed here and must be confirmed before
implementation. Until then this subsection states the definitions above as
the project's own, not as quotations.

Accepted by the owner (2026-12-13): the owner opens the book's section on
real nozzles and supplies the page and equation numbers, which are then
written here. The names η_c\* and η_CF stay; a confirmed mapping to Sutton's
ζ factors is added as a note.

### 5.2 Inputs and rows

| Input | Domain | Default |
| --- | --- | --- |
| η_c\* | 0 < η ≤ 1 | none |
| η_CF | 0 < η ≤ 1 | none |

| Row | State |
| --- | --- |
| η_c\* | Stated, or Unresolved: "not stated" |
| η_CF | Stated, or Unresolved: "not stated" |
| Isp with stated corrections | Computed when both factors are stated; otherwise Unresolved, naming the missing factor |

- **A missing factor is never 1.** "Unresolved is never zero" applies in
  the same way: one stated factor does not produce a corrected value with
  the other taken as ideal.
- **One row only.** Only the specific impulse is corrected. No corrected
  c\*, Cf, thrust or flow is shown.
- **The ideal row stays.** The ideal Isp in §4.2 is never replaced or
  hidden; the corrected row sits beside it.
- **Name.** "Isp with stated corrections", never "delivered" or "actual"
  Isp (D7).

### 5.3 The under-sizing note

LIQ-4 sizes the flow with the ideal Isp. A real engine at the same thrust
needs more flow, by the factor 1/(η_c\*·η_CF). The page states this in
words whenever the corrected row is shown. It does not compute a corrected
flow, because feeding the factors into sizing would change accepted LIQ-4
and needs its own owner decision (D7).

### 5.4 The one exception to "no new arithmetic"

D2 says LIQ-7 adds no arithmetic. The corrected Isp is a product, so it is
the single, declared exception, decided by D7. It is computed in the
service, never in QML, and its record states the three operands.

## 6. Database context

A collapsed section below the ledger, labelled **"Context, not a check"**
(D5). It lists reference engines whose record states the same propellant
pair and the same cycle as the concept. It gives the concept no value.

### 6.1 What the database records today

Counted from `rocketforge/data/evidence/engines/reference_engines.json` on
2026-12-13, configuration-level enum assertions only:

| Configuration | Oxidizer | Fuel | Cycle | Feed |
| --- | --- | --- | --- | --- |
| CFG-J2-230K | LIQUID_OXYGEN | LIQUID_HYDROGEN | GAS_GENERATOR | PUMP_FED |
| CFG-J2S | LIQUID_OXYGEN | LIQUID_HYDROGEN | TAP_OFF | PUMP_FED |
| CFG-RL10A-3-3A | OXYGEN | HYDROGEN | EXPANDER | — |
| CFG-IPD | LIQUID_OXYGEN | LIQUID_HYDROGEN | FULL_FLOW_STAGED_COMBUSTION | — |
| CFG-LE7-H2-1990-REVIEW | LIQUID_OXYGEN | LIQUID_HYDROGEN | STAGED_COMBUSTION | — |
| CFG-F1 | LIQUID_OXYGEN | RP_1 | GAS_GENERATOR | PUMP_FED |
| CFG-H1-188K-SA10 | LIQUID_OXYGEN | RP_1 | GAS_GENERATOR | — |
| CFG-LR87-AJ-11-T3E | NITROGEN_TETROXIDE | AEROZINE_50 | GAS_GENERATOR | PUMP_FED |

Eight of 22 configurations record a pair and a cycle. The other 14 record
one of them or neither. Several are well-known engines whose cycle is not
recorded (the RS-25 and RS-68 configurations, for example). The concept
does not supply what the record does not state.

Two token problems are visible:

- **Spelling.** RL10A-3-3A records `OXYGEN` and `HYDROGEN`; the others record
  `LIQUID_OXYGEN` and `LIQUID_HYDROGEN`.
- **Generic kerosene.** CFG-RD-170 records `KEROSENE`, not `RP_1`. A generic
  kerosene token does not say which specification the fuel meets.

### 6.2 Matching rule

1. **Own assertions only.** Only the configuration's own assertions count.
   Family and variant context is not merged in, as the catalog already
   keeps them apart.
2. **Pair, through an explicit table.** A LIQ-1 pair matches a configuration
   when its oxidizer token and its fuel token are both in the pair's row of
   a reviewed mapping table:

   | LIQ-1 pair | Oxidizer tokens | Fuel tokens |
   | --- | --- | --- |
   | `sutton-o2-h2` | LIQUID_OXYGEN, OXYGEN | LIQUID_HYDROGEN, HYDROGEN |
   | `sutton-o2-rp1` | LIQUID_OXYGEN, OXYGEN | RP_1 |
   | `sutton-o2-ch4` | LIQUID_OXYGEN, OXYGEN | — (none recorded) |
   | `sutton-nto-a50` | NITROGEN_TETROXIDE | AEROZINE_50 |
   | `sutton-nto-mmh` | NITROGEN_TETROXIDE | MONOMETHYLHYDRAZINE |
   | every other pair | — | — |

   `KEROSENE` maps to no pair. A pair with an empty row can never match.
3. **Cycle, one to one.** Gas generator → `GAS_GENERATOR`, expander →
   `EXPANDER`, staged combustion → `STAGED_COMBUSTION`, full-flow staged →
   `FULL_FLOW_STAGED_COMBUSTION`. `TAP_OFF` has no LIQ-2 counterpart and
   matches nothing.
4. **Pressure-fed.** A pressure-fed concept matches on the pair and
   `architecture.feed = PRESSURE_FED`. Today no configuration records both.
5. **Open choices.** When the feed or cycle is Auto, no list is formed; the
   section says "cycle open in LIQ-2".
6. **No nearness.** Nothing is matched or ordered by thrust, pressure or any
   other number. Matches are listed in the catalog's fixed order.

### 6.3 What is shown

For each matching configuration: its label, and its recorded chamber
pressure, vacuum thrust and area ratio. Each value appears as printed, with
its unit, conditions, status and locator, as on the Reference Engines page.
A value the record lacks is shown as "not recorded". The concept's own
values are in the ledger above; the section computes no difference, ratio
or percentage (D5).

The section always ends with a coverage line, for example "8 of 22
configurations record a pair and a cycle; the others are not considered".
"No matching engine recorded" means none is recorded, not that none exists.

### 6.4 Not part of the record

The context is a view of the shipped database, not part of the concept
record. The JSON record holds no reference value. Recording a concept reads
nothing from the database; opening the section reads the catalog, which is
not a solver, as the Reference Engines page already does.

## 7. Record action and staleness

### 7.1 The action

The page has one action, **Record concept**. It is enabled when §3 holds
(every required input current and consistent). Pressing it:

1. resolves the basis: the five required results and, when present, SYS-5;
2. checks the §3 rule; a refusal records nothing and lists every failing
   input with its code, each with a link to its page;
3. builds the ledger (§4), the correction rows (§5) and the stated inputs
   (engine mass with its basis, η_c\*, η_CF) into one `ConceptRecord`;
4. stores it as the page's current concept.

Nothing else records. Opening the page, changing theme or window size,
expanding the database context (§6), or editing a stated input on this page
does not record. Editing a stated input marks the recorded concept stale, as
any upstream change does (§7.2).

### 7.2 Snapshot and staleness

The record holds, for each input it read, an `Upstream` entry: gate,
definition fingerprint and status (§1). It also holds the fingerprint of
its own stated inputs.

The concept is **Stale** when any of these differs from what the page
would read now:

- a required upstream result has a new fingerprint, a new status, or is
  gone;
- SYS-5 appears, disappears, changes, or stops being consistent;
- a stated input on this page changes.

A stale concept stays visible. Its values are not recomputed or hidden.
The page shows "Stale — record again" in the header chip and names each
input that changed. The chain strip shows the step as stale, as it does for
LIQ-4 to LIQ-6.

### 7.3 Persistence

The record round-trips through versioned JSON
(`schema: rocketforge.engine-concept`, version 1), as the propulsion-system
records do. A loaded record is compared against the live upstream results
the same way; with no live results it shows as Stale with the reason
"upstream results not loaded". Saving a session or exporting a record is
not part of LIQ-7 beyond this round trip.

### 7.4 Status

| State | Header chip |
| --- | --- |
| nothing recorded | Not recorded |
| recorded, current | Recorded |
| recorded, some rows Unresolved | Recorded with open terms |
| recorded, an input changed | Stale — record again |
| the last action was refused | Refused |

"Recorded with open terms" is not a warning: a concept without a cycle,
cooling or mass model is expected in LIQ-7. The chip counts the open rows.

## 8. Verification

The scope document's §8 rules apply. For LIQ-7 specifically:

1. **Carrying, by hand.** For one complete chain (LIQ-2 to LIQ-6 and SYS-5,
   built in the test from the existing fixtures), every ledger row equals
   the value in its source record, with the same unit, state and reason.
   The test reads the source by its key, not through the concept code.
2. **Consistency refusals.** One test per §3 code: build a chain, break the
   one relation, and check that recording refuses with that code and
   records nothing.
3. **SYS-5 states.** One test per row of the §3 SYS-5 table: the concept
   records, and the SYS-5 rows carry the stated Unresolved reason.
4. **Cycle table.** One test per row of §4.4, including the dumped-exhaust
   exception for staged and full-flow staged combustion.
5. **Correction factors.** Both stated: the product and its three operands;
   one or none stated: Unresolved, naming the missing factor; a factor
   outside (0, 1] is refused.
6. **Negative controls.** Changing any carried upstream value changes the
   matching row and marks the concept stale; changing a stated input marks
   it stale.
7. **Database context.** The §6.2 table, row by row, against the shipped
   catalog; `KEROSENE` and `TAP_OFF` match nothing; an Auto feed or cycle
   forms no list; the coverage line counts the catalog.
8. **Runtime.** In the running application: opening the page, switching
   theme and size, and expanding the context call no solver and record
   nothing; one press of Record concept records once.
9. **Round trip.** The JSON record loads to an equal record with the same
   fingerprint; an unknown schema or version is refused.
10. **No pinning.** No test compares a concept value with a reference
    engine's value.

## 9. Not in LIQ-7

**Filled by later phases, Unresolved until then:**

- LIQ-8: pump pressure rise and power per branch, turbine power, gas-
  generator flow and share, the dumped-exhaust Isp penalty (§4.4).
- LIQ-9: throat heat flux, heat load, coolant and its temperature rise
  (§4.5).
- LIQ-10: expander turbine drive, preburner flow and pressure (§4.4).
- LIQ-11: engine length, envelope diameter, mass by a chosen source (§4.6).

**Outside the concept phase** (scope §7): transients, combustion
efficiency models and stability, injector element design, nozzle contour
and length, film and ablative cooling, structures and materials, NPSH and
cavitation, optimisation or automatic choice of any kind, and vehicle-level
work. The Vehicle family (AER phases) reads no engine concept until AER-6
links them (vehicle scope D1).

**Also not in LIQ-7:** a corrected flow, thrust or c\* (§5.2); any ratio or
difference against a reference engine (§6.3); a thrust-to-weight ratio
(§4.6).

## 10. Decisions taken under delegation (2026-12-14)

The owner delegated the decisions on 2026-12-13. These were taken without a
per-section review and can be reopened by the owner:

| # | Section | Decision | Alternative not taken |
| --- | --- | --- | --- |
| L1 | §6.2 | `OXYGEN` and `HYDROGEN` count as `LIQUID_OXYGEN` and `LIQUID_HYDROGEN` through the mapping table; the catalog is not edited | normalise the catalog tokens first |
| L2 | §6.2 | `KEROSENE` maps to no pair | map it to RP-1 |
| L3 | §6.4 | the database context is not stored in the record | store the matched list with the record |
| L4 | §7.1 | editing a stated input on this page marks the concept stale; it does not record | record on every edit |
| L5 | §7.3 | JSON round trip in LIQ-7; session save is not | defer persistence |
| L6 | §7.4 | "Recorded with open terms" is a status, not a warning | warn on any Unresolved row |
| L7 | §3 | while the sizing anchor fails, only its issue is listed; the geometry and injector issues follow once it holds | list every issue at once |
| L8 | §1 | the ledger is built in the application service; `engine/concept.py` holds the types and the cycle table only | build the ledger in the engine layer |
| L9 | §4.1 | the design ambient pressure is Computed when it comes from a standard-atmosphere altitude, Stated otherwise | always Stated |
| L10 | §5.2 | the correction rows sit in the chamber group, under the ideal Isp | a separate group |
| L11 | §4.3 | a SYS-5 margin of another pressurization mode is Not applicable, with the reason | Unresolved |
| L12 | §4 | the ledger shows the display units of the source pages (bar, mm, cm², °); the record keeps SI | SI on screen |
| L13 | §4.4–§4.6 | the cycle, cooling and envelope rows have source LIQ-7 and say which phase fills them | name the later phase as the source |
| L14 | §7.2 | the LIQ-3 identity in the snapshot is the trade fingerprint with the selected candidate's status | the candidate alone |
| L15 | §7.3 | Copy record puts the record's JSON on the clipboard, as Engine Requirement does; Vehicle Stability pastes it (AER-6d M1) | a file dialog |

## 11. Implementation and verification (2026-12-14)

**Files.** `rocketforge/engine/concept.py` (row, inputs, record, cycle
table, JSON); `application/analysis/engine_concept_service.py` (basis
resolution, ledger, staleness, status, display, database context);
`engine_concept_controller.py` (singleton `EngineConcept`);
`ui/pages/EngineConceptPage.qml` (sixth Liquid Engine step). Registration:
`main.py`, `ui/data/Navigation.qml` (page, family, and the four
`GEOMETRY_*` issue links), `RFDesignChainStrip.qml`.

**Tests, against §8:**

| §8 item | Test | Result |
| --- | --- | --- |
| 1–7, 9, 10 | `tests/application/test_engine_concept.py` | 58 passed |
| 4, rows and record | `tests/engine/test_engine_concept_model.py` | 12 passed |
| 8 | `tests/application/test_engine_concept_runtime.py` | 7 passed |

The runtime test builds the chain through each page's controller with the
stub thermochemistry provider. Browsing, theme, size and the context
call no solver and record nothing; one press of Record concept records once
and calls no solver; Copy record puts the record's JSON on the clipboard and
records nothing (L15); a changed stated input makes the concept stale and
records nothing; no QML warning.

**Full suite** (base environment, 2026-12-14, before Copy record was
added): 9 881 passed, 459 skipped, 1 failed in 1 687 s. The failure is
`test_theme_repaint.py`, on the Nozzle and Isentropic pages. It fails in
the same way on a clean `master` (5e769dc) on the same machine at the same
time, so LIQ-7 does not cause it; the machine was loaded by other jobs,
and the exact cause is not known. After Copy record, the LIQ-7 tests and
`test_architecture.py` were run again: 131 passed.

**Mutations.** Each was applied alone and the files restored:

| Mutation | Tests failed |
| --- | --- |
| staged combustion no longer makes the dumped-exhaust row Not applicable | 2 |
| η_CF left out of the corrected Isp product | 1 |
| a margin of another pressurization mode carried, not Not applicable | 1 |
| a changed trade selection not marked stale | 1 |
| the database context ignores the cycle | 7 |
| the database context ignores the propellant pair | 8 |

**Screenshots** at 1920 × 1080 and 1366 × 768, dark and light, with an
O₂/CH₄ pump-fed concept (cycle open) and an O₂/H₂ gas-generator concept: no
QML warning. The gas-generator concept lists CFG-J2-230K with its chamber
pressure, vacuum thrust and area ratio as printed.
