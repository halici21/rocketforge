# AER-4 — Control surfaces, trim, hinge moments and actuators

**Status: ACCEPTED under delegation (2026-12-14).** The owner delegated the
vehicle decisions on 2026-12-13 ("kararları sen alıp iteratif ilerle").
Each decision below (C1–C9) was taken under that delegation and can be
reopened. Scope: [VEHICLE_AERO_CONTROL_SCOPE.md](VEHICLE_AERO_CONTROL_SCOPE.md)
§4 (AER-4) and §5.

AER-4 answers, for one vehicle at one stated flight condition:

1. How much normal force and pitching moment does a deflected control
   surface (canards or all-moving tail fins) or a gimballed thrust vector
   give? (control power)
2. What deflection holds the vehicle at an angle of attack, and how far can
   it be held? (trim)
3. What torque does the hinge carry, and does the hinge line sit ahead of or
   behind the panel's centre of pressure? (hinge moment)
4. Do the stated actuator torque, rate and bandwidth match those numbers?

## 1. Where it lives

| Part | Location |
| --- | --- |
| Slender-body interference factors | `rocketforge/physics/aerodynamics/interference.py` |
| Fin CP travel with Mach | `rocketforge/physics/aerodynamics/barrowman.py` (`fin_cp_fraction`) |
| Control power, trim, hinge moment, actuator, TVC | `rocketforge/engineering/vehicle/control.py` |
| Example control inputs | `rocketforge/engine/vehicle.py` (`EXAMPLE_CONTROL`) |
| Page, controller | `ui/pages/ControlSurfacePage.qml`, `application/analysis/control_surface_*.py` (singleton `ControlSurface`) |

## 2. Sources, read from the documents

**NACA Report 1307** — W. C. Pitts, J. N. Nielsen, G. E. Kaattari, *Lift and
Center of Pressure of Wing-Body-Tail Combinations at Subsonic, Transonic,
and Supersonic Speeds* (NACA, 1957; NTRS 19930091008). Read from the scanned
report, pp. 569–576:

| Eq. | Quantity | Meaning |
| --- | --- | --- |
| (5), (14) | K_W(B) | lift on the panels in the presence of the body ÷ panels alone, angle of attack, δ = 0 |
| (4), (21) | K_B(W) | lift carried over onto the body ÷ panels alone, angle of attack, δ = 0 |
| (8), (19) | k_W(B) | the same as K_W(B) for panel deflection δ, α = 0 |
| (7), (33) | k_B(W) = K_W(B) − k_W(B) | the same as K_B(W) for panel deflection |

With x = r/s (body radius ÷ semispan from the axis to the panel tip):

    K_W(B) = (2/π) { (1 + x⁴)[½ tan⁻¹(½(1/x − x)) + π/4] − x²[(1/x − x) + 2 tan⁻¹ x] } / (1 − x)²
    K_B(W) = { (1 − x²)² − (2/π){ same brace } } / (1 − x)²

and, with τ = s/r = 1/x and S = sin⁻¹((τ² − 1)/(τ² + 1)),

    k_W(B) = (1/π²) [ (π²/4)(τ + 1)²/τ² + π(τ² + 1)²/(τ²(τ − 1)²) S − 2π(τ + 1)/(τ(τ − 1))
                      + (τ² + 1)²/(τ²(τ − 1)²) S² − 4(τ + 1)/(τ(τ − 1)) S + 8/(τ − 1)² ln((τ² + 1)/(2τ)) ]

The report states the limits K_W(B) → 1, K_B(W) → 0 as x → 0 and K_W(B) = 2
as x → 1. Checks in the tests: those limits; K_W(B) + K_B(W) = (1 + x)², the
slender-body lift of the whole combination; and the report's remark that
k_B(W) and k′_B(W) = k_W(B)·K_B(W)/K_W(B) (Eq. 34) differ by at most 0.01.

**OpenRocket technical documentation** (S. Niskanen, version 13.05),
§3.2, p. 27, read from the PDF:

- Eq. 3.34 — subsonic fin CP at 25 % of the mean aerodynamic chord.
- Eq. 3.35 — for M > 2, X_f/c̄ = (Æβ − 0.67)/(2Æβ − 1), β = √(M² − 1),
  Æ = 2s²/A_fin (the two-panel aspect ratio).
- Eq. 3.36 — between M 0.5 and 2, a fifth-order polynomial p(M) with
  p(0.5) = 0.25, p′(0.5) = 0, p(2) = f(2), p′(2) = f′(2), p″(2) = p‴(2) = 0.
  OpenRocket describes it as "a suitable function" fitted to a figure of its
  reference [18]; the page says so.

## 3. Decisions (delegated)

| # | Decision | Alternative not taken |
| --- | --- | --- |
| C1 | **All-moving panels only.** A control surface is a whole four-fin set whose pitch pair rotates about a stated hinge line, perpendicular to the body axis. Trailing-edge flaps are out of AER-4. | flaps with hinge-moment derivatives (Fleeman, Nielsen; no copy available) |
| C2 | **Four fins, "+" orientation.** The pitch pair is two opposite panels; the other two lie in the pitch plane and give no pitch force when deflected. Three, five or more fins are refused (`CONTROL_FIN_COUNT_NOT_FOUR`): their pitch–yaw mixing is not modelled. | a general mixing matrix |
| C3 | **Control force by Report 1307.** For the pitch pair, C_Nδ = 2 (C_Nα)₁ [k_W(B) + k_B(W)] with (C_Nα)₁ the AER-2 single-fin slope (Eq. 3.40) and x = r/(r + s). The body carry-over acts at the panel CP (stated assumption). The α part keeps AER-2's vehicle C_Nα and CP (Barrowman, with K_T(B)); the page shows K_W(B) + K_B(W) beside K_T(B) so the difference is visible. | replace AER-2's K_T(B) by Report 1307's factors |
| C4 | **Subsonic only (M < 1).** The single-fin slope Eq. 3.40 is subsonic, as in AER-3 (F5). At M ≥ 1 control power, trim and hinge moment are refused (`CONTROL_SUPERSONIC`); the CP travel chart still runs to M 3. | supersonic panel lift (Ackeret, Busemann) in a later phase |
| C5 | **Trim per burn frame.** Pitching moment about the CG, nose-up positive: C_Nα (x_cg − x_cp) α + C_Nδ (x_cg − x_δ) δ = 0, so δ/α = −C_Nα (x_cg − x_cp) / [C_Nδ (x_cg − x_δ)]. The trim α at full deflection, the trim α at which the panel's own angle (α + δ) reaches the linear limit of 10°, and the smaller of the two, with the normal load factor n = q A_ref (C_Nα α + C_Nδ δ)/(m g₀) at that α. | a full trim map over Mach |
| C6 | **Hinge moment per panel.** N_p = q A_ref (C_Nα)₁ [K_W(B) α + k_W(B) δ], acting at the panel CP x_p = x_MAC,LE + (X_f/c̄) c̄. Hinge moment H = N_p (x_p − x_h): positive when the CP is aft of the hinge (the load turns the panel back to zero). It is reported with the CP at M 0 (25 % MAC) and at the stated Mach (Eq. 3.36), at the stated α and δ = ±δ_max; the design value is the largest magnitude. A CP ahead of the hinge is a warning (`HINGE_OVERBALANCED`). The hinge line that balances the two CP positions is shown as a reference line, not as a recommendation. | CP fixed at 25 % (hides the Mach shift that drives hinge sizing) |
| C7 | **Actuator, stated only.** Torque, rate and bandwidth are stated or Unresolved; nothing is defaulted. Shown: torque margin = stated torque ÷ design hinge moment; time to full deflection = δ_max ÷ rate; the airframe weathercock frequency f_n = (1/2π) √(q A_ref C_Nα (x_cp − x_cg) / I_yy) and the ratio bandwidth ÷ f_n. No pass threshold for the ratio: that belongs to the AER-5 controller design. f_n is Unresolved when the pitch inertia is incomplete or the vehicle is unstable. | a rule-of-thumb bandwidth factor (no source read) |
| C8 | **Thrust vector control.** A stated gimbal point x_g and maximum angle δ_T: force T sin δ_T, moment T sin δ_T (x_g − x_cg) per burn frame, zero after burnout. Shown beside the fin control moment at the stated q, over the burn. Only the vehicle's own thrust curve is used; no nozzle, actuator or gimbal mass model. | — |
| C9 | **Canard–tail interference is Unresolved.** Report 1307 treats it with a line-vortex model it calls the most laborious part of the method (p. 576). AER-4 states that a deflected canard sheds vortices that change the tail's lift, and shows the row as Unresolved ("canard–tail vortex interference not modelled; Report 1307 line-vortex method, AER-4b"). | an empirical downwash factor (no source read) |

The flight condition is stated (Mach, altitude, α) and the atmosphere is
ENV-1, as in AER-3. The examples carry illustrative control inputs
(`EXAMPLE_CONTROL`), labelled as illustrative. The large example's control
condition is subsonic (M 0.8 at 7 km), because AER-4 is subsonic (C4).

## 4. Diagnostics

| Code | Severity | When |
| --- | --- | --- |
| `CONTROL_FIN_COUNT_NOT_FOUR` | error | the chosen fin set does not have four fins |
| `CONTROL_INPUT_INVALID` | error | hinge outside the root chord, δ_max not in (0°, 30°], gimbal point or δ_T not stated positive |
| `CONTROL_SUPERSONIC` | error | M ≥ 1 |
| `CONTROL_CP_NOT_KNOWN` | error | M > 0.5 and an aspect ratio Æ = 2s²/A below 1/√3 = 0.577 (Eq. 3.35 outside its range, see below) |
| `HINGE_OVERBALANCED` | warning | the panel CP is ahead of the hinge at either CP position |
| `TRIM_ABOVE_LINEAR` | info | the trim α is set by the 10° linear limit, not by δ_max |
| `CONTROL_SURFACE_AT_CG` | warning | the control force acts within 0.1 caliber of the CG: no useful moment |
| `ACTUATOR_TORQUE_SHORT` | warning | stated torque below the design hinge moment |
| `PITCH_INERTIA_INCOMPLETE` | info | f_n not formed |
| `CANARD_TAIL_INTERFERENCE_UNRESOLVED` | info | the vehicle has a fin set ahead of and behind the CG |

**Range of Eq. 3.35 (corrected 2026-12-26).** The relation is the linear
theory of a rectangular wing, (Æβ − 2/3)/(2Æβ − 1). It holds while the Mach
line from one tip meets the trailing edge before the other tip, Æβ ≥ 1; there
it gives 1/3 of the chord. Below that it falls without limit and has a pole at
Æβ = 1/2. Eq. 3.36 takes its value and slope at M 2, so between M 0.5 and 2 the
condition is Æ ≥ 1/√3. The first version refused only past the pole: a fin of
Æ 0.291 had its CP 60 chords ahead of its leading edge at M 0.6. No source at
hand gives the CP of a lower aspect ratio there, so the page refuses, and a
flight of AER-8 to AER-11 stops at M 0.5 (`FLIGHT_STOPPED`). Both examples have
Æ above 1.5. Known limit: for Æ from 0.577 to about 0.69 the polynomial of
Eq. 3.36 dips below 25 % of the chord between M 0.5 and 2, by 5.5 % at most.

## 5. Teaching layer

- **Animation.** A side view of the vehicle: the control panels rotate to the
  trim deflection of the current burn frame about their hinge line; arrows
  show the control force and the vehicle's restoring force; the TVC nozzle
  gimbals with its thrust arrow. A second view shows one panel in plan, its
  hinge line, and the CP sliding from 25 % MAC to its stated-Mach position,
  with the hinge-moment arrow changing size and sign. Frames come from
  Python; QML eases between them.
- **Charts.** δ/α over the burn; control moment over the burn for the fins
  (at stated q) and for TVC; X_f/c̄ against Mach (Eqs. 3.34–3.36) with the
  hinge line.
- **Equations** with this design's numbers; **assumptions** with their
  consequences.

## 6. Verification

1. Interference factors: the report's limits, K_W(B) + K_B(W) = (1 + x)²,
   |k_B(W) − k′_B(W)| ≤ 0.01, k_W(B) → 1 at both ends.
2. CP travel: 0.25 up to M 0.5; Eq. 3.35 at M ≥ 2; the polynomial meets the
   six constraints; X_f/c̄ → 0.5 as Æβ → ∞.
3. Trim: canard δ/α > 0 and tail δ/α < 0 for a stable vehicle; the moment
   sum at trim is zero; a negative control (moving the hinge or the CG
   changes the checked output).
4. Hinge moment: zero when the hinge is at the CP; sign change across it;
   scales with q.
5. TVC: moment = T sin δ_T (x_g − x_cg) by hand; zero after burnout.
6. Refusals for each error code; the runtime count of computations.

## 7. Not in AER-4

Flaps and tabs; supersonic control power; canard–tail vortex interference
(AER-4b); roll control and induced roll; actuator dynamics in the loop
(AER-5); trajectory-varying q (AER-6); structural design of the panel,
shaft or bearings.
