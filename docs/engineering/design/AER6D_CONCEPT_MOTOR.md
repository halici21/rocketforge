# AER-6d — A motor from an engine concept

Status: ACCEPTED under delegation (2026-12-14; the owner's /goal "kararları
sen alıp iteratif ilerle"). Builds on AER-6a (`AER6_FLIGHT_SIMULATION.md`),
AER-6b and AER-6c; their decisions hold unless an M decision below replaces
them. It is the step AER-6c H8 set aside.

## 1. What AER-6d adds

The vehicle pages fly a motor that is a stated thrust curve. The Liquid
Engine chain ends in an engine concept record (LIQ-7,
`LIQ7_ENGINE_CONCEPT_RECORD.md`): thrust, burn time, flow, nozzle exit and
design ambient of one engine at its design point. AER-6d makes a vehicle
motor from such a record, so a designed engine can be flown, its stability
checked and its apogee dispersed with the same pages.

It adds one model: a constant-thrust motor at the concept's design point,
corrected for altitude by AER-6a's pressure term. Everything else is
carried from the record. A value the record leaves Unresolved is refused,
never assumed.

## 2. Sources read

- `LIQ7_ENGINE_CONCEPT_RECORD.md` §4 (row keys and states), §5 (the
  correction factors and the under-sizing note) and §7.3 (the JSON record:
  schema `rocketforge.engine-concept`, version 1, SHA-256 fingerprint of the
  body).
- `AER6_FLIGHT_SIMULATION.md` F9 (the pressure term) and F10 (propellant
  leaves in proportion to impulse).
- `engineering/vehicle/geometry.py` `Motor` and `engineering/vehicle/mass.py`
  (`thrust_at`, `impulse_at`).

## 3. Decisions

### M1 — How the vehicle side reads a concept

The record crosses as its JSON text, the persistence format of LIQ-7 §7.3,
the way Engine Requirement moves its record: Copy record on the Engine
Concept page puts it on the clipboard, Paste engine concept on Vehicle
Stability reads it (a file slot does the same for tests). The
reader in `rocketforge/engine/concept_motor.py` checks the schema name, the
version and the fingerprint (recomputed over the body with
`engine/propulsion_system/records.fingerprint`), then reads rows by id.

Why the record text and not a live link: the LIQ-7 code lived on another
branch while AER-6d was built, and the owner reserves merges. The text also
travels between sessions, the way a motor file does. **Done at the merge
(2026-12-14):** the reader loads the record with `ConceptRecord.from_dict`,
so LIQ-7 is the one owner of the format, and
`test_the_fixtures_are_records_liq7_reads_and_writes_unchanged` proves the
fixtures are records LIQ-7 reads and writes back unchanged.

Not taken: merging the LIQ-7 branch into the vehicle branch (reserved for
the owner); copying `engine/concept.py` (two owners of one format).

### M2 — The rows used, and refusal

| Row id | Use |
| --- | --- |
| `requirement.target_thrust` | design thrust F_d |
| `requirement.burn_time` | burn time t_b |
| `requirement.design_ambient_pressure` | reference pressure p_d of the pressure term |
| `chamber.mass_flow` | flow ṁ |
| `chamber.exit_diameter` | exit area A_e = π D_e² / 4 |
| `chamber.exit_pressure` | over-expansion warning only (M5) |
| `chamber.specific_impulse` | ideal Isp, for the corrected basis |
| `chamber.corrected_specific_impulse` | corrected Isp, for the corrected basis |

A row that is missing, or not Computed or Stated, refuses the motor with
`CONCEPT_ROW_UNRESOLVED`, naming the row and carrying its reason. A file
that fails M1's checks refuses with `CONCEPT_FILE_INVALID`. No value has a
fallback.

### M3 — Thrust level: a stated basis

The record's design point is ideal: LIQ-4 sized the flow ṁ so that the
ideal Isp gives F_d at p_d. A real engine at that flow gives less thrust,
by η_c*·η_CF (LIQ-7 §5.3). The page asks which one to fly; there is no
default.

| Basis | Thrust at p_d | Needs |
| --- | --- | --- |
| Ideal design point | F = F_d | the rows above |
| With the stated corrections | F = F_d · Isp_corr / Isp_ideal | both Isp rows Computed |

The flow stays ṁ in both: the corrected engine burns the sized flow and
gives less thrust; it is not re-sized (LIQ-7 §5.2 keeps re-sizing out).

### M4 — The curve and the propellant

- Thrust curve: ((0, F), (t_b, F)). Ignition and shutdown transients are not
  modelled (LIQ-7 §9).
- Propellant mass: m_p = ṁ · t_b. With F constant, F10's
  impulse-proportional depletion is depletion at the flow ṁ.
  **Since LIQ-8** a gas-generator concept also burns its turbine-drive flow,
  so m_p = (ṁ + ṁ_g) · t_b when the record knows ṁ_g. When it does not, the
  chamber flow alone counts and `CONCEPT_DRIVE_FLOW_MISSING` says so
  ([LIQ8_POWER_BALANCE.md](LIQ8_POWER_BALANCE.md) §7).
- Propellant CG: the vehicle's own motor's propellant CG, as stated on the
  example (the tank position is the vehicle's, not the engine's).
- Propellant pitch inertia: the vehicle's stated value scaled by
  m_p / m_p,vehicle (the same distribution, more or less mass). Without a
  stated value it stays unstated, as AER-1 allows.
- The concept's engine mass is shown beside the vehicle's mass items, not
  put in their place: the vehicle's "engine and feed" item is the
  designer's to change.

### M5 — Altitude, and two warnings

The pressure term of F9 applies with A_e and p_d from the record:
F(h) = F + (p_d − p_a(h)) · A_e. The Flight Simulation page shows the exit
diameter and the reference pressure as "from the engine concept" and does
not take its own two fields while a concept motor is in use.

- `CONCEPT_OVEREXPANDED` (warning): the exit pressure is below the ambient
  pressure at the launch site. The nozzle is over-expanded at launch; flow
  separation is not modelled, so the thrust there is the attached-flow
  value.
- `CONCEPT_NOZZLE_WIDER` (warning): the exit diameter is larger than the
  vehicle's aft diameter. Geometry only; no drag or base change is made.

### M6 — The page

Vehicle Stability gets a **Motor** group: the source (the example's motor,
or an engine concept), Paste engine concept, the basis choice, Use the
example's motor, and
the motor's carried values with their rows and the record's fingerprint.
The equations panel shows F, m_p and the pressure term with the numbers
substituted. Loading, choosing the basis and clearing the concept each
re-evaluate the vehicle once; nothing else does. The vehicle fingerprint
changes with the motor, so Flight Simulation and Flight Dispersion report
their results stale and compute only on their own Compute.

### M7 — Verification

- The reader refuses a wrong schema, a wrong version, an edited value (the
  fingerprint no longer matches) and each M2 row made Unresolved.
- The motor equals the record by hand: F_d, t_b, m_p = ṁ t_b, A_e from D_e,
  p_d; the corrected basis gives F_d · Isp_corr / Isp_ideal.
- Flown at the design ambient with no drag and no gravity term change,
  the impulse equals F t_b (a check of the curve, not of the flight).
- The pressure term: at an altitude where p_a = p_d the thrust is F; below
  it, F + (p_d − p_a) A_e.
- Both warnings fire on a built case and stay quiet on the opposite case.
- Runtime: loading a concept on Vehicle Stability evaluates once; the Flight
  page turns stale and computes nothing until Compute; no QML warning.
- Mutations: the corrected ratio inverted; ṁ t_b replaced by F t_b / g0 with
  an assumed Isp; the pressure term's sign; the inertia scaling dropped.

## 4. Implementation and verification (2026-12-14)

**Files.** `rocketforge/engine/concept_motor.py` (reader, `ThrustBasis`,
`concept_motor`); `vehicle_stability_service.py` (`THRUST_BASES`,
`build_concept_motor`, `motor_rows`, `concept_equations`,
`concept_diagnostics`, and `evaluate(..., motor=)`);
`vehicle_stability_controller.py` (`loadConceptJson`, `pasteConcept`,
`loadConceptFile`, `setThrustBasis`, `useExampleMotor`, `motorModel`,
`concept_motor()`); `flight_controller.py` and `flight_service.py` (the
concept's pressure term, the concept identity in the question,
`concept_warnings`); the Motor group on `VehicleStabilityPage.qml`; the
locked pressure fields on `FlightSimulationPage.qml`.

**Fixtures.** `tests/engine/data/engine_concept_36kn_corrected.json` and
`..._ideal_only.json` were written by the LIQ-7 code with the test stub
thermochemistry provider: a 36 kN, 40 s O₂/CH₄ gas-generator concept at
5 MPa and area ratio 8 (ṁ = 14.89 kg/s, D_e = 216.4 mm, p_e = 90.44 kPa,
p_d = 101.325 kPa). The numbers are a test chain's, not CEA values.

**Tests, against M7:**

| M7 item | Test | Result |
| --- | --- | --- |
| reader, motor, pressure term | `tests/engine/test_concept_motor.py` | 18 passed |
| controllers, warnings, staleness | `tests/application/test_concept_motor_controller.py` | 10 passed |
| runtime | `tests/application/test_vehicle_stability_runtime.py` step 11 | passed |

The runtime step pastes the record through the real button: the paste
evaluates the vehicle once and the flight stays fresh (the example's motor
is still flown); choosing the basis evaluates once more and makes Flight
Simulation stale; Flight and Dispersion compute nothing; the Flight page
shows D_e = 216.419 mm in its locked field; no QML warning.

**Mutations.** Each was applied alone and the files restored:

| Mutation | Tests failed |
| --- | --- |
| the corrected Isp ratio inverted | 2 |
| the propellant from an assumed Isp instead of ṁ t_b | 2 |
| the propellant inertia not scaled | 1 |
| the fingerprint check dropped | 2 |
| the reference pressure taken as vacuum | 3 |
| Flight ignores the concept's exit diameter | 1 |
| the concept identity left out of the flight question | 0 |

The last one is an equivalent mutant: the motor label carries the record
fingerprint, so the vehicle fingerprint already changes. The behaviour
(another nozzle makes the flight stale) is held by
`test_a_record_with_another_nozzle_makes_the_flight_stale`.

**Screenshots** at 1920 × 1080 and 1366 × 768, dark and light: Vehicle
Stability with the concept waiting for a basis and in use; Flight
Simulation computed with the `CONCEPT_OVEREXPANDED` warning; the small
example with `CONCEPT_NOZZLE_WIDER`. No QML warning.

**Full suite** (base environment, 2026-12-14): 10 093 passed, 439 skipped,
2 failed in 2 348 s. `test_theme_repaint.py` fails the same way on a clean
`master` (5e769dc) on this machine at the same time; the dwell case of
`test_visual_polish.py` passed when run again alone (3 passed). The
machine was loaded by other sessions' jobs.
