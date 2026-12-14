# AER-6b — Six-degree-of-freedom flight

Status: ACCEPTED under delegation (2026-12-14; the owner's /goal "kararları
sen alıp iteratif ilerle"). Builds on AER-6a
(`AER6_FLIGHT_SIMULATION.md`); every AER-6a decision holds unless a G
decision below replaces it.

## 1. What AER-6b adds

AER-6a flies the vehicle in one vertical plane. AER-6b lets the flight leave
that plane: the launch has an azimuth, the wind has a direction, the
vehicle can roll, and canted fins make it roll. The page gains a ground
track, a rear view that rolls, and a roll-rate chart (a three-dimensional
attitude view is deferred, G8).

## 2. Sources read

| Source | Used for |
| --- | --- |
| OpenRocket technical documentation 13.05 (Niskanen 2009), §3.3 roll dynamics, Eqs. 3.61–3.74 (book pp. 37–40) | roll forcing and roll damping of the fins |
| same, §3.2.2, Eqs. 3.38–3.40 (book p. 29) | C_Nα0 = 2π/β in the roll damping; (C_Nα)₁ in the roll forcing |
| same, §4.2.2–4.2.4, Eqs. 4.8–4.24 (book pp. 64–69) | quaternion algebra and the simulation loop |
| Box, Bishop & Hunt 2011 (read in AER-5) | the rigid-body equations with pitch and yaw damping |

Two printed relations are not used as printed, and the reason is recorded:

- **Eq. 4.24** updates the orientation by cos(|ω|Δt) + ω̂ sin(|ω|Δt). By
  Eq. 4.13 a rotation by the angle φ = |ω|Δt is cos(φ/2) + û sin(φ/2); the
  printed form turns by twice the angle. RocketForge integrates the
  quaternion rate q̇ = ½ q ⊗ (0, ω_b) inside RK4 instead (G2), which does
  not need the closed-form update at all.
- **Eqs. 3.73–3.74** give the equilibrium roll frequency with y_MAC where
  Eq. 3.66 has y_MAC + r_t, and 3.74 has 4π where 3.73 has 4π². The
  equilibrium is not an input here; the page derives it by equating
  Eq. 3.66 with Eq. 3.69 as printed, and a test checks the simulated roll
  rate against that derivation.

## 3. Decisions

### G1 — Axes and the launch

Launch axes: x along the launch azimuth ψ (clockwise from north), y to its
left, z up; origin at the pad; a flat non-rotating Earth with gravity
−g(h) e_z (AER-6a F7). In these axes AER-6a's plane is y = 0, so the 3-DOF
and 6-DOF results compare directly; the page turns the path to east and
north for the ground track (E = x sin ψ − y cos ψ, N = x cos ψ + y sin ψ).
Body axes: x_b along the nose; at launch the body is pitched to the rail
elevation about the y axis, so z_b starts in the vertical plane. Stations
are measured aft from the nose tip as in AER-1, so a station x is at
x_cg − x on the body x axis.

### G2 — State and kinematics

Thirteen states: position r, velocity v (world), the unit quaternion q that
turns body vectors into world vectors, and the body rates ω_b =
(p, q_r, r_r). q̇ = ½ q ⊗ (0, ω_b); the quaternion is normalised after each
completed RK4 step. Euler's equations for principal axes with the inertia
(I_x, I_t, I_t): I_x ṗ = L, I_t q̇_r = M_y − p r_r (I_x − I_t),
I_t ṙ_r = M_z − p q_r (I_t − I_x). The rate of change of inertia is left
out, as in AER-6a. The pitch-plane questions of AER-6a's loop (rail
distance, liftoff, release at rail exit, climb, altitude) are answered by
each model, so both models share one integrator.

### G3 — Forces and moments

The air-relative velocity in body axes, v_b = q⁻¹ (v − w) q. The total angle
of attack α_t = atan2(|v_b,⊥|, v_b,x). Normal force q A C_Nα α_t along
−v_b,⊥/|v_b,⊥| at X_CP (AER-6a's linear model, now in either transverse
direction); axial force −q A C_A e_x; thrust T e_x. Pitch and yaw damping
−(D_aero + C_da) ω_⊥ with AER-5 P3's D_aero. The run's domain is AER-6a's.

### G4 — Roll

Roll forcing from fin cant δ_f (Eq. 3.66, with Eq. 3.40's single-fin
(C_Nα)₁ at the local Mach) and roll damping (Eqs. 3.69–3.70, C_Nα0 = 2π/β of
Eq. 3.38), both subsonic strip theory. The roll moment is formed only when
a fin is canted or the vehicle already rolls; above M 0.999 it has no value
and a rolling flight stops there with the reason "roll aerodynamics" (the
stated table has no roll columns). A flight without cant never rolls, so
it is not limited by this. Cant is a flight input per fin set (the page
states it for the tail, the aft-most set), within ±10°, so the vehicle
record does not change.

The step limit adds the roll time constant: the step is at most 0.15 of
I_x / (∂L/∂p), so a small roll inertia shortens the step (the small example
with I_x = 3·10⁻⁴ kg·m² takes about 13 000 steps, 1.7 s).

### G5 — Roll inertia

The roll inertia is stated for the flight (I_x, about the axis). Without
it the fins' own roll inertia is used: N ρ t ∫ c(ξ) ξ² dξ, the same
integral as Eq. 3.70, a lower bound because the body, motor and payload
add to it (`ROLL_INERTIA_LOWER_BOUND`). Canted fins with neither are
refused (`ROLL_INERTIA_MISSING`). A flight without cant does not need I_x:
p stays exactly zero.

### G6 — Wind

Speed U from a stated direction (meteorological: the azimuth it blows
from), constant with altitude, with AER-6a's turbulence along the wind.
Without a direction the wind is AER-6a's: signed, along the launch azimuth.
The pitch-plane model refuses a wind direction and fin cant
(`FLIGHT_INPUT_INVALID`), so it never drops a crosswind silently. A sample
keeps the wind along the launch azimuth in `wind` (AER-6a's meaning) and
the wind across it in `wind_cross`; the side and attitude views draw only
the first, so a pure crosswind shows no in-plane arrow.

### G7 — Verification

- In the launch plane (wind along the azimuth, no cant) the 6-DOF flight
  equals AER-6a's to 10⁻⁶ relative in apogee and downrange.
- Turning the launch azimuth and the wind direction together turns the
  trajectory and changes nothing else.
- |q| stays 1 to 10⁻¹².
- A crosswind turns the flight into the wind (weathercocking out of the
  launch plane), mirror-symmetric for ±90°.
- With canted fins the roll rate at maximum q equals the equilibrium of
  Eq. 3.66 = Eq. 3.69 at that instant within 2 % (the roll time constant is
  milliseconds, the speed changes over a second).
- Without wind, canted fins leave the launch plane only through the
  gyroscopic coupling p × q (I_x ≠ I_t): the small example drifts 0.03 m
  sideways in 1.6 km, and its apogee stays within 10⁻³ of the plane flight.
- Eq. 3.70 against a quadrature of ∫ c(ξ) ξ² dξ.
- In the launch plane both models take the same steps, and θ, ω and α read
  back from the quaternion match AER-6a's sample by sample (10⁻⁶ rad).
- AER-6a's tests pass unchanged on the shared integrator.

Mutation check (2026-12-14), each mutation applied alone to `flight6.py`
and the 6-DOF tests run: quaternion product order reversed — 2 failed;
yaw moment sign flipped — 2 failed; gyroscopic term sign flipped —
1 failed; roll damping doubled — 1 failed; θ̇ read with the wrong sign —
0 failed at first, so the sample-by-sample check above was added, after
which 2 failed. The file was restored and all tests passed again.

### G8 — The page

The Flight Simulation page gains a model choice (3-DOF plane / 6-DOF), the
launch azimuth, the wind direction, the tail fin cant and the roll inertia.
Views: a ground-track toggle beside the side view (north up, one scale,
the pad and the wind direction labelled); a rear view, in its own column
beside the attitude view so it never covers the hull, that turns the aft
fin set by the roll angle of the frame; the roll rate in place of the
margin chart, and α with β on the angle chart with a legend. The header
chip names the chosen model, and result rows show round-off below 10⁻⁹
(an angle of attack in a pure crosswind) as zero. A Qt Quick 3D attitude view is left to a later step: the
base environment has no Qt Quick 3D, so it could not be checked on every
run.
