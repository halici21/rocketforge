# LIQ-11 — Engine length, envelope and mass

**Status: IMPLEMENTED (2026-12-16), merged into `master` (2026-12-16).**
The owner delegated the decisions on 2026-12-13 ("kararları sen alıp iteratif
ilerle"). Each decision taken is in §9 and can be reopened. **One decision
was the owner's:** the published mass relation, which scope decision D6 keeps for
them. They chose none on 2026-12-16 (§6).

LIQ-7 recorded the engine length and the envelope diameter as Unresolved.
LIQ-11 fills them from the sized geometry and a few stated inputs, and adds the
thrust-to-weight ratio of a stated mass.

It builds on [ENGINE_CONCEPT_DESIGN_SCOPE.md](ENGINE_CONCEPT_DESIGN_SCOPE.md)
(D6) and [LIQ7_ENGINE_CONCEPT_RECORD.md](LIQ7_ENGINE_CONCEPT_RECORD.md) §4.6.

## 1. Where it lives

| Part | Location |
| --- | --- |
| Nozzle length | `rocketforge/engineering/chamber_geometry/nozzle_length.py` (the `nozzle` package is frozen) |
| Stated inputs | `rocketforge/engine/envelope.py` |
| Row table, record version | `rocketforge/engine/concept.py` |
| Rows and warning | `rocketforge/application/analysis/engine_envelope_service.py` |
| Inputs on the page | `ui/pages/EngineConceptPage.qml`, section "Engine envelope" |

No new page. Record concept is the only action that computes.

## 2. Inputs

Nothing has a default. A missing input leaves the rows that need it Unresolved
and names it.

| Input | Domain | Meaning |
| --- | --- | --- |
| Nozzle shape | conical or bell | which length rule applies |
| Half-angle | above 0°, below 90° | conical only, from the axis |
| Bell length | above 0 % | bell only: percent of the 15° reference cone (§3.1) |
| Length ahead of the injector face | 0 or above | injector face to the attachment plane: dome, gimbal block |
| Radial allowance | 0 or above | everything outside the largest hot-gas diameter: wall, coolant manifold, turbopump, lines |

Read from the chain: throat diameter, area ratio and exit diameter from LIQ-4;
chamber diameter and the injector-face-to-throat length from LIQ-5; the target
thrust from LIQ-2.

## 3. Model

SI units. Sources, read as pages on 2026-12-16:

- **[SP]** NASA SP-8120, *Liquid Rocket Engine Nozzles*, 1976
  (NTRS 19770009165), §2.1.2, p. 12.
- **[TM]** V. Verderaime, NASA TM X-53053, *Booster Parametric Design Method for
  Performance and Trajectory Analysis, Part II: Propulsion*, 1964
  (NTRS 19640019264), §3.0, §4.0.
- **[UMD]** D. Akin, University of Maryland, ENAE 483/788D, Lecture 8, *Mass
  Estimating Relations*, 2024, slides 27 and 30.

### 3.1 Nozzle length, throat to exit

A straight cone of half-angle α from the throat radius to the exit radius:

    L_cone(α) = R_t (√ε − 1) / tan α

[SP] p. 12 defines the length of a bell nozzle as a percent of the length of a
15° half-angle conical nozzle with the same expansion area ratio:

    L_bell = f · L_cone(15°)

The cone starts at the throat plane. The circular arc that joins the throat to
the cone is left out, as in LIQ-9's cooled cone. [SP] names the reference cone
but does not say whether its length includes that arc. With a downstream
radius of 0.4 R_t the arc adds 0.05 R_t.

**No contour is designed.** The bell length is a length; nothing says that a
contour of that length performs well. The divergence loss of a cone and the
loss of a short bell are not in the ideal Cf. They belong in the stated η_CF.

**Since LIQ-14** a stated nozzle contour gives a cone's length with its throat
arc, and the chamber length with the rounded throat. A bell keeps the length
above, which is stated. The divergence loss has a row of its own
(`LIQ14_NOZZLE_CONTOUR.md`). Without a contour nothing here changed.

### 3.2 Engine length

    L_chamber+nozzle = L_injector→throat (LIQ-5) + L_nozzle
    L_engine = L_forward + L_chamber+nozzle

Attachment plane to nozzle exit, as [TM] Fig. 1 and Eq. (3.0d) define it.

### 3.3 Envelope diameter

    D_gas = max(D_exit, D_chamber)
    D_envelope = D_gas + 2 · radial allowance

D_gas is a hot-gas diameter, not an outer one. [TM] p. 10 takes the nozzle exit
as the envelope on the assumption that the turbopump lies inside it, "particularly
true of long burning booster stages". This engine has no turbopump layout, so
that assumption is the designer's to make: they state the allowance.

The envelope is of the engine at rest. The space of a gimballed engine is not
modelled.

### 3.4 Thrust-to-weight

    T/W = T / (m g₀),   g₀ = 9.80665 m/s²

with the LIQ-2 target thrust at its design ambient and the **stated** mass. It
carries the mass basis in its note. It is a ratio of two stated values and
estimates nothing.

## 4. Rows

Group "Mass and envelope", source LIQ-11: nozzle shape, half-angle, bell
length, nozzle length, injector face to nozzle exit, length ahead of the
injector face, engine length, largest hot-gas diameter, radial allowance,
envelope diameter, thrust-to-weight. The engine mass row stays as in LIQ-7.

When no LIQ-11 input is stated, the group is LIQ-7's three rows, unchanged but
for the reasons, which now name the missing input.

## 5. Refusals and warnings

A value outside its domain cannot be recorded. The bell length is Not
applicable for a cone, and the half-angle for a bell; what the page holds for
the other shape is kept on the page and left out of the record.

| Code | Condition |
| --- | --- |
| `NOZZLE_CONE_DIFFERS_FROM_COOLING` | conical, and LIQ-9's cooled cone has another half-angle: one nozzle has two shapes |

## 6. Engine mass: decided by the owner (D6)

**Answer (2026-12-16): A, none.** The owner accepted the recommendation below.
The mass stays Stated or Unresolved, and no relation enters the program.

D6 asks for two or three published relations with their source, data basis and
range of validity. Two were found and read. No third is listed: a University
of Auburn thesis on engine dry weight could not be opened, and B. Zandbergen's
pump-fed engine relations were not found as a readable document.

**[UMD] slide 27**, pump-fed:

    m = 7.81·10⁻⁴ T + 3.37·10⁻⁵ T √(A_e/A_t) + 59      kg, T in N

Data basis: not stated. Range of validity: **not stated**. Mass basis: not
stated. The slide's own example (324 900 N, ε 30) prints 373 kg; the formula
gives 372.7 kg.

**[TM] Eq. (4.4a)**, pump-fed, turbopump + thrust chamber + accessories:

    m = [55·10³/√p_s + 90] · p_c A_t/(I_sp ρ) + 90·10⁶ · √(A_t³ ε/(p_c I_sp))

Data basis: "average value for large rocket engines" of 1964. Range: p. 2 says
engines above 10⁷ N/m² (100 bar) "may not conform". It needs the net positive
suction pressure p_s of each pump, which no gate of this chain has. Its printed
turbopump coefficient is 52·10³ in Eq. (4.1c) and 55·10³ in the total.

Compared with every engine of the shipped database that has a numeric mass,
thrust and area ratio in one configuration:

| Engine | Thrust | ε | Recorded mass | Basis | [UMD] | Difference |
| --- | --- | --- | --- | --- | --- | --- |
| F-1 | 7 776 kN vac | 16 | 8 444 kg | not stated | 7 181 kg | −15.0 % |
| F-1A | 8 007 kN SL | 16 | 8 618 kg | not stated | 7 392 kg | −14.2 % |
| J-2 | 1 023 kN vac | 27.5 | 1 249 kg | dry, basic | 1 039 kg | −16.8 % |
| | | | 1 584 kg | dry with accessories | 1 039 kg | −34.4 % |
| J-2S | 1 179 kN vac | 40 | 1 467 kg | dry, basic | 1 231 kg | −16.1 % |
| | | | 1 724 kg | dry with accessories | 1 231 kg | −28.6 % |
| RL10A-3-3 | 66.7 kN vac | 57 | 136.6 kg | total engine | 128.1 kg | −6.2 % |
| RL10A-3-3A | 73.4 kN vac | 61 | 138.3 kg | not stated | 135.6 kg | −2.0 % |

[TM] can be compared with one engine only, because only the RL10A-3-3 has its
throat and flows recorded: 104 to 149 kg against 136.6 kg, for p_s between 70
and 20 kPa, which [TM] gives as the range for hydrogen.

**Reading.** [UMD] is low for all six engines, by 2 to 17 % against the
smallest recorded mass. No engine of this table is a staged-combustion engine or
has a chamber pressure above 83 bar.

| Option | Consequence |
| --- | --- |
| **A. None** (recommended, built) | the mass stays Stated or Unresolved |
| B. [UMD] as an estimate | a Computed row beside the stated mass, for a pump-fed engine, with the table above as its only known check. D6 asks for a stated range and this source has none |
| C. [TM] as an estimate | needs two new inputs (p_s of each pump) and is out of range above 100 bar |

Nothing of B or C is in the program.

## 7. The record

A record with LIQ-11 rows is **version 5**. Versions 1 to 4 are written and
read as before.

## 8. Verification

1. **By hand**: cone and bell length, engine length, envelope and T/W
   recomputed from the rows.
2. **Against a second source**: [TM] Eq. (3.0b), L = 1.38 √A_e, from "a survey
   of several bell-type nozzles of existing liquid chemical engines", against
   §3.1 for an 80 % bell. The two do not share an equation.
3. **Rows**: each missing input, with its reason; nothing is zero.
4. **Record**: versions 1 to 5 round-trip; a hand edit is refused.
5. **Runtime**: typing records nothing; the page shows the field of the
   chosen shape only.
6. **No pinning** against a reference engine.

## 9. Decisions taken under delegation (2026-12-16)

| # | Decision | Alternative not taken |
| --- | --- | --- |
| R1 | engine length from a stated nozzle shape and one stated number | keep Unresolved; or a length rule chosen by the program |
| R2 | both cone and bell | the cone alone; [SP] p. 12 finds it "generally" on small rockets |
| R3 | no throat arc in either length | ask for a downstream throat radius |
| R4 | the length ahead of the injector is stated | [TM] Eq. (3.0c), an average over 1964 engines |
| R5 | the envelope needs a stated radial allowance | call the exit diameter the envelope |
| R6 | T/W only from a stated mass | leave it out, as LIQ-7 did |
| R7 | no LIQ-11 rows until a LIQ-11 input is stated, so older record versions keep their meaning | always write version 5 |
| R8 | the mass relation is left to the owner | choose one under the delegation: D6 names the owner |
| R9 | what another page must fix is shown above the inputs, with its link | leave it under the inputs, where the longer column hid it |

## 10. Not in LIQ-11

Nozzle contour and its loss, and the throat arc (all three since in LIQ-14);
extendible nozzles; wall, manifold
and turbopump layout; gimbal envelope; centre of mass and inertia; component
masses; a size limit in LIQ-2 to check the envelope against.

## 11. Implementation (2026-12-16)

The files are those of §1, plus `engine_concept_service.py` and
`engine_concept_controller.py` (the record and the page's inputs), the page and
the navigation note.

| Check | File |
| --- | --- |
| Cone and bell by hand, the 80 % bell against [TM] Eq. (3.0b), refusals | `tests/engineering/test_nozzle_length.py` |
| Rows by hand for both shapes, each missing input, the warning, version 5, the vehicle side | `tests/application/test_engine_envelope.py` |
| The page: one field per shape, typing records nothing, an input issue, the warning | `tests/application/test_engine_concept_runtime.py` |

**The second source.** An 80 % bell of §3.1 lies 8.5 % below [TM]'s survey
length at ε 16, 1.2 % below at 27.5, 2.8 % above at 40 and 5.9 % above at 57.

**Mutations.** 39 faults were put into the source one at a time. The tests
caught 37. One survivor left the cone warning off the page; the runtime test now
checks it there. The other changed a guard that could never act, because a mass
without its basis is refused before; the guard was removed.

**Full suite** (2026-12-16, PySide6 6.12.0 with NASA CEA and CoolProp). The
first run failed two tests, both from this phase: the nozzle length stood inside
the frozen `engineering/nozzle` package, and the longer input column pushed the
link to a missing upstream page out of view at 1920 × 1080. The module was moved
and the link now comes first (R9). Second run: 10 837 passed, 4 skipped,
0 failed.

**Worked example with NASA CEA** (no reference engine; every input is a made-up
design choice). O₂/H₂, 1 MN, 100 bar, A_e/A_t 40, L* 1 m, A_c/A_t 3; 350 mm ahead
of the injector face, 120 mm radial allowance, a stated dry mass of 1 250 kg:

| Quantity | 80 % bell | 18° cone |
| --- | --- | --- |
| nozzle length | 2 346 mm | 2 418 mm |
| engine length | 3 113 mm | 3 186 mm |
| envelope diameter | 2 107 mm | 2 107 mm |
| thrust to weight | 81.6 | 81.6 |

These are outputs of §3 and were compared with no engine.
