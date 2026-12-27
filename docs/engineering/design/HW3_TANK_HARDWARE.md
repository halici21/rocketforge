# HW-3: tank hardware in three dimensions

Status: IMPLEMENTED on the local branch `design/engine-hardware-3d` (2026-12-27); not merged. Third section of the
owner's request for realistic, interactive 3D "whose sizing is not made up" ([HW-1](HW1_ENGINE_HARDWARE.md) is the engine,
[HW-2](HW2_VEHICLE_HARDWARE.md) the vehicle). The decisions in §8 were taken under the owner's standing delegation.

The page **Tank Hardware** (Propulsion System) draws the two propellant tanks, their gas bottles and their lines as solid
parts. It has three views. *Parts* shows the parts and their sizes. *Expulsion* empties the tanks. *Stress* colours the
walls by the share of the allowed stress.

## 1. What it reads

One current chain of results: Propellant Inventory (SYS-1), Tank Geometry (SYS-2) and Tank Pressurization (SYS-4). From them
come the inside shape and volume, the liquid, the mass flow, the gas, the tank pressure and the bottle. It changes nothing
there. A stale or refused result is not drawn. A tank whose pressurization is only an intent has no pressure and is refused.

Fourteen values are stated on the page, none with a default: the relief setting over the stated pressure, the largest
acceleration, the tanks' material, weld efficiency, safety factor and least wall, the bottles' strength, density and factor,
and the velocities in the lines. Two tanks without bottles need ten of them.

## 2. Pressure

Pressures are absolute and the outside is a vacuum, which is the largest difference that a flight gives.

* The highest gas pressure is the stated one times the relief setting.
* The liquid adds its column, `ρ a h`, at the largest acceleration. The wall is sized for the lowest point at the start.
* During the expulsion the tank and bottle pressures follow SYS-4's relations: the bottle gives `p V / (R T)` to the space the
  liquid leaves, and the gas that stays expands with `p ~ m^n`. The curve meets SYS-4's own end pressure.

## 3. Strength rules

The allowed stress is strength × weld efficiency / safety factor.

| Part | Rule | Source |
| --- | --- | --- |
| Barrel | `t = p a / σ` | Huzel and Huang p. 339, Eq. (8-30) |
| Ends | `t = K p a / σ`, `K` from the chart, 0.67 at a hemisphere to 1.20 at 2:1 | same, p. 338, Eq. (8-17) and Fig. 8-7, combined stress |
| Sphere | `t = p a / 2σ` | same, p. 337, Eq. (8-11) |
| Gas bottle | `σ = p (Ro³ + 2 Ri³) / (2 (Ro³ − Ri³))` at the inner face | Lamé's solution, solved in the test from its two boundary conditions |
| Lines, bore | `ṁ = ρ v π d²/4` | continuity |
| Lines, wall | `t = p r / σ` | as the barrel |
| Crushing, ends | `2 C E t² / (k a)²`, `C = 0.05` | same, p. 339, Eq. (8-27); 0.05 is the low end of the book's 0.05 to 0.10 |
| Crushing, barrel | two fits, for short and for long barrels | same, p. 339, Eqs. (8-33), (8-34) |

* The book's Sample Calculation (8-3) is a test: 0.171, 0.162 and 0.202 in walls, and 16.3, 14.7 and 13.9 psi to crush them.
* `K` was read from the chart to about two digits. The chart ends at 2:1, so a flatter end is refused.
* **Eq. (8-14) of the book, a sphere's crushing pressure, is not used.** It prints `√(3(1−ν²))` as a factor where the classical
  result divides by it.
* A gas line behind the regulator passes the volume that the liquid leaves. The one ahead of it is sized for the end of the
  expulsion, when the bottle's gas is thinnest.
* A tank that a vacuum of 1 bar would crush gets a note. Thin tanks nearly always do.

**Not covered:** flight loads on the walls (HW-2 has them for tanks that are part of the skin), supports, the thicker rings
around openings, welds as parts, cold, thermal stress, fatigue, sloshing. **This is a preliminary layout and no stress
analysis.** A made wall is the next tenth of a millimetre, a made bore the next half millimetre.

## 4. The example

Tanks for the 20 kN engine that ships with HW-1. The flows and the 60 s burn are the engine record's. The rest is stated:
1.5 % residual, 5 % ullage, 0.55 m inside, ends 0.7 of the radius high, 3 bar, helium at 300 bar.

| Part | Needed, oxidiser / fuel | Made |
| --- | --- | --- |
| Barrel | 0.74 / 0.67 mm | 0.8 mm |
| Ends | 0.60 / 0.54 mm | 0.8 mm |
| Gas bottle, 4.2 / 4.1 L | 4.03 / 3.98 mm | 4.1 / 4.0 mm |
| Outlet, bore | 38.5 / 37.8 mm | 39 / 38 mm |

The walls and the bottles weigh 7.8 and 7.5 kg. An outside pressure of 0.08 bar above the inside crushes either tank.

## 5. The view

The stage of HW-1 and HW-2. 1000 scene units are the taller column's height. An end's wall is equally thick everywhere and its
opening is the bore of its line. The colours in *Stress* are the thin wall's membrane stress at the highest pressure; the
bending where an end meets the barrel is in `K`, so in the thickness, but not in the colours. The page says it.

**Chosen, not calculated:** the tanks stand side by side under their bottles; the lines are short and straight.
**Not drawn, because nothing calculates them:** regulators, valves, supports, baffles, insulation, rings around openings. The
regulator's place is left open and labelled.

## 6. Files

`engineering/structure/vessels.py`, `engineering/propulsion_system/tank_geometry.py` (the level of the liquid), `engine/tank_hardware.py`,
`application/visualization/tank_solids.py`, `application/analysis/tank_hardware_{service,controller}.py`,
`ui/pages/TankHardwarePage.qml`, `ui/pages/hardware/TankView3D.qml`.

## 7. Tests

`tests/engineering/test_vessels.py` (the book's example, a force balance, Lamé), `tests/engine/test_tank_hardware_sizes.py`
(each size by hand, the gas against SYS-4), `tests/application/test_tank_hardware.py` (the drawn metal weighs the calculated
mass, the drawn liquid is the liquid that is left, the chain's own tanks), `test_tank_hardware_runtime.py` (the real shell).

## 8. Decisions

| | Decision | Why |
| --- | --- | --- |
| T1 | a page of its own, last in the family | the five chain pages stay calculations; the picture needs three of them |
| T2 | separate tanks, not the vehicle's skin | SYS-2 states each tank's own diameter; HW-2 covers integral tanks |
| T3 | vacuum outside | on the safe side for the walls |
| T4 | the bottle's wall without the relief factor | its stated pressure is the fill pressure; its own safety factor stands for the rest |
| T5 | a reserve of gas stays in the bottle | SYS-4 adds it to the bottle's volume, so the bottle ends above the regulator's lowest pressure |
