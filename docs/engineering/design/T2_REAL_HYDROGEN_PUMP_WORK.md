# T2: the real hydrogen head in the power balance

Status: IMPLEMENTED (2026-12-22). LIQ-16 left open whether the power balance should use the real propellant's pump head
([LIQ16_TURBOPUMP.md](LIQ16_TURBOPUMP.md) §9 T2). VAL-3 measured what it costs
([VAL3_F1_SSME_COMPARISON.md](VAL3_F1_SSME_COMPARISON.md) §7.5), and the owner decided for hydrogen on 2026-12-22. §2-§6
were written before the code.

## 1. Why

LIQ-8 and LIQ-10 take a constant density through each pump: `w = Δp/(ρ η)`. Hydrogen is compressed on the way. Against
the printed 1973 SSME hydrogen pump (188 to 6981 psia) the constant density gives a head 15.2 % too high, and LIQ-10's
two-shaft loop then has no solution. The real propellant gives the printed head to 0.1 %.

## 2. Scope

- **Liquid hydrogen only**, as decided. Oxygen, methane and every other propellant keep the constant density. The same
  comparison puts oxygen 1.7 to 2.3 % high at 350 to 590 bar.
- The main pumps of all four balanced cycles: gas generator, expander, staged combustion, full flow.
- **Not the kick pump** of a staged cycle (LIQ-16 T11). It pumps hydrogen only when the preburner is oxidiser-rich, and
  then keeps the constant density.

## 3. When the real head is used

The real head needs the temperature at the pump inlet, a LIQ-16 input. Nothing is assumed for it.

| Stated | Pump work of a hydrogen pump |
| --- | --- |
| no pump inlet temperature | constant density, as before; the pump-head row says so and names the input |
| inlet temperature | the real propellant, one compression from inlet to discharge |
| inlet temperature and stages | the real propellant, each stage compressed from where the last one ended |

If the temperature is stated and the real head cannot be computed (a gas at the inlet, no fluid provider), the rows are
Unresolved with the reason. They do not go back to the constant density.

**Whose efficiency.** With stages stated, the stated efficiency is each stage's, as LIQ-16 §3.3 already takes it. Without
them it is the whole pump's. The two sources need both readings:

| Print | Its efficiency | Evidence |
| --- | --- | --- |
| SSME, SP-8107 Table II (3 stages) | the pump's | one compression gives the printed head and power to -0.1 %; three stages give +4.8 % and +4.7 % |
| RL10A-3-3A, TM-107318 Table 6.1.1 | each stage's | the table prints one efficiency per stage |

## 4. Model

    w(p_d) = w_s(p_d) / η,     w_s = the sum over the stages of ∫ dp/ρ along each stage's isentrope

`w_s` is LIQ-16's `fluid_compression`, unchanged. In a gas generator and an expander the discharge pressure is known
before the balance, so it is evaluated there once.

### 4.1 In the pressure loop

In a preburner cycle the discharge follows the preburner pressure, so the solver needs `w_s` and its slope at every step.
One evaluation takes 0.1 to 0.4 s. `PumpCurve` therefore evaluates `w_s/(p_d − p_s)`, the mean specific volume, at six
Chebyshev-Lobatto points of an interval over which the pressure rise doubles, and interpolates. The first interval starts
at the lowest discharge the loop can ask for; another is added only when the loop leaves it. The interval ends are nodes,
so the curve is continuous.

### 4.2 Does Newton's method still find the lowest solution?

LIQ-10 §3.5 relies on each shaft's margin `g = η_m P_t − P_p` being concave. A constant-density pump is linear in p. A
real one is concave, so the argument has to be made again. With `p_d = L + (1+φ) p`:

    P_t''  = −P_t' (1 + (γ−1)/γ) / p
    P_p''  = −P_p' (1+φ) / (ρ a²)            for one compression; a the speed of sound

Where g rises, `η_m P_t' > P_p'`. There g is concave whenever `p (1+φ) < (1 + (γ−1)/γ) ρ a²`. For hydrogen at pump
conditions the bulk modulus ρa² is several times the pressure (§8 checks it), so g rises, bends down once and never rises
again. Newton's method from `p = p_out` then climbs to the lowest solution as before, and a slope at or below zero still
means that there is none.

That covers one shaft. For the two coupled shafts of the full-flow cycle this is not a proof; §8 checks them against a
search from below.

## 5. Rows and page

No row, input or record version is added.

- **Pump head** and every row after it follow the work used. The head's note names the model, whose efficiency it took, and
  the constant-density head it replaces; or, without an inlet temperature, that the constant density overstates it.
  The note is always shown.
- **Real-propellant head / power-balance head** (LIQ-16) becomes 1 for a hydrogen pump that states its stages.
- The record's provenance names the model.
- The note of the power section says when the real propellant is used and whose efficiency is then meant.
- A record made before this change keeps its own values and notes. It is not marked Stale: staleness compares inputs, and
  they did not change. Record again to get the new values.

## 6. Verification

1. An incompressible stub gives the constant-density result in every cycle.
2. A stub liquid with a closed-form isentrope: work, slope, and the loop's root by a second method.
3. The curve against direct evaluation of `fluid_compression` for real hydrogen, between nodes and at the ends.
4. The loop with a compressible liquid against a scan from below, one shaft and two; §4.2's inequality with real
   hydrogen.
5. Every refusal; nothing changes for other propellants, value for value.
6. RL10A-3-3A, F-1 and SSME before and after, report-only.
7. Faults planted one at a time.

## 7. Before and after

NASA CEA 3.3.4 and CoolProp 8.1.0, 2026-12-22. Program less print, over the print; report-only, nothing was tuned.

**SSME of 1973** (VAL-3's record: one mean machine; the inlet temperature is that of the printed density, no stages):

| Row | Before | After |
| --- | --- | --- |
| Hydrogen pump power | +42.7 % | +7.0 % |
| Turbine power | +27.9 % | +1.1 % |
| Turbine inlet pressure | +23.1 % | +7.4 % |
| Hydrogen pump discharge pressure | +23.1 % | +7.4 % |

The pump power is still high because the loop closes at a higher discharge than the print's; between the printed
pressures it agrees to 0.1 %.

**RL10A-3-3A** (VAL-1's record with the channel, two stages stated): 64 of 66 rows are identical. The turbine flow goes
from 1.6309 to 1.6134 kg/s, -1.07 %, which is what LIQ-17 estimated. Both rows that moved went a little further from the
print: turbine torque from -2.8 % to -3.9 %, turbine flow from -40.6 % to -41.3 %.

**F-1:** no row moved; it burns RP-1.

## 8. Tests

- `tests/engineering/test_pump_curve.py`: work and slope against a stub's closed form; an incompressible liquid; interval
  ends; one evaluation per interval; stages; refusals; the stage by hand. The loop against a scan from below, for one shaft
  and for two coupled ones, with a compressible stub; a machine that the constant density calls open and the real work
  closes. With real hydrogen: the curve against direct compressions to 1e-6, and a bulk modulus above three times the
  pressure from 40 to 600 bar, which is what §4.2 needs. The two-shaft and one-shaft scans use the stub, not hydrogen.
- `tests/application/test_engine_pump_work.py`: all four cycles, staged combustion both ways, closed by hand on the stub's
  work; the notes and the provenance; methane and oxygen unchanged value for value; stages; the pump work in the drive gas;
  a gas at the inlet, no fluid model, and missing inputs, none of which falls back.
- `tests/application/test_sp8107_comparison.py`: the SSME's record states the inlet temperature and no stages.

37 faults were planted one at a time, on a green baseline. All 37 were caught.

The pump-head row was looked at on the page at 1366 and 1920, light and dark: the note fits and is not a tooltip.

## 9. Left open

- **Oxygen and methane** (§2). Methane has no comparison here.
- **The kick pump** of an oxidiser-rich staged engine on hydrogen.
- **A proof for two coupled shafts** (§4.2).
