# AER-7 — Vehicle sizing from the mission

Status: ACCEPTED under delegation (2026-12-16; the owner chose the step with
"Roket boyutlandırma", and the standing /goal "kararları sen alıp iteratif
ilerle" covers the decisions). Builds on AER-1/AER-2
(`AER1_AER2_VEHICLE_STABILITY.md`), AER-3 (`AER3_FIN_SIZING_FLUTTER.md`) and
AER-6a (`AER6_FLIGHT_SIMULATION.md`); their decisions hold.

## 1. What AER-7 adds

AER-1 to AER-6 study a rocket that already exists: its masses, body and
motor are stated. A designer starts one step earlier, with a payload and an
altitude. AER-7 answers that first question: **how large is the smallest
one-stage rocket that carries this payload to this apogee?**

It returns a complete vehicle (body, tail fins, masses, motor) that Vehicle
Stability and the pages behind it take over. It does not replace them: the
sized rocket is a first estimate whose lumped masses the designer then
replaces with real parts.

## 2. Sources read

| Source | Read for | Used |
| --- | --- | --- |
| NASA TM X-52390, J. C. Evvard, *Exploring in Aerospace Rocketry 3: Calculation of Rocket Vertical-Flight Performance*, 1966-67 (NTRS 19680007422), pp. 12-13, from the page image | closed-form speed and height at burnout, Eqs. (24) and (25), and the apogee | yes, §3.3 |
| NASA TM X-52396, R. W. Luidens, *9. Rocket Trajectories, Drag, and Stability*, 1966-67 (NTRS 19680008648) | how gravity and drag take speed from a small rocket | background for the speed budget |
| X-721-66-568, *Nike Apache Performance Handbook*, Goddard, December 1966 (NTRS 19670015760), weights p. 6, thrust p. 65, drag p. 66, trajectories p. 70, from page images | a published trajectory to compare the point mass with | comparison, §5 |
| NTRS 19660014270, *Effects of Payload Weight and Length on the Mass and Aerodynamic Characteristics of the Apache and Cajun Sounding Rockets* | a reference area for the drag coefficients | no: it does not settle which area the handbook uses |
| T. P. Kibbey, *Rho-Isp Revisited and Basic Stage Mass Estimating…*, 2015 (NTRS 20150016477) and *Small Launch Vehicle Sizing Analysis With Solid Rocket Examples*, 2019 (NTRS 20190027434) | inert-mass models | read, **not used** (S2) |

## 3. The model

### 3.1 One unknown

The structural coefficient is the definition ε = m_s / (m_s + m_p). With
every other statement fixed, the propellant mass m_p decides the rocket:

| Quantity | Relation |
| --- | --- |
| structure | m_s = ε m_p / (1 − ε), fins included |
| liftoff mass | m_0 = m_PL + m_s + m_p |
| thrust at the site | F_s = (T/W) m_0 g |
| exhaust velocity at the site | c_s = c + (1 − p_site/p_ref)(c_vac − c); c_s = c without a stated c_vac |
| flow and burn time | ṁ = F_s / c_s, t_b = m_p / ṁ |
| thrust at the stated c | F = ṁ c |
| propulsion section | L_M = 4 m_p / (ρ φ π d²), φ the share filled with propellant |
| body | L = f_N d + L_PL + L_M |
| diameter | stated, or the one positive root of (L/d − f_N) d³ − L_PL d² − 4 m_p/(ρ φ π) = 0 |

The search scans m_p upward from half the drag-free answer by a factor of
1.25 until the apogee passes the target, then solves the bracket with
`brent()`. The first crossing is therefore the smallest rocket.

A small trial can be impossible to build while a larger one is not: a longer
body gives the fins a longer arm. Such a trial is passed over. If the
smallest rocket that can be built already flies past the target, or none can
be built, the refusal names the cause.

### 3.2 The flight of every trial

A point mass at zero angle of attack, in still air, over a flat Earth at
rest:

    m dv/dt = (T − ½ ρ v² A C_D) v/|v| − m g(h) e_z

with WGS 84 spherical gravity, the ENV-1 atmosphere, a launch rail, and
fourth-order Runge-Kutta steps of 0.03 times the time scale |v|/|a|. When a
vacuum exhaust velocity is stated, the thrust gains (p_ref − p_a) A_e with
p_ref = 101 325 Pa and A_e = ṁ (c_vac − c) / p_ref (AER-6a F9). At the site
this is F_s, so the flown thrust-to-weight ratio is the stated one at any
altitude. Until 2026-12-26 the flow came from c instead of c_s: at a site of
1500 m a stated 3.0 flew as 3.084, and the propellant of the large example was
245.9 kg instead of 248.5 kg. At sea level nothing changes.

C_D comes from the AER-6a estimate, or from a stated table C_D(M) on the body
cross-section. A flight that leaves the range of its source stops; it is
never extrapolated. Above 86 km the U.S. Standard Atmosphere 1976 gives no
speed of sound, so no Mach number: drag is taken as zero there and the page
says so.

### 3.3 The closed form beside it

With R = m_0/m_f and constant g:

    v_b = c ln R − g t_b                                       TM X-52390 (24)
    h_b = c t_b [1 − ln R/(R − 1)] − g t_b²/2                  TM X-52390 (25)
    h   = h_b + v_b²/(2g)                                      p. 13

It gives the drag-free apogee of the sized rocket and the propellant a
drag-free flight would need. Both are shown beside the result and change
nothing in it.

### 3.4 Fins

Chords, sweep and thickness are stated in body diameters, so the fins scale
with the trial. The span is the smallest, from 0.1 to 3 diameters, that gives
the stated static margin at its worst instant (AER-3 F6). The propellant's
CG stays in place (AER-1), so the vehicle's CG moves one way and the worst
instant is liftoff or burnout.

### 3.5 Where the speed went

Along the path up to burnout, ∫(T/m)dt = v_b + ∫g sin γ dt + ∫(D/m)dt. The
page draws the three parts as one bar. This is what makes the size
understandable: gravity loss falls with thrust-to-weight, drag loss rises
with it.

## 4. Decisions

| # | Question | Decision | Reason |
| --- | --- | --- | --- |
| S1 | Stages | one | staging is a second problem with its own optimum; it needs its own step |
| S2 | Structure mass | the designer states ε; no correlation is offered | an inert-mass correlation is valid only for the vehicles behind it, and ε decides the size more than any other input. LIQ-11 took the same decision for the engine |
| S3 | Flight in the search | a point mass | a 3-DOF flight adds attitude the first estimate cannot know (wind, CG of real parts) and costs more per trial |
| S4 | Check of the result | the sized rocket is flown once by AER-6a when the estimate is in use and the flight is subsonic; the difference is shown | two codes compared, neither adjusted |
| S5 | Margin | subsonic, at Mach 0; a warning from Mach 0.8 | the project has no supersonic CP model. The fins of a fast rocket are then **not** proven |
| S6 | Diameter | either d or L/d, never both | both would over-determine the body |
| S7 | Thrust | constant, from T/W at liftoff | the motor does not exist yet |
| S8 | Trade | one statement times 0.6 to 1.6, eleven rockets, on request, one per turn of the event loop | shows what the size depends on; nothing is recommended |
| S9 | Hand-over | "Use this rocket" puts the vehicle on Vehicle Stability as a third choice. Flight Simulation takes the site, rail, roughness and nozzle the sizing stated. Wind, control surfaces, controller gains and the flutter condition start empty | nothing is defaulted: the sizing did not state them |
| S10 | Examples | two illustrative sets in RocketForge's own round numbers | they show the two regimes and describe no real rocket |
| S11 | Strength, heating, flutter | not checked; the highest dynamic pressure and axial load are reported | the structure is a stated mass, not a design |

## 5. Comparison with a published trajectory

`tests/engineering/vehicle/test_ascent.py` flies the Apache stage from the
handbook's second-stage ignition state, with the handbook's thrust table,
weights and drag case 1, for six payloads at a launch angle of 75°:

| Quantity | Difference from the handbook |
| --- | --- |
| speed at burnout | −1.12 % to −1.21 % |
| altitude at burnout | −0.27 % to −0.32 % |
| apogee | −3.5 % to −4.1 % |

Two statements enter that are not in the tables. The handbook does not say
which area its drag coefficients use; the 6.5 in body diameter was taken.
The thrust table sums to 29 855 lbf·s while the handbook gives 32 800 lbf·s
in flight; the exit area of the pressure term (0.0203 m²) was inferred from
that difference. NASA flew a rotating Earth. Nothing was tuned to close the
gap.

## 6. Refusals and advisories

| Code | Meaning |
| --- | --- |
| `SIZING_INPUT_INVALID` | a statement is missing or outside its range; the field is named |
| `DRAG_TABLE_INVALID` | the table does not start at M = 0 or Mach does not rise |
| `FIN_ROOT_TOO_LONG`, `FINS_OVER_STRUCTURE`, `MARGIN_NOT_REACHED` | no rocket of this shape can be built near this size |
| `TARGET_NOT_REACHED` | one stage cannot do it: R cannot pass 1/ε |
| `DRAG_SOURCE_ENDS` | the flight leaves the Mach range of the drag source before the target |
| `MARGIN_IS_SUBSONIC` (warning) | the flight reaches Mach 0.8 or more |
| `SIZING_NOT_CONVERGED` (warning) | the search ended off the target |
| `DRAG_OFF_ABOVE_86_KM`, `THRUST_AT_ONE_PRESSURE`, `SPAN_AT_LOWER_LIMIT`, `FLIGHT_CHECK_NOT_RUN` (info) | what the result rests on |

## 7. The page

*Vehicle Sizing* is the first page of the Vehicle family.

- **Inputs** in five groups. Opening the page, loading an example and typing
  compute nothing; *Size* does.
- **Animation.** The player steps through the rockets the search really flew,
  drawn to one scale. One drawing changes its length, diameter and fins, so
  more propellant is seen to make a larger rocket. The apogee chart marks the
  same trial.
- **Speed budget**, **trade chart**, and the Results, Equations and
  Assumptions tabs.
- An edit makes the result stale: it dims, the status says so, and the
  rocket cannot be handed over.

## 8. Where it lives

| Layer | File |
| --- | --- |
| physics | `rocketforge/physics/flight/ascent.py` (closed form) |
| engineering | `rocketforge/engineering/vehicle/ascent.py` (point mass), `rocketforge/engineering/vehicle/sizing.py` |
| engine | `rocketforge/engine/vehicle.py` (`EXAMPLE_SIZING`) |
| application | `vehicle_sizing_service.py`, `vehicle_sizing_controller.py`; `VehicleStabilityController.loadSizedVehicle` |
| UI | `ui/pages/VehicleSizingPage.qml` |

Two shared pieces changed. `nose_volume` keeps its last 64 results, because
a span search asks for one nose many times. `RFNumberField`'s stepper no
longer ends the field's binding: before, a field stepped once kept its value
when another example or a reset changed it, on every page that binds its text
to a controller.

## 9. What stays open

- A centre of pressure above Mach 0.8, without which fast rockets keep the
  S5 warning.
- Staging (S1).
- A controlled flight: the AER-5 controller inside the flight simulation.
- Carrying an engine concept (LIQ-7) back into the sizing: today the sized
  rocket states the thrust and exhaust velocity an engine must give, and the
  designer types them on the engine pages.

## 10. Verification record (2026-12-16)

| Subject | Test | What it holds |
| --- | --- | --- |
| closed form, point mass, Nike Apache | `tests/engineering/vehicle/test_ascent.py` | Eqs. (24), (25) against an integration of their own equation; the point mass against them; §5 |
| sizing, refusals, trade | `tests/engineering/vehicle/test_sizing.py` | every statement of §3 read back from the sized vehicle |
| controller and hand-over | `tests/application/test_vehicle_sizing_controller.py` | units, staleness, the player, the trade, what the other pages receive |
| running application | `tests/application/test_vehicle_sizing_runtime.py` | the real controls; no QML warning |

Measured on the two examples:

| Quantity | Small, 0.5 kg to 1 km | Large, 100 kg to 100 km |
| --- | --- | --- |
| liftoff / propellant mass | 0.9893 / 0.0979 kg | 514.9 / 290.4 kg |
| diameter × length | 54 × 634 mm | 353 × 6 361 mm |
| highest Mach number | 0.476 | 4.36 |
| drag-free apogee of the same rocket | 1 757 m | 144.2 km |
| apogee in the AER-6a model | 1 000.24 m (+0.02 %) | not flown (S4) |

**Deliberate faults.** 43 were applied one at a time. The first run missed
seven. Five were real gaps and have tests now: burnout as the worst instant,
the position of the propellant, the position of the structure, the reason a
supersonic rocket is not flown again, and edits left over from an earlier
vehicle. One guard was redundant and was removed. The last changes only where
the scan starts, not its result.

**Screenshots** were read at 1920 × 1080 and 1366 × 768 in dark and light:
empty, example loaded, playing, sized, stale, equations, trade done, and the
rocket on Vehicle Stability.

**Full suite** (production profile, PySide6 6.12.0, NASA CEA and CoolProp,
2026-12-16): 10 928 passed, 4 skipped, 0 failed in 1 102 s. An earlier run
crashed in a later test module because the new controller test created a
`QCoreApplication` while pytest collected it; it now uses the shared
`qt_app` fixture.
