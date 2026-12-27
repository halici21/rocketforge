# LIQ-16: turbopump

Status: IMPLEMENTED (2026-12-18). The owner opened NPSH in the scope document (§7) with the LIQ roadmap of 2026-12-16
and ordered this phase on 2026-12-18. The decisions in §9 are taken under the owner's standing delegation. §2-§8 were
written before the code; what the code settled afterwards is marked *(settled in the code)*.

LIQ-8 and LIQ-10 close the power balance with a pump work of `Δp/(ρ η)` and a turbine work, and nothing else. They
size no machine: no shaft speed, no stage, no impeller, no suction check. LIQ-16 takes the speed, the stages and a
head coefficient the designer states, and computes what a turbopump designer looks at first: the specific speed of
each stage, the impeller tip speed and diameter, the suction head the pump has and the suction specific speed it then
runs at, the torques, and the turbine's velocity ratio. It also computes each pump's head and discharge temperature
for the real propellant and sets them beside the power balance's own.

## 1. Sources, as read

| | Source | Used for |
| --- | --- | --- |
| [8109] | NASA SP-8109, *Liquid Rocket Engine Centrifugal Flow Turbopumps*, December 1973 (NTRS 19740020848): pp. 6-8, 11, 63, 65, 88-89 | specific speed (Eq. 1), head coefficient (Eq. 7), suction specific speed (Eq. 8), NPSH, flight experience, design limits |
| [8052] | NASA SP-8052, *Liquid Rocket Engine Turbopump Inducers*, May 1971 (NTRS 19710025474): pp. 12-13 | units of the suction relations; thermodynamic suppression head |
| [8107] | NASA SP-8107, *Turbopump Systems for Liquid Rocket Engines*, 1974 (NTRS 19750012398): pp. 44, 46, 111 | turbine velocity ratio (Eq. 24), turbine types by velocity ratio, pitch-line velocity limit |
| [RL10] | NASA TM-107318, January 1997 (NTRS 19970010379): pp. 4-5 (Tables 2.2.1, 2.3.1), 37 (Table 6.1.1) | the engine compared in §10 |

The pages were read as images of the scanned reports. [8052] p. 13 names gpm and rpm but not the unit of the head; the
constant 8147 of its Eq. (3) on p. 12 fits feet only.

Sutton & Biblarz, 9th ed., chapter 10, was read later, for V3 (2026-12-27). It is a second source for the specific speeds
(p. 381, Eqs. 10-9, 10-10), the tip speed (p. 382, Eq. 10-11), and the suction specific speed and suction head (p. 383,
Eqs. 10-14, 10-15). Its factor 21.2 belongs to ft³/s; the text beside it says gal/min.

## 2. Inputs

Nothing has a default. A missing input leaves the rows that need it Unresolved and names it. The inputs apply to a
pump-fed engine whose cycle has a power balance (LIQ-8, LIQ-10).

| Input | Domain | Meaning |
| --- | --- | --- |
| Shaft speed of each pump, N | above 0 | rpm on the page, rad/s in the record |
| Stages of each pump, z | whole, 1 or above | the head is shared equally |
| Head coefficient of each pump, ψ | above 0 | `g H_stage / u_t2²` of every stage ([8109] Eq. 7) |
| Inlet temperature of each pump, T_in | above 0 | of the propellant at the pump inlet |
| Suction specific speed limit of each pump (optional) | above 0 | in [8109]'s units: rpm, gpm, ft |
| Turbine speed | above 0 | the turbine's shaft; a pump at another speed is geared |
| Turbine mean diameter | above 0 | at the pitch line |
| Oxidiser-side turbine speed and mean diameter | above 0 | full-flow staged combustion only |

Everything else comes from the record: the pump inlet pressure (a LIQ-8 input), the pump discharge pressure, flow,
efficiency and power, and the turbine flow, power and efficiency (LIQ-8, LIQ-10). The propellant at each pump is that
branch's LIQ-3 propellant, through the fluid gateway of LIQ-9 and LIQ-13: parahydrogen for LH2.

[8109] p. 63 recommends a suction specific speed of at most 40 000 for a pump with an integral inducer, and 12 000
without one. The limit is the designer's, because only the designer knows the inducer; the page names both values.

## 3. Model

At one design point and steady. SI inside; [8109]'s units only where its relations are defined in them.

### 3.1 The propellant at the pump inlet

The fluid model gives the density ρ_in and the enthalpy h_in at (T_in, p_in), where p_in is the stated pump inlet
pressure, taken as a total pressure. The inlet must be a liquid (or a liquid above its critical pressure); a gas or a
two-phase state is refused.

The vapour pressure p_v(T_in) is not a property of the fluid package (`physics.fluids` carries five properties and is
frozen). It is found as the pressure at which the fluid model's phase at T_in changes between gas and liquid, by
bisection to a relative 1e-10. A temperature at or above the critical one has no vapour pressure, and the suction rows
are then Unresolved. On the line itself CoolProp may report two phases; that counts as the liquid side *(settled in the
code)*. CoolProp's phase changes up to 1.0e-6 below its own saturation pressure, so the result agrees with the library's
saturation call to that (§11).

### 3.2 Suction

    NPSH = (p_in − p_v) / (ρ_in g₀)                                     [8109] p. 88
    S_s  = N Q^½ / NPSH^¾,   N in rpm, Q in gpm, NPSH in ft             [8109] Eq. (8), p. 11; units [8052] pp. 12-13
    N_max = S_lim NPSH^¾ / Q^½

Q = ṁ/ρ_in at the inlet, with ṁ the record's pump flow. An inlet at or below its vapour pressure has no positive
suction head: the rows are Unresolved and say that the propellant boils at the pump inlet. N_max is the highest speed
at which the pump stays within the stated limit.

[8052] p. 13: for liquid hydrogen and oxygen a thermodynamic suppression head lowers the suction head the pump needs.
It is not modelled, so for those two the check errs on the safe side.

### 3.3 The real propellant through the pump

Along an isentrope `dh = dp/ρ`. The isentropic head is integrated from p_in to the discharge pressure p_d with the
fourth-order Runge-Kutta rule in p (24 steps), and the temperature at each (h, p) comes from Newton steps on the fluid
model's own enthalpy and cp, as LIQ-10's turbine expansion does (`engineering.power_cycle.expansion`). Then

    H   = (h_s(p_d) − h_in) / g₀
    h_d = h_in + g₀ H / η_p,    T_d from (h_d, p_d)

A pump of z stages shares the pressure rise equally. Each stage is compressed from the state the one before it left, at
the stated efficiency, and H is the sum of the stages' isentropic heads *(settled in the code)*. The first stage's losses
so warm the second stage's liquid, as in the machine: for the RL10's hydrogen pump the two-stage H is 2.5 % above one
compression over the whole rise. With no losses the split changes nothing.

H is set beside the power balance's head `Δp/(ρ g₀)` as a ratio. The power balance keeps its own (§9 T2); since
2026-12-22 a hydrogen pump's balance uses H itself ([T2_REAL_HYDROGEN_PUMP_WORK.md](T2_REAL_HYDROGEN_PUMP_WORK.md)).

### 3.4 Each stage

    H_stage = H / z,                the mean of the stages' heads
    N_s     = N Q^½ / H_stage^¾,   rpm, gpm, ft                          [8109] Eq. (1), p. 6
    Ω_s     = ω Q^½ / (g₀ H_stage)^¾                                    the same, without units
    u_t2    = (g₀ H_stage / ψ)^½,   D_t2 = 2 u_t2 / ω                   [8109] Eq. (7), p. 8

Q is the inlet's for every stage. [8109] p. 7: flight-proven centrifugal pumps lie between N_s 450 and 2100; some
development pumps reached 3000.

### 3.5 Shaft

    torque of a pump      = P_pump / ω_pump
    torque of the turbine = P_turbine / ω_turbine
    gear ratio of a pump  = ω_turbine / ω_pump

A one-turbine cycle drives both pumps; in the full-flow cycle the fuel-rich turbine drives the fuel pump and the
oxidiser-rich one the oxidiser pump (LIQ-10). The torques come from the record's powers, so they agree with the power
balance by construction.

### 3.6 Turbine

    U   = ω_t D_m / 2
    C₀  = (2 w_t / η_t)^½,   w_t = P_t / ṁ_t                             [8107] Eq. (24), p. 111
    U/C₀

For an ideal gas, `w_t/η_t` is exactly the bracket of [8107] Eq. (24); for an expander's real fluid it is the
isentropic enthalpy drop LIQ-10 integrated. [8107] p. 46 gives the turbine types by velocity ratio: below 0.2 two-row
velocity-compounded, 0.2 to 0.34 two-stage pressure-compounded, above that reaction. The record names that range; it
chooses nothing.

## 4. What it refuses

- an inlet that is not a liquid, or that has no vapour pressure (§3.1);
- an inlet at or below its vapour pressure (§3.2);
- a compression that meets a two-phase state or a state without data (§3.3);
- a propellant without a fluid model, such as RP-1: every pump row that needs a density is Unresolved. Torques, gear
  ratios and the turbine rows still compute.

## 5. What it leaves out, and which way that errs

- **The power balance is not changed** (§9 T2), until [T2](T2_REAL_HYDROGEN_PUMP_WORK.md) did so for hydrogen. For liquid hydrogen at high pressure the constant-density work is too
  high; the ratio row shows by how much.
- **Thermodynamic suppression head** (§3.2): the suction check is conservative for LH2 and LOX.
- **The inlet velocity head and the NPSH margin.** [8109] p. 63 asks for an inlet NPSH of at least 3, 2.3 or 1.3 times
  `c_m1²/2g` (water and RP-1, LOX, LH2). That needs the inlet diameter, which is not modelled.
- **Efficiency is stated, not predicted.** [8109] relates efficiency to N_s through figures; the record shows N_s and
  leaves the stated efficiency alone.
- **Material and tip-speed limits, critical speed, bearings, seals, axial thrust, the inducer, blade heights, partial
  admission, leakage.**
- **The kick pump of a staged-combustion engine** and any boost pump: their rows stay those of LIQ-10.
- **Unequal stages.** The head is shared equally; the RL10's two fuel stages differ by 6 % (§10).

## 6. Ledger rows and warnings

A **Turbopump** group, present only in a record that states a LIQ-16 input. Per branch (oxidiser, fuel):

| Row | Unit |
| --- | --- |
| Shaft speed; stages; inlet temperature; head coefficient; suction specific speed limit | stated |
| Inlet density; vapour pressure; NPSH available | kg/m³; Pa; m |
| Volume flow at the inlet | m³/s |
| Isentropic head of the propellant; over the power balance's head; discharge temperature | m; –; K |
| Head per stage; specific speed (rpm, gpm, ft); specific speed without units | m; –; – |
| Tip speed; impeller diameter | m/s; m |
| Suction specific speed; highest speed within the limit | –; rad/s |
| Pump torque; gear ratio, turbine over pump | N·m; – |

Per turbine (per branch in the full-flow cycle): speed and mean diameter (stated), pitch-line velocity, spouting
velocity, velocity ratio, torque.

Warnings, as the sources print them:

| Code | When |
| --- | --- |
| `PUMP_SUCTION_ABOVE_LIMIT` | S_s above the stated limit |
| `PUMP_SPECIFIC_SPEED_UNPROVEN` | a stage's N_s outside 450-2100 ([8109] p. 7) |
| `TURBINE_PITCH_LINE_ABOVE_LIMIT` | U above 1800 ft/s, 548.64 m/s ([8107] p. 111) |
| `COOLANT_INLET_BELOW_PUMP_DISCHARGE` | LIQ-9's coolant inlet temperature is more than 1 K below the discharge temperature of that branch's pump. No source: nothing cools the propellant on the way. A hotter inlet is not reported, because another part may heat it first |

## 7. Record and page

The inputs go into the record as a `turbopump` block; a record with one is version 9, and versions 1 to 8 still load.
The page shows the inputs in their own block below the power balance, with speeds in rpm, and the rows in the ledger.
There is no drawing.

## 8. Verification

1. Each relation of §3.2, §3.4-§3.6 by hand, in SI and in [8109]'s units.
2. The vapour pressure against a stub whose saturation line is known exactly, and against CoolProp's own saturation
   call for parahydrogen, oxygen and methane *(settled in the code: stronger than the normal boiling points)*.
3. The compression of an incompressible stub fluid: H equals `Δp/(ρ g₀)` and the discharge temperature rises by
   `g₀ H (1/η − 1)/c_p`.
4. The compression against CoolProp's entropy, which the integration never reads: `h(p_d, s_in) − h_in`
   *(settled in the code: independent of the method, not a second integration)*.
5. For an ideal-gas turbine, C₀ against [8107] Eq. (24) written out.
6. The RL10A-3-3A (§10), report-only: heads, stage exit temperatures and torques against Table 6.1.1.
7. Faults planted one at a time; each must fail a test.

## 9. Decisions taken under delegation (2026-12-18)

| # | Decision | Alternative not taken |
| --- | --- | --- |
| T1 | speed, stages and head coefficient are stated; the record computes from them | choosing the speed or the stage count for the designer, which is optimisation (scope §7) |
| T2 | the real-fluid head is set beside the power balance's, which keeps its own | feeding it back: the loop solver of LIQ-10 is built on a pump work linear in pressure, and changing it changes every cycle's closure; LIQ-17 can weigh it. **Reopened for hydrogen on 2026-12-22** after VAL-3 |
| T3 | the inlet temperature is a LIQ-16 input | LIQ-3's reactant temperature, which is the reference state of the chemistry and not a tank |
| T4 | vapour pressure by bisection on the fluid model's phase | a new property in the frozen fluid package |
| T5 | the suction limit is the designer's, and [8109]'s two values are named on the page | one value fixed in the code, which would assume the inducer |
| T6 | pressure rise shared equally between stages, each compressed from the last one's exit; Q of the inlet for every stage | a stated split |
| T7 | specific speed in [8109]'s units, with the unitless form beside it | one form only |
| T8 | the turbine's speed is stated; a pump at another speed is geared | the turbine at one pump's speed |
| T9 | thermodynamic suppression head left out, named | a correlation [8052] gives only for its own inducers |
| T10 | warnings at the values the sources print; none refuses | refusals |
| T11 | the kick pump is left to LIQ-10 | a third pump in every table |

## 10. The RL10A-3-3A

`run_rl10_comparison()`, RocketForge over NASA TM-107318, minus one. Report-only: nothing was tuned. The inputs are
Table 6.1.1's speeds and stages, the pump inlet temperatures of its stations, and ψ from Tables 2.2.1 and 2.3.1, which
describe the O/F 5.26 point (fuel 0.5942, the mean of 0.5768 and 0.6115 for one diameter; oxidiser 0.7296). The report
prints no suction limit, so none is stated.

**Before and after.** Before LIQ-16 none of these rows existed. Every row of every step that existed before is unchanged,
value for value, in both records (with and without the channel); the records gained 48 turbopump rows each.

On the printed stations, each stage from its own printed inlet to its own printed exit pressure, with the printed
efficiency:

| Quantity, Table 6.1.1 | Printed | RocketForge | Difference |
| --- | --- | --- | --- |
| Head, fuel stage 1 | 16 858 ft | 16 518 ft | -2.02 % |
| Head, fuel stage 2 | 17 901 ft | 17 558 ft | -1.92 % |
| Head, oxidiser pump | 1212 ft | 1208.4 ft | -0.30 % |
| Work, fuel stage 1 (enthalpy rise of the stations) | 36.89 Btu/lb | 36.26 Btu/lb | -1.71 % |
| Work, fuel stage 2 | 40.37 Btu/lb | 39.68 Btu/lb | -1.70 % |
| Work, oxidiser pump | 2.42 Btu/lb | 2.423 Btu/lb | +0.14 % |
| Exit temperature, fuel stage 1 | 47.65 R | 47.656 R | +0.01 % |
| Exit temperature, fuel stage 2 | 57.63 R | 57.413 R | -0.38 % |
| Exit temperature, oxidiser pump | 178.6 R | 178.55 R | -0.03 % |

From the recorded concept, which reaches the same pressures:

| Quantity | Printed | Record | Difference |
| --- | --- | --- | --- |
| Oxidiser head | 1212 ft | 1208.4 ft | -0.30 % |
| Fuel pump exit temperature, two stages from the inlet | 57.63 R | 57.44 R | -0.33 % |
| Oxidiser exit temperature | 178.6 R | 178.55 R | -0.03 % |
| Oxidiser pump torque (from the power balance) | 529.1 lbf·in | 520.8 lbf·in | -1.57 % |
| Turbine torque, with the LIQ-15 channel *(1533.1 before the hydrogen equation of 2026-12-27)* | 1577.8 lbf·in | 1516.8 lbf·in | -3.87 % |

Without the channel the record's expander does not close (VAL-1, LIQ-15 §10), so its turbine torque and velocity ratio
are Unresolved and say so.

**The printed head is a constant-density head.** Each printed head is `Δp/ρ` at its stage's inlet to 0.04 %
(`test_each_printed_head_is_the_pressure_rise_over_the_inlet_density`). The real-fluid isentropic head is 2 % lower for
hydrogen, because the liquid's density rises along the compression. So most of the -2 % in the heads is the definition,
not a disagreement. The work, the enthalpy rise of the printed stations, is a fair comparison: 1.7 % lower for hydrogen,
0.1 % higher for oxygen. The cause of the 1.7 % is not known. NASA's hydrogen tables agree with GASP (p. 122); which
hydrogen and which version is not printed. Its printed stage-1 exit temperature is matched to 0.01 % with less work,
which a single fluid model cannot do for both, so the two property tables differ there.

**The power balance's constant-density head is 1.3 % high for this hydrogen pump** (head ratio 0.9876) and 0.26 % for the
oxygen pump (0.9974). LIQ-8 and LIQ-10 keep it (§9 T2).

**What the record says about the machine** (no printed counterpart; each is the record's, not NASA's):

| Row | Fuel pump | Oxidiser pump |
| --- | --- | --- |
| Vapour pressure at the inlet | 20.48 psia | 28.55 psia |
| NPSH available | 222.8 ft | 23.79 ft |
| Suction specific speed | 13 594 | 16 402 |
| Specific speed per stage | 525 | 862 |
| Impeller tip diameter | 6.99 in (Table 2.2.1: 7.07) | 4.199 in (Table 2.3.1: 4.20) |

Both suction specific speeds lie above [8109]'s 12 000 for a pump without an inducer and below its 40 000 for one with
an integral inducer. Whether the RL10A-3-3A's pumps have inducers is not checked in the report's pages read here.
Both specific speeds lie in [8109]'s proven 450 to 2100. The diameters are not a check: ψ came from the printed
diameters, so only the head and speed differences between the two operating points move them.

The turbine's pitch line moves at 247.1 m/s (811 ft/s), below [8107]'s 1800 ft/s. On the printed turbine work
(92.02 Btu/lb at η 0.7353), C₀ is 763 m/s and U/C₀ 0.324, inside [8107]'s 0.2 to 0.34 for a two-stage
pressure-compounded turbine. The record with the channel gives 0.253, because its turbine gas is hotter (LIQ-15 §10).
The RL10A-3-3A turbine's own stage count is not read here.

## 11. Tests

- `tests/engineering/test_turbomachinery.py`: the relations of §3.2 and §3.4-§3.6 by hand in SI and in [8109]'s units,
  and the ratio of the two specific speeds as a constant of the units alone; the vapour pressure against a stub with a
  known saturation line (to 2e-10) and against CoolProp's saturation call for parahydrogen, oxygen and methane (1.0e-6,
  the library's own offset between its phase flag and that call); the compression of an incompressible stub, exact to
  1e-12; one stage against CoolProp's entropy for six cases of LH2, LOX and LCH4 to 1e-6; two stages as two
  compressions in a row; every refusal.
- `tests/application/test_engine_turbopump.py`: every row of both pumps and the turbine by hand from the record's own
  cycle rows, with a stub of two incompressible liquids; U/C₀ against [8107] Eq. (24) written out for the gas
  generator's ideal gas; each missing input and what it opens; a boiling inlet; no fluid model; the full-flow cycle's
  two turbines; the warnings at the sources' values; version 9 and the vehicle side's reading of it; the inputs' domains;
  the real propellants through CoolProp.
- `tests/application/test_rl10_comparison.py` and `tests/comparison/test_rl10a33a_1997.py`: ψ by hand in printed units,
  each stage on its printed stations with a stub, the printed values against their tables, and the real comparison for
  structure only.
- `tests/application/test_engine_concept_runtime.py`: the page's block for staged combustion, typing in rpm, one record,
  version 9, the ledger in rpm, the suction warning, and clearing the block back to version 6.

- `tests/engine/test_concept_motor.py`: version 9 is now a known version; the unknown one is 10, as LIQ-15 did for 9.

The two new files hold 101 and 86 tests; the RL10 files gain two tests each, the page test one test and one step of its tour. Every fault was planted alone and the focused tests run against it: 65
faults over the relations, the vapour pressure, the compression, the inputs, the rows, the record's version, the
warnings, the ledger's display, the RL10 transcription and comparison, the controller and the page. The first run
caught 47 of 62; 10 did not apply, because four files had Windows line endings that the fault text did not, and 5 were
missed: a path into two phases accepted, the head ratio inverted, the full-flow turbines' warnings dropped, the stages
not passed to the compression, and rpm shown as rad/s. A test was added for each; all 5 are caught now, with 9 of the
10 that did not apply. The tenth, returning the bisection's upper bound in place of its geometric mean, is equivalent:
the two lie within the bisection's own 1e-10. The three page faults (the rpm scale on typing, the warnings not joined,
the field calling the power slot) are caught by the page test.

## 12. Left for others

- **Feeding the real head back into the power balance** (§9 T2): done for hydrogen, open for the rest. For the RL10 it would lower the hydrogen pump's work
  by about 1.2 % and so the turbine's.
- **The NPSH margin** `c_m1²/2g` of [8109] p. 63, which needs the inlet diameter.
- **Thermodynamic suppression head** for LH2 and LOX ([8052] p. 13).
- **Efficiency from N_s**, through [8109]'s figures; it stays stated.
- **The animation and the schematic.** The Engine Animation scenes and the cycle schematic do not show the turbopump
  rows; their owner decides whether they should.
- **Sutton & Biblarz ch. 10**: done in V3, see §1.
