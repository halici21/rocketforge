# LIQ-7 — Engine concept record

**Status: DRAFT (2026-12-13). Nothing is implemented.** The owner reviews
this document one section at a time, as with the scope decisions. §1–§3 are
written for review. §4–§9 are headings with their planned content and are
written after §1–§3 are accepted.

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

## 4. The ledger rows (planned)

The complete row list, grouped: requirement and choice, chamber and
nozzle, injector and feed pressure, cycle and power, cooling, mass and
envelope. For every row: its source, its possible states, and the reason
text for Unresolved and Not applicable. Cycle rules from D3: Auto stays
Unresolved, a cycle without a model is Unresolved with "no model in this
build", and a pressure-fed engine's pump and turbine rows are Not
applicable.

## 5. Correction factors (planned)

η_c\* and η_CF as stated inputs (D7), their definitions confirmed from
Sutton & Biblarz 9th ed. with chapter and equation, the "Isp with stated
corrections" row, and the stated under-sizing note.

## 6. Database context (planned)

The collapsed "Context, not a check" section (D5): match on pair and cycle,
columns, locators, the "no matching engine" state.

## 7. Record action and staleness (planned)

The "Record concept" action, the snapshot, Stale on any upstream change, and
what browsing must not do (D1, D9).

## 8. Verification (planned)

Hand-checked carrying of every row, the consistency refusals, negative
controls, the runtime count of solver calls, and the JSON round trip.

## 9. Not in LIQ-7 (planned)

Everything the scope document assigns to LIQ-8 to LIQ-11, and everything it
puts out of scope.
