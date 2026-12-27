# HW-1: engine hardware in three dimensions

Status: IMPLEMENTED on the local branch `design/engine-hardware-3d` (2026-12-27); not merged. The owner asked for
realistic, interactive 3D designs "whose sizing is not made up", in every section. This is the first section: the thrust
chamber. The decisions in §10 were taken under the owner's standing delegation.

The page **Engine Hardware** draws the recorded engine concept as solid parts: a copper liner with its milled channels, the
jacket, the inlet ring, the injector with its posts, the dome, the bolted flange and the lines. It also shows the coolant in
those channels and the hot gas in the nozzle and its jet. Every size that carries a load, heat or a flow is calculated.

## 1. What it reads

It reads one `ConceptRecord` (LIQ-7) and changes nothing in it. Needed in the record:

| From | Used for |
| --- | --- |
| LIQ-4, LIQ-5 | throat, chamber, pressures, flows |
| LIQ-6, LIQ-13 | injector areas, pressure drops, densities |
| LIQ-11, LIQ-14 | nozzle length and the wall's contour |
| LIQ-15 | the channel's count, ribs, wall, depth, route and profile; optional |

Without LIQ-15 the chamber gets a plain wall and the page says that nobody checked its temperature. Without a nozzle length
or a bell's wall there is no engine to draw, and the page names the missing phase.

## 2. Stated inputs

Thirteen, none with a default: safety factor, jacket strength, injector and flange strength, least wall, number of
elements, post wall, feed holes, line velocity, cavity velocity, bolt size, proof stress, preload, joint factor. A button
copies the example's values, which are illustrative and no material specification.

What the sources say about them:

| Input | Source |
| --- | --- |
| proof stress | ISO 898-1: 580 MPa for class 8.8 up to M16 |
| preload | SAND2008-0371 p. 12: 75 % of proof for a removable fastener; NASA TM-106943 p. 4: 65 % of yield, ±25 % scatter with a torque wrench |
| joint factor | NASA-STD-5012C Table 1: 1.20, and 1.40 when safety critical, on the **minimum** preload. The page applies the factor to the stated preload, so the scatter has to be in the factor. |
| least wall | **no source for a number.** SP-8123 p. 24 has 0.81 mm for lines above one inch; SP-8088 p. 54 thickened a tank for handling only |
| line velocity | **no source for liquid oxygen or cryogenic fuel lines.** SP-8123 and Huzel size a line by its pressure drop. SP-8087 p. 62: coolant passages below 61 m/s for a liquid and Mach 0.3 for a gas |

## 3. Strength rules

`σ` is the stated strength over the stated safety factor.

| Part | Rule | Source, read as a page image |
| --- | --- | --- |
| Jacket, lines, ring | `t = p r / σ` | Huzel and Huang p. 339, Eq. (8-30), without the weld efficiency |
| Dome, 2:1 ellipse | `t = 1.2 p a / σ` | Huzel and Huang p. 338, Eq. (8-17); K = 1.2 read from Fig. 8-7 at k = 2, combined stress |
| Face plate, plate between the propellants | `σ = ¾ p r² / (η t²)` | NASA TM X-73306, B9 p. 18, Table B9-3: edge moment `q a²/8` of a clamped plate |
| Bolts | `A = π/4 (d − 0.9382 P)²`, preload ≥ factor × opening load | SAND2008-0371 p. 29, Eq. (37) |
| Flange | `σ = 3 F e / (π t² r ln(R/r))` | Timoshenko, *Strength of Materials* II, p. 141, Eq. (129), with `M_t a = F e / 2π` |

The jacket is sized at the channel station where `p r` is largest. The plate between the propellants carries one manifold's
full pressure with the other one empty, the start-up case. The opening load is the larger of two: the dome's pressure over
the seal, or the chamber's gas plus the coolant in the ring outside it.

**Assumptions, not sourced rules:**

* `η`, the ligament efficiency, is published for the membrane stress of a shell. Dividing a plate's bending stress by it is
  an assumption. The recognised method for a perforated plate (O'Donnell and Langer, 1962) was not read.
* The strength is one number for a part. Thermal stress, fatigue, creep and buckling are not looked at. A regeneratively
  cooled liner usually fails by thermal strain, so **this is a preliminary layout and no stress analysis.**
* The flange is a free ring. The wall it grows from would help it.

A made size is the next half millimetre above the needed one, and at least the stated least wall. The page shows both.

Without a fluid model (CoolProp) the coolant's density at its inlet is not known. The line and the inlet ring are then
sized for the warm fuel at the injector, which made the example's line 128 mm wide instead of 27 mm. The page gives a note.
The packaged application has the fluid model.

Flows give the rest: posts and sleeves from the LIQ-6 and LIQ-13 areas over the element count, bores from the stated
velocities, half of the flow in each half of the ring. A concept whose elements, bolts or feed holes do not fit is refused
in words. If the coolant leaves its channels above the pressure that the injector needs, a note gives the difference that a
valve has to take. In the example that is 41 bar.

## 4. The solid model

`application/visualization/solids.py` lays down shells of revolution, plates with holes, tubes, hexagons and drilled webs as
triangles, in NumPy, without a CAD kernel. The section is not a boolean operation: triangles are cut at `z = 0`, and each
primitive knows its own cut face. The example has 369 000 triangles and takes 0.7 s.

**Chosen, not calculated:** the shapes of the two inlet nuts, the lengths of the lines, corner radii, bolt lengths, places
of bolts and seals in bolt diameters, element pattern (rings). The page says so.
**Not drawn, because nothing calculates them:** igniter, valves, sensors, thrust mount, turbopumps.

A prototype with a CAD kernel (`experiments/engine_hardware_3d/`) made the same parts first; the application does not use it.

## 5. The gas

* Ahead of the throat: one-dimensional isentropic flow over the recorded wall.
* Nozzle: the axisymmetric march of LIQ-14, kept station by station (`nozzle_contour/field.py`).
* Jet: the same march with a free edge at the ambient pressure; its angle comes from the Prandtl-Meyer relation.

γ is not a row of the record. It comes from the record's own expansion, `T0/Te = 1 + (γ − 1)/2 Me²`.

| Check, example engine | 30 cells | 60 cells |
| --- | --- | --- |
| mass over the field | 0 | 2e-16 |
| axial momentum of the jet | −5.7e-8 | −6.7e-9 |
| Mach number on the axis at the exit | 3.298 | 3.292 |
| first shock on the axis, from the throat | 205.7 mm | 207.2 mm |

The page uses 30 cells. No friction, no mixing with the air, no reactions, so a real plume is hotter at its edge and fades.
A jet whose shocks make it subsonic (a Mach disc) ends there, and the page says it.

## 6. The coolant

The temperatures are the recorded LIQ-15 profile. The velocity is continuity with the fluid model's density. Without a
fluid model there are no moving marks. Marks move with the calculated speed, slowed down by one factor for the whole view;
two marks are one twelfth of the channel's transit time apart. The start of the marks in each channel is random and means nothing.

## 7. The example engine

`examples/engine_hardware_example.py` runs the application's real chain (NASA CEA, CoolProp) and records 20 kN, LOX and
methane at O/F 2.8, 40 bar, area ratio 5.5. The record ships as `rocketforge/data/engines/example_lox_methane_20kn.json`.
The page shows it when no concept is recorded and always labels it "Example". Its highest wall temperature is 782 K against
a stated limit of 800 K, which is less margin than LIQ-15's own accuracy (10 to 20 %).

## 8. The view

Qt Quick 3D, the module that the 3D nozzle already ships. Orbit, pan, zoom, section, explode, hide, click a part for its
sizes, point at the flow to read it. Without the module or a 3D renderer the tables stay and the reason stands in place of
the picture.

* Qt 6.12 stops drawing a `Model` whose `geometry` changes. `RFSolidGeometry` therefore keeps its object and refills its
  buffers, and whole and halved parts are separate models.
* The first start on a computer compiles the materials (20 to 60 s measured, on a loaded computer). The view says
  "Preparing the 3D view" until the third frame. Later starts take a few seconds.
* A test that moves the mouse with `QTest` can stop for ever: `QTest` keeps Python's lock while the render thread asks for
  it. Post the event and let the event loop deliver it.

The 3D stage, the part list and the small pages around them are shared with the other hardware pages since HW-2:
`ui/components/viewport/RFSolidStage.qml`, `RFSolidParts.qml`, `RFPin.qml`, `ui/pages/hardware/` and
`application/analysis/hardware_page.py`.

## 9. Tests

`tests/engineering/test_structure.py`, `test_nozzle_field.py`, `tests/engine/test_hardware.py`,
`tests/application/test_engine_solids.py` (closed parts, half is half, true volumes), `test_engine_hardware.py`,
`test_engine_hardware_runtime.py` (the real shell, offscreen). The 3D picture itself is checked by eye; the offscreen
platform has no renderer for it.

## 10. Decisions

| | Decision | Why |
| --- | --- | --- |
| H1 | a page of its own beside Engine Animation | the animation teaches; this one sizes |
| H2 | needed and made size side by side | the owner's condition: the sizing must not be made up |
| H3 | no defaults, an example button instead | the rule of every LIQ phase |
| H4 | own mesh builder, no CAD kernel in the package | a kernel is a large binary dependency, and every shape here is of revolution, drilled or extruded |
| H5 | the 1.2 knuckle factor for the dome | the membrane formula alone is not on the safe side at the knuckle |
| H6 | the example ships with the application | the page explains itself before a concept exists |
