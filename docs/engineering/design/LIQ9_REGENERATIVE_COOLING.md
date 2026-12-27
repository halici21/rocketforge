# LIQ-9 — Regenerative cooling, first order

**Status: IMPLEMENTED (2026-12-15), merged into
`master`.** The implementation and its
checks are in §11. The owner delegated the decisions on 2026-12-13 ("kararları sen alıp iteratif
ilerle"). Each decision taken is in §9 and can be reopened.

LIQ-9 fills the **Cooling** group of the concept ledger. It computes the
throat and chamber heat flux by one stated correlation, the total heat load on
the cooled wall, and the coolant temperature rise, and it checks the coolant
outlet against a stated limit.

It builds on [ENGINE_CONCEPT_DESIGN_SCOPE.md](ENGINE_CONCEPT_DESIGN_SCOPE.md),
[LIQ7_ENGINE_CONCEPT_RECORD.md](LIQ7_ENGINE_CONCEPT_RECORD.md) §4.5 and the
pattern of [LIQ8_POWER_BALANCE.md](LIQ8_POWER_BALANCE.md).

## 1. Where it lives

| Part | Location |
| --- | --- |
| Correlation, wall integral | `rocketforge/engineering/heat_transfer/bartz.py` |
| Coolant enthalpy balance | `rocketforge/engineering/heat_transfer/coolant.py` |
| Hot-gas viscosity, cp, Pr | `rocketforge/providers/cea_liquid/transport.py` |
| Stated inputs | `rocketforge/engine/cooling.py` |
| Row table, record version | `rocketforge/engine/concept.py` |
| Rows, warnings | `rocketforge/application/analysis/engine_cooling_service.py` |
| Inputs on the page | `ui/pages/EngineConceptPage.qml` |

There is no new page. `engineering/cooling` stays reserved: two architecture
guards forbid that package name, and this phase designs no cooling jacket.

**One action.** Record concept computes the cooling rows. Editing an input
computes nothing and marks the concept stale. Any engine may state cooling
inputs, whatever its feed and cycle.

## 2. Inputs

### 2.1 Read from the chain

| Quantity | Source |
| --- | --- |
| chamber temperature T0, γ on the trade's basis | LIQ-3 candidate |
| chamber pressure, reactants, O/F, stream temperatures | LIQ-4 operating point |
| c\*, throat diameter and area, branch flows, nozzle Ae/At | LIQ-4 |
| contraction ratio, converging half-angle, chamber diameter, cylinder length | LIQ-5 |
| cooling-jacket pressure loss of the coolant branch | LIQ-6 ledger |

### 2.2 Stated on the concept page

Nothing has a default. A missing input leaves the rows that need it
Unresolved and names it.

| Input | Symbol | Domain |
| --- | --- | --- |
| Gas-side wall temperature | T_w | > 0 |
| Throat curvature radius over throat radius | r_c/R_t | > 0 |
| Area ratio where the cooled wall ends | ε_c | ≥ 1; 1 is the throat |
| Half-angle of the cooled diverging cone | θ_d | 0 < θ < 90°; needed when ε_c > 1 |
| Coolant | — | fuel or oxidiser |
| Coolant share of its LIQ-4 branch flow | x_c | (0, 1] |
| Coolant inlet temperature, pressure | T_i, p_i | > 0 |
| Coolant outlet temperature limit (optional) | T_lim | > 0 |
| Mean coolant cp, stated instead of the fluid model (optional) | cp_c | > 0 |

The wall temperature is one number for the whole cooled wall. It is stated
because wall thickness, conductivity and channel geometry are not modelled:
without them no model here can find it.

**Since LIQ-15** the designer may state a cooling channel instead. The wall
temperature is then a result and differs along the wall; the stated one does not
apply, and the flux, the heat load and the outlet pressure are the channel's
(`LIQ15_COOLING_CHANNEL.md` §2, §6). LIQ-15 also adds one optional input here, a
factor on the correlation, for a designer with a measurement. It has no default
and gets its own row. Without both nothing here changed.

## 3. Models

SI units.

### 3.1 The correlation

Bartz's closed-form approximation as printed in JPL TR 32-387 (1963),
Eqs. (49) and (50):

    h_g = [0.026/D*^0.2 (μ0^0.2 cp/Pr^0.6) (p0/c*)^0.8 (D*/r_c)^0.1] (A*/A)^0.9 σ

    σ = 1 / { [½(T_w/T0) X + ½]^(0.8 − m/5)  X^(m/5) },   X = 1 + (γ−1)/2 M²

The factor g of Eq. (50) belongs to its pound-force units and is absent in SI.
The report gives μ ~ T^m with m = 0.6 in the source of the constant 0.026, and
0.65 as another fit, and calls the choice arbitrary. This phase uses 0.6.

The same equation appears in NASA TM-X-61900 (D. M. Smith, 1970), Eq. (15).
Both documents were read as page images on 2026-12-15.

    T_aw = T0 (1 + R (γ−1)/2 M²)/X,   R = Pr^(1/3)         (Eq. 65 and its text)
    q = h_g (T_aw − T_w)                                     (Eq. 64)

M is the one-dimensional isentropic Mach number at the local area ratio, with
the γ the trade used for c\* and the nozzle. p0/c\* is the ideal LIQ-4 value.

**What the correlation does not give** (shown on the page at all times):

- It is a correlation, not a measurement. TM-X-61900 pp. 5-6 reports earlier
  comparisons: about 50 % above heated-air data at 75-250 psia; 45 % above at
  the throat in another air test; in an N₂O₄/hydrazine engine at 80-290 psia,
  from 80 % above to 45 % below the data in the throat region and considerably
  below it in the convergent section.
- TR 32-387 p. 30 gives C = 0.0225 from its better boundary-layer solution,
  against 0.026, and says C moves about 10 % with the inlet boundary layer.
  Its p. 72 favours the adiabatic wall temperature as the reference on a
  different form, with factors of 1.3-1.8 in the chamber and contraction and
  1.3-1.4 in the transonic region, falling to 1 near Mach 4. None of that is
  applied: no factor is chosen here.
- NASA's thermocouples in a hydrogen-oxygen chamber put it 17 to 126 % high along
  the wall at 67 bar, and 40 % high at the throat near 21 bar
  (`VAL2_MEASURED_HEAT_FLUX.md` §7).
- It does not hold near the entrance of a thin boundary layer. The
  chamber cylinder starts at the injector, so its flux is the weakest number.
- No radiation, no recombination at the wall, no film or ablative cooling, no
  injector streaks, no combustion oscillation.

Chamber pressures of modern engines are far above those tests. How far off the
correlation is there is not known here and is not claimed.

### 3.2 Hot-gas properties

μ0, cp and Pr are NASA CEA's at the chamber state. CEA reports them only when
its equilibrium solver runs with `transport=True`, which the frozen provider
does not do, so the LIQ-1 provider package gets one extra operation. It uses
the same request mapping, the same product set and the same constraint.

CEA units, checked by the identity μ cp/k = Pr, which closes to better than
1e-6 only with: viscosity in millipoise (×1e-4 → Pa·s) and conductivity in
mW/(cm·K) (×0.1 → W/(m·K)).

The **frozen** cp and Pr are used (decision K3). Values measured with CEA
3.3.4:

| Point | T0 K | μ0 Pa·s | cp frozen / equilibrium J/(kg·K) | Pr frozen / equilibrium |
| --- | --- | --- | --- | --- |
| CH₄/O₂, O/F 3.2, 100 bar | 3566.1 | 1.1272e-4 | 2380 / 6201 | 0.671 / 0.537 |
| H₂/O₂, O/F 5.0, 100 bar | 3308.7 | 0.9874e-4 | 4165 / 6722 | 0.682 / 0.519 |
| RP-1/O₂, O/F 2.4, 70 bar | 3618.5 | 1.1026e-4 | 2071 / 5501 | 0.635 / 0.478 |

Equilibrium values would raise h_g by the ratio of cp/Pr^0.6: about 3.0 for
CH₄/O₂ and 1.9 for H₂/O₂. The recombination enhancement that TR 32-387 p. 70
could infer from engine tests did not exceed about 10 %. The equilibrium pair
is therefore not used as if it were the wall's behaviour.

The transport solve repeats the chamber equilibrium. If its temperature is
not LIQ-3's chamber temperature within 0.1 %, the rows are Unresolved with
that reason.

### 3.3 Heat load

The cooled wall runs from the injector face to ε_c:

    Q = q(ε_ch) π D_ch L_cyl + (A*/sin θ_c) ∫₁^{ε_ch} q dε + (A*/sin θ_d) ∫₁^{ε_c} q dε

A cone's wall area between two sections is their area difference over sin θ.
The integrals run over Mach number, because dε/dM is smooth at the throat and
dM/dε is not:

    dε/dM = ε (M² − 1) / [M (1 + (γ−1)/2 M²)]

They use a fixed 48-point Gauss-Legendre rule. The converging wall is the
LIQ-5 cone; the rounding at the throat that r_c describes is not in the area.
The injector face is not cooled by this flow.

**Since LIQ-14** an engine with a stated nozzle contour takes the same flux over
that wall: the throat's two arcs and a cone or a bell. ε_c keeps its meaning and
θ_d does not apply (`LIQ14_NOZZLE_CONTOUR.md` §4). Without a contour nothing
here changed.

### 3.4 Coolant

    ṁ_c = x_c ṁ_branch,   p_o = p_i − Δp_jacket,   h(T_o, p_o) = h(T_i, p_i) + Q/ṁ_c

Δp_jacket is LIQ-6's cooling-jacket term for the coolant's branch. If it is
unresolved or declared not applicable there, the outlet pressure is Unresolved
and says so: a jacket without a loss term is a contradiction, not a zero.

h comes from the fluid gateway (CoolProp: oxygen, methane, hydrogen). The
outlet temperature is found with the project's bracketed root finder. Two
results are refused with a reason: an outlet inside the two-phase region, and
an outlet beyond the range of the equation of state. Kinetic energy is
neglected.

**Since LIQ-13** the hydrogen is CoolProp's parahydrogen, which is what liquid
hydrogen is (`LIQ13_ENERGY_CLOSURE.md` §2). LIQ-9 was written with normal
hydrogen; VAL-1 measured what that cost, 27.7 K at the RL10A-3-3A's jacket exit.

For a coolant without a fluid model (RP-1, MMH, A-50, NTO) the designer may
state a mean cp; then T_o = T_i + Q/(ṁ_c cp_c) and no pressure is needed. A
stated cp always replaces the fluid model, and the row says it is stated.
Coking and decomposition are not modelled.

**The most heat the coolant can take** (added 2026-12-24). Q is the heat that
holds the wall at the stated T_w; it does not depend on the coolant. Heat flows
from the hotter side, so the coolant cannot leave above T_w:

    Q_max = ṁ_c [h(T_w, p_o) − h(T_i, p_i)]

or ṁ_c cp_c (T_w − T_i) with a stated cp. Where the equation of state ends below
T_w (methane at 625 K), Q_max is taken at its end and the row says so. With
Q ≥ Q_max this flow does not hold that wall temperature. The heat load and the
outlet temperature stay as they are, with a warning, but nothing uses that heat:
LIQ-13 returns none of it, a preburner's gas is taken without it, and an expander
has no turbine inlet temperature. The same holds while Q_max is not known. A
LIQ-15 channel needs no such check, because its wall temperature is a result.

### 3.5 What is not fed back

The heat the coolant returns to the injector would raise the chamber enthalpy
and change the fuel density at the injector. LIQ-4 and LIQ-6 keep their
values; the page says this. **Since LIQ-13** rows of their own follow the heat
to the injector and into the chamber, and a preburner burns the heated coolant.
Nothing in LIQ-4, LIQ-6 or this phase's own rows changed for it.

## 4. Ledger rows

Group **Cooling**, source gate LIQ-9. C = Computed, S = Stated.

| Row | State when known |
| --- | --- |
| Gas-side wall temperature | S |
| Throat curvature radius / throat radius | S |
| Hot-gas viscosity, cp, Prandtl number at the chamber | C |
| Adiabatic wall temperature at the throat | C |
| Throat heat-transfer coefficient | C |
| Throat heat flux | C |
| Chamber-cylinder heat flux | C |
| Cooled to area ratio | S |
| Half-angle of the cooled diverging cone | S; Not applicable when the cooled wall ends at the throat or is a LIQ-14 contour |
| Cooled wall area | C |
| Total heat load | C |
| Coolant | S |
| Coolant share of its branch flow | S |
| Coolant flow | C |
| Coolant inlet temperature, inlet pressure | S |
| Coolant outlet pressure | C |
| Coolant mean cp | S; Not applicable when the fluid model gives the enthalpy |
| Most heat the coolant can take | C; Not applicable with a LIQ-15 channel |
| Coolant outlet temperature | C |
| Coolant temperature rise | C |
| Coolant outlet temperature limit | S |

The four LIQ-7 row keys (`throat_heat_flux`, `heat_load`, `coolant`,
`coolant_temperature_rise`) keep their names.

## 5. Checks

Reasons that stop a value appear in its row:

| Condition | Effect |
| --- | --- |
| ε_c above the LIQ-4 nozzle area ratio | heat load and coolant outlet Unresolved |
| T_w not below T_aw everywhere on the cooled wall | flux rows Unresolved: the wall would heat the gas |
| p_i not above the jacket loss | coolant outlet pressure Unresolved, and the outlet temperature too unless a mean cp is stated |

Conditions that do not stop it are warnings:

| Code | Condition |
| --- | --- |
| `COOLANT_OVER_LIMIT` | T_o > T_lim |
| `COOLANT_LIMIT_NOT_STATED` | T_o is known and no limit is stated |
| `COOLANT_HOTTER_THAN_WALL` | T_o ≥ T_w: the wall could not heat the coolant to that |
| `COOLANT_HEAT_ABOVE_CEILING` | Q ≥ Q_max while T_o is not known, such as beyond the range of the fluid model |
| `COOLANT_OUTLET_BELOW_INJECTOR` | p_o below chamber pressure plus that branch's injector drop |
| `COOLANT_OUTLET_BELOW_PREBURNER` | p_o above that and more than 0.1 % (the closure of LIQ-10's loop) below p_pb (1 + φ), when the coolant's branch feeds a preburner; the higher p_pb of a full-flow engine. Not given when the coolant fits into the part of a staged engine's branch that passes the preburner by |

They are derived from the record's own rows.

## 6. The record

A record that holds cooling inputs is **version 3**, with or without power
inputs. Records without them keep version 1 or 2. The reader accepts all three
and refuses a record whose version does not match its content.

## 7. Verification

1. **By hand**: throat h_g, q and T_aw worked outside the code.
2. **Form**: Eq. (50) equals TM-X-61900 Eq. (15) written with local diameter,
   mass flux and property ratios, at subsonic and supersonic stations.
3. **Integral**: agrees with a fine trapezoid over the radius; the wall areas
   equal the closed-form cones and cylinder.
4. **Scaling**: h_g ~ p0^0.8, D*^-0.2 at fixed r_c/D*.
5. **Coolant**: the recomputed outlet enthalpy closes the balance; two-phase
   and out-of-range outlets are refused.
6. **Rows**: one test per missing input, with its reason. Nothing is zero.
7. **CEA**: μ cp/k = Pr; the transport solve repeats the chamber temperature.
8. **Record**: versions 1, 2 and 3 round-trip.
9. **Runtime**: typing solves nothing; one Record makes one transport call.
10. **No tuning or pinning** against a reference engine.

## 8. Not in LIQ-9

Cooling channels, coolant-side film coefficient, wall conduction and wall
temperature (since in LIQ-15), materials, jacket pressure loss, film, dump, transpiration,
radiation and ablative cooling, nozzle contour (since in LIQ-14), boiling,
coking, the effect of
the returned heat on LIQ-4 and LIQ-6, and the expander turbine (LIQ-10).

## 9. Decisions taken under delegation (2026-12-15)

| # | Decision | Alternative not taken |
| --- | --- | --- |
| K1 | Bartz Eq. (50) with C = 0.026 and the mean film temperature, as printed | C = 0.0225, or the adiabatic-wall reference with factors |
| K2 | viscosity exponent m = 0.6, the one given with C = 0.026 | 0.65 |
| K3 | frozen cp and Pr | equilibrium, about 2-3 times the flux |
| K4 | the wall temperature is stated and uniform | invent a wall and a channel |
| K5 | r_c, ε_c and θ_d are stated | defaults such as 1.5 R_t and 15° |
| K6 | the same correlation over the cylinder, with the caution shown | leave the cylinder out of the heat load without saying so |
| K7 | coolant share is of the LIQ-4 branch flow | include the gas-generator flow through the pump |
| K8 | outlet pressure from the LIQ-6 jacket loss | a second, stated loss |
| K9 | a stated mean cp replaces the fluid model | refuse every coolant CoolProp lacks |
| K10 | two-phase outlets are refused | a quality and a saturated temperature |
| K11 | cooling inputs apply to every engine | restrict them to some cycles |
| K12 | record version 3 only when cooling inputs are present | version 3 for every record |
| K13 | the published deviations are shown under the throat flux at all times | a tooltip |

## 10. For the owner

The relations here are cited to the two reports that were read. Sutton &
Biblarz, 9th ed., prints the same Bartz equation as Eq. 8-22 (p. 313); it was
opened for V3 (2026-12-27).

## 11. Implementation (2026-12-15)

The files are those of §1, plus `engine_concept_service.py` and
`engine_concept_controller.py` (the record, the page's inputs), the LIQ-1
provider's `solve_chamber_transport`, and the navigation note.

Choices the design left open:

- The row collector of LIQ-8 is shared (`engine_power_service.Ledger`), and
  the warning type of both phases is `ConceptWarning`.
- The transport solve runs only when the wall temperature and the throat
  curvature are both stated; until then no hot-gas row needs it.
- A provider failure is the row's reason. It does not stop the record.
- The page shows the warnings of LIQ-8 and LIQ-9 in one list.

| Check | File |
| --- | --- |
| Throat by hand, the second source's local form, scaling, wall integral, coolant balance, refusals | `tests/engineering/test_heat_transfer.py` |
| Transport set against the chamber solve for four pairs, units | `tests/providers/cea_liquid/test_transport.py` |
| Rows by hand from the upstream records, each missing input, warnings, fluid model, version 3, staleness, the real providers | `tests/application/test_engine_cooling.py` |
| The page: typing solves nothing, one Record makes one transport call | `tests/application/test_engine_concept_runtime.py` |

**Mutations.** 34 faults were put into the source one at a time: the constant
and each exponent, σ dropped, stagnation instead of recovery temperature, cone
area with tan, the cylinder left out, the outlet enthalpy at the inlet
pressure, viscosity units, equilibrium cp, the share or the jacket loss
ignored, each check inverted or removed. The tests caught 33. The last one,
cooling inputs recorded without their domain check, survived; a test was added
and catches it.

**Full suite** (2026-12-15, PySide6 6.12.0 with NASA CEA and CoolProp):
10 708 passed, 4 skipped, 0 failed.

**Worked example with NASA CEA and CoolProp** (not a reference engine; every
input is a made-up design choice). O₂/H₂, 1 MN, chamber 100 bar, contraction
ratio 3, L\* 1 m, wall 800 K, r_c/R_t 1.5, cooled to A/A_t 7 at 15°, all the
hydrogen as coolant from 30 K and 160 bar with a 20 bar jacket loss:

| Quantity | Value |
| --- | --- |
| hot gas | 87.33 µPa·s, cp 4 644 J/(kg K), Pr 0.6544 |
| throat | adiabatic wall 2 927.5 K, h 32 854 W/(m² K), 69.9 MW/m² |
| chamber cylinder | 27.2 MW/m² |
| heat load | 55.8 MW over 2.21 m² |
| coolant | 56.71 kg/s, 30 K to 102.9 K, 140 bar at the outlet |

These are outputs of the correlation in §3.1, with the uncertainty stated
there. They were compared with no engine.
