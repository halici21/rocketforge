# AER-9 — Yaw and roll control

Status: ACCEPTED under delegation (2026-12-17; the owner chose the step with
"Yaw ve roll kontrolü", and the standing /goal "kararları sen alıp iteratif
ilerle" covers the decisions). Builds on AER-4, AER-5, AER-6b (six degrees of
freedom) and AER-8 (controlled flight). Their decisions hold; AER-9 lifts the
pitch-plane restriction K1 of AER-8 on its own page.

## 1. What AER-9 adds

AER-8 steers in one plane. A real launch is pushed out of it: the wind comes
from the side and the fins are never perfectly straight. AER-9 answers: **what
does each control axis add, and how fast may the vehicle spin before its pitch
and yaw loops disturb each other?**

Four 6-DOF flights of one launch are shown together: the airframe alone, pitch
control, pitch and yaw control, and pitch, yaw and roll control.

## 2. Sources read

| Source | Read for | Used |
| --- | --- | --- |
| US 5,088,658 A (Raytheon), *Fin command mixing method* | pitch from one pair of fins, yaw from the other, roll from all four; earlier practice gives roll the first claim on the deflection | yes, T4 and T6 |
| US 9,037,315 B2 (Raytheon), *Air vehicle control system and method* | four fins and three commands leave one combination free; a 4×4 allocation matrix and its inverse | yes, for the form of §3.2. It states neither signs nor a saturation rule |
| E. C. Suiçmez, A. T. Kutay, *The Aeronautical Journal* 126 (1305), 2022, pp. 1815–1833, doi 10.1017/aer.2022.30 | the rigid-body equations of a rolling airframe; roll couples pitch and yaw and can lead to a growing coning motion; actuator lag shrinks the stable region | yes, §3.5 |
| P. W. Fortescue, *Aeronautical Quarterly* 33 (2), 1982, pp. 124–139 (**abstract only**) | the coupling comes from the different frames in which airframe and servos stand still, and from the gyroscopic term | supports the matrix D of §3.5; no formula was taken |
| P. Dobrowolski, arXiv:1506.05481 (2015), §2.2 | the twist of a rotation about a given axis and where it is undefined | yes, T5 |
| A. B. Blair, NASA TP-1316 (1978) | canards as roll control, M 1.70 to 2.86. With a free-rolling tail they give conventional roll control without reversal at low α | yes, T3. The scan at hand lacks the pages that discuss the fixed tail, so no statement about the size of its effect is taken from it |

The per-plane matrix form of §3.5 is RocketForge's own derivation. It is
checked against the nonlinear equations, not against a printed formula.

## 3. The model

### 3.1 Axes

Body x points forward, y to the left at launch, z up. Seen from behind, a
positive roll turns clockwise. Wind direction is measured from the launch
direction: 90° is a wind from the right.

### 3.2 Panels

Panel k = 1…4 sits at φ_k = 0°, 90°, 180°, 270° from y towards z. A positive
δ_k pushes it along t_k = (−sin φ_k, cos φ_k) and rolls the body positively.

    δ_k = δ_roll + cos φ_k δ_pitch − sin φ_k δ_yaw
    δ_pitch = (δ_1 − δ_3)/2,  δ_yaw = (δ_4 − δ_2)/2,  δ_roll = (δ_1+δ_2+δ_3+δ_4)/4

The fourth combination, (δ_1 − δ_2 + δ_3 − δ_4)/4, gives neither force nor
moment. The controllers never command it.

| Axis | Force or moment | Relation |
| --- | --- | --- |
| pitch, yaw | Z_δ δ at X_δ | AER-4, unchanged |
| roll | 4 q A C_Nα,1 (r + y_MAC) δ | the canted-fin moment of AER-6b G4 |

A gimballed engine has two angles: F = T (cos δ_p cos δ_y, cos δ_p sin δ_y,
sin δ_p). It cannot roll the vehicle.

### 3.3 Errors

With n the commanded direction of the nose seen in body axes, the pointing
error has the size of the angle between n and x and the direction of n across
the body. Its part on z drives pitch, its part on y drives yaw. It does not
depend on roll. What is left of the rotation to the command is a turn about x
(the *twist*): the roll error. It is undefined only with the nose 180° away.

### 3.4 Laws

Pitch and yaw each run the same AER-5 law of AER-8 (fixed PID, scheduled PID
or fixed LQR). The vehicle is axisymmetric, so the gains are the same. Roll:

    u = s_φ (K_φ e_φ − K_ω p) + i,   i′ = s_φ K_i e_φ + k_t (sat(u) − u)
    s_φ = min(s_max, L_δ,design / L_δ) with the scheduled PID, otherwise 1

with L_δ the roll acceleration per radian of all four panels.

### 3.5 Roll couples pitch and yaw

Let z = z_y + i z_z collect the two planes for each of [θ, α, ω, δ, i], and A
be the AER-5 closed loop of one plane. In body axes that turn at p:

    z′ = (A − i p D) z,   D = diag(1, 1, 1 − I_x/I, 0, 0)

Attitude and angle of attack stand still in space, so the turning body sees
them go round. The pitch rate does too, less the gyroscopic part I_x/I. The
panel angle and the integral turn *with* the body. A panel that needs the time
τ to move therefore pushes in a direction that lags by about arctan(pτ). The
**critical roll rate** is the smallest |p| at which a mode grows.

### 3.6 Step length

AER-8's limits, and Δt ≤ 0.15/|p| and 0.15/ω of the roll loop.

## 4. Decisions

| # | Question | Decision | Reason |
| --- | --- | --- | --- |
| T1 | What is compared | one launch with zero, one, two and three controlled axes; one law for all | it shows what an axis is worth. Comparing laws is AER-8's question |
| T2 | Where inputs live | the launch from Flight Simulation (either model), the gains from Pitch Control, the turn from Controlled Flight. This page states the wind direction, the fin misalignment, the roll inertia and the roll gains | each statement has one home. The launch azimuth is taken as zero, because directions are relative to it |
| T3 | Which effector may roll | four all-moving fins with no fins behind them. A thrust vector and canards ahead of fins are refused with their reason, and the other three flights are flown | a gimbal's thrust line passes through the axis. The wake of a canard rolls the tail the other way; no relation for it has been read |
| T4 | Panel arrangement | '+', as AER-4 requires | the pitch pair and the yaw pair then do not share a panel |
| T5 | Attitude error | swing and twist | Euler roll has no meaning with the nose vertical, and the example flies there |
| T6 | Who gets the deflection first | roll, up to a stated limit; pitch and yaw share what is left | a spinning vehicle couples its two other loops. The limit keeps roll from taking everything. No panel command can pass its own limit |
| T7 | Roll gains | stated by the user, with the loop's poles at the design point shown beside them | as in AER-5. Aerodynamic roll damping of the small example is about 100 1/s, more than any modest pole placement asks for |
| T8 | Roll inertia | a stated constant; left empty, the fins' own with an advisory | as AER-6b |
| T9 | Critical roll rate | solved at the design point and at 60 instants of each flight with two closed planes, up to four actuator corner frequencies | above that the actuator no longer follows. "None" on the page means none below that limit |
| T10 | Hinge moment | per panel with its own flow angle; the part of α that roll itself gives a panel is left out | AER-4's relation is used as it is |
| T11 | Loss of control | AER-8 K8 with the total angle of attack | one rule for all axes |
| T12 | Supersonic flight | a rolling flight ends at Mach 1, as in AER-6b | its roll moments are subsonic relations |
| T13 | Gain table | not offered here | it belongs to a flight that is solved along itself; AER-8 shows it |

**One shared correction.** `FlightSample.total_alpha` folded angles beyond 90°
back to the nose when both α and sideslip were present. It now continues to
180°. A 6-DOF flight that ends tail first reports its true angle.

## 5. Refusals and advisories

| Code | Severity | When |
| --- | --- | --- |
| `AXIS_INPUT_INVALID` | error | law, roll gains or roll limit missing or out of range |
| `ROLL_INERTIA_MISSING` | error | none stated and the fins have no mass |
| `ROLL_FROM_CANARDS_NOT_MODELLED` | warning | T3 |
| `ROLL_NOT_CONTROLLABLE` | info | T3, thrust vector |
| `ROLL_COUPLING_UNSTABLE` | warning | the flown roll rate makes the two planes unstable at some instant |
| `LOOP_UNSTABLE_IN_FLIGHT` | warning | the loop is unstable there even without roll |
| `ROLL_LOOP_UNSTABLE` | warning | the frozen roll loop has a growing mode |
| `ACTUATOR_TORQUE_SHORT`, `PANEL_ANGLE_ABOVE_LINEAR` | warning | as AER-8, for the worst panel |
| `ACTUATOR_SATURATES`, `PANEL_DRAG_NOT_MODELLED`, `ROLL_INERTIA_LOWER_BOUND` | info | as AER-8 and AER-6b |

## 6. The page

*Three-Axis Control* follows Controlled Flight in the Vehicle family.

- **From behind.** The four panels at the true roll angle, each with the force
  its deflection makes, and what they add up to. This is the mixing of §3.2
  as it happens.
- **Pointing.** The nose against its commanded direction, seen along the
  command and fixed in space. A coning motion appears as a circle.
- **Paths from behind the launcher.** Height over drift, all four flights.
- **Comparison table** and six charts: pointing error, roll rate, the panels of
  the chosen flight, its three commands, flown against critical roll rate, and
  the growth of the coupled loop over roll rate at the design point.
- Equations with this flight's numbers, and assumptions with consequences.
- Nothing flies until *Fly*. One flight lands per turn of the event loop.

## 7. Results of the two examples

RocketForge's own illustrative vehicles; they describe no real rocket. Wind
from the right; the small rocket's fins are misaligned by 0.5°.

| Small, moving fins, scheduled PID | Alone | Pitch | Pitch, yaw | Three axes |
| --- | --- | --- | --- | --- |
| largest pointing error | 29.4° | 5.57° | 2.03° | 1.67° |
| largest roll rate | 504°/s | 504°/s | 504°/s | 71°/s |
| drift at apogee, right positive | 112 m | −8 m | −39 m | −49 m |

The pitch controller alone looks better than it is. With straight fins the same
controller drifts 111 m, as far as the airframe alone: nothing steers sideways.
With crooked fins the vehicle turns 10.6 times about its axis and carries the
two pitch panels around, so they also push in yaw, and the drift falls to 8 m.

Roll control holds the roll rate below 10°/s from 0.65 s of flight on. Its
largest roll error, 10.1°, comes at 0.36 s, at low speed. The error stays under
1° after 1.65 s.

The least critical roll rate along the flight is 736°/s with the scheduled PID
and 334°/s with the fixed PID. It is lowest at the slow ends of the flight. The
flown 504°/s comes near burnout, where the limit is above 4 600°/s, so no flight
of this example passes 17 % of its critical rate. With the LQR only the first
instant has a critical rate below the search limit of T9.

| Large, thrust vector, scheduled PID | Alone | Pitch | Pitch, yaw |
| --- | --- | --- | --- |
| largest pointing error | 58.2° | 31.8° | 0.29° |
| drift at apogee, right positive | 8 380 m | 14 189 m | −147 m |

Pitch control alone makes the drift larger: it holds the nose up while nothing
holds it sideways, so the vehicle climbs longer and sails further across.

## 8. Verification

1. The airframe alone equals AER-6b bit for bit, for both examples.
2. With no side wind and no misalignment every controlled flight equals
   AER-8's flight of the same law (apogee to 1e-6, errors and loads to 1e-4).
3. Turned launch: from a vertical rail a side wind does in yaw what a head
   wind does in pitch. Mirrored wind and misalignment give the mirrored flight.
4. §3.5 equals the Jacobian of the nonlinear equations at a rolling state, by
   central differences to 2e-4, for fins and thrust vector. The α rows differ
   by the axial force and gravity terms AER-5 leaves out (AER-8 §4).
5. The same nonlinear equations, marched with the roll rate held at 0.7 and 1.4
   times the critical rate, decay and grow.
6. Mixing is checked by adding the four panel forces and moments. The roll
   moment equals the canted-fin moment of AER-6b.
7. The roll poles satisfy their characteristic polynomial. Halved steps give
   the same flights.
8. Limits: no panel command passes its limit, and roll is served first.
9. Twenty-two deliberate faults in the model, the presentation and the
   controller each fail at least one test.
10. The page: numbers equal a direct call, browsing flies nothing, upstream
    changes mark the result stale, and the real buttons run in a subprocess
    that fails on any Qt warning.

## 9. Not covered

Sensors and their delay, bending, sloshing, downwash of canards on the tail,
induced roll at high α, Magnus forces, rolling thrust, guidance, and panels in
'×' arrangement.
