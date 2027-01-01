# LIQ-15: cooling channel

Status: IMPLEMENTED (2026-12-17). The owner opened the wall temperature in the scope document (§7) with the LIQ roadmap
of 2026-12-16 and ordered this phase on 2026-12-17. The decisions in §9 are taken under the owner's standing delegation.
§2-§7 were written before the code; what the code settled afterwards is marked *(settled in the code)*.

LIQ-9 asks the designer for one wall temperature and LIQ-6 for one jacket pressure loss. Both are results of the
cooling channel. LIQ-15 takes the channel's dimensions instead and computes them, station by station along the LIQ-14
wall: wall temperature on both sides, heat flux, coolant temperature and coolant pressure.

## 1. Sources, as read

| | Source | Used for |
| --- | --- | --- |
| [RL10] | NASA TM-107318, January 1997 (NTRS 19970010379): pp. 5, 13-15, 36-37, 55, 119-123, 129-132, 158 | coolant-side correlation, film temperature, wall conduction, what its makers met; the engine compared in §8 |
| [SP] | NASA SP-8087, *Liquid Rocket Engine Fluid-Cooled Combustion Chambers*, April 1972 (NTRS 19730022965): pp. 5, 15-16, 54-62 | coolant passes, passage practice, coolant velocity, wall-temperature limits |
| [TR] | JPL TR 32-387, through LIQ-9 | gas side |
| Colebrook, through `engineering.line` | friction | |

Sutton & Biblarz, 9th ed., chapter 8, was read later, for V3 (2026-12-27). Its Eq. 8-24 (p. 318) is Colburn's equation
with Pr^(1/3) in place of Pr^0.4 and the same 0.023; the two differ by Pr^(1/15), under 4 % for Pr from 0.6 to 1.7.

## 2. Inputs

Nothing has a default. A missing input leaves the rows that need it Unresolved and names it.

| Input | Domain | Meaning |
| --- | --- | --- |
| Coolant route | one of four | one pass from the nozzle end; one pass from the injector; one and a half; two |
| Inlet area ratio | above 1, below ε_c | one and a half passes only: where the coolant enters |
| Channels around the throat, N | whole, 1 or above | with two passes N counts both and is even |
| Rib thickness b | above 0 | metal between two channels; constant along the wall |
| Channel depth at the chamber, the throat, the cooled end | above 0 | linear in wall radius between them |
| Hot-wall thickness t | above 0 | |
| Wall conductivity k_w | above 0 | one mean value |
| Channel roughness | 0 or above | absolute; 0 is a smooth wall |
| Gas-side wall temperature limit (optional) | above 0 | |
| Stated coolant density, viscosity, conductivity | above 0 | only for a coolant with a stated cp (LIQ-9 K9) |
| Factor on Bartz's constant (optional) | above 0 | a LIQ-9 input; applies with or without a channel |

Everything else comes from LIQ-9's inputs (cooled area ratio ε_c, throat curvature, coolant, share, inlet temperature
and pressure), from LIQ-4 and from the LIQ-14 contour.

**The route switches the channel on.** Without a route nothing here exists and LIQ-9 works as before, with its stated
wall temperature. With a route:

- the stated wall temperature does not apply and is left out of the record;
- the flux rows and the heat load of LIQ-9 come from the computed wall temperature;
- the coolant outlet pressure comes from the computed loss and not from LIQ-6's term;
- a LIQ-14 contour is needed. An unfinished contour or channel leaves the heat load Unresolved; nothing falls back.

[SP] Table I (p. 5) lists eleven production chambers. Their routes are the four above, and helical ones, which are not
modelled.

## 3. Model

One-dimensional and steady. At each station three resistances stand in series between gas and coolant.

### 3.1 Gas side

LIQ-9's flux at the local wall temperature: `q = c_B h_g(T_wg) (T_aw − T_wg)`. c_B is the stated factor, or 1.

**Why a factor is offered.** VAL-2 found NASA's measured flux at 967 psia 2.2 times below the correlation at the throat
and about 2 of that in the constant; [RL10] p. 120 raises the constant by 1.08 for its engine. The constant is the
least certain number in the chain and depends on the injector. LIQ-9 keeps 0.026 as printed. The designer who has a
measurement may state a factor, and the record shows it. This program proposes no value.

### 3.2 Wall

`q = k_w (T_wg − T_wc)/t`. The wall is thin against its radius, and the heat flows straight through it.

### 3.3 Coolant side

Two equations, chosen by the coolant *(changed on 2026-12-27 by the owner's order, after [V3_SOURCES.md](V3_SOURCES.md) §4;
until then every coolant had the second)*. G = ṁ/(N_p A) is the mass flux of one of the N_p channels of a pass.

**Hydrogen, and methane since 2026-12-31** ([METHANE_COOLANT_SIDE.md](METHANE_COOLANT_SIDE.md)). NASA TN D-4332 (Taylor, 1968) p. 12, Eq. (20), fitted to ten investigations of hydrogen in heated tubes:

    h_c = 0.023 (k_b/D_h) (cp_b μ_b/k_b)^0.4 (G D_h/μ_b)^0.8 (T_wc/T_c)^−(0.57 − 1.59/(x/D))

The properties are those of the bulk, at T_c and the local static pressure. x/D is the length from the coolant inlet,
summed as ∫ ds/D_h because the channel's diameter changes; for a constant one it is the printed x/D. A second pass goes on
counting: the turn between passes is not an inlet. The report gives the equation for x/D of 3.4 to 252 (p. 12, Fig. 2);
below 3.4 the value at 3.4 is used, which is the lower one. The film state is not needed, so the hot wall may lie beyond
the fluid model.

**Every other coolant.** [RL10] pp. 120-121, Colburn's equation with properties at the film temperature:

    h_c = 0.023 (k_f/D_h) (cp_f μ_f/k_f)^0.4 (G D_h/μ_f)^0.8,   T_f = (T_c + T_wc)/2

k_f, cp_f and μ_f are at T_f and the local static pressure. No measurement of these coolants at a hot wall was
compared with it. Hydrogen's data leave this form above T_wc/T_c = 3.5 ([TN D-4332] p. 6), so the page warns there.

The channel is rectangular. Its width is what the rib leaves of the pitch, `w = 2π(r + t)/n − b` with n channels
around that station, its depth is d, and `D_h = 2wd/(w + d)`. The floor and both ribs give heat to the coolant. A rib
is a fin of thickness b whose outer end is insulated. From `k_w b θ'' = 2 h_c θ`:

    q · 2πr/n = h_c (T_wc − T_c) (w + 2 d η),   η = tanh(md)/(md),   m = √(2 h_c/(k_w b))

[SP] pp. 59, 61 asks for this two-dimensional effect and gives no formula; the fin is derived here.

### 3.4 Along the channel

With the wall area dS of a station shared by the n channels around it:

- energy: `ṁ d(h + u²/2) = q (N_p/n) dS`;
- momentum: `dp = −G du − f_D G²/(2 ρ D_h) ds`, with `ds = dS/(2πr)` and `u = G/ρ`.

The first term of the momentum equation is the acceleration of a coolant that gets lighter or enters a narrower
channel. f_D is Colebrook-White at the bulk state (`engineering.line`). It is a turbulent relation: below Re = 4000 the
channel is refused.

The stated inlet pressure is the pressure in the inlet manifold, at rest. The loss is from manifold to manifold, with
the exit's velocity head counted as kept. Losses in the manifolds, at the entrance and in the turn between two passes
are **not** in it.

The outlet temperature follows from the heat load and the outlet pressure, with the same enthalpy balance as in LIQ-9.

A coolant with stated properties is incompressible, and its enthalpy is `h = cp T + p/ρ` along the channel *(settled in
the code)*. With `h = cp T` alone it would cool down each time it speeds up, which a liquid does not do. LIQ-9's outlet
temperature keeps its own `T_o = T_i + Q/(ṁ cp)`; the two differ by the friction heat, `Δp/(ρ cp)`.

### 3.5 Routes

| Route | Passes |
| --- | --- |
| one, from the nozzle end | N channels, ε_c to the injector |
| one, from the injector | N channels, injector to ε_c |
| one and a half | N from the inlet at ε_i to ε_c, then N back to the injector. Behind ε_i there are 2N channels around the wall |
| two | N/2 from the injector to ε_c, then N/2 back |

Two passes that lie side by side have two wall temperatures at one station. The throat flux is then their mean, and the
highest wall temperature is the higher one. Heat conducted from one pass to the other through the rib is neglected.

### 3.6 Numbers

The stations are the LIQ-14 wall's Gauss points, one cell each with the point's weight as its wall area, so the wall
area is exactly the contour's. A cell's heat heats the second half of itself and everything behind. The wall
temperature of a station is the root of one monotonic equation, found with the project's bracketed root finder. A
station without area sits on the throat and one at the end of the cylinder, where LIQ-9's two flux rows are read.

Each pass also starts and ends with a station without area *(settled in the code)*. Without them the exit velocity was
that of the last cell's middle, and the loss converged only with the first power of the cell size. With them it
converges with the second. 32 points per piece of wall are used since V4 (16 before), and each row shows no more digits
than that grid carries ([V4_NUMERICS.md](V4_NUMERICS.md)). One channel adds 1 to 3 s to a Record action, and one cooled
with oxygen 5 to 10 s.

"Monotonic" holds for the heated-tube equation and for stated properties. With properties at the film temperature a coolant
near its critical pressure, here oxygen, can take less heat from a hotter wall, and then up to three walls balance the heat.
The hottest is used, and the highest wall's note says so when the search met a cooler one (V4 section 3).

## 4. What the channel refuses

| Condition | Why |
| --- | --- |
| No room for the channels: w not above 0 | the ribs are as wide as the pitch |
| A liquid coolant below its critical pressure with a wall above saturation | it would boil; there is no boiling model |
| A coolant inside the two-phase region | as LIQ-9 K10 |
| A coolant or film state beyond the fluid model's range | no data |
| Re below 4000 | the friction relation does not hold |
| The loss takes the whole pressure, or the coolant reaches its speed of sound | no steady flow |
| A wall that would be hotter than the gas side can heat | as in LIQ-9 |

## 5. What it leaves out, and which way that errs

- **Curvature of the channel.** [RL10] p. 121 multiplies h_c by `[Re (D_h/2R)²]^±0.05`: plus where the coolant is
  thrown against the hot wall, which is so at the throat, minus where it is thrown off it. [SP] p. 61 allows the
  increase for gases, advises against it for liquids, and asks for the decrease. Left out: the throat is computed too
  hot, and the bend between chamber and cone too cool.
- **A hot wall and a cold gas, for a coolant other than hydrogen.** The film equation carries the density of the cold bulk
  through G. For hydrogen that made the coefficient 1.7 to 2.9 times too high along most of the channel
  ([V3_SOURCES.md](V3_SOURCES.md) §4). For methane the size is UNKNOWN; the direction is the unsafe one.
- **Hydrogen near its critical point.** With an inlet between 1.29 and 3.65 MPa and below the temperature where cp peaks,
  only 40 % of 948 measurements lie within 25 % of the equation, against 87 % of 3674 elsewhere ([TN D-4332] p. 14).
- **Entrance effect**, for a coolant other than hydrogen: the coefficient is too low just behind the inlet.
- **Tubes.** A wall of round tubes has more hot surface than a smooth one ([RL10] p. 123). Table 2.4.1 there prints an
  effective 7200 in²; the smooth wall has about 4200 in².
- **Deterioration** of heat transfer near the critical temperature, coking and decomposition.
- **Conduction along the wall.** The peak at the throat is computed too sharp.
- **The gas side near the injector**, as in LIQ-9.
- [RL10] p. 13 and p. 123: experts put the accuracy of such a prediction at 10 to 20 %, and engines of one type differ by
  about 10 % in heat and pressure loss.

## 6. Ledger rows and warnings

Group **Cooling channel**, source gate LIQ-15, present only with a route. Stated: every input of §2. Computed:

| Row | Note |
| --- | --- |
| Channel width at the throat | |
| Wall temperature at the throat, gas side and coolant side | the hotter pass |
| Highest wall temperature, gas side and coolant side | and the A/A_t where it is |
| Coolant-side coefficient at the throat | |
| Pressure loss of the channel | manifold to manifold |
| Cooling-jacket loss in LIQ-6 | read there, for comparison; its source gate is LIQ-6 |
| Highest coolant velocity, and its Mach number there | Mach needs the fluid model |
| Lowest Reynolds number | |

LIQ-9's rows keep their names. With a channel the throat and cylinder fluxes are the solution's at those two stations, the
mean of the passes where there are two. The coefficient at the throat is that flux over `T_aw − T_wg`. The wall
temperature says Not applicable. The factor on Bartz's constant gets a row of its own when it is stated.

When the channel is incomplete or has no solution, the highest gas-side wall-temperature row says why in full and every
other row points to it.

The record also keeps the profile: for every station its pass, axial position, A/A_t, flux, both wall temperatures, coolant
temperature and pressure. The page draws it as a third view of the recorded concept, "Channel", with the stated wall limit
as a line.

| Warning | Condition |
| --- | --- |
| `WALL_OVER_LIMIT`, `WALL_LIMIT_NOT_STATED` | highest gas-side wall temperature against the stated limit |
| `JACKET_LOSS_DIFFERS` | the computed loss and LIQ-6's stated term differ by more than 1 %. The pump discharge is built on LIQ-6's |
| `COOLANT_TOO_FAST` | above Mach 0.3 ([SP] p. 62, gases); above 61 m/s for a coolant with stated properties ([SP] p. 62, liquids) |
| `COOLANT_SIDE_UNTESTED` | the film equation with a coolant-side wall above 3.5 times the coolant's temperature somewhere. A record made before 2026-12-27 with hydrogen says so too: it holds the old equation's numbers. Also the heated-tube equation with methane that enters below 289 K and below 130 bar |
| `COOLANT_NEAR_CRITICAL` | hydrogen's equation with an inlet between 1.29 and 3.65 MPa and below 42 K, where cp peaks at 3.65 MPa |
| `COOLANT_WALL_ABOVE_PUBLISHED_LIMIT` | coolant-side wall above 728 K with RP-1 (coking) or 589 K with A-50 (detonation), [SP] p. 62 |

LIQ-6 is not changed. The designer copies the computed loss into it.

**One correction to LIQ-10.** An expander's pump discharge is the coolant inlet pressure plus LIQ-6's losses ahead of the
jacket. LIQ-10 found those by taking the jacket's drop off LIQ-6's sum, and until now that drop was LIQ-6's own term. With
a channel it is not, so LIQ-6's term itself is now taken off. Without a channel the number is the same.

## 7. Record

Version 8 is written when a route or a factor on the constant is stated. The reader keeps 1 to 7.

## 8. Verification

1. **By hand**: one station with constant properties, worked outside the code; η from the fin equation.
2. **Limits**: a very thin, very conductive wall and a very good coolant give LIQ-9's heat at T_wg = T_c; a
   frictionless channel of constant area loses G² Δ(1/ρ); an unheated constant-density one loses f L/D · ρu²/2.
3. **Second method**: the march against an independent integration with ten times as many cells and another scheme.
4. **Conservation**: ṁ Δh equals the summed flux; total pressure falls; the passes' shares add up to the whole wall.
5. **Direction**: a thicker wall, a deeper channel and a lower flow each move the wall temperature and the loss the way
   they must.
6. **Every refusal and every missing input**, with its reason.
7. **Record** versions 1 to 8, the page, one Record makes one transport call.
8. **RL10A-3-3A**, report-only: the channel on the report's printed inputs, and the record before and after.
9. **Hydrogen's equation** (tolerances fixed before the code): one station worked by hand to 1e-6; at T_wc = T_c the
   film equation's value to 1e-12; the entrance term at x/D 3.4, 10, 50 and 200 by hand to 1e-12; the march against the
   independent integration of check 3 within its 2e-4; every other coolant unchanged to the last digit.

The report's engine is a pass and a half of 180 + 180 tubes. What the comparison (§10) states, and from where:

| Input | Value | From |
| --- | --- | --- |
| Tubes at the throat, behind the inlet | 180, 360 | p. 119 |
| Inlet manifold | 13.0 in behind the throat | Fig. 4.2.1 (p. 55) |
| Hot wall | 0.013 in | Table 2.4.1 (p. 5) |
| Rib | 0.026 in, two tube walls | the same |
| Tube height, outside | 0.42 in at the chamber, 0.30 in at the throat, 0.71 in at the end | Fig. D1 (p. 129), read at 600 dpi to about ±0.02 in. The channel's depth is this less two walls |
| Cross-section | rectangle | Fig. 4.2.1 shows straight sides and round ends; a rectangle is 6 % larger at the throat |
| Conductivity of the wall | 20 W/(m·K) | not in the report, which names type 347 steel (p. 119). [A supplier's page](https://www.goodfellow.com/uk/resources/aisi-347h-stainless-steel-properties-processing-applications/) prints 14 at 23 °C and 20 at 400 °C for 347H, without a source |
| Roughness | 4.6·10⁻⁵ in | p. 158, for the jacket's tubes |

One contradiction stays open. The figure's heights and 360 tubes give 1800 in³ of coolant (1410 in³ with elliptic tubes),
and 2080 in³ with the depth linear between the three points. Table 2.4.1 prints 966.1 in³ and Table 4.3.1 971.8 in³. So the
comparison is made twice: with the heights of the figure, and with all of them multiplied by 0.464, which gives the
printed volume. Neither was chosen by its result.

**A third source supports the printed volume (2026-12-31).** Tomsik's RECOP paper
([NTRS 19950002773](https://ntrs.nasa.gov/citations/19950002773), Fig. 10, p. 172) plots the design height and width of the tubes. At the
throat the height is about 0.14 in outside, where Figure D1 was read as 0.30. §10.3 has the result.

## 9. Decisions taken under delegation (2026-12-17)

| # | Decision | Alternative not taken |
| --- | --- | --- |
| K1 | the route switches the channel on, and the stated wall temperature then does not apply | two heat loads side by side on one page |
| K2 | the channel needs a LIQ-14 contour | a second geometry for LIQ-9's cones |
| K3 | Colburn with film properties, as NASA's own RL10 model. **Replaced for hydrogen on 2026-12-27** by TN D-4332's equation (owner's order) | a hydrogen-only correlation; bulk properties |
| K4 | no curvature factor | [RL10]'s, which [SP] advises against for liquids |
| K5 | constant rib thickness, depth linear in radius | constant width and varying ribs; a depth at every station |
| K6 | four routes | one pass only. Every tubular engine in [SP] Table I has more than one pass, except NERVA |
| K7 | an optional factor on Bartz's constant, shown in the record | a fitted constant; no factor |
| K8 | LIQ-6's jacket loss is compared, not replaced | feeding it back, which would change LIQ-6 and the pumps behind the designer's back |
| K9 | boiling refused | a boiling model |
| K10 | manifolds and the turn are left out and named | an assumed loss coefficient |
| K11 | limits for coking and detonation as [SP] prints them, as warnings | as refusals |
| K12 | the profile is kept in the record | computed again on loading, which would need CEA and CoolProp |

## 10. The RL10A-3-3A, before and after

### 10.1 With hydrogen's own equation (since 2026-12-27)

Printed inputs, RocketForge over NASA TM-107318. The coefficient is the only thing exchanged; nothing was tuned.

| Quantity | Heights of the figure: film | hydrogen | Printed volume: film | hydrogen |
| --- | --- | --- | --- | --- |
| Jacket heat (7714 Btu/s; tests 7920) | +3.7 % | **-23.3 %** (5918) | +12.9 % | **-1.9 %** (7567) |
| Jacket pressure loss (195.7 psi) | -93.3 % | -94.7 % (10.3) | -55.6 % | -61.1 % (76.1) |
| Highest wall (1500.8 R; curves 1870 to 2060 R) | 2138 R | **3008 R** | 1871 R | **2325 R** |

In the recorded concept, at the figure's heights: jacket heat -26.6 % (was -0.8), jacket exit temperature -21.2 % (was
+0.6), turbine exit temperature -24.4 % (was -3.5), turbine flow -25.4 % (was -40.6), turbine specific work +28.8 % (was
+63.7).

**The figure's heights fit worse now, and that is reported and not mended.** The good heat of §10.2 came from a coefficient
that was too high in a passage that was too large; §10.2 already called it partly luck.

**The passage that gives the printed loss.** §10.2 found that the loss needs about 0.35 of the figure's height. There:

| At 0.35 of the figure's height | film | hydrogen | Report |
| --- | --- | --- | --- |
| Pressure loss | 202.8 psi | 180.6 psi | 195.7 |
| Jacket heat | 8929 Btu/s | 8083 Btu/s | 7714; tests 7920 |
| Highest wall | 1787 R | 2131 R | curves 1870 to 2060 |

With hydrogen's equation one passage brings loss, heat and wall near the report together; the heat is 2 % above the tests.
This is an observation and not a proof: the height is inferred from the loss, and the curvature factor and the silver throat
are still out. Nothing was set from it.

Smaller effects, at the figure's heights: a wall conductivity of 14 W/(m·K) gives 3219 R and 25 gives 2876 R. A smooth wall
loses 8.5 psi and ten times the printed roughness 15.8 psi.

### 10.2 With the film equation (2026-12-17 to 2026-12-27)

`run_rl10_comparison()`, RocketForge over NASA TM-107318, minus one. "Before" is LIQ-14 (§12 there). Nothing was tuned, and
no factor on Bartz's constant is stated.

| Quantity | Before: one stated wall temperature | Channel, heights of the figure | Channel, printed volume |
| --- | --- | --- | --- |
| Jacket heat, printed inputs | -8.1 % | **+3.7 %** | +12.9 % |
| Jacket pressure loss (195.7 psi) | stated | **-93.3 % (13.1 psi)** | -55.6 % (86.8 psi) |
| Highest wall temperature (1500.8 R) | stated | **+42.4 % (2138 R)** | +24.7 % (1871 R) |
| Jacket heat, recorded concept | -12.3 % | -0.8 % | |
| Jacket exit temperature, recorded | -9.3 % | +0.6 % | |
| Turbine exit temperature, recorded | -9.3 % | -3.5 % | |
| Turbine flow, recorded | open: 7.1 % short of coolant | -40.6 % | |
| Turbine specific work, recorded | open | +63.7 % | |

No other row of the comparison moved. The engine tests give 7920 Btu/s at this mixture ratio; the channel gives 8003.

**The heat is no longer low.** One wall temperature for the whole wall was what LIQ-9 lacked, as VAL-1 §7.1 said. With the
wall computed at the figure's heights, the heat lies within 4 % of NASA's model and about 1 % of the tests. With the
printed volume it is 13 % high. Engines of this type differ by about 10 % (p. 123), so the small number is partly luck. The
throat flux peaks at 17.2 Btu/(s in²), 19.0 with the printed volume; Figure D4 (p. 131) shows 19 to 21.

**The wall temperature has no single reference.** Table 6.1.1 prints 1500.8 R as the maximum. Figure D5 (p. 131) plots a
maximum near 2060 R for the RTE code, 2000 R for Pratt & Whitney's and 1870 R for the same system model. The channel's 2138 R
at the figure's heights is above all of them, as it should be with the curvature left out (§5). The conductivity carries
much of it: 14 W/(m·K) gives 2365 R and 25 gives 2012 R. The silver insert at the 3-3A's throat (Figure 4.2.1, p. 55) is
not in the channel.

**The pressure loss is not settled, and the passage area is why.** Three things were tried, to find the cause and not to
choose a value:

- Roughness is not it. A smooth wall gives 10.9 psi and ten times the printed roughness 20.0 psi.
- The loss rises steeply with a smaller passage: 22 psi at 0.8 of the figure's height, 45 at 0.6, 133 at 0.4. The printed
  loss needs about 0.35, which is 2.8 times the mass flux.
- Figure D6 (p. 132) shows the same from the other side. Nearly all of NASA's loss falls between 5 in behind the throat
  and 1 in ahead of it, so its model also has a mass flux there of about 2.7 to 3 times that of the figure's tubes.

The report prints no passage area. Figure 4.2.1 (p. 55) calls the tubes "booked" and draws them taller than wide; what that
leaves open at the throat is UNKNOWN. Nothing was set from this reading.

**What it means for a design.** The computed loss is only as good as the passage's dimensions at the throat: 20 % less
height is 70 % more loss. In the record the error goes straight into the turbine, which here gets 1013 psia in place of
813.8 and needs 40 % less flow. The record names it: `JACKET_LOSS_DIFFERS`.

### 10.3 With the heights of RECOP's Figure 10 (2026-12-31)

An observation; no code uses it. Outside heights read as 0.195 in at the chamber, 0.14 at the throat and 0.34 at the end, with
the channel's straight depth between them. The figure's step at the inlet is not in the channel. Hydrogen's equation.

| Quantity | Channel | Reference |
| --- | --- | --- |
| Coolant volume | 940 in³ | 966 printed |
| Jacket heat | 7693 Btu/s | 7714; tests 7920 |
| Highest wall | 2249 R | curves 1870 to 2060 |
| Pressure loss | 100 psi | 195.7; RECOP 256; its engine tests 260 to 280 |

A reading error of 0.01 in at the throat moves the loss to 84 or 123 psi, the heat by 0.8 % and the wall by 60 R. So the
passage area explains the heat. **The pressure loss stays about half of the reference and is open**; it is not to be trusted
for a tubular engine. The wall is hotter than the curves, with the curvature factor and the silver throat left out.

## 11. Tests

`tests/engineering/test_cooling_channel.py` holds the checks 1 to 6 of §8. The march agrees with an independent
fourth-order integration to about 3 parts in a million in heat and coolant temperature, and 20 in pressure loss.
`tests/application/test_engine_channel.py` marches the same channel from the upstream records and checks every row,
every missing input, the warnings, the record and what the schematic and the animation do with it.
`tests/application/test_rl10_comparison.py` checks the tubes by hand and runs the comparison for structure only. 66
faults were planted, one at a time, on 2026-12-17; 62 were caught, and the four missed ones (the friction of a pass that ends inside a
cell, the coolant share, one curve per pass, the page's route box) got their own checks and are caught now.
For hydrogen's equation (2026-12-27) 20 more were planted, and all were caught.

## 12. Left for others

- The cooling scene of the Engine Animation page (`engine_scene_service.py`) says that the wall temperature is stated, that
  the wall thickness is not in the model and that the flow direction is not known. With a channel the three are wrong. The
  scene still draws, with "Not applicable" for the wall temperature.
- The passage area at the RL10's throat (§10).
