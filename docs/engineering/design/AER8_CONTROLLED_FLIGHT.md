# AER-8 — Controlled flight

Status: ACCEPTED under delegation (2026-12-16; the owner started the step
with "Evet, başla", and the standing /goal "kararları sen alıp iteratif
ilerle" covers the decisions). Builds on AER-4
(`AER4_CONTROL_SURFACES.md`), AER-5 (`AER5_PITCH_CONTROL.md`) and
AER-6a (`AER6_FLIGHT_SIMULATION.md`); their decisions hold except for the two
amendments named in K5 and K11.

## 1. What AER-8 adds

AER-5 designs a controller at one instant: speed, air density, mass and
thrust stand still while the loop settles. AER-6a flies the vehicle while all
of them change, but nothing steers it. AER-8 puts the AER-5 controllers into
the AER-6a flight and answers: **do gains chosen at one instant still hold
the vehicle over the whole flight, and what does letting them follow the
flight change?**

Five flights of one launch are shown together: the airframe alone, the PID
and the LQR with fixed gains, and both with gains that follow the flight.

## 2. Sources read

| Source | Read for | Used |
| --- | --- | --- |
| K. J. Åström, R. M. Murray, *Feedback Systems*, version v2.10b (2009) | §12.5: gain scheduling, the controller chosen by a measured variable that is well correlated with the process variation, for aircraft Mach number and dynamic pressure; §7.5: a linear controller K(x_d) for each condition, valid while the condition varies slowly; §10.4: the tracking form of anti-windup | yes, K5, K6, K10, K11 |
| MIT 16.30/31, *Feedback Control Systems*, Fall 2010, topic 23, p. 8 | the same anti-windup law; with no saturation it has no effect | yes, K11 and a test |
| S. J. McNamara et al., *Gain Scheduling for the Orion Launch Abort Vehicle Controller*, NASA Johnson Space Center | LQR gains computed off-line and interpolated in a table over time since abort, Mach number and altitude | yes, for the form of K6. It does **not** scale a PID by its control effectiveness |
| B. Wie, W. Du, M. Whorton, *Analysis and Design of Launch Vehicle Flight Control Systems*, 2008, Eq. (8) | the gimbal must be able to balance the wind: M_δ δ_max > M_α α_max | yes, §3.5 |

The ratio μ_design/|μ| of K5 is RocketForge's own choice of scheduling law.
No source above gives it in this form.

## 3. The model

### 3.1 The flight with a control force

AER-6a's six states gain two: the deflection δ and the integral part i of
the PID command. With M_δ = Z_δ (x_CG − x_δ):

| Effector | Force normal to the body | Force along the body | Where |
| --- | --- | --- | --- |
| all-moving fins | q A C_Nδ(M) δ | none (K12) | x_δ(M), AER-4 |
| thrust vector | T sin δ | T (cos δ − 1) | the gimbal, AER-4 |

With δ = 0 every added term is exactly zero, so the airframe alone is the
AER-6a flight, sample by sample.

### 3.2 The controllers

With e = θ_c(t) − θ and μ = M_δ / I, the pitch acceleration one radian of
deflection gives:

    PID   u  = s (K_p e − K_d ω) + i,     i′ = s K_i e + k_t (sat(u) − u)
          δ_c = sign(μ) sat(u)
    LQR   δ_c = sat(−K [θ − θ_c, α, ω, δ])
    δ′   = (δ_c − δ) / τ,   |δ′| ≤ rate limit,   |δ| ≤ deflection limit

K_p, K_i, K_d, K, the weights, τ and both limits are those AER-5 used at its
design point. Nothing is tuned again for the flight.

### 3.3 Gains that follow the flight

- **PID:** s = min(s_max, μ_design / |μ(t)|). As long as s is below its
  limit, s μ = μ_design: one degree of error gives the same pitch
  acceleration at every instant.
- **LQR:** the Riccati equation of AER-5 is solved again at 60 instants of
  the flight the scheduled PID flew, with the AER-5 weights. The gains are
  linear between rows; the first and the last row are held outside them.

### 3.4 Attitude command

The command holds the rail's elevation, turns from t_0 at a stated constant
rate and stops at a stated final attitude. It is a program, not guidance: it
knows nothing of the trajectory.

### 3.5 What is measured

Errors and loads are measured inside the **control window**: off the rail, q
at least 1 % of its peak and, for a thrust vector, thrust at least 10 % of
its peak.

| Quantity | Meaning |
| --- | --- |
| largest \|θ_c − θ\|, and the error at burnout | how well the attitude is held |
| largest q\|α\| | the bending load a controller costs or saves |
| largest \|δ\|, Σ\|Δδ\|, share of time at a limit | what the actuator does |
| least damping ratio of the frozen loop | K10 |
| \|α\| / \|α\|_trim with \|α\|_trim = \|M_δ/M_α\| δ_max | Wie Eq. (8) at every instant; above 1 the full deflection cannot balance the moment |

### 3.6 Step length

RK4 with Δt ≤ min(20 ms, 0.15/ω_fast, τ/5). ω_fast is the fastest of the
airframe's own rate (AER-6a) and an estimate of the loop's bandwidth.

## 4. Decisions

| # | Question | Decision | Reason |
| --- | --- | --- | --- |
| K1 | Plane | the 3-DOF pitch plane; a launch set to 6-DOF is refused with its reason | the AER-5 controllers are pitch-plane laws. Yaw and roll need their own laws, effectors and mixing |
| K2 | Where the controller acts | from rail exit | on the rail the rail sets the attitude; the integral starts empty |
| K3 | Command | a stated attitude program | guidance is another problem with its own sources |
| K4 | Measurements | attitude, rate, α and flight condition are known exactly | no sensor model has been read. The page says that a real LQR must estimate α |
| K5 | Scheduling of the PID | on μ = M_δ/I, with a stated largest factor s_max | μ is what the loop feels. It carries q, Mach, thrust, CG and inertia in one number. **Amends AER-5 P8**, which scaled with \|M_δ\| and left the inertia out |
| K6 | Scheduling of the LQR | a gain table along the scheduled PID's flight | the LQR needs a flight condition to solve at; a neighbour of its own flight is available without iterating. If that flight lost control, the table is not solved and the page says so |
| K7 | Control window | as §3.5 | near apogee q vanishes: α and the error there say nothing about the controller |
| K8 | When control is lost | \|α\| > 30° while q ≥ 10 % of its peak so far, or \|α\| > 90° while q ≥ 1 %. The angle must also exceed the one at rail exit | a strong wind across a slow rail exit gives a large α that falls at once; that is not a loss. The flight ends there and has no apogee |
| K9 | Step length | at most one fifth of the actuator time constant | halving every step changes the results less than the test bounds |
| K10 | Stability along the flight | the poles of the linear loop with the flight stopped at 120 instants | the frozen loop is a guide, not a proof: it describes a system that changes slowly compared with its modes (Åström & Murray §7.5) |
| K11 | Anti-windup | the tracking form with a stated k_t; left empty there is none | **amends AER-5 P6** for the flight. AER-5 itself stays without it, so its ideal-actuator comparison still shows what the limits cost |
| K12 | Drag of a deflected panel | not modelled; an advisory gives the size of the effect if the panel force were normal to the panel | AER-4 has no drag relation for it. An apogee with moving fins is therefore an upper bound |
| K13 | Supersonic flight with fins | the flight ends at Mach 1 with moving fins | AER-4's control power has no relation there; the thrust vector and the airframe alone go on as in AER-6a |
| K14 | Upstream | the page reads the launch of Flight Simulation and the results of Control Surfaces and Pitch Control. One button computes the missing ones; no computed flight is needed | a controller is stated once, on its own page |
| K15 | Examples | each example has an autopilot in RocketForge's own round numbers; a sized rocket starts with empty fields | nothing is defaulted: AER-7 did not state them |

**The linear model beside the flight.** AER-5's Z_α = q A C_Nα + T leaves out
the component −q A C_A that the axial force has normal to the flight path. The
flight carries it. At the four conditions tested it is below 12 % of Z_α. It
enters only the flight-path equation, not the moment. AER-5 keeps its form.

## 5. Refusals and advisories

| Code | Severity | When |
| --- | --- | --- |
| `AUTOPILOT_INPUT_INVALID` | error | the turn, the final attitude, s_max or k_t is missing or out of range; a thrust vector without a gimbal |
| `LOOP_UNSTABLE_IN_FLIGHT` | warning | the frozen loop (or the airframe alone) has a growing mode at some instant |
| `CONTROL_AUTHORITY_SHORT` | warning | the airframe is unstable and the flown \|α\| is above \|α\|_trim |
| `GAIN_TABLE_NOT_SOLVED` | warning | K6: no flight to solve along |
| `ACTUATOR_TORQUE_SHORT` | warning | the hinge moment passes the stated torque; the flight assumes the actuator still moves |
| `PANEL_ANGLE_ABOVE_LINEAR` | warning | \|α + δ\| passed 10° |
| `ACTUATOR_SATURATES` | info | share of the time at a rate or deflection limit |
| `SCHEDULE_AT_LIMIT` | info | s stayed at s_max: thin or slow air for fins, low thrust for a thrust vector |
| `PANEL_DRAG_NOT_MODELLED` | info | K12 |

The warnings of the AER-6a flight itself are passed on.

## 6. The page

*Controlled Flight* follows Flight Simulation in the Vehicle family.

- **Inputs:** t_0, turn rate, final attitude, s_max, k_t. Opening the page,
  loading an example and typing fly nothing; *Fly* does, one flight per turn
  of the event loop, and can be cancelled between flights.
- **Animation.** All five vehicles climb together on one scale. The chosen
  one is also drawn at its attitude with the command, the airspeed and the
  wind, and its panel or nozzle is drawn at the true deflection beside the
  commanded one, so the actuator lag is visible.
- **Comparison table** and six charts: attitude, error, deflection, why the
  gains must change (μ/μ_design and s), damping of the frozen loop, and the
  share of the authority used. Charts thin their points but keep the first,
  last, lowest and highest point of every time bucket, so no peak is lost.
- **Equations** with this flight's numbers, and **assumptions** with their
  consequences.
- Colour means the controller; dashed means fixed gains, solid means gains
  that follow the flight.
- A flight that ended early has no apogee and no q_max (Unresolved); its largest
  error, load and deflection are shown as lower bounds (≥).
- A change on any page it reads marks the flights stale; they stay visible.

## 7. Results of the two examples

RocketForge's own illustrative vehicles; they describe no real rocket.

| | Small, moving fins | Large, thrust vector |
| --- | --- | --- |
| largest error, airframe alone | 7.85° | 26.7° |
| PID / scheduled PID | 1.97° / 1.61° | 0.291° / 0.283° |
| LQR / LQR with gain table | 0.577° / 0.54° | 0.41° / 0.254° |
| apogee alone → controlled | 1586 m → 1586 m | 18 040 m → 21 127 to 21 129 m |

The large vehicle weathercocks into the wind when nothing holds it; holding
the attitude is where its extra 3 km come from. Scheduling helps little on
these flights, because both vehicles are stable and the design point is well
chosen. It decides the outcome when the airframe is not what the controller
was designed for: with the small rocket's dry CG moved 0.25 m aft in the
flight only, the airframe alone is lost at 0.80 s, the LQR at 3.39 s and the
PID at 9.93 s, while both scheduled controllers reach apogee. At 0.30 m all
five are lost, because the full deflection balances 6.75° and the wind gives
8.14°.

## 8. Verification

1. The airframe alone equals AER-6a bit for bit, for both examples: every
   sample, the step count, the apogee.
2. The linear loop of AER-5 is the Jacobian of the nonlinear equations,
   actuator and law included, by central differences to 1e-6 at four
   conditions. The one different term is the axial force of §4.
3. A mirrored wind gives the mirrored flight. Halved steps give the same
   flight within the test bounds.
4. s μ = μ_design wherever s < s_max; a table row is the LQR of its instant;
   the table keeps the damping the fixed gain loses.
5. Anti-windup empties the integral of a saturated command and changes
   nothing without saturation (MIT 16.30, p. 8).
6. A thrust vector acts only while the motor burns. The hinge moment equals
   AER-4 at the AER-4 condition.
7. Refusals, a lost flight, a tail-first flight and a strong wind at rail
   exit each have their own test.
8. The page: the numbers equal a direct call of the engineering layer, the
   charts keep every peak, browsing flies nothing, and every upstream change
   marks the result stale. The real buttons are driven in a subprocess that
   also fails on any QML warning.
9. Deliberate faults: see §9.
10. Full suite on PySide6 6.12.0 (2026-12-16): 11 057 passed, 4 skipped.

## 9. Deliberate faults

Twenty-three faults were put into the model, the service, the controller and
the page one at a time, each with the focused test file that should notice.
The first pass caught nineteen. Three of the other four were gaps in the
tests, closed by a test each: the loss of thrust along the body at a large
gimbal angle, the cause named by `SCHEDULE_AT_LIMIT`, and the status of a
page where only the airframe alone was lost. All three are caught now. The
fourth fault changed nothing because the code it removed did nothing: a clamp
on δ, which the limited command never passes. The clamp was deleted and a
test holds the limit.

## 10. Open

- Yaw and roll control in 6-DOF, with mixing of the panels (a later phase).
- Sensor noise, delay and an α estimator; flexible modes.
- Control power above Mach 1 and the CP between Mach 0.8 and 1.2: no source
  accepted yet (open since AER-2).
- Guidance: what attitude program a mission needs.
- The drag of a deflected panel (K12).
