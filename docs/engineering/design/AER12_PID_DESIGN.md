# AER-12 — PID design

Status: ACCEPTED under delegation (2026-12-22; "pid tasarımı" is on the owner's
list of the vehicle line, the owner said "devam" after AER-11, and the standing
/goal "kararları sen alıp iteratif ilerle" covers the decisions D1–D10). Builds
on AER-5 (pitch loop and PID) and AER-11 (servo in the loop). Their decisions
hold, except that Pitch Control now computes in turns (section 6).

## 1. What AER-12 adds

AER-5 takes three gains that the user types. AER-11 showed that the gains of
the small example are unstable behind a real servo. Nothing in the application
said which gains would hold, or how much room they leave. AER-12 answers, for
the vehicle, the burn instant and the actuator Pitch Control states:

1. For which K_p and K_d is the loop stable, and how close to the edge is a
   given pair?
2. What are the largest gains that keep a stated distance from instability?
3. What do two classical answers, the Ziegler–Nichols rule and the LQR, give
   on the same loop?

## 2. Sources

- K. J. Åström and R. M. Murray, *Feedback Systems*, v2.10b (authors' open
  copy): gain and phase margin (eq. 9.5, 9.6), stability margin as the shortest
  distance from the Nyquist curve to −1 and the reasonable range 0.5–0.8
  (§9.3), delay margin (§9.3), M_s = 1/s_m (§11.3), M_s = 2 guarantees 30° of
  phase margin (exercise 12.5), the Ziegler–Nichols frequency-response rule and
  its lack of robustness (§10.3, Table 10.1b).
- K. J. Åström and T. Hägglund, *Advanced PID Control*, §6.8: the largest
  integral gain under a limit on M_s; M_s of 1.4–2.0 in use.

The LQR's property |1 + L| ≥ 1 is Kalman's inequality; it is used as a test.
Table 10.1b is given there for the ideal PID; this page applies it unchanged.

## 3. Decisions (delegated)

| # | Decision | Alternative not taken |
| --- | --- | --- |
| D1 | **The loop is cut at the controller's output**: `L(s) = (K_p + K_i/s + K_d s) G(s)`, with `G` from the nose-up command to the attitude and the actuator in it. The derivative on the measured rate (AER-5) gives the same `L`. | cutting at the sensor (the same loop here: one command) |
| D2 | **The actuator is the one Pitch Control has chosen.** The stated first-order lag, or the DC servo's own linear loop with its hinge load (AER-11 M7). A stepper has no linear loop: the design uses the stated actuator and says so. | a describing function for the ramp |
| D3 | **M_s decides.** The airframe rings, so \|L\| passes 1 up to three times and a design by one crossover and one phase margin fails (it asks for negative gains below the airframe's own frequency). Gain, phase and delay margin are reported over *all* crossings; an unstable loop states none. | phase margin at a chosen crossover |
| D4 | **The integral time `T_i = K_p/K_i` is stated**, 2 s in both examples (the ratio of their gains). With `T_i` free the rule of the source picks almost pure integral action on an airframe that rings: K_p 0.066, K_i 4.3 for the small rocket. | a search over `T_i` (built, measured and removed) |
| D5 | **The rule**: the largest `K_i`, which for a stated `T_i` is the largest `K_p`, with `M_s ≤ limit`, `K_p θ_step ≤ δ_max` and `T_d = K_d/K_p ≤ T_i/4` (a PID with two real zeros). At that `K_p`, the `K_d` with the lowest `M_s`. The limit starts at 2.0 and is the user's. | a cost on the response |
| D6 | **The search does not know the map.** It covers all `K_p` up to its limit and all `T_d`, in ratio, then refines. What the map shows, or which gains are stated, cannot change the design. | picking from the map's cells (tried: the stated gains then moved the design from K_p 0.42 to 0.54) |
| D7 | **The map** holds the signed distance to −1 (minus where a pole is in the right half-plane), so the edge of the stable region is its zero line. The distance is taken to the chords between samples. With a servo the edge behind the stated actuator is drawn too, on the same axes. | M_s itself, infinite at the edge |
| D8 | **Linear response, exact in time** (`e^{At}`): no rate, deflection or current limit. The panel rate it asks for is reported beside the actuator's. Pitch Control and Controlled Flight show what the limits do. | a second simulation with limits |
| D9 | **One design per click.** The page computes on Design. A pick on the map or a stop of the walk evaluates one set of gains on the stored plant. "Use on Pitch Control" states the gains there, with three digits, and computes nothing there. | a map that follows every input |
| D10 | **Ziegler–Nichols and the LQR stay unchanged beside the design**: the rule from the critical gain and period, the LQR gain solved with the stated actuator (AER-11 M6) on whichever actuator is chosen. | tuning them too |

## 4. Diagnostics

| Code | Severity | When |
| --- | --- | --- |
| `DESIGN_INPUT_INVALID`, `ACTUATOR_NOT_STATED`, `NO_CONTROL_MOMENT`, `MOTOR_NEEDS_FINS` | error | an input the design cannot use |
| `NO_GAINS_KEEP_LIMIT` | warning | no gains keep M_s at the limit |
| `STATED_GAINS_UNSTABLE` | warning | the gains of Pitch Control are unstable on this plant |
| `LQR_UNSTABLE_BEHIND_SERVO` | warning | the LQR gain does not hold behind the servo |
| `STATED_GAINS_PAST_LIMIT` | info | they hold, with a larger M_s than allowed |
| `DESIGN_HELD_BY_DEFLECTION` | info | the deflection limit holds K_p, not M_s |
| `DESIGN_RATE_DEMAND` | info | the linear step asks for more panel rate than there is |
| `INTEGRAL_TAIL` | info | the attitude settles after the chart ends |
| `SEVERAL_CROSSOVERS` | info | \|L\| passes 1 more than once |
| `STEPPER_HAS_NO_LINEAR_LOOP` | info | a stepper is chosen |

## 5. Teaching layer

**PID Design**, after Pitch Control: the gain map (stable, within the limit,
M_s ≤ 1.25) with the stated and the designed point; the Nyquist curve with the
circle of radius 1/M_s about −1 and the shortest distance drawn in; the step
response over that of the stated gains; a table of the loops side by side. A
click on the map tries a point. "Raise K_p step by step" walks along the best
K_d: the Nyquist curve grows towards −1 while the response quickens, rings and
runs away. The equations carry the numbers of the design.

## 6. Pitch Control computes in turns

With a motor, Compute took 2.0–2.8 s for the large rocket and the window did
not answer meanwhile. (The AER-11 report said about 5 s; that was measured with
a script that used shorter motor steps.) The button now runs the same
computation in turns of the event loop and says "Computing…". The results are
the same, value for value.

## 7. Results of the examples (computed 2026-12-22, T_i = 2 s, M_s ≤ 2)

| | K_p | K_i [1/s] | K_d [s] | M_s | gain margin | phase margin | overshoot | settles |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **Small, stated actuator** — example gains | 1 | 0.5 | 0.03 | 2.95 | none | 21° | 7 % | 5.4 s |
| design | 0.542 | 0.271 | 0.0328 | 2.00 | none | 33° | 11 % | 6.8 s |
| Ziegler–Nichols | 0.225 | 3.39 | 0.0037 | 2.06 | 6.8 | 57° | 20 % | 1.6 s |
| **Small, DC servo** — example gains | 1 | 0.5 | 0.03 | unstable | | | | |
| design | 0.230 | 0.115 | 0.0045 | 2.00 | 2.5 | 53° | 18 % | 8.7 s |
| Ziegler–Nichols | 0.218 | 3.24 | 0.0037 | 2.08 | 2.6 | 58° | 17 % | 1.6 s |
| **Large, thrust vector** — example gains | 2 | 1 | 0.5 | 1.15 | none | 62° | 4 % | 11.8 s |
| design (deflection limit) | 3 | 1.5 | 0.604 | 1.18 | none | 59° | 3 % | 8.9 s |
| Ziegler–Nichols | 0.636 | 1.15 | 0.088 | 2.81 | none | 21° | 25 % | 10.1 s |
| **Large, canards, DC servo** — example gains | 2 | 1 | 0.5 | 1.28 | 385 | 55° | 22 % | 23 s |
| design (deflection limit) | 10 | 5 | 3.22 | 1.08 | 60 | 65° | 8 % | 13.6 s |

"None": the phase only tends to −180°, so in this model no gain makes the loop
oscillate. A real airframe with bending modes and a computing delay has one.

- **The servo takes most of the small rocket's stable region away.** K_p may
  be 0.23 there and 0.54 behind the stated 8 Hz lag, although the servo's
  bandwidth is twice as high (AER-11 section 6 says why).
- **The LQR** has M_s 1.00 behind the lag it was solved for, and is unstable
  behind the small rocket's servo. Its robustness belongs to its model.
- **The integral time sets the tail.** On the small rocket K_p hardly depends
  on it down to 0.1 s, and with 0.1 s the servo's loop settles in 1.9 s instead
  of 8.7 s.

**Flown in the AER-8 flight** (small rocket, largest attitude error; airframe
alone 7.85°):

| Gains | actuator | PID | PID, scheduled |
| --- | --- | --- | --- |
| example | DC servo | lost at 2.4 s | lost at 0.97 s |
| design for the servo | DC servo | 3.61° | 3.01° |
| the same with T_i 0.1 s | DC servo | 3.18° | 20.1° |
| design for the stated actuator | stated | 2.36° | 2.26° |
| the same | stepper | 2.25°, no step lost | 2.23°, no step lost |

The 20.1° is the reason the examples keep their long T_i: gains that lean on
the integral term hold at their own flight condition and not across the gain
table. The stepper flies the design, but in Pitch Control's 5° step it loses
steps and the attitude runs away. The design for M_s ≤ 1.7 (K_p 0.32) holds
that step too, with 2.81° in flight. The large rocket on its canards (design
for the stated actuator, K_p 10) keeps 1.55°, scheduled 0.72°, until the known
end of that flight at 28 s.

## 8. Verification

1. `1 + L(s)` equals `det(sI − A_closed)/det(sI − A_open)` with the matrices
   of AER-5 and AER-11, for the PID and a state feedback, on four plants.
2. *Feedback Systems*, example 9.8: s_m 0.271 (book 0.27), phase margin 69.8°
   (book 70°). The book's gain margin of 266 is not reproduced: the phase of
   that loop as printed tends to −180° and never reaches it.
3. The poles cross the axis at the gain margin; the delay and the phase margin
   put the curve on −1, and no smaller delay does; the critical gain has poles
   at `±2πi/T_c`.
4. Gain and phase margin are never smaller than M_s guarantees; an LQR has
   M_s ≤ 1 on its own plant.
5. A second-order loop gives the textbook overshoot, settling time, crossover
   and phase margin; the step response equals AER-5's simulation where no limit
   is reached.
6. 3 000 random gains above the designed K_p all miss the limit; the design is
   the same with and without stated gains.
7. The map's sign agrees with the eigenvalues and its size with the margins.
8. Pitch Control in turns gives the responses of the blocking computation,
   value for value.
9. 41 deliberate faults, one at a time, are each caught by these tests.

## 9. Not in AER-12

Bending modes, sensor and computing delay (the delay margin says how much the
loop would bear); a filter on the derivative; designs at several instants (the
AER-8 gain table scales the one design); yaw and roll loops; an LQR solved with
the servo's dynamics.
