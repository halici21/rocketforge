# Source metadata of engineering functions

Some functions carry a machine-readable link to the source they implement. The decorators come from
[YKN](https://github.com/ayberkdt/YKN), an evidence and citation tool. They attach metadata and return
the same function object, so signatures, results and run time do not change.

```python
from rocketforge.core._scimeta import scientific_method, source


@scientific_method("rocketforge.turbopump.specific_speed", operation="pump.specific_speed")
@source("REF-NASA-SP-8109", where="p. 6, eq. (1)", review="equation_read")
def specific_speed(speed: float, volume_flow: float, head: float) -> float: ...
```

## What is in the repository

| File | Content |
| --- | --- |
| `rocketforge/core/_scimeta.py` | YKN's decorator file at commit `b19c44a` (2026-12-21), copied without a change |
| `docs/references.json` | the sources that the decorators name, in YKN's reference format |
| `pyproject.toml` | the `[tool.ykn]` table; RocketForge is still not an installable package |
| `tests/core/test_source_metadata.py` | the gate: known source, stated place, unique identifier, unchanged copy |
| `LICENSES/YKN.txt` | YKN's BSD 3-Clause licence; the package carries it too |

RocketForge does not depend on YKN. This is YKN's integration mode M1, one copied file.

## Marked functions

State of 2026-12-27. Each printed equation was opened again and compared with the code.

| Function | Source | Place |
| --- | --- | --- |
| `similarity.specific_speed` | NASA SP-8109 | p. 6, Eq. (1) |
| `similarity.tip_speed` | NASA SP-8109 | p. 8, Eq. (7) |
| `similarity.suction_specific_speed` | NASA SP-8109 | p. 11, Eq. (8) |
| `similarity.net_positive_suction_head` | NASA SP-8109 | p. 88, NPSH |
| `similarity.spouting_velocity` | NASA SP-8107 | p. 111, Eq. (24), denominator |
| `bartz.property_correction` | JPL TR 32-387 | p. 30, Eq. (49) |
| `bartz.heat_transfer_coefficient` | JPL TR 32-387 | p. 30, Eq. (50) |
| `bartz.adiabatic_wall_temperature` | JPL TR 32-387 | p. 39, Eq. (65) |
| `channel.colburn_coefficient` | NASA TM-107318; Sutton, 9th ed.; NASA TN D-4332 | pp. 120-121, without the curvature factor (`adapts`); p. 318, Eq. (8-24) (`adapts`); pp. 1, 3, 6, which limit it (`background`) |
| `channel.heated_tube_coefficient` | NASA TN D-4332; NASA CR-171051 | p. 12, Eqs. (19), (20); appendix, methane measured against it (`background`) |
| `similarity.specific_speed_si` | Sutton, 9th ed. | p. 381, Eq. (10-9) |
| `gas_generator.turbine_expansion` | Sutton, 9th ed. | p. 389, Eq. (10-18) |
| `hydraulics.orifice_sizing` | Sutton, 9th ed. | pp. 280-282, Eqs. (8-1), (8-2), (8-5) |
| `hydraulics.dynamic_head` | Sutton, 9th ed. | p. 423, Eqs. (11-6), (11-7), the dynamic head |
| `pressure_budget.branch_budget` | Sutton, 9th ed. | p. 377, Eq. (10-7) |
| `relations.cylindrical_conical_chamber` | Sutton, 9th ed. | p. 285, Eq. (8-8), with the 1/3 it lacks; p. 287, Eq. (8-9) (`adapts`) |
| `pressure_loss.combustion_pressure_ratio` | NASA TM-100785 | p. 3, Eq. (4) |
| `nozzle_length.bell_nozzle_length` | NASA SP-8120 | p. 12, section 2.1.2 |
| `wall.bell_wall` | NASA SP-8120 | p. 15, Fig. 5(a), which prints no equation (`adapts`) |
| `walls.cylinder_thickness` | Huzel and Huang | p. 339, Eq. (8-30), without the weld efficiency |
| `walls.ellipsoidal_dome_thickness` | Huzel and Huang | p. 338, Eq. (8-17) with Fig. 8-7 |
| `walls.clamped_plate_thickness` | NASA TM X-73306 | section B9, p. 18, Table B9-3 |
| `shells.buckling_correlation` | NASA SP-8007 (1968) | p. 5, Eqs. (5), (6); p. 7, Eqs. (9), (10) |
| `shells.buckling_stress` | NASA SP-8007 (1968) | p. 4, Eq. (4) |
| `shells.body_wall_thickness` | NASA SP-8007 (1968) | p. 13, Eq. (30) |
| `vessels.end_stress_factor` | Huzel and Huang | p. 338, Fig. 8-7, combined stress |
| `vessels.tank_end_thickness` | Huzel and Huang | p. 338, Eq. (8-17) |
| `vessels.thin_sphere_thickness` | Huzel and Huang | p. 337, Eq. (8-11) |
| `vessels.crushing_pressure_end` | Huzel and Huang | p. 339, Eq. (8-27) |
| `vessels.crushing_pressure_barrel` | Huzel and Huang | p. 339, Eqs. (8-33), (8-34) |
| `joints.bolt_stress_area` | SAND2008-0371 | p. 29, Eq. (37) |
| `joints.ring_flange_thickness` | Timoshenko, part II | p. 141, Eq. (129) |

## Mark another function

1. Open the source and compare its equation with the code.
2. Add the source to `docs/references.json` if it is not there.
3. Write the page and equation in `where`. If you did not open the source, write `where=None` and leave
   `review` out; the link is then `pending`, and the test refuses it.
4. Add a row to the table above.

`equation_read` means that the author of the change, or a coding assistant, read the equation.
`mapping_reviewed` needs a second person. No link has it yet. A link says where an equation comes from.
It is not evidence that the code is correct; the tests are.

**Do not mark a file under a freeze manifest.** A decorator changes its digest.

## Run YKN

YKN is an optional developer tool. With a checkout of commit `b19c44a` at `path\to\YKN`:

```powershell
$env:PYTHONPATH = "path\to\YKN\src"
.venv\Scripts\python.exe -m ykn catalog build
.venv\Scripts\python.exe -m ykn doctor
```

`catalog build` writes `.science/catalog.json`, which is not tracked. On 2026-12-22 `doctor` passed: 11
methods, 5 references, 0 errors, and the copied file reported as `current`. 3703 public symbols are not
classified; under the `development` policy that is not an error.

## Update the copy

1. Copy `src/ykn/citations/scimeta.py` over `rocketforge/core/_scimeta.py`.
2. Put the new SHA-256 in the test, and the new commit here and in `THIRD_PARTY_NOTICES.md`.
3. Run the test and `ykn doctor`.
