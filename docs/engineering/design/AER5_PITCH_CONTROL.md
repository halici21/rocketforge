# AER-5 — Pitch-plane dynamics and controllers

**Status: ACCEPTED under delegation (2026-12-14).** The owner delegated the
vehicle decisions on 2026-12-13 ("kararları sen alıp iteratif ilerle").
Each decision below (P1–P10) was taken under that delegation and can be
reopened. Scope: [VEHICLE_AERO_CONTROL_SCOPE.md](VEHICLE_AERO_CONTROL_SCOPE.md)
§4 (AER-5) and §5.

AER-5 answers, for one vehicle at one stated flight condition and one burn
instant:

1. How does the airframe alone respond to a disturbance? (open-loop
   short-period mode: natural frequency and damping ratio)
2. How do a PID attitude loop and an LQR state-feedback loop, each with the
   stated actuator, follow an attitude step and reject a gust?
3. What do the actuator's rate and deflection limits do to those responses?
4. How do the closed-loop modes change over the burn, with fixed and with
   gain-scheduled PID gains?

## 1. Where it lives

| Part | Location |
| --- | --- |
| Fin set's own pitch inertia (plate) | `rocketforge/engineering/vehicle/mass.py` (`fin_set_pitch_inertia`) |
| Linear model, controllers, responses | `rocketforge/engineering/vehicle/pitch_control.py` |
| Example inputs | `rocketforge/engine/vehicle.py` (`EXAMPLE_PITCH`) |
| Service, controller | `rocketforge/application/analysis/pitch_control_service.py`, `pitch_control_controller.py` (singleton `PitchControl`) |
| Page | `ui/pages/PitchControlPage.qml` (navigation `pitchcontrol`, Vehicle family) |
| Tests | `tests/engineering/vehicle/test_pitch_control.py`, `tests/application/test_vehicle_stability_runtime.py` |

## 2. Sources, read from the documents

**Box, Bishop & Hunt 2011.** S. Box, C. M. Bishop, H. Hunt, "Stochastic
Six-Degree-of-Freedom Flight Simulator for Passively Controlled High-Power
Rockets", *J. Aerosp. Eng.* 24(1):31–45, DOI 10.1061/(ASCE)AS.1943-5525.0000051.
Read from the published PDF, pp. 31–43.

- p. 32: weathercocking — after the launch rail a crosswind gives an angle of
  attack; the restoring moment turns the vehicle into the wind and its
  angular momentum causes "a characteristic damped oscillation".
- p. 36, Eqs. 4–5: Ẋ = P/M, ω = R I₀⁻¹ Rᵀ L (rigid body, angular momentum L).
- p. 36, Eqs. 10–13: α = cos⁻¹(V̂ · R_A); the apparent velocity at the CP is
  V = V_cm + V_ω, where V_ω is the rotation's velocity at the CP, magnitude
  ω times the perpendicular distance X̄ = |X_cp − X_cm| (Eq. 13). This is the
  source of the aerodynamic pitch damping below.
- p. 37, Eqs. 24–31: F = F_T + F_g + F_A + F_N; F_N = ½ρV²A_RB C_N, normal to
  the roll axis in the plane of the roll axis and V.
- p. 37, Eqs. 32–34: τ = τ_N + τ_da + τ_R; τ_N = F_N X̄ (R_A × V̂); **thrust
  damping** τ_da = −C_da R m R⁻¹ ω with m = diag(1, 1, 0) — "hot gas within
  the motor tube will be accelerated laterally". C_da is a database input
  (Table 3, a function of t); the paper gives no formula for it.
- p. 42–43, Fig. 17: the measured and simulated lateral acceleration during
  weathercocking agree in "amplitude, wavelength, phase and rate of decay".

**OpenRocket technical documentation 13.05, §3.2.3 (pp. 35–36), read.** It
treats pitch damping as crossflow drag on a rotating body: a cylinder element
at distance ξ gives dF = 1.1 · ½ρ(ωξ)² · 2r_t dξ (Eq. 3.57), so the moment
grows with ω² (Eqs. 3.58–3.60, fins with 0.6 N A_fin ξ³). The document calls
it "only a rough estimate" that matters near apogee and ignores pitch rate in
upward flight. A term in ω² has zero slope at ω = 0, so it adds nothing to a
linear model. AER-5 therefore uses the linear damping from the normal-force
slope at the local angle ω (x − x_cg)/V (P3). The two describe different
regimes: the linear term small local angles, the quadratic term large ones.

**Jet damping, not resolved.** The Wikipedia article "Jet damping" (read
2026-12-14) states in words that jet damping is stabilising while the
distance from the CG to the nozzle exit exceeds the transverse radius of
gyration; it gives no equation. Its cited sources (van der Ha & Janssens,
AIAA 2003; Etkin & Reid 1996, p. 141) and the BRL memorandum ADA089980 were
not read (no copy; DTIC returned 403). So AER-5 takes C_da as a stated input
only (P4).

**Not read from a document in this phase.** The algebraic Riccati equation,
its Hamiltonian solution and Bryson's rule are standard control results
(e.g. Bryson & Ho, *Applied Optimal Control*, 1975 — not read here). They are
verified numerically instead (§6): the Riccati solution against an
independent Kleinman–Newton iteration, and optimality against perturbed
gains.

## 3. Decisions (delegated)

| # | Decision | Alternative not taken |
| --- | --- | --- |
| P1 | **Linear pitch-plane model, frozen coefficients.** States θ (attitude), α (angle of attack), ω (pitch rate); input δ. θ′ = ω; α′ = ω − (Z_α α + Z_δ δ)/(mV); ω′ = (M_α α + M_δ δ − D ω)/I. Mach, altitude, q and V are the stated flight condition; mass, CG, inertia and thrust are those of the chosen burn frame. Gravity, the change of q and V during a response, and flexible modes are not modelled. The run length is set from the slowest dynamics (6 flight-path time constants mV/Z_α, 6 open-loop periods, 5 time constants of the slowest closed-loop pole; 2 s to 40 s). | a time-varying model along a trajectory (AER-6) |
| P2 | **Force and moment terms.** Z_α = q A C_Nα + T (aerodynamic normal force and the thrust component normal to the flight path); M_α = q A C_Nα (x_cg − x_cp) from AER-2. Fins: Z_δ = q A C_Nδ acting at x_δ (AER-4 C3). TVC: Z_δ = T acting at the gimbal point. M_δ = Z_δ (x_cg − x_δ). Positive δ always gives a positive normal force. | — |
| P3 | **Aerodynamic damping per component.** A pitch rate ω adds a normal velocity ω (x − x_cg) at station x, so a local angle ω (x − x_cg)/V (Box et al. Eq. 13, applied at each component's CP rather than only at the vehicle CP): D_aero = (q A / V) Σ C_Nα,i (x_i − x_cg)². The vehicle-CP-only value (q A / V) C_Nα (x_cp − x_cg)² is shown beside it; with every C_Nα,i ≥ 0 the component sum is never smaller (Cauchy–Schwarz). | the vehicle-CP-only form (Box et al. as written) — underestimates the damping of a long body with nose and fins far apart; OpenRocket's crossflow-drag damping (Eqs. 3.57–3.60) — quadratic in ω, so zero in a linear model |
| P4 | **Thrust damping is stated or absent.** D = D_aero + C_da when C_da (N·m·s/rad) is stated; otherwise the damping is aerodynamic only and an info line says so. No formula is used because none was read (§2). | ṁ (l² − k²) or ṁ l² from memory |
| P5 | **Actuator.** A first-order lag δ′ = (δ_c − δ)/τ with τ = 1/(2π f_bw), the stated rate limit and the deflection limit (AER-4 δ_max for fins, δ_T max for TVC). All three are the AER-4 stated values; nothing is defaulted. | a second-order servo model (no data) |
| P6 | **PID on attitude.** u = K_p e + K_i ∫e − K_d ω, e = θ_c − θ, with derivative on the measured rate (no derivative kick); δ_c = sign(M_δ) u. No anti-windup: the "PID, ideal actuator" run beside it shows what the limits cost. | anti-windup: AER-8 K11 adds the tracking form to the flight; AER-5 stays without it |
| P7 | **LQR with the actuator in the design.** State [θ − θ_c, α, ω, δ], input δ_c; Q = diag(1/θ_max², 1/α_max², 1/ω_max², 0), R = 1/δ_max² (Bryson's rule with stated acceptable maxima; an empty α or ω maximum gives weight 0; θ_max is required because θ is the integral of ω and the cost must see it). Solved from the stable eigenvectors of the Hamiltonian with NumPy; the Riccati residual and closed-loop stability are checked, else `LQR_NOT_SOLVED`. | a 3-state LQR without the lag (it put a ζ 0.13 mode at 184 rad/s on the small example once the lag was added) |
| P8 | **Gain scheduling, shown over the burn.** The scheduled PID scales the design-instant gains by μ(t_design) / μ(t) with μ = \|M_δ\| / I (amended 2026-12-16 by AER-8 K5; it was \|M_δ\| alone, which left the falling inertia out). Poles of the fixed PID, the scheduled PID and the fixed LQR are shown at every burn frame. Because q is frozen (P1), only mass, CG, inertia and thrust vary; scheduling on q is AER-8. | scheduling on q: done in AER-8 |
| P9 | **Scenarios.** An attitude step θ_c (PID, LQR, and PID with an ideal actuator); a sharp-edged crosswind gust w, entered as an initial α = atan(w/V) (open loop, PID, LQR) — the weathercocking case of Box et al. p. 32. | a gust profile (1-cosine) |
| P10 | **Validity guards.** A response stops when \|α\| passes 30° (`RESPONSE_DIVERGED`); angles past the 10° linear range (AER-3/AER-4) are reported (`RESPONSE_ABOVE_LINEAR`). Fixed-step RK4 with step ≤ τ/5 and ≤ T/2000. | an adaptive integrator (AER-6) |

Also in this phase: **the fin set's own pitch inertia.** A fin set with
thickness and density now states its own inertia about its centroid: each
fin is a flat plate; for N ≥ 3 evenly spaced fins Σ cos² φ_i = N/2, so
I_own = t ρ [N ∫(x − x_c)² dA + (N/2) ∫ ρ_r² dA], integrated by Simpson's
rule over the span (ρ_r is the distance from the body axis). This removes
the AER-4 "upper bound" on f_n for the examples, which now have a complete
pitch inertia.

## 4. Diagnostics

| Code | Severity | When |
| --- | --- | --- |
| `PITCH_INPUT_INVALID` | error | unknown effector, TVC without a gimbal, negative gains, no θ_max or δ_max, non-finite step/gust/time, negative C_da |
| `ACTUATOR_NOT_STATED` | error | bandwidth or rate not stated on Control Surfaces |
| `NO_CONTROL_MOMENT` | error | M_δ = 0 at the chosen instant (TVC with no thrust) |
| `LQR_NOT_SOLVED` | error | no stabilising Riccati solution |
| `OPEN_LOOP_UNSTABLE` | warning | an open-loop pole in the right half-plane |
| `PID_UNSTABLE` | warning | a linear PID closed-loop pole in the right half-plane |
| `PID_UNSTABLE_IN_BURN` | warning | the fixed PID is unstable at some burn frame |
| `PITCH_INERTIA_INCOMPLETE` | warning | the model uses the known part of the inertia |
| `STEP_NOT_SETTLED` | warning | the attitude is not within 2 % of the command at the end of the run |
| `RESPONSE_DIVERGED` | warning | \|α\| passed 30° |
| `PID_LIGHTLY_DAMPED` | info | the PID loop's least-damped mode has ζ < 0.2 |
| `RESPONSE_ABOVE_LINEAR` | info | α (+ δ for fins) passed 10° |
| `ACTUATOR_SATURATES` | info | the actuator sat at a limit during a run |
| `THRUST_DAMPING_NOT_STATED` | info | no C_da |

## 5. Teaching layer

- **Animation.** A side view of the vehicle pitching through a chosen
  response: the body rotates by θ(t), the velocity vector shows α(t), the
  control panels or the nozzle deflect by δ(t), and the restoring and
  control moments are drawn as arrows. A player scrubs and plays the
  response; frames come from Python, QML only eases between them.
- **Charts.** θ(t) for the step (PID, LQR, ideal-actuator PID) and the gust
  (open loop, PID, LQR); δ(t) beside them with the limit lines; a pole map
  (open loop, PID, LQR) in the complex plane; damping ratio over the burn
  for the fixed PID, scheduled PID and LQR.
- **Equations** with this design's numbers (Z_α, M_α, M_δ, D, the
  short-period ω_n and ζ, the LQR gain); **assumptions** with their
  consequences.

## 6. Verification

1. Model terms by hand against AER-2/AER-4 outputs; the 2 × 2 short-period
   characteristic polynomial gives the same ω_n and ζ as the eigenvalues.
2. Component damping ≥ CP-only damping; stated C_da adds to D and raises ζ.
3. LQR equals a Kleinman–Newton iteration (Lyapunov solves by Kronecker
   product) to 1e-6; perturbing any gain by ±10 % does not lower the cost.
4. RK4 open-loop gust equals the exact solution e^{At} x₀ to 1e-9.
5. Both examples' steps settle within 2 % with < 10 % overshoot; tail fins
   (M_δ < 0) and canards (M_δ > 0) both step the right way; PID and LQR
   hold the attitude in a gust better than the open loop.
6. A rate limit appears in the δ slope; an aft CG makes the open loop
   diverge and stop at 30°; a high PID gain is unstable with the lag; the
   scheduled PID equals the fixed PID at the design instant; TVC with no
   thrust is refused. Two mutations (PID sign, damping square) each fail
   three tests.

## 7. Not in AER-5

Yaw and roll; coupled pitch–yaw; gravity turn and trajectory (AER-6);
time-varying q; gain and phase margins and frequency response (built in AER-12);
anti-windup; sensor noise and delay; flexible modes; thrust-damping formula
(no source read); canard–tail vortex interference (AER-4b).
