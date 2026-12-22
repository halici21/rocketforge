# AER-11 — The motor inside the control loop

Status: ACCEPTED under delegation (2026-12-22; the owner chose the step with
"Başlat" when asked whether the motors of AER-10 go into the Pitch Control and
Controlled Flight loops, and the standing /goal "kararları sen alıp iteratif
ilerle" covers the decisions M1–M9). Builds on AER-5 (pitch loop), AER-8
(controlled flight) and AER-10 (DC servo and stepper). Their decisions hold.

## 1. What AER-11 adds

AER-5 and AER-8 move the panel as a first-order lag with a rate and a
deflection limit. AER-10 models the motor behind it, but outside the loop: it
answers one step against a constant hinge load. AER-11 closes the loop around
the motor and answers, for the gains the user already stated:

1. Does the loop still hold when the panel moves as a servo or a stepper moves
   it, and not as the lag?
2. What does a servo's deadband leave in the attitude?
3. Does a stepper lose steps in flight, and what does the autopilot, which is
   told only the step count, make of it?
4. How much current does the servo draw over a flight?

## 2. Sources

AER-11 adds no physical relation. The motors are AER-10's (its section 2 lists
the sources), the pitch model and the gains AER-5's, the flight AER-8's, the
hinge moment AER-4's. Its own are the coupling scheme (M3), the moving target
of the ramp generator (M5) and the servo's linear loop (M7), which is the
AER-5 matrix with AER-10's A5 equation in place of the lag.

## 3. Decisions (delegated)

| # | Decision | Alternative not taken |
| --- | --- | --- |
| M1 | **The stated actuator stays the default; the motor is a choice** on each page (stated actuator / DC servo / stepper). The motor is the one Actuators states; no computed result is needed there. With a motor, the runs with the stated actuator stay, bit for bit, and the motor's runs are added: four responses in Pitch Control, four flights in Controlled Flight. | replacing the lag (the comparison is what teaches) |
| M2 | **Fins only.** The motors turn a panel; a gimbal's load is not modelled, so a thrust vector keeps the stated actuator and the page says why. | a gimbal inertia and load without a source |
| M3 | **Two rates.** One step of the airframe predicts the command and the hinge load at its end as if the panel stood still; the drive moves the panel through it in short steps of its own (servo RK4, stepper velocity Verlet, 40 steps per period of its ringing), and RK4 takes the airframe through it with that motion known. Inside the step the command also gets what the panel's own motion does to it: with `W = ∫(δ − δ_0)`, `A = ∫W` and `μ = M_δ/I`, the pitch rate moves by `μW` and the attitude by `μA`. RK4 reads the panel's angle at mid-step as the value for which Simpson's rule gives the true mean, because a stepper's rotor rings faster than the airframe's step. | one common step (the airframe evaluated about 30 times as often); the prediction without `W` and `A`: it needs a four times shorter step, and at the AER-8 step it invented 84 lost steps in a flight that has none |
| M4 | **The hinge load of the flown instant**: `H(q, M, α, δ)` of AER-4 with the arm of that Mach number. Pitch Control uses the arm at the stated Mach, where the control force of its model acts; AER-10 sizes the motor to the larger of two arms. | AER-10's constant load |
| M5 | **The stepper's ramp chases a moving target**: at each short step it heads for the commanded microstep with speed `min(rate, √(2 a gap))` and changes speed by at most `a dt`; at each whole microstep the count and the field take one step. Under a held command this is AER-10's trapezoid within two microsteps. | replanning a trapezoid at every sample |
| M6 | **The gains stay**: the PID gains, the LQR gain and the LQR gain table are the ones solved with the stated actuator. Nothing is retuned for the motor, and the pages say so. | solving again with the servo (would hide what the motor does) |
| M7 | **The linear loop of the servo** has the states `[θ, α, ω, δ, δ', ∫e]` and the hinge load's `H_α` and `H_δ`; its poles go on the page beside the lag's. The frozen loop of a flight uses it at each instant. A stepper has no such loop: the frozen loop counts its rotor's ringing as a lag `1/ω_n`, which holds for corrections of a few microsteps only; the page says so when control is lost. | a describing function of the ramp |
| M8 | **What the autopilot is told**: the panel's angle with a servo (it has a potentiometer), the step count with a stepper. The LQR's gain on δ therefore acts on the count. Lost steps are counted at the end in whole electrical cycles (AER-10 A9). | a panel sensor beside the stepper |
| M9 | **A response stops at 30° of attitude error too**, not at 30° of α only: a panel held at a wrong angle turns the vehicle round with a small α. A stepper's travel is that of its count, since the samples cannot follow the ringing. | — |

Three-Axis Control (AER-9) keeps the stated actuator.

## 4. Diagnostics

| Code | Severity | When |
| --- | --- | --- |
| `MOTOR_NEEDS_FINS` | error | a motor with a thrust vector |
| `ACTUATOR_INPUT_INVALID` | error | a motor field outside AER-10's range |
| `MOTOR_LOOP_UNSTABLE` | warning | Pitch Control: the linear loop with the servo has a growing mode |
| `MOTOR_STEPS_LOST` | warning | the rotor ends whole cycles away from its count |
| `STEPPER_RAMP_SLOW` | info | control is lost with a stepper: the shortest time its ramp needs for the deflection reached |
| `MOTOR_SATURATES` | info | servo: duty, current limit or stop; stepper: largest step rate or stop; with the share of time |

With a motor, `ACTUATOR_TORQUE_SHORT` compares the hinge moment with the
motor's own torque, and says that the air then moves the panel.

## 5. Teaching layer

- **Pitch Control**: a chooser beside the inputs; the motor's responses in the
  player's list; in both charts the motor's lines heavy and pale under the thin
  lines of the stated actuator; the motor's torque, hinge slopes, deadband or
  microstep, the attitude error that these hide from `K_p`, and the servo's
  least-damped mode among the results; the motor's equation.
- **Controlled Flight**: a chooser; a switch that shows one of the two sets of
  flights everywhere on the page; the table "What the motor changes" (peak
  error, travel, how the flight ended, current or lost steps); the current or
  the load angle of the frame in the close-up, in red with the count when the
  rotor has slipped.

## 6. Results of the examples (computed 2026-12-22)

**Small rocket, DC servo: the example's gains do not hold.** The servo's
bandwidth is 15.7 Hz (AER-10), twice the 8 Hz of the stated actuator, and yet
the loop runs away. A bandwidth is one point of a response: the servo's own
loop is of second order, 11 Hz with ζ 0.41, and near 11 Hz, where this PID
crosses over, it lags by 90° where the stated lag has 54°.

| Least-damped mode | stated actuator | DC servo |
| --- | --- | --- |
| PID | ζ 0.12, 11.3 Hz | ζ −0.128, 12.5 Hz |
| LQR | ζ 0.70 | ζ −0.117, 25.8 Hz |

The responses end in an oscillation that the 3 A current limit bounds. In
flight the fixed PID loses the vehicle at 2.4 s and the scheduled one at
0.97 s; the two LQRs reach 986 m and 991 m instead of 1 586 m, with 1 200° to
1 500° of panel travel. With 0.35 of the PID gains the servo holds: 3.13° of
largest error against 3.02° with the stated actuator, in 14° of travel.

**Small rocket, stepper: the PID flies, the LQR does not.**

| | peak error, stated → stepper | load angle | end |
| --- | --- | --- | --- |
| PID | 1.97° → 1.82° | 58° el. | apogee 1 586 m |
| PID, scheduled | 1.61° → 1.60° | 43° el. | apogee 1 586 m |
| LQR | 0.577° → lost | 80° el. | control lost at 0.83 s |
| LQR, gain table | 0.540° → lost | 88° el. | control lost at 0.96 s |

No step is lost in these flights: the ramp (10 800°/s² at the panel) is too
slow for the LQR's large corrections, although the frozen loop looks well
damped. The 5° step of Pitch Control asks for more, and there the rotor slips
under the PID and the LQR (72 and 48 full steps); the air then turns the
panel, the count does not know, and the attitude runs away.

**Large rocket on its canards.** Both motors fly as the stated actuator does
(largest error within 0.02°), also where that flight itself ends at 28.1 s
because the canards lose their hold. The servo draws 0.17–0.27 A rms and at
most 4.8 A. Its 0.1° deadband stays in the attitude: the step response wanders
about the command instead of settling. The stepper is near its edge: under the
PID it slips just before the flight ends, and in the LQR's gust response the
load angle reaches 160° el. or slips, whichever step length is taken.

**How far to trust a slip.** That a rotor slips, and when, does not change
with the step length except at such an edge. How many cycles it loses does:
after the first slip the motion is chaotic, so the number is an example.

## 7. Verification

1. A held command gives AER-10's responses: servo within 0.01°, stepper within
   two microsteps; the peak current agrees within 0.1 %.
2. The mid-step angle gives the true mean of the panel's motion; the feedback
   of `W` and `A` inside a step equals the same feedback applied from outside
   in 200 parts.
3. A servo stated so that it *is* the lag (`K_d = 0`, `ω_0` the rate limit,
   `K_p = 1/(ω_0 τ)`) gives the AER-5 responses within 3 % and the AER-8
   flights within 0.05°, for the PID, the scheduled PID and the LQR.
4. A small step without a deadband follows `exp(At)` of the servo's linear
   loop within 1 %; a stiff servo has the poles of the lag.
5. The six responses and the five flights without a motor are unchanged, bit
   for bit, with and without the motor's runs beside them.
6. Step lengths: apogee within 0.05 m and largest error within 0.5 % when both
   steps are halved; the LQR's loss of control stays at 0.82 ± 0.03 s with a
   four times shorter step.
7. The load and the command handed to the drive are those of the flown
   instant; the feedback gains equal central differences of the command.
8. The ramp keeps its rate and acceleration and arrives; a stop holds; steps
   are lost in whole cycles; a weakened stepper slips in flight and says so.
9. Controllers: the default changes nothing, a choice makes the result stale,
   a thrust vector and a missing field say why; runtime: both pages in the
   real shell without a Qt warning.
10. Thirty-five deliberate faults, one at a time in a copy of the tree, each
    fail at least one of the engineering and controller tests.

## 8. Not in AER-11

The motor in Three-Axis Control; gains tuned to the motor; sensor noise and
sample time of the autopilot; backlash, stiction and shaft compliance; the
winding's warming and the battery's voltage; a panel sensor that would close a
stepper's loop.
