# HW-2: vehicle hardware in three dimensions

Status: IMPLEMENTED on the local branch `design/engine-hardware-3d` (2026-12-27); not merged. Second section of the
owner's request for realistic, interactive 3D "whose sizing is not made up" ([HW-1](HW1_ENGINE_HARDWARE.md) is the first).
The decisions in §8 were taken under the owner's standing delegation.

The page **Vehicle Hardware** draws a stated vehicle as solid parts: nose, skin, two liquid tanks or a solid grain, and
fins. It has three views. *Body* shows the parts and their sizes. *Burn* moves the time: the liquids sink, the centre of
gravity moves. *Loads* colours the skin by the share of the allowed load and draws the air's forces.

## 1. What it reads

The vehicle in use on Vehicle Stability (AER-1): shape, masses, motor, fins. It changes nothing there. When that vehicle's
motor is the engine concept recorded in this session (AER-6d), its engine is drawn too, with the sizes of the Engine
Hardware page. Otherwise the page says why no engine is there.

Twenty more values are stated on the page, none with a default: the flight condition (Mach number, altitude, angle of
attack, time of the burn), the skin's material and least wall, the fins' strength, the wanted flutter margin, and the
propellants' densities, mixture ratio, ullage, tank pressure and the gap between the tanks. A solid motor needs its
propellant density instead of the last six.

## 2. Flight loads

`engineering/vehicle/body_loads.py`. The vehicle is one rigid body at one instant.

* The air pushes sideways at each component's centre of pressure, `F = q S C_Nα α` (the Barrowman model of AER-1).
* Every mass resists with its own acceleration: `a(x) = F/m + θ'' (x_cg − x)`. This is Newton's and Euler's law, with no
  source needed. A mass that states its own inertia also carries a couple.
* Shear and moment are the sums of both sets ahead of a station. They must vanish at the aft end. The page shows what is
  left as a share of the largest moment; in the example it is 6e-16.
* Along the axis, the thrust pushes at the aft end. **All drag acts at the nose**, which gives each station more
  compression than it has.

**Not covered:** Mach 1 and above, where the loads can be higher; gusts; bending vibration; a turned engine or surface;
separation, handling and landing. A least wall that is stated for handling often sets the size of a small rocket.

## 3. Strength rules

The loads carry the stated safety factor.

| Part | Rule | Source |
| --- | --- | --- |
| Skin, buckling | `N/(2πrt)/σ_c + M/(πr²t)/σ_b = 1`, with `σ = γ E t / (r √(3(1−ν²)))` | NASA SP-8007 (1968): p. 4 Eq. (4); p. 13 Eq. (30), read as page images |
| its `γ` | `1 − 0.901 (1 − e^−φ)` in compression, `1 − 0.731 (1 − e^−φ)` in bending, `φ = √(r/t)/16` | same, p. 5 Eqs. (5), (6) and p. 7 Eqs. (9), (10) |
| Skin, strength | `N/(2πrt) + M/(πr²t) = σ` | thin-wall statics |
| Tank barrel | `t = p r / σ` | HW-1, Huzel and Huang p. 339 |
| Tank ends, 2:1 ellipse | `t = 1.2 p a / σ` | HW-1, Huzel and Huang p. 338 |
| Fins, bending | `σ = 6 M / (c_r t²)` with AER-3's root moment | plate statics on the whole root |
| Fins, flutter | AER-3's screen; the flutter speed grows with `t^(3/2)` | NACA TN 4197 |

* A tank's pressure is the stated one plus the column of its liquid at the vehicle's acceleration.
* The help of the tank pressure against buckling is **left out**. SP-8007 allows it, but only while the tank is
  pressurised.
* SP-8007's factors come from tests with r/t below 1500. A thinner skin is refused. For an unsupported length above five
  radii the source asks for caution; the page says so with a note.
* The nose is sized where its radius is at least half of its base's. The rest gets the same wall.
* No stiffeners, frames, joints, doors, welds or thermal stress. **This is a preliminary layout and no stress analysis.**

A made wall is the next tenth of a millimetre, and at least the stated least wall. A fin whose thickness the vehicle
states keeps it, and a note says when that is less than needed.

## 4. Tanks

The tanks are part of the skin, the oxidiser is ahead. Their volume is the propellant mass over the density and the filled
share, and their place follows from the propellant's stated centre of gravity: with full tanks, the two liquids have
exactly that centre. Tanks that do not fit the body are refused, with the stations they would need.

In *Burn*, both levels fall in the mixture ratio. The liquids sink, so the centre of gravity differs from Vehicle
Stability, which keeps the propellant's centre at one place. The page says it. The liquids are drawn at rest.

## 5. The example

Built around the 20 kN engine that ships with HW-1; its thrust, burn time and propellant mass are the record's. The other
masses are round numbers. 0.42 m by 7.5 m, 657 kg at liftoff, Mach 0.8 at 1.6 km.

| Part | Needed | Made |
| --- | --- | --- |
| Nose | 0.36 mm | 0.8 mm |
| Body ahead of the tanks | 0.50 mm | 0.8 mm |
| Tank barrels, and between them | 0.65 mm | 0.8 mm |
| Body behind the tanks | 0.57 mm | 0.8 mm |
| Tank ends | 0.59, 0.51 mm | 0.8 mm |
| Fins | 6.31 mm (flutter) | 7.0 mm, stated |

Largest moment 2.16 kN m at 4.13 m; largest compression 20 kN. Buckling rules every stretch of skin, and the stated least
wall of 0.8 mm covers all of it.

## 6. The view

The stage of HW-1, now shared (`RFSolidStage.qml`). A rocket is long, so it lies across the picture, nose to the left like
the charts; in *Burn* it stands. Each 1000 scene units are the vehicle's length.

**Chosen, not calculated:** the oxidiser ahead, 2:1 tank ends, square fin edges.
**Not drawn, because nothing calculates them:** payload, avionics, frames, joints, pipes between the tanks and the engine.

PySide6 6.12.0 crashes when QML binds to a property of a Python class whose notify signal belongs to that class's Python
base class. The two controllers therefore have a signal of their own (`hardware_page.py`).

## 7. Tests

`tests/engineering/vehicle/test_body_loads.py` (curves of SP-8007, balance, Newton, a dumbbell by hand),
`tests/engine/test_vehicle_hardware_sizes.py`, `tests/application/test_vehicle_hardware.py` (the drawn metal has the
calculated mass, the drawn liquid is the liquid that is left), `test_vehicle_hardware_runtime.py` (the real shell).

## 8. Decisions

| | Decision | Why |
| --- | --- | --- |
| V1 | a rigid body at one stated instant | every number can be checked by balance; a gust or a bending mode needs data that the vehicle does not have |
| V2 | all drag at the nose | on the safe side, and the drag's share of each part is not known to the wall |
| V3 | the 1968 edition of SP-8007 | public, read page by page; the 2020 revision was not read |
| V4 | pressure relief left out | a skin that needs its tank pressure is a decision for the designer |
| V5 | tanks integral with the skin | the vehicle states one diameter; separate tanks would need a second one |
| V6 | masses without a shape are not drawn | their shape would be made up |
