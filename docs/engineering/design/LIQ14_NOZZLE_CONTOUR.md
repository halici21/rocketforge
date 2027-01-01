# LIQ-14: nozzle contour

Status: IMPLEMENTED (2026-12-16). Approved with the LIQ roadmap of the same day, which opened the nozzle contour in the
scope document (§7). §1 to §10 were written before the code; §7's third warning was widened while writing it. The
decisions in §8 were taken under the owner's standing delegation.

Until now the concept had a nozzle length (LIQ-11) and a cooled cone (LIQ-9), and no nozzle. LIQ-14 draws one wall from
the injector face to the exit: the throat's two arcs, then a straight cone or a parabolic bell. From that wall come the
area the gas heats, the heat load, the length, and the loss of a jet that does not leave parallel to the axis.

LIQ-4's sizing does not change.

## 1. Sources, as read

| | Source | Used for |
| --- | --- | --- |
| [SP] | NASA SP-8120, *Liquid Rocket Engine Nozzles*, July 1976 (NTRS 19770009165): pp. 5-6 (Table I), 9-12, 15 (Fig. 5), 16-18 (Fig. 7), 65-68 | throat arcs, canted parabola, wall angles, divergence efficiency, wall pressure |
| [TM] | V. Verderaime, NASA TM X-53053, 1964 (NTRS 19640019264), Eq. (3.0b) | a second source for the length, as in LIQ-11 |
| [VAL-1] | NASA TM-107318, January 1997 (NTRS 19970010379): p. 6, pp. 135-136, Tables E1 and E3, Figure E1 | the RL10A-3-3A |

What [SP] says, in short:

* p. 9-10: the wall near the throat is an upstream circular arc tangent to a downstream one at the geometric throat.
* p. 10: the nozzle's aerodynamic efficiency stayed constant for R_u/R_t from 1.5 down to 0.6.
* p. 11: R_d = 0.4 R_t usually is a good compromise for a tube wall; a sharp corner gives the highest efficiency.
* p. 15: one canted parabola comes very close to every optimum bell of the same area ratio and length. Fig. 5 gives its
  initial and exit wall angles.
* p. 16-18: a cone approaches the point-source result as the area ratio grows, and oscillates about it below that.
* p. 67: such a parabola costs of the order of 0.25 % of performance.
* p. 68: the wall pressure of a good contour falls all the way to the exit. Where it does not, take a smaller initial
  angle or a larger exit angle.

## 2. Inputs

Nothing has a default. A missing input leaves the rows that need it Unresolved and names it.

| Input | Domain | Meaning |
| --- | --- | --- |
| Upstream radius R_u/R_t | 0 or above | wall arc ahead of the throat; 0 is a sharp edge |
| Downstream radius R_d/R_t | 0 or above | wall arc behind the throat; 0 is a sharp edge |
| Initial wall angle θ_i | above 0°, below 90° | bell only: where the arc meets the parabola |
| Exit wall angle θ_e | 0° or above, below 90° | bell only |

Read from LIQ-11: the nozzle shape, the cone's half-angle, the bell length. Read from the chain: throat area, area
ratio, γ, chamber pressure, design ambient and Cf (LIQ-4); L*, contraction ratio and converging half-angle (LIQ-5).

**The angles are not looked up.** [SP] Fig. 5 is a small printed chart that reads to about 1°. The page names the chart;
the designer reads it. As a help, this is what it gives, read at 220 dpi:

| Bell length | θ_i at ε 10 / 20 / 40 / 80 | θ_e at ε 10 / 20 / 40 / 80 |
| --- | --- | --- |
| 60 % | 31 / 34 / 37 / 39 | 16 / 14.5 / 13 / 12 |
| 80 % | 26 / 29 / 31 / 33 | 10.5 / 9 / 8 / 7 |
| 100 % | 22 / 25 / 28 / 31 | 6.5 / 5.5 / 4.5 / 4 |

Beyond ε 50 the chart is extrapolated.

## 3. Geometry

x runs along the axis from the throat plane. Lengths in throat radii.

### 3.1 Behind the throat

The arc, to the angle θ_N where it ends (the cone's half-angle α, or θ_i):

    x = R_d sin φ,    r = 1 + R_d (1 − cos φ),    0 ≤ φ ≤ θ_N

**Cone.** Straight at α from the arc's end N to r = √ε. Its length, throat to exit, is

    L = (√ε − 1)/tan α + R_d tan(α/2)

which is LIQ-11's cone plus the arc LIQ-11 left out.

**Bell.** [SP] Fig. 5(a) measures the bell length from the throat plane, so L = f · L_cone(15°), as in LIQ-11. A
parabola whose ends N and E and whose two end tangents are given is unique. It is the quadratic Bezier curve whose
middle point Q is where the two tangents meet:

    P(t) = (1−t)² N + 2t(1−t) Q + t² E

Q must lie between N and E. Else no canted parabola has those angles in that length, and the contour is refused with
the chord's angle, which must lie between θ_e and θ_i.

### 3.2 Ahead of the throat

An arc of R_u up to the converging half-angle β, then LIQ-5's cone out to the chamber, then the cylinder. LIQ-5
neglects the throat's rounding. Its L* is a volume, so **the volume is kept** and the cylinder gets shorter by what the
arc adds. The corner between cylinder and cone stays sharp, as in LIQ-5.

Refused: an arc that is wider than the chamber before it reaches β, and a converging section larger than L* A_t.

### 3.3 Wall area

An arc sweeps 2π R [(1 + R)φ − R sin φ], a cone π (r_a + r_b) times its slant. The parabola is integrated by Gauss
quadrature.

## 4. Heat load

LIQ-9's local flux is integrated over this wall instead of its cylinder and two cones, from the injector face to the
stated area ratio. The flux is the same function of A/A_t. Distance is measured from the throat and its square root is
the variable, because M − 1 grows with that root on a sharp edge; the integrand is then smooth for every shape.

With both radii 0 and a cone, this is LIQ-9's closed integral, which is the first test.

When any LIQ-14 input is stated, the wall is the contour. The cooled cone's half-angle does not apply then, and is left
out of the record. An unfinished contour leaves the heat load Unresolved. LIQ-9 does not fall back to its cones. A
contour that cannot exist is explained in one row, and the rows that depend on it point there.

## 5. Divergence loss

### 5.1 Definition

With a uniform throat flow, the same γ and the same throat and exit areas:

    λ = Cf(2-D) / Cf(1-D)

at LIQ-4's design ambient. The ambient term is the same in both, so the loss ΔCf found in vacuum is taken off LIQ-4's
Cf. In vacuum this is the quantity [SP] Fig. 7 plots.

For a cone, flow from a point source gives (1 + cos α)/2 for the momentum term alone. The row's note shows it.

**No published formula was found for a bell's λ.** The exit flow is neither parallel nor a source flow, so λ is
computed for both shapes.

### 5.2 Method

Steady supersonic flow of a perfect gas, axisymmetric, inviscid, with one total enthalpy. Marching in x:

    d(r F)/dx + d(r G)/dr = (0, 0, p),   F = (ρu, ρu² + p, ρuv),   G = (ρv, ρuv, ρv² + p)

* Finite volumes between the axis and the wall, uniform in r/r_w. The cell faces follow the wall, so mass and momentum
  are kept to rounding.
* Second order: van Leer limited slopes in r, Heun's method in x. The side fluxes are HLL with the two characteristic
  slopes tan(θ ± μ).
* At the wall only the pressure acts. It is the pressure after the gas of the last cell turns, isentropically, onto the
  wall's direction.
* The flow starts at the throat plane, uniform, at Mach 1.01. A sonic start has vertical characteristics. At 1.01 the
  flow is 0.008 % below choked, and the result is divided by it.
* Cf(2-D) is the momentum and pressure through the exit plane.

The method is shock-capturing because a cone's throat corner can send a weak shock downstream ([SP] p. 17), where a
characteristics net folds. [SP] Fig. 7 was computed by characteristics, so it is a check by another method.

Where the axial flow is no longer supersonic, the marching stops and λ is Unresolved with that reason.

### 5.3 What it leaves out

Friction, finite-rate chemistry, a γ that changes along the nozzle, and the uneven flow of a real throat. The last one
is why R_u does not enter λ: [SP] p. 10 found no effect from 1.5 down to 0.6. Outside that range the row says so.

λ is one factor of η_CF. It is **never multiplied into anything**. η_CF stays the designer's number. A row shows what it
leaves for friction, chemistry and the rest: η_CF/λ.

## 6. Ledger rows

Group "Nozzle contour", source LIQ-14, between the cycle and the cooling. Present when a LIQ-14 input is stated.

| Row | State |
| --- | --- |
| Upstream and downstream wall radius / throat radius | S |
| Initial wall angle, exit wall angle | S; Not applicable for a cone |
| Cylinder length, injector face to throat (throat edge rounded) | C |
| Wall area, injector face to throat; wall area, throat to exit | C |
| Divergence efficiency | C |
| η_CF left for friction, chemistry and the rest | C |
| Lowest wall pressure; wall pressure at the exit | C |

Rows of other gates that now read the contour: LIQ-9 cooled wall area and heat load, and so all that follows from them;
LIQ-11 nozzle length of a cone, injector face to exit, engine length.

A record with LIQ-14 rows is **version 7**. Versions 1 to 6 are written and read as before.

## 7. Warnings

| Code | Condition |
| --- | --- |
| `ETA_CF_ABOVE_DIVERGENCE` | the stated η_CF is above λ: it leaves nothing for friction |
| `WALL_PRESSURE_RISES` | the wall pressure at the exit is more than 1 % above its lowest value ([SP] p. 68) |
| `THROAT_RADIUS_DIFFERS_FROM_COOLING` | LIQ-9's throat curvature is neither one of the contour's two wall radii nor between them |

1 % is the resolution of the wall pressure on this grid, not a design margin. Since V4 the flow has 120 cells and is also
solved on 60. A wall pressure that differs by more than 0.5 % between the two is Unresolved, and its row says why
([V4_NUMERICS.md](V4_NUMERICS.md) section 4). LIQ-9's source asks for one radius of
curvature and a real throat has two, so any value from the one to the other is accepted.

## 8. Decisions

| # | Decision | Alternative not taken |
| --- | --- | --- |
| C1 | the wall angles are stated; the page names [SP] Fig. 5 | digitise the chart, or let the program choose the angles |
| C2 | λ from a 2-D flow solution, for both shapes | (1 + cos α)/2 stretched to a bell, which no read source supports |
| C3 | a conservative marching solver instead of the characteristics method the roadmap names | characteristics: the net folds at the weak shock of a cone, found in a trial |
| C4 | the wall radii are asked here, next to LIQ-9's curvature, and a curvature outside them is a warning | one shared input: an engine without a cooling estimate also has a throat |
| C5 | the chamber keeps LIQ-5's volume, not its length | keep the length and let L* drift |
| C6 | an unfinished contour blocks the heat load | fall back to cones without saying so |
| C7 | λ is shown and not used | multiply it into Cf: the designer's η_CF would count it twice |
| C8 | no drawing in this phase | PROP owns the 3D nozzle, and the coordinates leave with LIQ-18 |

## 9. Verification

1. **Closed forms**: the cone's length, volume and area; a parabola's end points and end slopes; volume by quadrature.
2. **Second method**: radii 0 give LIQ-9's heat and area. The length of a bell against [TM], as in LIQ-11.
3. **Exact flow**: a point-source flow is an exact solution inside its cone. Started on one, the solver must stay on it,
   and the error must fall with the grid.
4. **Published curves**: [SP] Fig. 7, twelve extremes and end points at γ 1.15, read from the print to ±0.0005.
5. **Published angles**: near [SP] Fig. 5's angles λ must be near its highest value for that length and area ratio,
   within the 0.25 % of p. 67.
6. **Conservation**: mass to rounding; exit momentum equals throat momentum plus the wall's push.
7. **No pinning** of a value against a reference engine.

## 10. Not in LIQ-14

An optimum contour, the discharge coefficient of the throat ([SP] Fig. 3), separation in an overexpanded nozzle, a
rounded corner between cylinder and cone, a nozzle extension, and a drawing.

## 11. What the verification gave

| Check (§9) | Result |
| --- | --- |
| 3, exact point-source flow, 20° cone, A/A_t growing ninefold | mean Mach error below 5e-5 at 80 cells; falls more than threefold each time the cells double |
| 4, [SP] Fig. 7, 12 points read to ±0.0005 | 10 within 0.0007; +0.0022 and -0.0015 at the maxima of the 15° and 20° curves |
| 5, [SP] Fig. 5 angles, four bells | λ within 0.0008 of the best of nine angle pairs around them |
| 6, mass, and momentum against the wall's push | mass to 1e-12, momentum to 1e-3 |
| Grid and start | 120 cells for 60, and Mach 1.005 for 1.01, each move λ by less than 1e-4 |
| [SP] p. 17, the J-2's parabola | its wall pressure is lowest near A/A_t 24 and rises 19 % to the exit; [SP] puts the minimum between 14 and 27 |

The two larger differences with Fig. 7 are not explained. They are not the grid: four times the cells move λ there by
2e-4 only, one of them away from the print. The figure is a small print of a calculation from before 1976.

A contour costs about 0.4 s in a Record action, and since V4 about 2 s the first time. The same wall and γ are solved once.

## 12. The RL10A-3-3A, before and after

`run_rl10_comparison()`, RocketForge over NASA TM-107318, minus one. "Before" is LIQ-13 (§9 there). Nothing was tuned.

The wall is the RL10A-3-3's, from [SP] Table I: a bell 46.3 in long that starts at 32.5°. The 3-3A keeps its tubes and
adds a sharp silver insert at the throat ([VAL-1] p. 6, pp. 135-136), so R_d is 0. The exit angle, 9.2°, is [SP]
Fig. 5 at ε 61 and 74 %. R_u is VAL-1's own r_c/R_t, 1.36, from a node of Table E1 ahead of the throat. Nothing was
taken from the nodes behind it, so they are a check.

**The shape.** Against the nine downstream nodes of Table E1 the parabola's A/A_t differs by -5.4 to +0.6 %.

| Quantity | Two cones (before) | LIQ-14 wall (after) | NASA's printed nodes |
| --- | --- | --- | --- |
| Jacket heat, printed throat | -4.1 % | **-8.1 %** | -10.1 %, to A/A_t 56.1 only |
| The same, to A/A_t 56.1 | -5.3 % | -10.5 % | -10.1 % |
| Jacket heat, recorded concept | -8.6 % | **-12.3 %** | |
| Jacket exit temperature, recorded | -6.1 % | -9.3 % | |
| Turbine exit temperature, recorded | -6.1 % | -9.3 % | |
| Coolant the turbine needs, of 2.717 kg/s | 2.811 kg/s | 2.909 kg/s | |

Heat against the engine tests, O/F 4.72 to 5.71: -10.7, -10.5, -11.9, -13.1, -13.3 %. Before: -6.8, -6.6, -8.1, -9.4,
-9.6 %. No other row of the comparison moved.

**The heat looks worse because the wall is right.** A real bell opens faster behind the throat than the 21° cone did, so
less of it is close to the throat, where the flux is high. Over the same length of nozzle, this wall and NASA's own
nodes now agree to 0.5 %. The two cones hid about 4 % of heat that the one stated wall temperature leaves out. What
remains is the wall temperature, which VAL-1 §7.1 found, and LIQ-15 computes it (`LIQ15_COOLING_CHANNEL.md` §10: -0.8 % in
the recorded concept).

**The loss.** λ is 0.9886, so divergence takes 1.1 % of Cf. Table E3 (p. 140) gives 0.947 to 0.952 for TDK's nozzle
efficiency at O/F 4 to 6 and 500 psia. That number also has friction and kinetics in it, so it must be the lower one,
and it is. The two are different quantities, and no row compares them.

## 13. Tests

| File | What it holds |
| --- | --- |
| `tests/engineering/test_nozzle_contour.py` | §9 and §11: the wall by hand and by a second sum, the refusals, the flow |
| `tests/engineering/test_heat_transfer.py` | the flux over a conical wall against LIQ-9's own integral |
| `tests/application/test_engine_contour.py` | every row from the upstream records, the heat by a plain sum, each missing input, the rows that must not move, the three warnings, version 7 |
| `tests/application/test_engine_concept_runtime.py` | the page: the inputs follow the shape, typing records nothing, the cooled cone's field goes and comes back |
| `tests/application/test_rl10_comparison.py` | the RL10's wall leads back to its prints |

57 faults were planted, one at a time. 55 were caught at once. The two that were not (the thrust taken per unit of
choked flow, and the contour's warnings on the page) each got a check of their own, and all 57 are caught now.

The page was looked at with a bell, a cone and an unfinished contour, at 1366, 1920 and 2560 wide, light and dark. One
thing changed for it: a contour that cannot exist repeated its long reason in seven rows, and now says it once.

Full suite under `.venv-qt612-prod`: 11 156 passed, 24 skipped. Its first run had 17 failures. Fifteen had one cause:
the page asked an unstated contour for its inputs on every edit upstream, and no longer does. The other two were older
tests that counted the ledger's groups and took version 7 for an unknown one.
