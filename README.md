# RocketForge

[![tests](https://github.com/halici21/rocketforge/actions/workflows/tests.yml/badge.svg)](https://github.com/halici21/rocketforge/actions/workflows/tests.yml)
[![Latest release](https://img.shields.io/github/v/release/halici21/rocketforge)](https://github.com/halici21/rocketforge/releases/latest)
[![Python 3.13](https://img.shields.io/badge/Python-3.13-blue.svg)](requirements.txt)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

**[Workspaces](#workspaces) · [Install](#install) · [Verification](#verification-and-freeze-status) · [Limits](#known-limitations) · [Documentation](docs/README.md) · [Changelog](CHANGELOG.md)**

RocketForge is a native Windows desktop application for the preliminary design of rockets. It
covers compressible flow, NASA CEA thermochemistry, nozzle performance, the liquid engine and its
propellant system, and the flight of the vehicle. Every result comes from a tested physics layer
that also works from Python, without the interface.

![Rocket Performance, 3D view: a LOX/LCH4 chamber at 100 bar expanded
through an Ae/At 40 nozzle in vacuum, with Isp 348.658 s, Cf 1.88903,
c* 1810.01 m/s and c_eff 3419.16 m/s beside the bell-shaped schematic](docs/images/screenshots/rocket-performance-3d.png)

*Rocket Performance for LOX/LCH₄ at 100 bar, expanded to Aₑ/Aₜ 40 in vacuum: Isp 348.658 s from
a NASA CEA chamber and the ideal rocket model. The drawing is schematic. It shows the solved area
ratio and not a solved contour.*

## Workspaces

`master` has 39 workspaces in nine families, and a separate Engine Design mode.

| Family | What you can do |
| --- | --- |
| **Compressible Flow** | Isentropic flow, mass flow, normal and oblique shocks, Prandtl–Meyer, Fanno and Rayleigh flow, and a nozzle lab for every back-pressure regime |
| **Thermochemistry** | Chamber equilibrium from NASA CEA 3.3.4 for bipropellants and solid formulations, with mixture-ratio sweeps |
| **Rocket Performance** | c\*, Cf, effective exhaust velocity and Isp from a solved chamber, in 2D or 3D |
| **Trade Study** | A sampled design space with constraints, objectives and a Pareto front |
| **Fluids and Feed** | Fluid properties from CoolProp, and pressure drop in a straight line |
| **Liquid Engine** | From a thrust requirement to propellant trade, chamber and nozzle sizing, and injector. The engine concept adds first-order estimates of cycle power balance, regenerative cooling, turbopump, length and envelope |
| **Propulsion System** | Propellant inventory, tank geometry, propellant management, pressurization and feed network |
| **Vehicle** | Sizing from payload and apogee, static stability, fin flutter, control surfaces and their actuators, 3-DOF and 6-DOF flight, Monte Carlo dispersion, and pitch, yaw and roll control |
| **Reference** | Equation library, propellant database, and 22 historical engine configurations with their sources |

**Engine Design** shows a recorded engine concept as a cycle schematic. A separate sketch mode has
no values. [Each workspace in detail](docs/REFERENCE.md#workspaces-in-detail)

| | |
| --- | --- |
| ![Nozzle Lab 3D view: a converging-diverging nozzle at p_b/p0 = 0.70 with the quasi-1D normal-shock station at A/At = 1.51009 drawn as a faint plane between the throat and exit rings](docs/images/screenshots/nozzle-lab-3d.png) **Nozzle Lab.** An internal normal shock at A/Aₜ = 1.51009 for p_b/p₀ = 0.70. | ![Thermochemistry sweep: the chamber temperature plot lifted out of a four-plot overview and enlarged in place, with the pointer readout at O/F 3.000](docs/images/screenshots/thermochemistry-sweep-peek.png) **Thermochemistry.** A 41-point NASA CEA sweep. Hovering enlarges a plot in place. |
| ![Thrust Chamber Sizing: a 100 kN LOX/LCH4 chamber at 10 MPa and Ae/At 40 in vacuum, with the design-chain strip above it showing the requirement stated, the trade and the sizing done, and the geometry and injector not run](docs/images/screenshots/thrust-chamber-sizing.png) **Thrust Chamber Sizing.** A 100 kN LOX/LCH₄ engine: throat diameter 82.21 mm. The strip shows the design chain. | ![Trade Study design space: 328 evaluated designs, specific impulse against chamber temperature, with the Pareto-efficient points for maximum Isp and minimum chamber temperature marked](docs/images/screenshots/trade-study-design-space.png) **Trade Study.** 328 evaluated designs. Every marker is a computed point. |
| ![Isentropic Flow relation: p0/p against Mach number on a logarithmic axis, with the solved state at M = 2 marked](docs/images/screenshots/isentropic-flow.png) **Isentropic Flow.** The relation, with the calculator and the checked table one tab away. | ![Reference Engines: the J-2 at its 230,000 lb nominal vacuum thrust rating, with its five capabilities and its performance reference values as printed, each with its conditions](docs/images/screenshots/reference-engines.png) **Reference Engines.** The J-2: each value as printed, with the condition it was printed at. |
| ![Vehicle Stability: a 54 mm example rocket to scale, with its centre of gravity and centre of pressure marked, a static margin of 2.80 calibres, and the margin over the burn below](docs/images/screenshots/vehicle-stability.png) **Vehicle Stability.** The static margin grows from 2.80 calibres at ignition as the motor burns. | ![Flight Simulation: the same rocket flown to 1586 m in 3-DOF, with its trajectory to scale and plots of altitude, air speed, dynamic pressure, angle of attack, static margin and drag](docs/images/screenshots/flight-simulation.png) **Flight Simulation.** The same rocket reaches 1586 m, at a maximum of Mach 0.766. |

## Install

### Windows build

Download the ZIP from [Releases](https://github.com/halici21/rocketforge/releases/latest), extract
it and open `RocketForge.exe`. It needs no Python.

> The current build is `v0.1.0` of 2026-09-14. It has the compressible-flow, thermochemistry,
> performance, trade-study and fluids workspaces. Liquid Engine, Propulsion System, Vehicle and
> Reference Engines are newer: run them from source.

### From source

You need Windows and Python 3.13. This installs every optional part:

```powershell
git clone https://github.com/halici21/rocketforge.git
cd rocketforge
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-thermochemistry.txt -r requirements-fluids.txt -r requirements-3d.txt
.\.venv\Scripts\python.exe main.py
```

Only `requirements.txt` is required. The other files add features:

| File | Adds | Needed for |
| --- | --- | --- |
| `requirements-thermochemistry.txt` | NASA CEA | Thermochemistry, Rocket Performance, Trade Study, most of Liquid Engine |
| `requirements-fluids.txt` | CoolProp | Fluid Properties, Line, propellant densities |
| `requirements-3d.txt` | PySide6-Addons | 3D views |

> **conda and miniforge users:** use a plain virtual environment. A conda `icu` on the DLL search
> path breaks `import PySide6.QtCore`.

### Use the physics from Python

```python
from rocketforge.physics.compressible import PerfectGas, nozzle

air = PerfectGas(gamma=1.4, gas_constant=287.05)  # J/(kg K)
result = nozzle.classify(2.0, 0.70, air).unwrap()  # exit area ratio, back pressure ratio
print(result.regime.value, result.shock.area_ratio_shock)
```

More examples are in [examples/compressible](examples/compressible).

## How it works

- **Layers.** `core → evidence → physics → engineering → engine → providers → comparison →
  application`. Qt lives only in `application`, and NASA CEA and CoolProp only in `providers`.
  A [test](tests/test_architecture.py) enforces these boundaries.
- **Views never solve.** Plots, tables and the Inspector share one selection of solved results.
  Zooming, selecting and switching between 2D and 3D start no solver.
- **Honest drawings.** The solvers are 0-D and 1-D, so there is no CFD picture and no invented
  contour. The one 2-D solution, for nozzle divergence in the Engine Concept, appears as a number.
- **Same numbers in the package.** A packaged build must give the same values as its source
  commit, bit for bit.

### Verification and freeze status

"Frozen" means that the outputs, tolerances and public API do not change without a recorded
decision.

| Area | Status |
| --- | --- |
| Classic gas dynamics (Fanno, Rayleigh, isentropic, normal and oblique shock, Prandtl–Meyer, mass flow) | Frozen, `rocketforge.physics.compressible`. The isentropic, normal-shock and Prandtl–Meyer calculators compare each state with Anderson's published tables |
| Thermochemistry | **Verified.** NASA CEA is the provider, and Cantera is an independent check in development only. Both agree with published references: [verification report](docs/engineering/verification/CEA_CANTERA_VERIFICATION_R1.md) |
| Fluid properties | Frozen, `rocketforge.physics.fluids` |
| Line and transport (pressure drop, friction) | Frozen v1.0, `rocketforge.engineering.line` |
| Chamber and nozzle performance (c\*, Cf, Isp) | Frozen v1.0. Scalar only: no geometry, contour or dimensions |
| Engine concept (cycle, cooling, turbopump) | First-order estimates, not frozen. Set beside [NASA's RL10A-3-3A model](docs/engineering/design/VAL1_RL10A33A_COMPARISON.md), [measured heat flux](docs/engineering/design/VAL2_MEASURED_HEAT_FLUX.md), and [published F-1 and SSME turbopump data](docs/engineering/design/VAL3_F1_SSME_COMPARISON.md), without a pass or fail verdict |
| Vehicle and flight | Preliminary design, not frozen. Sources and limits: [design documents](docs/engineering/design/VEHICLE_AERO_CONTROL_SCOPE.md) |

### Known limitations

- **Preliminary design only.** Do not use the results as a clearance for hardware or flight.
- **Performance is the ideal-rocket model**, with no efficiency factors. The Engine Concept
  evaluates a nozzle contour that you state. It designs none.
- **Flight models are simplified.** The built-in aerodynamics are linear and subsonic, the sensors are
  perfect, and a flight stops where its aerodynamic source ends.
- **Engine Design solves nothing.** It displays the concept recorded on the Engine Concept page.
  Its sketch has no values.
- **SI only.** Pressure entry in Thermochemistry, Fluid Properties and Line also takes bar and MPa.
- **Verified on Windows 11.** The 3D view needs a 3D-capable renderer. Without one, the 2D view
  stays and says why.

The full list is in [docs/REFERENCE.md](docs/REFERENCE.md#known-limitations).

## Development

### Testing

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
```

Tests of NASA CEA and CoolProp need their profiles, as in the full installation above. Always call
the interpreter of the virtual environment: a bare `python` or `pytest` can start the wrong one.

CI runs three jobs on every push: the base suite, the production profile with NASA CEA and
CoolProp, and the base suite at the lowest declared versions. Tests that read the untracked
`acceptance/` folder skip themselves and give the reason.

### Building the Windows executable

```powershell
.\build_exe.bat
```

This is the only build command. It refuses a dirty or unpushed tree, stamps the commit into the
package and checks the result by running it. See
[Build and launch](docs/engineering/release/BUILD_AND_LAUNCH.md).

### Documentation

| Document | Contents |
| --- | --- |
| [docs/README.md](docs/README.md) | Index of specifications, design documents and verification reports |
| [docs/REFERENCE.md](docs/REFERENCE.md) | Workspaces in detail, keyboard shortcuts, project structure, design system, all limitations |
| [Visualization contract](docs/engineering/INTERACTIVE_VISUALIZATION_CONTRACT.md) | What the interactive views may and may not do |
| [CONTRIBUTING.md](CONTRIBUTING.md) | How to send a change |

## Citation and license

To cite RocketForge, use [CITATION.cff](CITATION.cff) and state the commit or release that you used.

[MIT](LICENSE). Files copied from other projects keep their own licences: see
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
