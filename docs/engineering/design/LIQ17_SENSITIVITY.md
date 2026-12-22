# LIQ-17: sensitivity

Status: IMPLEMENTED (2026-12-18). The owner approved the LIQ roadmap on 2026-12-16 (scope document §11, R1) and
ordered this phase on 2026-12-18. The decisions in §9 are taken under the owner's standing delegation. §2-§8 were
written before the code; §10-§12 after it.

A recorded concept holds a few dozen values the designer states: efficiencies, pressures, temperatures, the wall, the
channel, the turbopump. Every computed row depends on some of them, and the record does not say which ones matter.
LIQ-17 measures it. For each computed row it gives, for each stated input of the concept page, the **elasticity**: the
percentage the row moves when the input moves by one percent. Where the designer states a range for an input, it also
records the concept again at both ends of the range and gives the **swing** of every row.

The record itself does not change. The study is made from the record and belongs to it.

## 1. Sources

None is cited. The difference formulas of §3 are Taylor-series identities, and the tests check them on functions whose
derivatives are known (§8). The engine compared in §10 is the RL10A-3-3A of VAL-1 (NASA TM-107318). That report gives
no steady-state sensitivity: its section C.3 (p. 109) is about the start transient, so nothing is compared with NASA.

## 2. What varies

**The concept page's own inputs, one at a time, around the recorded design point.** These are the stated values of
`record.inputs` (LIQ-7 to LIQ-16): the corrections η_c\* and η_CF, the engine mass, and the power, cooling, envelope,
contour, channel and turbopump blocks. Only the inputs the record uses take part. `effective_inputs` has already
removed the others, for example the gas-side wall temperature when a channel computes it.

| Kind of input | Elasticity | Range |
| --- | --- | --- |
| a real number, not zero | yes | yes |
| a real number that is zero, such as a sharp throat edge (R_d/R_t = 0) | no: a relative step needs a value | yes |
| a whole number: stages, channels | no: a whole number has no derivative | yes, by a whole number |
| a choice: coolant, nozzle shape, channel route, mass basis | no | no |

**The upstream records stay as they are**: the requirement and LIQ-3 to LIQ-6 (thrust, chamber pressure, mixture
ratio, area ratio, injector drops, line losses). Each belongs to its own page and is a snapshot here. Moving one would
mean running LIQ-3 to LIQ-6 again for each step. The Trade Study workspace already sweeps chamber pressure, mixture
ratio, area ratio, ambient pressure and throat area for the chamber's performance.

## 3. Method

### 3.1 Elasticity

For a computed row y and a stated input x, both at the recorded values y₀ and x₀:

    e = (x₀ / y₀) · ∂y/∂x

e is the percentage y moves for one percent of x, and it has no unit. A row with y₀ = 0 has no elasticity; its line
gives the derivative ∂y/∂x in SI units instead. Each derivative is in SI units, the record's own.

### 3.2 Central differences at two steps

The concept is recorded again at x₀ ± h and x₀ ± 2h, with h = δ |x₀| and δ = 10⁻³ (§3.4):

    D(h)  = (y(x₀ + h) − y(x₀ − h)) / 2h
    D(2h) = (y(x₀ + 2h) − y(x₀ − 2h)) / 4h

D(h) is the derivative. D(2h) is the check: for a smooth row the two differ by `h² y‴/2`, a part in 10⁶ of the
derivative's own scale. A jump, a change of regime or a solver's noise makes them differ more.

### 3.3 One-sided differences at an edge

An input can sit at the edge of its domain: a coolant share of 1, an efficiency of 1, a cooled area ratio at the nozzle
exit. Then one side cannot be recorded, or the rows on that side are Unresolved. The study then records the open side
at 4h as well, and uses the second-order one-sided formulas on that side (s = +1 forward, −1 backward):

    D(h)  = (−3 y₀ + 4 y(x₀ + s h) − y(x₀ + 2 s h)) / (2 s h)
    D(2h) = (−3 y₀ + 4 y(x₀ + 2 s h) − y(x₀ + 4 s h)) / (4 s h)

### 3.4 When a derivative is settled

    |D(h) − D(2h)| · |x₀|  ≤  0.01 · |D(h)| · |x₀|  +  10⁻⁴ · S,      S = the largest |y| of the samples

that is, the two elasticities agree to one percent of their size or to 10⁻⁴, whichever is larger. A derivative that is
not settled is Unresolved, with both values in its reason. A row that is Unresolved in a record the study needs makes
that derivative Unresolved with the row's own reason and the sample's place (for example "at x₀ + 2h"). An
elasticity below 10⁻⁴ is shown as 0: the check cannot tell it from zero.

δ and the tolerances were chosen on the RL10A-3-3A record with a cooling channel, before the code: every pair of its 133 computed rows and
the 31 real inputs that are neither zero nor at an edge, at δ = 10⁻³ and at δ = 10⁻⁴ (§10). At 10⁻³ the largest disagreement between D(h)
and D(2h) is 0.15 % of the derivative, from curvature (the suction specific speed against the inlet temperature, e ≈ 16).
At 10⁻⁴ it is also 0.15 %, from the noise of the nozzle contour's characteristic net. 10⁻³ keeps the noise ten times
smaller. One percent leaves a margin of six over both.

## 4. Ranges and swing

The designer states a range for an input as a half-width ±Δ, in the input's page unit. The study records the concept
at x₀ − Δ and at x₀ + Δ, and for every row gives both values and the swing `y(x₀ + Δ) − y(x₀ − Δ)`. Beside it stands
the linear estimate `2Δ · ∂y/∂x`; where the two differ, the row is not linear over the range. An end that cannot be
recorded, or where the row is Unresolved, is Unresolved with its reason; the other end still stands.

No range has a default. Ranges belong to the page, not to the record.

## 5. What it refuses

- an output row that is not Computed, or has no value, in the record: it is not offered;
- an output row the record carries from an upstream record (LIQ-2 to LIQ-6, SYS-5): none of the page's inputs moves
  it, so it is not offered;
- a study of a record whose upstream records have changed since it was recorded: the study records the concept again
  with the record's own upstream, and the page then says to record again first;
- a derivative whose samples are not all known (§3.2, §3.3), or that is not settled (§3.4): Unresolved, with the reason;
- a range of zero or below, or a range on a whole number that is not whole.

## 6. What it leaves out

- **The upstream inputs** (§2).
- **Moving inputs together.** Each input moves alone. Two inputs that matter together, such as two efficiencies on one
  shaft, show only their separate effects.
- **Probability.** No input has a distribution, and no result is a confidence interval. That needs a σ for every
  input, which nobody has at the concept stage. AER-6c does it for flight, where the σ are stated.
- **Optimisation**, in any form (scope §7).
- **The model's own error.** The study moves inputs, not models: a correlation that is 40 % off (VAL-2) is not in it.

## 7. Page and running

The recorded concept gets a fourth view, **Sensitivity**, beside Ledger, Cycle and Channel. It shows:

1. the output: any Computed row of the record, chosen from a list;
2. a table of the inputs for that output: the input, its value, the elasticity with a bar, the range field, both ends,
   the swing and the linear estimate. The inputs with a range come first, by the size of their swing; then the others,
   by the size of their elasticity; then those without one. The bar is the elasticity over the largest of the table;
3. a Run button, with the number of records it will make, and Cancel. A cancelled study keeps the inputs it
   finished.

The study runs one record per event-loop turn on a zero-interval timer, as the Trade Study and Flight Dispersion do: in
series, cancellable, with progress. A study belongs to one record. A new record clears it. An edited range makes it
Stale until it runs again, and a stale study stays on screen, dimmed and labelled.

The study is not saved in the record and does not change the record's version. LIQ-18 exports.

## 8. Verification

1. The difference formulas on polynomials and on exp: both are exact for a quadratic; D(2h) − D(h) equals `h² y‴/2`
   for a cubic in the central form; noise added at a known level is caught.
2. The study on the gas-generator test chain against derivatives written out by hand from LIQ-8's closed forms: the
   pump pressure rise against the pump inlet pressure, the turbine exit pressure against the drive pressure and the
   pressure ratio, the engine Isp against the exhaust Isp, the drive flow against the turbine efficiency.
3. An input at the edge of its domain uses the one-sided formulas and agrees with the central ones of an interior point.
4. A range by hand: the two ends are the records at x₀ ± Δ, row for row.
5. Every real input of every block is found, and none of the choices.
6. The RL10A-3-3A (§10): no record row moves; the study's elasticities are reported, not compared.
7. Faults planted one at a time; each must fail a test.

## 9. Decisions taken under delegation (2026-12-18)

| # | Decision | Alternative not taken |
| --- | --- | --- |
| S1 | one input at a time, around the recorded point | joint variation or Monte Carlo, which need a σ nobody states at this stage |
| S2 | the concept page's own inputs; the upstream records stay | running LIQ-3 to LIQ-6 per step; the Trade Study sweeps the chamber's own variables |
| S3 | elasticity, without a unit, beside the derivative in SI | the derivative alone, whose units differ for every pair |
| S4 | central differences at h and 2h, δ = 10⁻³ of the value | one step; a complex step, which CoolProp and CEA cannot take |
| S5 | one-sided second-order differences at an edge | refusing every input at the edge of its domain |
| S6 | settled at 1 % or 10⁻⁴ of the elasticity; otherwise Unresolved | showing an unsettled number |
| S7 | a range as ±Δ in the page unit, recorded at both ends | a percentage; an asymmetric range |
| S8 | whole numbers and zeros get a range but no elasticity | a fractional channel count |
| S9 | every Computed row can be the output | a fixed list of headline rows |
| S10 | not saved, not in the record | a version 10 for a study that changes no engine value |
| S11 | serial, one record per turn, cancellable | threads, which the Trade Study measured and found no gain in |

## 10. The RL10A-3-3A

The study adds no row and changes no record: `record_concept` is not touched, and the VAL-1 comparison gives the same
figures before and after (§7.5 of `VAL1_RL10A33A_COMPARISON.md` stands). The study was run on both VAL-1 records, with
the real CEA and CoolProp (2026-12-18, measured):

| Record | Inputs | Rows followed | Records | Time | Unresolved | One-sided |
| --- | --- | --- | --- | --- | --- | --- |
| plain (stated wall temperature) | 27 | 76 | 98 | 108 s | 0 | cooled area ratio (at the exit), coolant share (at 1) |
| with the tube channel of VAL-1 | 35 | 101 | 126 | 359 s | 0 | the same two |

The times were measured with a second study running beside each; alone, the plain record took 46-54 s.

Some elasticities (the study's own numbers, not compared with anything):

| Row | Input | Elasticity |
| --- | --- | --- |
| fuel pump power | fuel pump efficiency | −1 |
| fuel pump power | coolant inlet pressure | +0.987 |
| fuel pump discharge pressure | coolant inlet pressure | +0.962 (the only input that moves it) |
| turbine-drive flow (channel) | turbine efficiency, mechanical efficiency | −1, −1 |
| turbine-drive flow (channel) | fuel pump efficiency | −0.862 |
| coolant outlet temperature (plain) | coolant share; gas-side wall temperature | −0.820; −0.462 |
| coolant outlet temperature (channel) | coolant share; cooled area ratio; bell length | −0.720; +0.412; +0.404 |
| hottest gas-side wall (channel) | wall conductivity; wall thickness; channel depth at the throat | −0.281; +0.238; +0.183 |
| fuel pump suction specific speed | fuel inlet temperature; fuel inlet pressure | +13.1; −3.04 |
| stored propellant's impulse (closure) | any input of the page | 0 |

**The LIQ-16 real-fluid head, weighed.** LIQ-16 found the real hydrogen pump work 1.24 % below the constant-density
one. The fuel pump power has the elasticity −1 against the fuel pump efficiency, so that correction is worth the same
as a fuel pump efficiency 1.26 % higher: 0.584 in place of 0.577. On the channel record, with the elasticity −0.862 of
the drive flow, it lowers the turbine-drive flow by about 1.07 % (a linear estimate, not a record). T2 later put the real
work in the balance, and the record's flow fell by 1.07 % (`T2_REAL_HYDROGEN_PUMP_WORK.md` §7).

**Faults.** 46 were planted in `engine/sensitivity.py` and the study service, one at a time. The first run caught 40.
Four of the six it missed were then caught by new tests: the elasticity scale of the settled test, a derivative that
is not settled (a recorder that kinks one row at x₀ + h), and the sign of the bar. The other two are equivalent: a
sample row with a value that is not Computed (no output row changes state between the study's records), and the
scale S read from y₀ in place of the largest sample (they differ by about 0.2 % of a 10⁻⁴ floor). A seventh, the
"complete" flag of a study cancelled after its last record, showed that the flag was wrong in that case; it now
means "every input finished".

Three faults were planted in the controller and run against the page test: a new record that keeps the old study, an
edited range that does not make it Stale, and Run allowed on a record whose upstream has changed. The page test caught
the first two; the third was caught after the page test checked a record loaded from elsewhere.

## 11. Tests

| File | What it checks |
| --- | --- |
| `tests/engine/test_sensitivity_model.py` | §8.1: both forms exact for a quadratic; `h² y‴/2` (central) and `−h² y‴/3`, `−4h² y‴/3` (one-sided) for a cubic; exp at δ = 10⁻³; a 5 % kink is not settled; the 10⁻⁴ floor is against the largest sample; which far sample an edge needs; §8.5: the blocks are every input block of `ConceptInputs`, the whole inputs are exactly the fields whose domain is whole, every number of every block is found in page order and no choice is, one number moves and nothing else |
| `tests/application/test_engine_sensitivity.py` | §8.2 on LIQ-8's gas-generator chain: ∂Δp_ox/∂p_in,ox = −1; the turbine exit pressure has the elasticities +1 (drive pressure) and −1 (pressure ratio); ∂Isp_engine/∂Isp_exhaust = the turbine flow share; the drive flow against η_t and η_m equals −η·w/(η·w − c) from the record's own rows. §8.3: η_m = 1 and 0.999 go one-sided and 0.99 central, each against the formula at its own point. §8.4: both ends equal the records at x₀ ± Δ; an end outside the domain is named and the other end kept; a zero and a whole number get a range and no derivative. The record is unchanged by a study; a cancelled study keeps the inputs it finished; the table's order and bar; a zero row keeps its derivative; every number of the page has a label and a unit |
| `tests/application/test_engine_concept_runtime.py` | the page itself, offscreen: the Sensitivity view beside Ledger and Cycle (and Channel), Run and Cancel, 58 records with one equilibrium call each and none through Record, the record JSON the same after the study, a refused range said on its line, Stale on an edited range, cleared by a new record with the followed row kept |

Faults: see §10's last paragraph.

## 12. Left for others

- **LIQ-18** exports the record. It leaves the study out, because the study is not in the record (LIQ-18 §8 A6).
- **Joint variation and probability** (§6) need a σ for each input. Nobody states one at the concept stage; AER-6c is
  the pattern when somebody does.
- **The upstream inputs** stay with their own pages; the Trade Study sweeps the chamber's own variables.
