# LIQ verification roadmap

Status: the owner approved V1 on 2026-12-24; it is in [V1_PHASE_AGREEMENT.md](V1_PHASE_AGREEMENT.md). The owner approved V2
on 2026-12-26; it is in [V2_TEST_AUDIT.md](V2_TEST_AUDIT.md). The owner approved V3 on
2026-12-27; it is in [V3_SOURCES.md](V3_SOURCES.md). The owner ordered V4 on
2027-01-02; it is in [V4_NUMERICS.md](V4_NUMERICS.md). V5 and V6 are PROPOSED and have not started. Section 1 is the state
before V1.

Three questions for LIQ-1 to LIQ-18:

1. Do the tests test the right thing, or only run the lines?
2. Does each equation match a source that somebody opened?
3. Do the phases agree with each other inside one record?

## 1. What is known today

Measured at `0086a27` unless another place is given.

| Fact | Value | From |
| --- | --- | --- |
| Full suite | 13 212 passed, 0 failed, 25 skipped, 1466 s in six processes | 2026-12-24 |
| Line coverage of the LIQ relations and services | 96 to 100 % per file | audit of 2026-12-23, at `0fd2b87` |
| Branch coverage | not measured | the same data file |
| Audit findings that line coverage would have shown | none of C1 to C15 | audit, section 3 |
| Public functions in the LIQ engineering packages | 56 | static count |
| Functions with a machine-readable source link | 11, none reviewed by a second person | `SOURCE_METADATA.md` |
| Functions no test calls by name | `bartz.property_correction`, `channel.colburn_coefficient` | static count; they run through their callers |
| Engines compared | RL10A-3-3A (expander), F-1 (gas generator), SSME (staged) | VAL-1, VAL-3 |
| Not compared with any engine | full-flow staged, methane, storable pairs, pressure-fed | same |

**Line coverage is not the gap.** The files that held C3, C5, C6 and C7 were covered by 97 to 99 %. Each phase was tested
on its own terms; the fault was between two phases.

**A new example, found while this page was written.** The LIQ-6 fuel density is stated by the designer. LIQ-16 reads the
real density of the same propellant. With methane:

| LIQ-6 density | Real density in the record | Fuel pump power | Warning |
| --- | --- | --- | --- |
| 422.6 kg/m³ | 420.6 kg/m³ | 4.97 MW | none needed |
| 900 kg/m³ | 420.6 kg/m³ | 2.26 MW | **none** |

**The source notes disagree.** LIQ-5 and LIQ-6 cite Sutton sections 8.1, 8.2, 8.9 and 10.4 with equation numbers. LIQ-15
and LIQ-16 say that chapters 8 and 10 were not read. Which pages were opened is not recorded in one place. *(Settled in V3.)*

## 2. Phases

The order follows the evidence: the faults found so far were between phases, so that check comes first.

### V1. Agreement between phases

1. List every quantity that more than one phase states or computes: temperatures, densities, pressures, flows, areas,
   wall temperature, throat radii, gas properties.
2. Give each pair one class: *same value*, *different by definition* (with the reason), or *must be checked*.
3. Check the whole record once: mass per branch, energy from tank to chamber, the pressure ladder from tank to chamber,
   and shaft power.
4. Run chains over a seeded grid of cycles, propellants, thrusts and pressures, with real CEA and CoolProp.
5. Add a warning, or a refusal, where two values contradict.

Done when every pair has a class, every *must be checked* pair has a test, and the grid closes each balance to a tolerance
stated before the run.

### V2. Do the tests test the right thing?

1. Give each physics test one evidence class: independent second method, printed example, conservation law or limit,
   recorded value, or behaviour only.
2. List the functions that have only the last two classes. They are the real gaps.
3. Measure branch coverage.
4. Change operators, constants and comparisons in the 56 functions by script, and count what the tests catch. Until now
   the LIQ phases used changes chosen by hand, and the audit took a sample of the whole project (285 changes, 29 not
   caught).
5. Check the scaling of each function with its units.

Done when each function has at least one test of the first three classes, and each surviving change is either caught by a
new test or shown to be equivalent.

### V3. Sources

1. For each of the 56 functions write one of: source and equation, first principles (with the derivation), or no source.
2. Open each printed equation again and compare it with the code: form, units, range of validity.
3. Settle the Sutton pages and correct the documents that disagree.
4. Compare the stated range of each correlation with the range the program accepts.

Done when no function is without a class and no document cites a page that was not opened. A second person's review stays
open; an assistant cannot give it.

### V4. Numerics

1. Step and grid convergence of the cooling-channel march, the nozzle contour and the wall-heat integrals, with an
   observed order.
2. Tolerance and bracket of each root solve, and what happens when no root exists.
3. Behaviour at the edges of the fluid model and near the critical point.

Done when each reported digit is larger than the numerical error.

### V5. Comparison with reality

1. Repeat VAL-1, VAL-2 and VAL-3 after V1 to V4 and record the differences before and after. Nothing is tuned.
2. Check the equilibrium chamber with a second code. Cantera is a candidate and is not installed.
3. Look for a published balance of a methane or full-flow engine. Whether one exists with enough data is unknown.
4. State for each output the difference found and the range it was found in.

Done when each main output has a stated difference, or says that it has never been compared.

### V6. Keep it

1. Put the agreement grid of V1 and a short set of the V2 changes into CI.
2. Write one table: function, source, evidence class, compared with.

## 3. Rules

- A tolerance is written down before the run that uses it.
- A finding is reproduced before it is fixed, and each fix is a commit of its own.
- No coefficient is adjusted to an engine.
- C1, C2 and C13 are fixed on the local branch `fix/condensed-products`, which is not merged. V1 and V5 use real CEA, so
  that branch goes into `master` first; otherwise fuel-rich cases are measured with the known fault.
- Each phase ends with a full suite run. Merge and push need the owner's order.

## 4. Decisions for the owner

| No. | Question | Proposal |
| --- | --- | --- |
| R1 | Start with V1, after `fix/condensed-products` is merged? | Yes |
| R2 | A contradiction such as the density: warn or refuse? | Warn, and refuse only what physics forbids |
| R3 | Install `coverage` (V2) and Cantera (V5) in a separate environment? | Yes, outside the application's environments |
| R4 | Sutton & Biblarz, 9th ed.: can the owner supply chapters 8 and 10? | Done: the owner's copy was read for V3 |
