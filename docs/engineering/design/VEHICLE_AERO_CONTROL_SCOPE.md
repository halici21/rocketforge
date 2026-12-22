# Vehicle aerodynamics, stability and control — scope and order of work

**Status: ACCEPTED (2026-12-13).** The owner delegated the nine decisions in
§10 ("decide them yourself and proceed iteratively", 2026-12-13). §12
records each choice and its reason.

This document sets the scope of a new module inside RocketForge: the
vehicle around the engine. It covers fin sizing and placement, the centre
of pressure (CP) and centre of gravity (CG) and how they move in flight,
canard, tail-fin and thrust-vector control, control and mechanical
sufficiency, hinge moments, controller styles, and a flight simulation that
ties them together. Every gate also teaches: it shows its equations, the
assumptions behind them and where they stop being valid, with an animation
driven by computed results.

It proposes no equation in detail. Each phase gets its own design document,
reviewed section by section, before any code is written, as LIQ-2 to LIQ-7
were.

## 1. What prompted it

The owner shared a 15-second promotional clip of a third-party web rocket
simulator (2026-12-13). Seen frame by frame, it shows a project library with
apogee, maximum speed, mass and motor per design; a side view with CP and CG
markers and fins; tabs for staging and masses, simulation, active control
("pilotage") and Monte Carlo; plots of speed and position; and a 3D flight
view with fins and thrust-vector control. The soundtrack is music only.

The clip is a statement of the **kind** of capability wanted, not a design
to copy. Nothing here reproduces that product's interface, names or look;
RocketForge's own shell, page grammar and scientific-UI rules apply.

## 2. What exists today

| Exists | Where | Useful for |
| --- | --- | --- |
| U.S. Standard Atmosphere 1976 | `rocketforge/physics/atmosphere` (ENV-1) | density, pressure, temperature, speed of sound, viscosity vs altitude |
| Flight point state | `rocketforge/physics/flight` (ENV-3) | Mach, dynamic pressure, Reynolds number, local gravity |
| Liquid engine chain | LIQ-2 to LIQ-6 (LIQ-7 in design) | thrust, flow, engine dimensions |
| Solid propellant thermochemistry | `rocketforge/physics/solid_propellant` | ideal solid-motor chemistry; no grain ballistics |
| Equation library page, 3D viewport component | `ui/pages/EquationLibraryPage.qml`, `ui/components/viewport/RFEngineeringViewport3D.qml` | the teaching layer and a 3D view |

What does **not** exist: any vehicle geometry or mass model, any
aerodynamic coefficient, CP, static margin, fin or control-surface model,
hinge moment, actuator, controller, equation of motion, trajectory
integrator, wind or dispersion model. ENV-3 says so in its own "Not in"
list. There is also no ODE integrator: SciPy is not allowed at runtime
(`tests/test_architecture.py`), so a trajectory needs an in-house one.

## 3. The two size classes

The owner asked for small and large rockets. The physics is the same; the
regime and the dominant risks differ, so every phase states which class
its models cover.

| | Small (hobby / student) | Large (sounding rocket, launcher stage) |
| --- | --- | --- |
| Speed | mostly subsonic, some transonic | transonic and supersonic |
| Stability | passive fins, static margin | fins plus active control; often aerodynamically unstable at some point in flight |
| Motor | solid, by a stated thrust curve | liquid (the LIQ chain) or large solid |
| Control | usually none; canards or TVC in advanced projects | TVC, tail fins, canards, roll control |
| Dominant risks | low exit speed, weathercocking, fin flutter | max-q loads, control authority, structural bending, flexible-body modes |

## 4. Proposed phases

The order follows dependencies. A phase starts only when the owner accepts
its own design document. Every phase ships with its teaching layer (§6).

| Phase | Name | Gives |
| --- | --- | --- |
| **AER-1** | Vehicle definition and mass | nose, body, transitions, fin sets, canards, motor mount; component masses and positions; CG, mass and inertia, and their change as propellant burns |
| **AER-2** | Static aerodynamics | normal-force slope and CP per component and for the vehicle (Barrowman, subsonic); static margin in calibers; CP and CG over the burn |
| **AER-3** | Fin sizing and placement | span, chords, sweep, position and count studied against static margin; fin normal load at max q; a stated flutter boundary check |
| **AER-4** | Control surfaces and actuators | control power of canards, tail fins and TVC; trim; hinge moments and actuator torque, rate and bandwidth; canard–tail interaction |
| **AER-5** | Pitch-plane dynamics and controllers | linearised short-period model; open-loop stability; PID, gain-scheduled PID and LQR in the same frame; step, gust and actuator-limit responses |
| **AER-6** | Flight simulation | in-house integrator; 3-DOF pitch-plane trajectory first, then 6-DOF; wind; apogee, maximum speed and q, rail exit speed; later Monte Carlo |
| **AER-7** | Vehicle sizing (added 2026-12-16) | the smallest one-stage rocket for a stated payload and apogee: propellant, body, tail fins, thrust; a trade of one statement; hand-over to AER-1 (`AER7_VEHICLE_SIZING.md`) |
| **AER-8** | Controlled flight (added 2026-12-16) | the AER-5 controllers fly the AER-6a equations with fins or a thrust vector: fixed gains, a scheduled PID and an LQR gain table beside the airframe alone; attitude error, load, actuator use and authority along the flight (`AER8_CONTROLLED_FLIGHT.md`) |
| **AER-9** | Yaw and roll control (added 2026-12-17) | the AER-5 law in pitch and yaw and a roll PID inside the AER-6b flight: what each axis adds, how four panels share three commands, and the roll rate above which pitch and yaw disturb each other (`AER9_THREE_AXIS_CONTROL.md`) |
| **AER-10** | Fin actuators (added 2026-12-18) | a DC servo and a hybrid stepper motor against one panel's hinge load: torque–speed and pull-out curves, step responses, lost steps, and the torque, rate and bandwidth each gives back to AER-4/AER-5 (`AER10_ACTUATORS.md`) |
| **AER-11** | The motor in the loop (added 2026-12-22) | the AER-10 servo or stepper moves the panel in the AER-5 responses and the AER-8 flights, beside the stated actuator and with the same gains: the servo's own dynamics, its deadband and current, the stepper's ramp and lost steps (`AER11_MOTOR_IN_THE_LOOP.md`) |
| **AER-12** | PID design (added 2026-12-22) | the gains Pitch Control could state: a map of every K_p and K_d with its stable region, the loop's distance to instability (M_s, gain, phase and delay margins), the largest gains under a stated M_s, and Ziegler–Nichols and the LQR beside them (`AER12_PID_DESIGN.md`) |

AER-1 and AER-2 come first on purpose: every later question (fin size,
control power, controller gains) is asked about a vehicle whose CP, CG and
mass are known.

## 5. Models: what each phase is allowed to use

Every relation is cited to an edition, chapter or page, and equation
number in the phase's own design document. The sources below are where
the topics are treated; editions and equation numbers must be confirmed
per phase, as in the engine work.

| Topic | Source | Rule |
| --- | --- | --- |
| CP and normal-force slope, subsonic | J. S. Barrowman, *The Practical Calculation of the Aerodynamic Characteristics of Slender Finned Vehicles*, M.S. thesis, Catholic University of America, 1967 | small angle of attack, thin flat fins, axisymmetric body, subsonic; the validity domain is shown on the page and checked |
| Body lift at angle of attack, extensions | S. Niskanen, OpenRocket technical documentation (2009 thesis and later) | each extension named; OpenRocket itself is an independent code: compared, never used as a check |
| Supersonic fins | linear (Ackeret) theory | labelled as linear theory; no transonic claim |
| Missile control surfaces, hinge moments, canards | E. L. Fleeman, *Tactical Missile Design*, 2nd ed., AIAA; J. N. Nielsen, *Missile Aerodynamics* | hinge line, surface CP shift with Mach stated |
| Fin flutter | NACA TN 4197 (D. J. Martin, 1958) and its simplified form used in amateur rocketry | labelled a screening boundary, never a clearance |
| Equations of motion, controllers | a named flight-dynamics or missile-guidance text chosen in the AER-5 document | every gain, limit and actuator model stated, none defaulted |
| Atmosphere, Mach, q, Re | ENV-1 and ENV-3, already accepted | reused, not restated |

The engine rules carry over:
- **No physics in QML.** Animations play time series and geometry computed
  in Python.
- **Nothing is defaulted.** A material property, gain or efficiency is
  stated by the designer or Unresolved.
- **Independent codes are compared, never judged.** OpenRocket, RASAero and
  similar tools give comparisons, not acceptance.
- **Unresolved is never zero.**

## 6. The teaching layer

The owner wants to see the theory, the assumptions and how designs behave,
with good animations. Every AER page therefore has, beside its result:

1. **Equations.** Each relation the page uses, with its source and the
   symbols bound to the current values.
2. **Assumptions and validity.** What the model assumes, the domain it was
   derived for, and whether the current design is inside it. A design
   outside the domain gets a visible warning, not a silent extrapolation.
3. **Animation.** A schematic that moves with the result: for example the
   CP and CG markers sliding along the body as a fin grows or propellant
   burns, a fin deflecting with its hinge moment arrow, a rocket pitching in
   response to a gust under each controller. Frames come from the backend;
   QML interpolates and draws.
4. **Comparison cases.** Small and large example vehicles, defined in the
   project's own words and numbers, run through the same page, to show
   "what theory says happens" in each regime.

The same layer can later be added to the engine chain (LIQ-2 to LIQ-7),
which the owner also asked for. That is a separate track (§8, decision D9).

## 7. Where it lives

A new **Vehicle** family in the navigation rail, with its own chain strip
(AER-1 to AER-6). Code follows the existing layers:

| Layer | Package | Holds |
| --- | --- | --- |
| physics | `rocketforge/physics/aerodynamics` | component coefficient relations; no vehicle, no Qt |
| engineering | `rocketforge/engineering/vehicle` | vehicle assembly, mass properties, stability, control power, hinge moments, linear dynamics, integrator |
| engine | `rocketforge/engine/vehicle` | definitions, results, JSON records |
| application | `rocketforge/application/analysis/vehicle_*` | services, controllers, animation frames |

"Plugin" here means a self-contained module inside RocketForge with its
own family, packages and tests, removable without touching the engine
chain. A runtime plugin-loading mechanism is not proposed.

## 8. Out of scope for this module

- CFD of any kind; wind-tunnel data reduction.
- Flexible-body dynamics and aeroelastic analysis beyond the flutter
  screening boundary.
- Recovery systems (parachutes) beyond the apogee event itself.
- Guidance laws for targets (proportional navigation); orbital insertion.
- Structural design of the airframe beyond fin root loads.
- A reproduction of any existing simulator's interface or workflow.

## 9. Verification, the same for every phase

- Worked examples from the cited sources, with their inputs and printed
  results; printed rounding is stated.
- Hand calculations for each relation; a negative control for every check.
- Independent codes (OpenRocket, RASAero) as INDEPENDENT_CODE comparisons:
  compared, never judged, never tuned against.
- Integrator tests against closed-form motion (constant thrust vacuum
  ascent, free fall, a damped oscillator) before any rocket is flown.
- No physics in QML; zero solver calls while browsing; animation frames
  reproduced exactly from a stored result.

## 10. Decisions for the owner

| # | Question | Recommendation | Alternative |
| --- | --- | --- | --- |
| D1 | Where does the module live? | A new **Vehicle** family inside RocketForge, as packages in the existing layers (§7) | A separate application or a runtime plugin loader |
| D2 | First phases | AER-1 (vehicle and mass) then AER-2 (static aerodynamics, CP, static margin) | Start with control (AER-4/5) on an assumed vehicle |
| D3 | First aerodynamic model | Barrowman, subsonic, with its validity domain checked on the page | A broader empirical method (transonic/supersonic) from the start |
| D4 | Motor model for the vehicle | A stated thrust curve with propellant mass, for small rockets first; a link to the LIQ chain later | Couple to the LIQ chain or a solid-grain model from the start |
| D5 | Teaching layer | Every AER page ships with equations, assumptions and validity, and an animation (§6) | Teaching pages added after the calculations |
| D6 | Animation technology | Qt Quick 2D schematics and plots for AER-1 to AER-5; Qt Quick 3D for the AER-6 flight view | 3D from the first phase |
| D7 | Dynamics scope | Linear pitch-plane model and controllers first (AER-5); 6-DOF in AER-6 | 6-DOF simulation first, controllers inside it |
| D8 | Example vehicles | One small and one large example, defined in the project's own numbers and marked illustrative | Real vehicles from published data |
| D9 | Relation to the engine work | LIQ-7 continues; the AER track runs beside it; the engine teaching layer is a later, separate track | Pause LIQ-7 until AER-2 is done |

## 11. What happens after acceptance

1. Write the AER-1 design document with the accepted decisions, section by
   section.
2. Implement AER-1 on its own branch with tests and screenshots.
3. Repeat for each phase.

## 12. Decision record

On 2026-12-13 the owner delegated the decisions of §10 and asked for
iterative progress. Each recommendation was taken, with these settled
sub-questions:

- **D1 — A.** A **Vehicle** family inside RocketForge, packages in the
  existing layers. The link to the LIQ chain's thrust is made in AER-6.
- **D2 — A.** AER-1 then AER-2 first.
- **D3 — A.** Barrowman, subsonic. The page checks and shows the validity
  domain; a Mach above the stated limit is a visible warning.
- **D4 — A.** A stated thrust curve (time, thrust) and a stated propellant
  mass. Propellant mass is taken to deplete in proportion to the impulse
  delivered; that assumption is stated on the page.
- **D5 — A.** Every AER page carries equations, assumptions, validity and an
  animation.
- **D6 — A.** Qt Quick 2D for AER-1 to AER-5; Qt Quick 3D in AER-6.
- **D7 — A.** Linear pitch-plane model and controllers first.
- **D8 — A.** One small and one large example vehicle in the project's own
  illustrative numbers, labelled illustrative.
- **D9 — A.** LIQ-7 continues on its own branch; the AER track runs beside
  it.

Reason: these keep each phase to one new subject, reuse what is accepted
(ENV-1, ENV-3, the page grammar) and keep the teaching layer part of every
deliverable rather than an afterthought.
