# AER-1 and AER-2 — Vehicle, mass properties and static stability

**Status: ACCEPTED (2026-12-13), decisions delegated by the owner (see
[VEHICLE_AERO_CONTROL_SCOPE.md](VEHICLE_AERO_CONTROL_SCOPE.md) §12).**

AER-1 defines a rocket as an axisymmetric body with fin sets, a list of
stated masses and a stated motor, and gives its mass, centre of gravity
(CG) and pitch inertia over the burn. AER-2 gives the normal-force slope
and centre of pressure (CP) of every component and of the vehicle, and the
static margin over the burn. Both ship as one page, **Vehicle Stability**,
the first member of the Vehicle family, with its teaching layer.

## 1. Where it lives

| Part | Location | Layer |
| --- | --- | --- |
| Nose profiles, body-component and fin relations | `rocketforge/physics/aerodynamics/` | physics |
| Vehicle geometry, layout, mass properties, stability | `rocketforge/engineering/vehicle/` | engineering |
| Definition JSON record, illustrative example vehicles | `rocketforge/engine/vehicle.py` | engine |
| Evaluation, rows, equations, animation frames | `rocketforge/application/analysis/vehicle_stability_service.py` | application |
| QML singleton `VehicleStability` | `rocketforge/application/analysis/vehicle_stability_controller.py` | application |
| Page | `ui/pages/VehicleStabilityPage.qml` | ui |

## 2. Source

S. Niskanen, *OpenRocket technical documentation*, for OpenRocket 13.05,
2013-05-10, chapter 3 ("Aerodynamic properties of model rockets"), which
restates Barrowman's method (J. S. Barrowman, 1967 thesis) with equation
numbers. Read from the document on 2026-12-13:

| Relation | Equation | Page |
| --- | --- | --- |
| Assumptions: α ≈ 0, steady irrotational flow, rigid body, sharp nose tip, flat-plate fins, axisymmetric body | §3.2 list | 21 |
| Body component: C_Nα = (2/A_ref)[A(l) − A(0)] (with sin α/α → 1) | 3.19 | 22 |
| Body component CP: X_B = [l A(l) − V] / [A(l) − A(0)] | 3.28 | 24 |
| Vehicle CP: X = Σ X_i (C_Nα)_i / Σ (C_Nα)_i | 3.29 | 25 |
| Trapezoidal fin CP: X_f = (X_t/3)(C_r + 2C_t)/(C_r + C_t) + (1/6)(C_r² + C_t² + C_r C_t)/(C_r + C_t) | 3.34 | 27 |
| CP stays at 25 % MAC subsonic; "starts moving rearward above approximately Mach 0.5" | text | 27 |
| One fin: (C_Nα)_1 = 2π (s²/A_ref) / [1 + √(1 + (β s²/(A_fin cos Γ_c))²)], β = √(1 − M²) | 3.40 | 29 |
| N equally spaced fins, N ≥ 3: Σ sin²Λ_k = N/2 | 3.53 | 32 |
| Fin–fin interference factor: 1.000 (N ≤ 4), 0.948 (5), 0.913 (6), 0.854 (7), 0.810 (8) | 3.54 | 34 |
| Fin–body interference: K_T(B) = 1 + r_t/(s + r_t) | 3.56 | 34 |

At M = 0 the fin relation reduces to the classic Barrowman form
4N(s/d)²/[1 + √(1 + (2 l_m/(C_r + C_t))²)]; a test checks the identity.

OpenRocket is also an independent code. Its relations are used here as a
published method; its program output is never used as a check.

## 3. AER-1 — the vehicle

**Body.** A nose cone followed by body sections in order, from the nose tip
(x = 0) aft. Each section is a tube (length, diameter) or a conical
transition (length, fore and aft diameter). A section's fore diameter must
equal the previous aft diameter; a step is refused (`BODY_DISCONTINUOUS`).

**Nose shapes.** Cone, tangent ogive, power series (0 < n ≤ 1), parabolic
series (0 ≤ K′ ≤ 1) and Haack series (C = 0 von Kármán, C = 1/3 LV). The
profile r(x) is the standard closed form of each; the volume is integrated
numerically (composite Simpson, 2 000 intervals) and checked against the
closed form for the cone. The tip is sharp (Barrowman assumption 4).

**Reference.** d_ref is the nose base diameter, A_ref = π d_ref²/4.

**Fin sets.** Trapezoidal: count N, root chord C_r, tip chord C_t, span s
(root to tip), leading-edge sweep distance X_t, root leading-edge position.
A fin set ahead of the CG is a canard set; nothing else distinguishes it.
N from 3 to 8 is accepted; other counts are refused (`FIN_COUNT_OUTSIDE_MODEL`).
Fin roots must lie on one constant-radius body section.

**Masses.** A list of stated mass items (label, mass, CG position, and
optionally the item's own pitch inertia about its CG). A fin set with a
stated thickness and material density adds its own mass, N·A_fin·t·ρ, at
the planform centroid
x̄ = [X_t(C_r + 2C_t) + C_r² + C_r C_t + C_t²]/[3(C_r + C_t)] from the root
leading edge, so the fins' mass moves when they are resized. Without both
values the fin set adds no mass, and the page says so.

**Motor.** A stated thrust curve (t, F) starting at t = 0, a propellant
mass m_p and its CG x_p. The motor case is a mass item.
- Total impulse I_tot is the trapezoidal integral of the curve.
- Propellant remaining: m_p(t) = m_p [1 − I(t)/I_tot]. Its CG stays at x_p
  (a stated assumption: no grain or tank-slosh motion).
- Peak thrust-to-weight is the curve's maximum thrust over the liftoff
  weight, with g0 = 9.80665 m/s².

**Mass properties at time t.**
m = Σ m_i, x_CG = Σ m_i x_i / m,
I_pitch = Σ [I_i + m_i (x_i − x_CG)²].
The pitch inertia is reported only when every item states I_i; otherwise
the point-mass part is reported as the **minimum known** inertia with the
list of items that lack one (the LIQ-6 ledger rule).

## 4. AER-2 — static stability

Per component: C_Nα and X (from the nose tip). Body components use 3.19
and 3.28; a tube contributes zero. Fin sets use 3.40 × N/2 × the 3.54
factor × K_T(B), with r_t the body radius at the fin root, A_fin =
s(C_r + C_t)/2 and cos Γ_c = s/l_m from the mid-chord line l_m. The
vehicle CP is 3.29.

**Static margin** = (X_CP − X_CG)/d_ref, in calibers, at liftoff, at
burnout and over the burn. Positive means the CP is aft of the CG (the
vehicle is statically stable); negative means unstable. No "good" margin
is encoded: rules of thumb are not part of the model.

**Mach.** Two modes, chosen by the user: the incompressible limit (M = 0,
Barrowman's original form), or a stated evaluation Mach number in [0, 1)
applied to the fins through β (3.40). Body components do not change with
Mach (as in the source). At or above M = 0.5 the page warns that the fin
CP is known to move aft and the model keeps it at 25 % MAC.

**Neglected, and said so on the page.** Body lift at angle of attack
(3.26), launch lugs and protrusions, fin cant and roll, roll-angle effects,
supersonic flow, and aeroelastic deformation.

## 5. Teaching layer

- **Equations.** Every relation in §2, with its equation number, and the
  current numbers substituted for the dominant fin set and the nose.
- **Assumptions and validity.** The six Barrowman assumptions; the checks
  "fin count in model", "Mach below 0.5", "Mach below 1" shown pass/warn.
- **Contribution table.** Each component's C_Nα, X and share of the total,
  so it is visible that the fins set the CP.
- **Animation.** A to-scale side view drawn from backend outline points:
  body, fins and canards, a CP marker and a CG marker. Markers glide to new
  positions when an input changes. A burn player steps through backend
  frames, moving the CG and redrawing the margin. A margin-vs-time chart
  shows the same frames.
- **Two illustrative vehicles**, small (54 mm hobby rocket) and large
  (0.4 m sounding rocket with canards), in project numbers, labelled
  illustrative. The large one flies far beyond M = 0.5, which the page shows
  as a validity warning: this is the lesson, not a defect.

## 6. Execution

Opening the page computes nothing. A result is computed by a user action:
choosing an example, editing an input, or Evaluate. The relations are
closed-form algebra with no provider, so each action computes at once; a
runtime test counts that browsing (open, theme, resize) calls no relation.

## 7. Verified

- Profiles: cone volume closed form; ogive and Haack end radii; monotonic
  profiles.
- Body components: cone nose CP at 2/3 L and C_Nα = 2; conical transition
  CP closed form L(2r₁ + r₀)/(3(r₁ + r₀)); a tube contributes zero.
- Fins: the M = 0 identity with the classic Barrowman form; X_f against
  the MAC quarter-chord built from 3.30–3.32 by quadrature; interference
  factors; scaling (C_Nα ∝ N for N ≤ 4).
- Mass: hand-computed CG and inertia; propellant depletion by impulse;
  the minimum-known inertia rule.
- Negative controls: larger fins move the CP aft; nose ballast moves the
  CG forward; a canard set moves the CP forward.

## 8. Not in AER-1/AER-2

Drag, trajectory, dynamic stability and damping, control surfaces and
hinge moments, fin flutter, supersonic or transonic aerodynamics, body
lift, roll, multi-stage vehicles, and tanks with moving propellant.

## 9. Implementation notes

- Navigation key `vehiclestability`, in the new **Vehicle** family (rail
  label VEH, icon `rocket`). Later AER pages join the same family.
- Repeated rows (inputs, results, component shares, equations, validity,
  advisories, assumptions, component CP ticks) are published through
  `RowListModel`. The burn player reads one stored frame at a time through
  scalar properties (`frameXcg`, `frameMargin`, `frameThrustShare`), so
  playback converts no list and evaluates nothing.
- The vehicle is a Canvas repainted only on a new result, theme or size.
  The CP and CG markers, the margin bracket, the component CP diamonds and
  the exhaust are scene-graph items. An edit eases each marker from the old
  backend position to the new one; playback steps a frame index.
- The examples' item inertias use the slender-rod estimate m L²/12 and are
  labelled illustrative. The fins' own mass carries no own inertia, so the
  page reports the pitch inertia as a minimum and names the fin sets.
