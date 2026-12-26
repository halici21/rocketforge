# AER-10 — Fin actuators: a DC servo and a hybrid stepper motor

Status: ACCEPTED under delegation (2026-12-18; the owner chose the step with
"Evet, AER-10'u başlat" after asking what of "servo, step motor" was done,
and the standing /goal "kararları sen alıp iteratif ilerle" covers the
decisions A1–A12). Builds on AER-4 (hinge moment) and AER-5 (actuator lag).
Their decisions hold.

## 1. What AER-10 adds

AER-4 states an actuator as three numbers — torque, rate and bandwidth — and
AER-5 flies it as a first-order lag with limits. Neither says where those
numbers come from. AER-10 puts a motor behind them and answers, for one
all-moving panel at the AER-4 flight condition:

1. Does a stated DC servo or stepper motor hold the panel against its hinge
   load, and how far short of the command does the load leave it?
2. How fast does each motor take a commanded step, and what limits it — the
   duty saturating, the current limit, or the stepper losing steps?
3. Which torque, rate and bandwidth does each motor amount to, so that
   Control Surfaces and Pitch Control can be fed with them?

## 2. Sources read

Every relation below was read in an open source (a research pass on
2026-12-18 fetched each one). "Derived" marks one algebra step from what the
source prints.

| Relation | Source, place |
| --- | --- |
| DC motor: `V = R i + L di/dt + k_e ω`, `T = k_t i` | UPenn MEAM 510, L03.1 *DC Brushed Motors* (2011), slides 2 and 4 |
| `k_t = k_e` in SI | UPenn L03.1 slide 2 (`K_t[mNm/A] = 9.55 K_e[V/krpm]`); maxon *Key information* (May 2009) p. 36 (`k_n k_M = 30000/π`) — unit conversion derived |
| Linear torque–speed line, stall torque and no-load speed | maxon p. 36–37; UPenn slide 6 — `T_s = k_t V/R`, `ω_0 = V/k_e` derived (set ω = 0, T = 0) |
| Mechanical time constant `J R / k²` | maxon p. 39 |
| Gears: output speed `ω_M / N`, motor torque `T_L / (N η)`, reflected inertia `J_L / N²` | Purdue ME588 Unit 9 *DC Motor Gearing* (2015) slides 6, 10, 11; maxon p. 43 — the output-side form `N² J_M + J_L` derived |
| RC servo = DC motor, gears, potentiometer, proportional control; sheets give stall torque and s/60° | Seattle Robotics Society, *What's a servo*; Hitec HS-422 specification v2.2 |
| Stepper torque–angle `T = −T_H sin(N_r θ)` | D. W. Jones, *Control of Stepping Motors* (Univ. of Iowa) §2; Microchip AN907 (Condit and Jones, 2004) Eq. 1; MathWorks Simscape *Stepper Motor* block |
| `N_r` rotor teeth, step angle `π/(2 N_r)` (1.8° ↔ 50 teeth) | MathWorks block; Oriental Motor *Technical Reference* F-29 |
| A rotor pushed past half a tooth pitch drops to the next stable point | Oriental Motor F-33; Industrial Circuits *Stepper Motor Basics* (1998) p. 4 |
| Ringing about a step `ω_n = √(N_r T_H / J)` | Jones §2 (resonance, `k = (π/2) h/S`) — `S = π/(2N_r)` substituted; smd.ee *Stepper motor resonance* gives the same with `N = 4 N_r` |
| Phase equation with back-EMF `e = −k_m ω sin(N_r θ)`; inductance and back-EMF cut the torque at speed | MathWorks block; Jones §2; AN907 pp. 13–14 |
| Microstepping: sine/cosine phase currents; torque per microstep `T_H sin(π/2μ)` | Jones §5; AN907 Eqs. 3–4; TI SLOA293A §2.2.3 Table 2-1; *Machine Design*, "Microstepping myths" (2003) |

Not found in a source and therefore RocketForge's own: the closed form of
the phasor current (A8, solved from the phase equation), the bandwidth root
(A5, solved from the transfer function), the use of the final angle as the
reference of rise and settling (A11), and the stepper's equivalent bandwidth
`0.35 / t_r` (A10), which is the rise-time relation of a first-order lag.
The MathWorks block models a permanent-magnet stepper; a hybrid motor obeys
the same phase equation with `N_r` teeth (Jones §2, Oriental Motor), which is
how it is used here.

## 3. Decisions (delegated)

| # | Decision | Alternative not taken |
| --- | --- | --- |
| A1 | **The hinge load is a line in δ.** `H = H_0 + H_δ δ`, with `H_0 = q A (C_Nα)_1 K_W(B) α · arm` and `H_δ = q A (C_Nα)_1 k_W(B) · arm` from AER-4 C6. The arm is the one (M 0 CP or stated-Mach CP) whose AER-4 hinge moment is the larger. At ±δ_max the line meets AER-4's own cases. A negative `H_δ` (overbalanced hinge) is a warning. | the CP moving with δ (not modelled in AER-4 either) |
| A2 | **Panel inertia** `J_p = t ρ ∫(x − x_h)² dA` over one flat panel, Simpson's rule (200 intervals), plate thickness term dropped. Shaft and bearings are not counted. | a stated panel inertia |
| A3 | **One actuator per panel**, its output shaft on the hinge line. A linkage ratio is folded into the stated torque and speed. | a pushrod/bell-crank model |
| A4 | **DC servo at its output shaft**: supply V, stall torque `T_s`, no-load speed `ω_0` (entered as the sheet's s/60°), efficiency η, rotor and gears referred to the output, `K_p`, `K_d`, deadband and an optional current limit. `T = T_s (u − ω/ω_0)`, `i = I_s (u − ω/ω_0)`, `I_s = T_s ω_0/(η V)`. η sets only the current: the stated torque–speed line is already at the output. Winding inductance neglected. | motor and gearbox stated apart (k_t, R, N): the same line with three more fields |
| A5 | **Position loop** `u = K_p e − K_d δ'`, clipped to ±1; zero inside the deadband (the motor then brakes on its back-EMF). Small signal: `J δ'' + T_s (K_d + 1/ω_0) δ' + (T_s K_p + H_δ) δ = T_s K_p δ_c − H_0`. Natural frequency, damping ratio, the −3 dB bandwidth from `J² x² + (c² − 2kJ) x − k² = 0` (x = ω²), and the steady offset `(H_0 + H_δ δ_c)/(T_s K_p + H_δ)`. A loop with `T_s K_p + H_δ ≤ 0` is a warning; the panel then runs to its stop. | PID with integral (an RC servo has none) |
| A6 | **Servo response**: fixed-step RK4 of the non-linear loop with saturation, current limit, deadband and mechanical stops at ±δ_max; step from 0 to the stated δ_c. | — |
| A7 | **Hybrid stepper, two-phase**: full steps per turn (a multiple of 4; `N_r` = steps/4), microsteps μ, holding torque `T_H` at the drive current, phase R and L, supply V, rotor inertia, gear ratio N and efficiency, viscous damping, step rate and step acceleration (full steps/s, /s²). Holding torque at the panel `η N T_H`. | five-phase motors |
| A8 | **Torque at speed**: `T_a(ω) = k_m I(ω)`, `k_m = T_H/I_d`, with I the positive root of `V² = (I R + k_m ω)² + (I N_r ω L)²` capped at `I_d` — the chopper drive forces the current up to its supply against `R + jω_e L` and the back-EMF, quasi-steady. Inside the motion the torque is `T_a(|ω|) sin(N_r (θ_c − θ))`. | the two phase currents integrated (stiff, ~100× slower) |
| A9 | **Open-loop command**: a trapezoidal microstep profile to `round(δ_c N / microstep)` at the stated rate and acceleration; the command is the floor of the profile in microsteps. No feedback: a load angle beyond half an electrical cycle drops the rotor a whole cycle (four full steps), which stays lost. At rest the lag solves `T_0 sin(N_r e) = T_load(θ_c − e)` on the stable half of the curve; no solution means the rotor slips. | a closed-loop stepper |
| A10 | **Equivalent actuator** handed back to Control Surfaces on request: servo — torque = stall torque or the current limit's torque, rate = `ω_0 (1 − |H|_max/T_s)`, bandwidth = the −3 dB frequency; stepper — torque = `η N T_H`, rate = the smaller of the stated step rate and the speed where the pull-out torque meets `|H|_max`, bandwidth = `0.35 / t_r` of the simulated step. Handing over makes Control Surfaces stale; AER-10 reads only the hinge load, so its own result stays fresh. | feeding the motor model into AER-5 directly (a later phase) |
| A11 | **Response figures** about the final angle: 10–90 % rise, overshoot, last exit from a band of 2 % of the step; the final error (command − final angle) is reported apart, because the hinge load leaves an offset. The response lasts long enough for both motors (servo: 3 slews plus 8 envelope time constants; stepper: 1.2 × profile plus ringing), 0.1 s to 3 s. | settling about the command (never settles under load) |
| A12 | **Examples are illustrative**, of the order a hobby servo, a NEMA 14/23 stepper and an electromechanical servo state; they name no product. | — |

## 4. Diagnostics

| Code | Severity | When |
| --- | --- | --- |
| `ACTUATOR_NONE_STATED` | error | neither motor is stated |
| `ACTUATOR_INPUT_INVALID` | error | a field outside its range (named in the message) |
| `HINGE_OVERBALANCED` | warning | `H_δ < 0` |
| `SERVO_TORQUE_SHORT` | warning | largest servo torque below `|H|_max` |
| `SERVO_LOOP_UNSTABLE` | warning | `T_s K_p + H_δ ≤ 0` |
| `SERVO_CURRENT_LIMITED` | info | the current reached its limit during the step |
| `STEPPER_HOLD_SHORT` | warning | `η N T_H < |H|_max` |
| `STEPPER_STEPS_LOST` | warning | the rotor ended whole electrical cycles (four full steps each) behind the command; a load angle inside the stable half cycle is lag, not loss (corrected 2026-12-26) |
| `STEPPER_VOLTAGE_LOW` | warning | `V < R I_d` |
| `STEPPER_RATE_ABOVE_PULLOUT` | info | the stated step rate is above the speed where pull-out meets `|H|_max` |

## 5. Teaching layer

- **Animation.** Both panels edge-on, turning about their hinge pins to the
  stored angle of the frame shown, each with its command dashed; the stepper's
  rotor turns with its 50 teeth at N times the panel; a load-angle bar shows
  how far the rotor trails its command (green: the stable half of the
  torque-angle curve; past 180° el. a step is lost). 121 stored frames;
  QML only draws them, "slowed for the eye".
- **Charts.** Panel angle against time for both motors and the stepper's
  microstep command; torque against panel speed: the servo line at full
  duty, the stepper pull-out curve and the design hinge moment.
- **Table.** The three numbers Control Surfaces and Pitch Control read:
  as stated there, as the servo gives them, as the stepper gives them, with
  a button for each motor to state them there.
- **Equations** with this design's numbers; **assumptions** with their
  consequences.

## 6. Results of the examples (measured 2026-12-18)

Small rocket, 10° step, hinge load at M 0.6, 300 m, α 4°: `|H|_max` 0.452 N·m,
`H_δ` 1.28 N·m/rad, `J_p` 4.7·10⁻⁵ kg·m².

| | DC servo (6 V, 1.2 N·m, 0.12 s/60°) | Stepper (0.12 N·m, 5:1, 1/8 step) |
| --- | --- | --- |
| Torque at the panel | 1.2 N·m | 0.48 N·m |
| Rate at `|H|_max` | 312°/s | 316°/s (stated step rate 540°/s) |
| Small-signal bandwidth / equivalent | 15.7 Hz, ζ 0.41 | 10.5 Hz (0.35 / t_r) |
| Rise 10–90 % | 25.8 ms | 33.2 ms |
| Overshoot | 20.9 % | 0.4 % |
| Final error | 1.47° (the air spring against `K_p`) | 0.18° (load angle at rest) |
| Steps lost | — | 0 |

The servo, whose position loop is proportional, ends 1.47° short because the
air spring needs a steady error to be held; the stepper, stiff per step, ends
within one microstep plus its load angle. Raising the step rate to 20 000
full steps/s loses steps in whole electrical cycles (a test pins it).

Large rocket canards, 10° step, M 0.8 at 7 km: `|H|_max` 9.80 N·m. The servo
(28 V, 45 N·m, 120°/s) settles in 96 ms with 0.18° offset; the stepper
(1.9 N·m, 10:1) holds 14.2 N·m at the panel and settles in 66 ms. The servo's
small-signal bandwidth is 16.9 Hz but its 10° step rises in 71 ms: the duty
saturates, so a large step runs at the motor's speed, not at the loop's.

## 7. Verification

1. Panel inertia: a rectangular plate gives `m c²/12` about its mid-chord and
   `m c²/3` about its leading edge; moving the hinge fits the parallel-axis
   parabola.
2. Hinge line meets the AER-4 moments at ±δ_max.
3. Servo line: stall torque and current at u = 1, zero at ω_0, torque per
   ampere `η V/ω_0`, current-limit clip.
4. Bandwidth: |G| = 1/√2 at the root, above and below on either side.
5. Small step: overshoot equals `exp(−πζ/√(1 − ζ²))` within 3 %; the final
   error equals the small-signal offset.
6. Stepper current closes the phase-voltage balance and falls with speed;
   the low-supply case reaches `V/R` only.
7. Trapezoid reaches its target, peaks at the rate, and has the triangle
   form for a short move.
8. Stepper at rest lags by the solved load angle within 10⁻⁴; ringing
   frequency formula; steps lost come in multiples of 4.
9. A deadband wider than the small-signal offset leaves the panel at the
   band's edge; settling is the last exit from 2 % of the step about the
   final angle; the stepper's rest lag carries the load through `η N`.
   Equivalent actuators match their definitions; refusals name the field.
10. Controller: upstream order, staleness, hand-back keeps this result
    fresh, player computes nothing; runtime: the real shell, no Qt warning.
11. Twenty-seven deliberate faults, one at a time in a copy of the tree, each
    fail at least one of the engineering and controller tests.

## 8. Not in AER-10

Brushless motors and their commutation; winding inductance in the servo;
stiction, backlash and shaft compliance; stepper detent torque and
mid-band resonance; heating and continuous duty; feeding the motor model
into the AER-5/AER-8 loops instead of the equivalent lag; one actuator
driving a panel pair through a linkage.
