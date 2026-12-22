# LIQ-18: the analysis package

Status: implemented 2026-12-22 on `feature/liq18-analysis-export`. Phase of the roadmap approved on 2026-12-16
(`ENGINE_CONCEPT_DESIGN_SCOPE.md` §11 R1).

## 1. What it is for

RocketForge stays zero- and one-dimensional. Flow separation, a hot streak, a channel corner or a wall stress needs another
program: CFD, conjugate heat transfer or finite elements. That program needs the wall, the conditions on its edges and the
gas. LIQ-18 writes these to files. It runs no outside program, makes no mesh and writes no solver's own format.

No new physics. Every number is in the recorded concept, follows from it by a formula of an earlier phase, or is one of
the four derived gas values of §4.

## 2. What it reads

**The record, and nothing else.** So a loaded record exports as well as a fresh one, and a stale record exports what it
holds. The page still says that it is stale, and the export message repeats it.

The record does not keep the wall itself, the gas's γ or the flow along the wall. The package builds them again and
**checks them against the rows that the record does keep** (§5). A table that does not reproduce the record is withheld.
That happens when an older version of a model wrote the record. A file that somebody edited does not load at all, because a
record carries its own fingerprint.

## 3. Files

One new folder, `rocketforge-engine-<12 digits of the record's fingerprint>`, inside the folder that the user chooses. An
existing folder is never written into: the next free name gets `-2`, `-3` and so on.

| File | Holds | Needs |
| --- | --- | --- |
| `manifest.json` | schema, axes and units, every column, the checks, what is absent and why, the SHA-256 of the other files | always |
| `conditions.json` | gas, inlet, outlet, wall and channel values, each with unit, state, source and reason; the exact wall segments | always |
| `concept_record.json` | the record, as Copy record gives it | always |
| `contour.csv` | the gas-side wall as points: segment, x, r, slope, A/At | a LIQ-14 wall, either half |
| `gas_along_wall.csv` | at the same points: one-dimensional Mach number, pressure, temperature, density, speed; the adiabatic wall temperature when the Prandtl number is known | the contour and γ |
| `nozzle_wall_pressure.csv` | the wall pressure of LIQ-14's two-dimensional flow, throat to exit | the diverging half and γ |
| `wall_heat.csv` | the cooled wall at its one stated temperature: adiabatic wall temperature, h_g, heat flux; the last point is the cooled end | LIQ-9 without a channel, on a contour |
| `cooling_channel.csv` | each pass in flow order: wall area, channel count, width and depth, h_g, heat flux, both wall temperatures, coolant temperature and pressure | a LIQ-15 solution |

SI units, radians. x is on the engine axis, zero at the throat plane and positive towards the exit. r is the distance from
the axis. A CSV has one header line, commas, decimal points and no blank cell: a column is complete or it is not there.
Numbers have as many digits as a double needs, so reading them gives the same numbers.

The exact wall is in `conditions.json` as well: each segment is a `line` (two ends), an `arc` (ends, centre, radius) or a
`parabola` (the three control points of a quadratic Bézier curve). A CAD program or a mesher can take these in place of the
points.

The points divide each segment evenly in its own parameter. A step is at most a tenth of the throat radius long and turns
the wall by at most one degree. Segment ends are points, so a corner is never cut.

## 4. Derived values

| Value | Formula | Why |
| --- | --- | --- |
| γ | `1 + 2 (T0/Te − 1)/Me²` | the record names its basis and not its value; T0, the exit temperature and the exit Mach number are rows |
| gas constant | `Ru / M` | from the molar-mass row |
| cp of the one-γ gas | `γ R/(γ − 1)` | a solver with one γ needs this cp; the recorded hot-gas cp is CEA's frozen one, and both are written with their names |
| speed of sound in the chamber | `(γ R T0)^½` | acoustic modes |

The viscosity's temperature exponent, 0.6, is the one Bartz's equation uses (LIQ-9 §3.1). It is written with that source.

## 5. Checks against the record

Relative difference at most 1e-6; otherwise the table is withheld and the manifest says so. Every check made is written
with both numbers.

| Package | Record |
| --- | --- |
| c\* from γ, R and T0 | `chamber.characteristic_velocity` |
| wall areas of both halves | `contour.chamber_wall_area`, `contour.nozzle_wall_area` |
| exit diameter | `chamber.exit_diameter` |
| lowest and last wall pressure | `contour.lowest_wall_pressure`, `contour.exit_wall_pressure` |
| heat flux at the throat | `cooling.throat_heat_flux` |
| channel stations: number, pass, position and area ratio of each | the recorded profile |
| channel heat, Σ q dS | `cooling.heat_load` |

After writing, the folder is read back and compared with what was to be written. A difference is reported as a failure.

## 6. What the numbers are not

The manifest carries these sentences, because the folder travels without this document.

- The mass flow is LIQ-4's ideal one. A real engine needs more for the same thrust.
- The gas is that of the propellants as stored. `total_temperature_as_injected` is the warmer one, where LIQ-13 knows it.
- One γ, no friction, no chemistry in the nozzle. The one-dimensional values are a first guess and not a boundary condition
  inside the nozzle.
- The chamber pressure is taken as the total pressure at the nozzle inlet. The pressure lost by burning is a separate value.
- The two-dimensional flow is inviscid and enters uniform at Mach 1.01.
- The heat-transfer coefficient is Bartz's correlation, not a measurement.
- Ambient pressure is the design point's.

## 7. Page

**Export…** beside Copy record opens a folder dialog. The message line names the folder and the number
of tables, and says that `manifest.json` names what is absent. Without a record the button is off. Nothing is recorded, and the record does not change.

## 8. Decisions taken under delegation (2026-12-22)

| # | Decision | Reason |
| --- | --- | --- |
| A1 | Read from the record only | a package always belongs to one fingerprint; works on a loaded record |
| A2 | Rebuild and check, no new record version | the record has all operands; storing the wall would change every record |
| A3 | A missing table is named, the package is still written | the ledger's rule: unresolved is never zero, and never silent |
| A4 | Plain CSV and JSON, no solver format | the outside program is not chosen; both are read by every candidate |
| A5 | Never write into an existing folder | an export must not destroy an earlier one |
| A6 | The LIQ-17 study stays out | it is not in the record (LIQ-17 §7), so it has no fingerprint to travel with |
| A7 | No time stamp | the same record gives the same bytes |

## 9. Verification

| What | How |
| --- | --- |
| Same values after reading | the package equals the one that was written, and the plain `csv` module with `float()` gives the same doubles, including 5e-324 and −0.0 |
| Wall | points on `DivergingWall.radius` and `slope`; volume and area of the chords against the chamber volume and wall area; every joint a point; step and turn limits |
| One-dimensional gas | ρuA equals the recorded mass flow at every point, the state equation, the energy equation with the package's own cp, and the recorded exit state |
| Nozzle wall pressure | a second march on a wall of unit throat radius |
| Wall heat | the trapezoid sum over the points against the recorded heat load; the throat flux |
| Channel | all four routes: the recorded profile, ribs and channels that fill the section, Σ q dS and Σ dS against the ledger |
| Checks | a record with one number changed by 1e-5 loses exactly the tables that need it; by 1e-7 it loses none |
| Folder | an existing folder stays byte for byte; a full disk leaves nothing behind; a changed byte is found |
| Page | the real button and folder dialog, in `test_engine_concept_runtime.py` |

Sixty-nine planted faults, one at a time on a green baseline. Four of the first 68 were not caught and showed gaps in the tests
(a check on a negative value, a wall cooled to the throat alone, the adiabatic temperature along the channel, a check without
a finite number). The tests now cover them, and all 69 are caught.

Two real records, with NASA CEA and CoolProp (measured 2026-12-22):

| Record | Tables | Checks | Build | Write and read back |
| --- | --- | --- | --- | --- |
| RL10A-3-3A of VAL-1, one wall temperature | contour 291 points, gas, wall pressure 551, wall heat | 7, largest difference 1.2e-16 | 0.9 s | 0.3 s |
| RL10A-3-3A of VAL-1, tubes of LIQ-15 | contour, gas, wall pressure, channel 102 stations | 9, largest difference 1.2e-16 | 1.6 s | 0.7 s |
| SSME of VAL-3, no contour | none; the values and the reasons only | 1 | under 0.1 s | 0.1 s |

The page waits while it writes, about two seconds at most in these cases.

## 10. Left open

- No outside program has read a package yet. The first one that is chosen may need its own column names or a mesh.
- The equilibrium composition of the gas is not in the record, so a reacting-flow program gets the propellants and the mixture
  ratio and has to solve its own inlet.
- Channel corners, manifolds and the outer wall are not modelled, so they are not in the package.
- The current `dist` package is older than this phase.
