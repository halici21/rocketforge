# AER-3 — Fin sizing, fin load and the flutter screen

**Status: ACCEPTED (2026-12-14), decisions delegated by the owner (see
[VEHICLE_AERO_CONTROL_SCOPE.md](VEHICLE_AERO_CONTROL_SCOPE.md) §12).**

AER-3 answers three questions about one fin set of a vehicle defined in
AER-1/AER-2, and shows the trade between them:

1. **Sizing.** What fin span gives a stated static margin at the worst
   instant of the burn?
2. **Load.** What normal force and root bending moment does one fin carry at
   a stated flight condition and angle of attack?
3. **Flutter screen.** Where is the stated flight speed relative to the
   bending-torsion flutter boundary of NACA TN 4197?

A larger span raises the margin and lowers the flutter speed. The page shows
both curves against span on one axis, so the designer sees the trade rather
than a single answer.

## 1. Where it lives

| Part | Location |
| --- | --- |
| Flutter relation, panel aspect ratio, fin load | `rocketforge/physics/aerodynamics/flutter.py` |
| Span sizing, flight condition, flutter screen | `rocketforge/engineering/vehicle/fin_design.py` |
| Illustrative flight conditions and fin shear moduli | `rocketforge/engine/vehicle.py` |
| Rows, curves, equations | `rocketforge/application/analysis/fin_design_service.py` |
| QML singleton `FinDesign` | `rocketforge/application/analysis/fin_design_controller.py` |
| Page **Fin Sizing & Flutter** (Vehicle family) | `ui/pages/FinDesignPage.qml` |

The page reads the vehicle the Vehicle Stability page holds (duck-typed
source, as LIQ-5 reads LIQ-4). "Apply span" sends the sized span back to
that page as an ordinary input edit.

## 2. Source of the flutter relation

D. J. Martin, *Summary of Flutter Experiences as a Guide to the Preliminary
Design of Lifting Surfaces on Missiles*, NACA TN 4197, February 1958
(supersedes RM L51J30, 1951). Read from the NTRS scan on 2026-12-14.

| Item | Where |
| --- | --- |
| Theodorsen–Garrick empirical flutter speed for heavy, high-aspect-ratio wings | Appendix Eq. 1 (p. 11) |
| Tapered-panel torsion frequency factor f₁ ≈ 1 + 1.87(1 − λ)^1.6 | Eq. 8 (p. 12) |
| Effective shear modulus G_E = 6JG/(c t³) | Eq. 12 (p. 13) |
| Aspect-ratio correction A/(A + n), n = 2 | Eq. 15–16 (pp. 13–14) |
| 1/(f₁² f₂²) ≈ (λ + 1)/2; ρa² = γp; γ = 1.4; ε = 0.25 | Eq. 17 and text (p. 14) |
| (V_f/a)² = G_E / [39.3 A³/((t/c)³(A + 2)) · (λ + 1)/2 · p/p₀] | **Eq. 18** (p. 14) |
| X = 39.3 A³/((t/c)³(A + 2)) | Eq. 19 (p. 15) |
| Worked example: A = 2, t/c = 0.04 → X ≈ 1.25 × 10⁶ psi | p. 6 |

The constant is 39.3 = (24ε/π) · γ · p₀ with ε = 0.25, γ = 1.4 and
p₀ = 14.7 psi, from Eqs. 16–17. RocketForge evaluates Eq. 16–17 in that
unit-free form, (V_f/a)² = G_E / [(24εγ/π) · p · A³/((t/c)³(A + 2)) ·
(λ + 1)/2], with p the local static pressure in Pa and G_E in Pa. A test
reproduces 39.3 and the report's worked example.

**What the report itself does with Eq. 18.** It plots the denominator against
G_E for flight and tunnel data and draws an empirical safe/unsafe division
(Fig. 3). It says the criterion is "crude" and "should not be considered as
perfectly general". Reading Eq. 18 as a flutter speed is the common amateur
rocketry practice, not the report's own use. The page therefore calls the
result a **flutter-speed index** and the comparison a **screen**, never a
clearance (scope §5).

## 3. Decisions (delegated)

- **F1. Panel aspect ratio** A = s²/A_fin, which equals L/c₀.₅₀ for a
  trapezoid (report symbol list: "panel aspect ratio" of one exposed panel).
- **F2. Thickness ratio.** A flat fin of constant thickness t has its
  smallest t/c at the root. RocketForge uses t/C_r, the conservative choice
  (lower t/c, lower V_f). The report assumes a constant thickness ratio; the
  difference is stated on the page.
- **F3. Shear modulus.** Stated per fin set (`shear_modulus`, Pa). A solid
  fin uses the material's G; a built-up fin needs G_E from Eq. 12. No
  material table is shipped: no default value.
- **F4. Flight condition** is stated: Mach number, geometric altitude and
  angle of attack. The atmosphere is ENV-1 (U.S. Standard Atmosphere 1976).
  AER-6 will replace the stated condition with a trajectory.
- **F5. Fin load** at the stated condition: one fin in the pitch plane at
  angle of attack α carries N₁ = q A_ref K_T(B) (C_Nα)₁ α (Eqs. 3.40, 3.56).
  Its root bending moment is N₁ · y_MAC, with y_MAC the spanwise MAC
  station (Eq. 3.33) and a sign-free magnitude. The subsonic fin relation
  limits this to M < 1; above it the load is reported unavailable.
- **F6. Sizing variable** is the span of one fin set; chords, sweep and
  position stay as stated. The objective is the lowest margin over the burn
  (the AER-2 frames). The margin is **not monotonic** in span when the fins
  carry their own mass: past some span the added fin mass moves the CG aft
  faster than the fins move the CP aft, and the margin falls again
  (measured on the small example: peak 3.56 cal near 0.15 m). RocketForge
  scans 41 spans in [0.2 s₀, 4 s₀] and solves with `brent()` on the first
  crossing: the **smallest span** that reaches the target, so the lightest
  fin. A target above the scanned peak is refused (`TARGET_NOT_BRACKETED`,
  with the peak named), never extrapolated. **Corrected 2026-12-26:** the
  bracket moves by its own ratio of 20, up to three times, down until it
  starts below the target on the rising side and up while the margin still
  rises at its end. Before, 2 cal gave 52.8 mm from a stated 70 mm and was
  refused from a stated 300 mm; now the answer does not depend on s₀.
- **F7. Explicit action.** The sizing solves a root and scans 41 spans, so
  the page computes on **Compute** only, like the Liquid Engine pages.

## 4. Diagnostics

| Code | Severity | Meaning |
| --- | --- | --- |
| `FIN_STIFFNESS_NOT_STATED` | error (flutter only) | no thickness or shear modulus |
| `FLIGHT_CONDITION_INVALID` | error | Mach ≤ 0, altitude outside ENV-1, |α| ≥ 90° |
| `TARGET_NOT_BRACKETED` | error (sizing only) | target margin not reached at any span searched (F6) |
| `TARGET_ALREADY_EXCEEDED` | error (sizing only) | the smallest span searched already gives more than the target |
| `FLUTTER_INDEX_BELOW_FLIGHT_SPEED` | warning | V_f < V at the stated condition |
| `FLUTTER_INDEX_MARGIN_SMALL` | info | V_f/V < 1.5: inside the region where the report's own data scatter |
| `FIN_LOAD_SUPERSONIC` | info | M ≥ 1: the subsonic fin relation gives no load |
| `ANGLE_OF_ATTACK_ABOVE_LINEAR` | warning | α > 10°, beyond Barrowman's linear range |

The 1.5 ratio is a display threshold for an INFO line, not a safety factor:
the page never says "safe".

## 5. Teaching layer

- The fin planform drawn to scale, eased from the current span to the sized
  span when a result arrives (one Behavior, a change of the same object).
- A speed bar: flight speed against the flutter-speed index, animated.
- Charts: margin and V_f against span, with the target and the flight speed
  as guides; V_f against altitude with the stated flight point.
- Equations with this fin's numbers substituted, and the report's
  assumptions: bending-torsion type only; ε = 0.25; γ = 1.4 (air); solid
  section or measured G_E; geometrically similar sections; constant
  thickness ratio; no stall flutter, no pitch-bending flutter.

## 6. Verified

- 24εγ/π · 14.7 = 39.3; the report's worked example X ≈ 1.23 × 10⁶ psi.
- V_f grows with G and t/c and falls with A and with pressure.
- Sized span reproduces the target margin; two crossings give the smaller
  span; the margin peaks with fin mass and rises monotonically without it.
- Fin load scales with q and α; root moment = load × y_MAC.
- Refusals for each code above.

## 7. The page (implemented 2026-12-14)

- **Fin Sizing & Flutter** is the second page of the Vehicle family
  (`findesign`). The singleton `FinDesign`
  (`application/analysis/fin_design_controller.py`) reads the vehicle that
  `VehicleStability` holds through a duck-typed source (`vehicle()`,
  `analysis()`, `mach()`, `example()`, `setParameter()`); it imports no other
  controller.
- **Computes only on Compute (F7).** A vehicle or input change re-announces
  state only. A result whose question (vehicle fingerprint, fin set, flight
  condition, target, stability Mach) has moved shows "Stale — compute again".
- **Flight condition.** Loading an example fills its illustrative condition
  (`EXAMPLE_FLIGHT_CONDITIONS`), labelled as standing in for a trajectory.
  The angle of attack is entered in degrees on the page and converted to
  radians in the controller.
- **Apply sized span** sends the sized span to the vehicle as an ordinary
  edit of `fin:<i>:span`. The vehicle re-analyses, and this result becomes
  stale; the runtime test checks that the lowest margin then equals the
  target (2.0 cal to 1e-4).
- **Motion.** The planform is a `Shape`: the stated span dashed, the sized
  span filled, its span easing from stated to sized when a result arrives.
  Chords and sweep distance stay as stated (F6). The speed bars ease to the
  flight speed and the flutter-speed index. No Canvas, no timer.
- **Runtime test** (`tests/application/test_vehicle_stability_runtime.py`):
  browsing and editing compute nothing; one Compute computes once; Apply
  marks the result stale; no Qt warnings.
