# AER-6 — Flight simulation

**Status: ACCEPTED under delegation (2026-12-14).** The owner delegated the
decisions of the vehicle track ("kararları sen alıp iteratif ilerle"). Each
decision below is recorded with its reason so the owner can review and
overturn it.

## 1. What AER-6 is, and how it is split

The scope document (§4) gives AER-6 as: an in-house integrator, a 3-DOF
pitch-plane trajectory first and then 6-DOF, wind, apogee, maximum speed and
q, rail exit speed, and later Monte Carlo. D6 gives AER-6 a Qt Quick 3D
flight view. AER-6 is split so that each step ships with tests, a page and
screenshots:

| Step | Gives |
| --- | --- |
| **AER-6a** | 3-DOF pitch-plane flight from the pad to apogee: rail, thrust, drag build-up, normal force, pitch damping, wind with turbulence, events and the Flight Simulation page (2D animated trajectory) |
| **AER-6b** | 6-DOF flight with quaternion attitude (Box et al. 2011), roll, and the Qt Quick 3D flight view |
| **AER-6c** | Monte Carlo over stated dispersions, and the link to the LIQ chain's thrust (scope D1) |

This document fixes AER-6a and the decisions AER-6b and AER-6c inherit.
**Reason:** the 3-DOF model already answers the scope's questions (apogee,
maximum speed and q, rail exit speed, weathercocking in wind). A 3D view of a
planar flight adds nothing a 2D side view does not show, so the 3D view goes
with the 6-DOF model that needs it.

## 2. Sources read

**S. Niskanen, *Development of an Open Source model rocket simulation
software*, M.Sc. thesis, Helsinki University of Technology, 2009 — the
OpenRocket technical documentation, version 13.05.** Read from the PDF on
2026-12-14. Book page numbers are given; the PDF page is the book page + 9.

| Part | Pages | Used for |
| --- | --- | --- |
| §3.2.1 body lift (Eqs. 3.26–3.29) | 24–25 | not used in AER-6a (small-angle flight); noted for AER-6b |
| §3.2.2 planar fins (Eqs. 3.30–3.56) | 25–34 | supersonic fins (3.41–3.49) not used in AER-6a: the source gives no transonic bridge |
| §3.2.3 pitch damping (Eqs. 3.57–3.60) | 35–36 | compared in AER-5 §2; not used |
| §3.4 drag (Eqs. 3.75–3.97) | 41–53 | the drag build-up (§5) |
| §4.1.1 atmosphere (Eqs. 4.1–4.2, Table 4.1) | 56–58 | compared with ENV-1; ENV-1 is used |
| §4.1.2 wind (Eqs. 4.3–4.7) | 58–62 | turbulence (§8) |
| §4.2 flight, RK4 (Eqs. 4.17–4.24) | 62–69 | integration (§9) |
| §4.2.6 events (Table 4.2) | 70–71 | event list (§10) |
| Appendix B (Eqs. B.1–B.9) | 108–112 | nose pressure drag, blunt-body stagnation drag |

**A. Box, C. Bishop and H. Hunt, "Estimating the dynamic and aerodynamic
parameters of passively controlled high power rockets for flight simulation",
*J. Aerosp. Eng.* 24(1), 2011, pp. 31–45.** Read in AER-5. Eqs. 4–5
(translation and rotation), 24–31 (forces: thrust, gravity, axial
½ρV²A C_A along the body axis, normal force) and 32–36 (moments) are the
equations of motion reduced to the pitch plane in §4.

**ENV-1** (U.S. Standard Atmosphere 1976) and **ENV-3** (spherical WGS 84
gravity), both accepted, are reused and not restated.

**Not read, therefore not used:** Stoney's nose-cone drag data (the source's
data curves for Haack, power, parabolic and ellipsoid noses at M > 0.8); the
axial-force α-polynomial of §3.4.7, described in words only; the transonic
interpolation of fin normal force, which §3.2.2 does not give.

## 3. Decisions

### F1 — Pad to apogee, no descent

AER-6a flies from ignition to apogee. Recovery and descent are not modelled.
**Reason:** the scope's outputs end at apogee, and a stable rocket's flip at
apogee leaves the small-angle force model (§4). The page says the run ends
at apogee.

### F2 — Equations of motion in the pitch plane

Flat Earth, x downrange and z up, no Coriolis term (OpenRocket §4.2, p. 62).
The state is (x, z, vₓ, v_z, θ, ω): position, velocity, pitch attitude θ
from the horizontal and pitch rate. With the air-relative velocity
**v**ₐ = **v** − (W, 0), speed V, flight-path angle γ = atan2(vₐ_z, vₐₓ) and
angle of attack α = θ − γ:

- body axis **e**_b = (cos θ, sin θ); body normal **e**_n = (−sin θ, cos θ);
- thrust T **e**_b; axial force −q A C_A **e**_b; normal force
  q A C_Nα α **e**_n acting at X_CP; weight −m g **e**_z (Box Eqs. 24–31);
- m d**v**/dt = sum of forces (Box Eq. 4);
- I dω/dt = −q A C_Nα α (X_CP − X_CG) − (D_aero + C_da) ω (Box Eq. 5 with
  Eqs. 32–36 in the plane; the damping D_aero as in AER-5 P3).

C_A is taken as C_D0, the zero-angle drag (§3.4: "at zero angle of attack
these two coincide"). The source's α-scaling of C_A is not given in closed
form, so it is not used; |α| above 10° raises a warning instead (F11).
**Reason:** Box et al. write the forces in body axes with exactly these
terms; the planar reduction keeps them.

### F3 — The rail

On the rail the vehicle moves along the rail at the stated elevation, with
θ held and ω = 0. The rail carries every force normal to it. Acceleration
along the rail is (T − q A C_A − m g sin θ_rail)/m, and the vehicle does not
move while that is negative from rest. Rail exit is the instant the distance
travelled equals the stated rail length. Rail friction is not modelled and
the page says so. The angle of attack at rail exit, atan(W / V_exit) for a
vertical rail, is reported beside the exit speed.

### F4 — Where the aerodynamic coefficients come from

Each run uses one stated **aerodynamic source**:

1. **RocketForge estimate.** Normal force and CP from AER-2 (Barrowman) at
   the local Mach; C_D0 from the build-up of §5. Defined for M < 1. The drag
   of a Haack, power, parabolic or ellipsoid nose is defined only up to
   M 0.8 (§5).
2. **Stated table.** Rows of (M, C_D0, C_Nα, X_CP), Mach strictly
   increasing, from the designer (wind tunnel, another code, or their own
   estimate). Linear interpolation; nothing beyond the last row.

**When the flight reaches a Mach the source does not cover, the run stops
there.** The partial trajectory is shown with the stopping reason; no apogee
or maximum is reported. **Reason:** "Unresolved is never zero" (scope §5).
Holding the last coefficient or extrapolating would print an apogee no
relation supports.

With a stated table the pitch damping uses the vehicle-CP form (AER-5 P3's
lower bound), since the table carries no component split; an INFO line says
so.

### F5 — The drag build-up (OpenRocket §3.4 and Appendix B)

C_D0 = (friction, 3.85) + Σ (A_T/A_ref)(C_D•)_T over the nose pressure,
shoulder and boattail pressure, base and fin pressure terms (3.97). In
detail:

| Term | Relation | Needs |
| --- | --- | --- |
| skin friction | turbulent C_f (3.78), roughness limit R_crit and C_f (3.79–3.80), R < 10⁴ floor (3.81), compressibility (3.82–3.84, the roughness value never below the turbulent one), wetted-area form (3.85) | stated surface roughness; fin thickness |
| nose pressure | subsonic 0.8 sin²φ (3.86) with the a Mᵇ fit (3.87); conical: B.3–B.6, a cubic bridge on 1 ≤ M ≤ 1.3; ogive: the cone value times the shape factor (B.8) | joint angle φ, fineness |
| shoulder | as a nose of the area difference (§3.4.3) | — |
| boattail | (A_base/A_boattail)(C_D•)_base × the length-ratio factor (3.88) | — |
| base | 0.12 + 0.13 M² below M 1, 0.25/M above (3.94); while thrusting the nozzle exit area is subtracted (§3.4.5) | nozzle exit diameter, when stated |
| fin pressure | leading edge 3.89–3.91 (square: stagnation B.2; rounded and airfoil: 3.89), trailing edge 3.92 (square: base; rounded: half; airfoil: none), on N t s | stated fin profile; fin thickness |

Choices made where the source leaves room, each stated on the page:

- The joint angle φ of a tangent ogive, Haack, power, parabolic or
  ellipsoid nose is taken from the nose profile's slope at the base. For the
  tangent shapes it is zero.
- The a Mᵇ fit (3.87) is anchored at M = 1, the lower bound of the conical
  transonic relations (B.5–B.6).
- The conical bridge on 1 ≤ M ≤ 1.3 is the cubic Hermite polynomial with
  the value (B.6) and slope (B.5) at M = 1 and the value and slope of B.4 at
  M = 1.3. The source names the boundary conditions, not the polynomial.
- For Haack, power, parabolic and ellipsoid noses the source's high-subsonic
  term needs Stoney's data. Below M 0.8 the estimate uses 0.8 sin²φ alone,
  which the source's own interpolation can only raise: the page labels the
  nose pressure drag there a lower bound. Above M 0.8 it is unresolved.
- Without a nozzle exit diameter the base drag while thrusting counts the
  whole base: an upper bound, said by an INFO line.
- Interference drag, fin-tip vortices and protrusions (launch lugs, rail
  buttons) are not modelled, as in §3.4 ("ignored as small"); §3.4.6 puts
  launch guides at 0–10 % of a model rocket's drag. The page says so.

### F6 — Normal force and damping

The estimate's C_Nα and X_CP are AER-2's at the local Mach. The pitch
damping is AER-5 P3: D_aero = (q A / V) Σᵢ C_Nα,i (Xᵢ − X_CG)², plus the
stated thrust damping C_da when stated. **Reason:** one model across AER-5
and AER-6, so a step response on the Pitch Control page and the flight here
describe the same airframe.

### F7 — Atmosphere and gravity

ENV-1's U.S. Standard Atmosphere 1976 at geometric altitude h_site + z, with
its density, speed of sound and viscosity; ENV-3's spherical gravity
GM/(R + h)². The Reynolds number uses ν = μ/ρ from the atmosphere and the
vehicle length (3.76). Above 86 km the Standard gives no speed of sound, so
the run stops there (F4's rule).

### F8 — Wind

A horizontal wind W in the pitch plane, positive downrange, constant with
altitude (as OpenRocket §4.1.2), plus optional turbulence: pink noise from
the two-pole Kasdin filter (4.5–4.6, α = 5/3), normalised to unit standard
deviation, sampled at 20 Hz and interpolated linearly, scaled by the stated
intensity I_u = σ_u / W (4.7) with a stated random seed. The normalising
deviation is computed from the filter's own Yule–Walker relations;
the source's 2.252 is a check, not an input. The filter runs 200 samples
(10 s) before t = 0 so its start-up transient does not reach the flight.
The white noise comes from SplitMix64 with the Box–Muller transform,
written in the module rather than taken from Python's `random`, so a seed
gives the same gusts on every Python version and `physics/flight` keeps
its import boundary (core, atmosphere and `math` only).

### F9 — Thrust

The stated thrust curve, linear between points. Optional pressure term:
with a stated nozzle exit diameter and the ambient pressure at which the
curve was measured, F = F_curve + (p_ref − p_a) A_e. That is the momentum
plus pressure thrust relation of the accepted performance model, with the
momentum term and exit pressure held fixed. Without both statements the
curve is used as given at every altitude, and the page says so.

### F10 — Mass

AER-1's mass model: propellant depletes in proportion to the impulse
delivered, at its stated CG; its own inertia scales with the remaining mass.
The run uses the same model in closed form (dry part once, propellant by its
fraction); a test checks it against `mass_properties` at the sample times.
The momentum of the exhaust leaving the vehicle and the rate of change of
inertia are not modelled (their pitch effect is the stated C_da).

### F11 — Integration and events

Classical RK4 (OpenRocket Eqs. 4.20–4.22). Liftoff — the instant the
thrust first exceeds the weight component along the rail — is found by
bisection while the vehicle is held on the pad. The step is the smaller of
0.02 s and 0.15/ω_n, with ω_n² = q A C_Nα |X_CP − X_CG| / I the local
weathercock frequency, so the short-period motion is resolved. Steps land
on every thrust-curve point and every 20 Hz wind sample, so no step
straddles a corner of either. A step that starts at burnout takes the
curve's right-hand limit (zero), so a curve that ends on a non-zero thrust
does not carry it past burnout. Rail exit, burnout, the domain stop and apogee (v_z = 0) are located
by bisection on the step length. A test halves the step and checks that
apogee and the maximum q move by less than 10⁻⁴ relative.

Events reported (after Table 4.2): ignition, liftoff, rail exit, maximum q,
burnout, apogee — or the stop with its reason. The maximum speed is reported
as a value with its time, not as an event.

### F12 — Validity guards

| Code | Severity | When |
| --- | --- | --- |
| `FLIGHT_INPUT_INVALID` | error | a launch input is missing, not finite or out of range |
| `NO_MOTOR` | error | the vehicle has no motor |
| `DRAG_INPUT_MISSING` | error | the estimate is chosen and the roughness, fin profile or a fin thickness is not stated |
| `AERO_TABLE_INVALID` | error | the stated table is empty, has a non-increasing Mach, or a non-positive C_Nα or negative C_D0 |
| `NO_LIFTOFF` | error | thrust never exceeds the weight component along the rail |
| `FLIGHT_STOPPED` | warning | the flight left the aerodynamic or atmospheric domain; the partial trajectory is shown |
| `UNSTABLE_IN_FLIGHT` | warning | the static margin is negative at some instant after rail exit |
| `ANGLE_OF_ATTACK_ABOVE_LINEAR` | warning | \|α\| exceeds 10° after rail exit where q ≥ 1 % of the flight's maximum q (Barrowman's linear range, as AER-3) |
| `RAIL_EXIT_ANGLE_ABOVE_LINEAR` | warning | the angle of attack at rail exit exceeds 10° |
| `MACH_ABOVE_FIN_CP_ADVISORY` | info | the estimate is used above M 0.5 (AER-2's advisory) |
| `NOSE_DRAG_LOWER_BOUND` | info | a non-conical, non-ogive nose: its pressure drag is a lower bound (F5) |
| `BASE_DRAG_UPPER_BOUND` | info | no nozzle exit diameter: base drag while thrusting counts the whole base |
| `THRUST_AS_STATED` | info | no pressure correction of the thrust curve |
| `THRUST_DAMPING_NOT_STATED` | info | as AER-5 |
| `TABLE_DAMPING_CP_ONLY` | info | the stated table: damping from the vehicle CP only |

The α check is limited to q ≥ 1 % of the maximum q (`ALPHA_CHECK_Q_FRACTION`).
Near apogee q falls toward zero, the vehicle has no restoring moment left,
and α grows without any load behind it: the small example reaches 63° there
at q ≈ 0. A warning on that would be about nothing the vehicle feels. The α
chart uses the same rule, from rail exit (kept whatever its q) to the last
instant q is at or above the threshold.

### F13 — The examples

- **Small rocket:** the RocketForge estimate. Surface "optimum
  paint-sprayed" (5 µm, Table 3.2), rounded fins, a 1.0 m rail at 85°, 3 m/s
  wind with 10 % turbulence.
- **Large sounding rocket:** a stated table, because the flight is
  supersonic and its Haack nose is unresolved above M 0.8. The table is
  illustrative in RocketForge's own numbers: up to M 0.8 the estimate's
  values, above it a hand-written transonic rise and supersonic fall. It
  claims nothing about any real vehicle, and the page says so.

## 4. The page

**Flight Simulation** in the Vehicle family after Pitch Control.

- **Inputs:** aerodynamic source; site altitude; rail length and elevation;
  wind and turbulence intensity with the seed; surface roughness (with
  Table 3.2's surfaces as a pick list); fin profile; optional nozzle exit
  diameter, curve reference pressure and C_da; Compute.
- **Animation:** the trajectory in side view on one scale both ways (a
  toggle stretches the downrange axis), with the rocket drawn at its
  attitude and markers for burnout, maximum q and apogee; beside it the
  vehicle turned about its CG by θ with the air-relative velocity, the wind
  and the normal force of the frame. A player plays the flight; QML only
  moves to frames the backend computed (600, thinned evenly in time with
  every event instant kept).
- **Charts:** altitude, air speed, q, α, static margin, all against time,
  with burnout and apogee as guides; C_D0 against Mach (from M 0.05, where
  the Reynolds number is clear of the floor of Eq. 3.78) with its build-up
  terms stacked, or the stated table.
- **Teaching tabs:** results (advisories, the flight, events), equations
  with the values at maximum q, assumptions with their validity, and the
  editable aerodynamic table (one row per line: M, C_D0, C_Nα, X_CP).

## 5. Verification

- Drag terms by hand at stated points; the turbulent and roughness branches
  and both compressibility branches; the Kasdin coefficients and the 2.252
  deviation.
- A wind-free, drag-free vertical burn against an independent RK4 of
  dh/dt = v, dv/dt = F/m − GM/(R + h)² written in the test (10⁻⁸), and
  against the constant-g rocket equation (2·10⁻⁴).
- The drag-free coast against the energy apogee
  v_b²/2 = GM [1/(R + h_b) − 1/(R + h_a)] (10⁻⁷).
- Liftoff at the instant T = m g sin(rail elevation); the rail-exit angle of
  attack on a vertical rail equals −atan(W/V).
- Step halving (F11).
- Weathercocking: a head wind turns the flight path into the wind; zero wind
  keeps a vertical rail's flight vertical.
- The domain stop: the large example with the estimate stops near M 0.8 with
  `FLIGHT_STOPPED`.
- The pressure term at altitude: F = F_curve + (p_ref − p_a) A_e at the
  highest thrusting sample.
- The page computes only on Compute and plays without recomputing
  (`test_vehicle_stability_runtime.py`, `test_flight_controller.py`).
- Two deliberate faults — the restoring moment's sign and a constant g —
  each fail the flight tests (5 and 3 failures).

## 6. Not in AER-6a

6-DOF, roll and the 3D view (AER-6b); Monte Carlo and the LIQ thrust link
(AER-6c); descent and recovery; body lift at large α (§3.2.1); supersonic
normal force; the α-dependence of C_A; launch-guide drag; Earth rotation and
curvature; wind varying with altitude.
