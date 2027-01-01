# Changelog

All notable changes to this project are documented here. Format loosely
follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); this
project does not yet follow strict Semantic Versioning (Engine Design mode
is not feature-complete, so a 1.0.0 would overstate it — see
[Known limitations](README.md#known-limitations)).

## [Unreleased]

### Added
- Engine Concept: checks between the phases of one record. New warnings name a stated density that is not the propellant's,
  a pump inlet where the propellant boils, a pump or jacket inlet colder than the storage, a jacket above the tank supply
  of a pressure-fed engine, and a dumped exhaust with more Isp than its heat allows. Two new rows give the vapour pressure
  and density of each propellant as stored. No computed value changes. See
  [docs/engineering/design/V1_PHASE_AGREEMENT.md](docs/engineering/design/V1_PHASE_AGREEMENT.md).
- Engine Concept, **Export…**: a recorded concept as files for CFD and other programs. The wall (points and exact curves), the
  conditions on its edges, the gas, the nozzle wall pressure and the cooling channel, as CSV and JSON in one new folder. Every
  rebuilt table is checked against the record, and the manifest names what is absent and why. See
  [docs/engineering/design/LIQ18_ANALYSIS_PACKAGE.md](docs/engineering/design/LIQ18_ANALYSIS_PACKAGE.md).
- **Changed result:** the cooling channel uses NASA TN D-4332's equation for hydrogen (measurements to a wall-to-coolant
  ratio of 27.6) in place of the film-temperature equation, which was about twice too good on a hot wall. Walls come out
  hotter and the jacket heat lower. Every other coolant keeps the film equation, with a warning above a ratio of 3.5.
  A record made earlier with hydrogen keeps its numbers and gets that warning. See
  [docs/engineering/design/LIQ15_COOLING_CHANNEL.md](docs/engineering/design/LIQ15_COOLING_CHANNEL.md) §3.3.
- LIQ verification, phase V3: every public function of the LIQ physics has a stated source or derivation, and seven more
  functions name their page and equation. The records that called parts of Sutton & Biblarz unread are corrected. See
  [docs/engineering/design/V3_SOURCES.md](docs/engineering/design/V3_SOURCES.md).
- Source metadata: eleven engineering functions name the page and equation they implement, with the decorators of
  [YKN](https://github.com/ayberkdt/YKN) (one copied file, no dependency). No computed value changes. See
  [docs/engineering/SOURCE_METADATA.md](docs/engineering/SOURCE_METADATA.md).
- Reference Cases workspace (Reference family): DB-4C's four 1985 TDK points, each with its printout, run
  inputs, step A (the printout beside NASA CEA) and step B (RocketForge's constant-gamma reduction beside CEA) in
  separate panels, one point at a time, with every declaration visible. It computes only on an explicit Run.
  Differences are signed and name their operands; none is styled or judged. See
  [docs/engineering/design/DB4C_IDEAL_REFERENCE_DISPLAY.md](docs/engineering/design/DB4C_IDEAL_REFERENCE_DISPLAY.md).
- Reference cases, DB-4C: the SSME current design at 109% as the 1985 TDK program printed it (NASA-CR-178740), held as
  an independent code. Three quantities are recorded: the chamber temperature and the vacuum Isp, shifting and frozen
  at the chamber. A hand-run report compares them with CEA at the same point without a verdict, and separately shows
  RocketForge's constant-gamma reduction against CEA as a model difference. No row compares RocketForge with the
  printout directly. A second point from the same report, its enlarged-throat design study at 3010 psia and area
  ratio 69.5, is compared the same way and is linked to no catalog configuration, and so is a third, the RL-10 OTV
  test engine from the TDK manual's own sample (NASA-CR-178628) at 394.3 psia and area ratio 205.03, and a fourth,
  the manual's second sample, Rocketdyne's prototype Advanced Space Engine at 2287 psia and area ratio 400.7148. The comparison
  units gain degrees Rankine and lbf·s/lbm, both exact. No regression reference is
  added, and no engine evidence or catalog entry changes.
- Reference engines, DB-4B: an engine-level Isp ratio that puts a printed engine Isp beside RocketForge's ideal Isp under
  both gamma bases. It is a report-only reading with no verdict or tolerance, and it is not a thrust-chamber efficiency.
  J-2 and J-2S are the only eligible engines. No regression reference is added.
- Reference engines, DB-2B Wave 5: the assertion backlog is closed. All 62 undecided assertions on 10 engines are now
  decided: 6 ship and 56 are recorded with the reason they do not. The 6 are one new configuration, the RS-68's
  1999 performance baseline from before first flight, taking the catalog from 21 to 22 and the assertions from 189
  to 195. It is not a regression reference and ships no mixture ratio, because the slide prints no direction. The
  owner reviewed the slides' rights reading and kept the NK-33 slides withheld.
- Reference engines, DB-2B Wave 4: four configurations from US design and test documents (RL10A-3-3, LR91AJ-11,
  H-1 at the 200K rating, F-1A), taking the catalog from 17 to 21 and the assertions from 156 to 187. None is a
  regression reference. RL10A-3-3 ships two design-estimate chamber pressures, each at its printed station, and
  no mixture ratio ships without a printed direction. The owner reviewed the three new sources' rights readings.
- Reference engines: two weights now ship by owner decision, each for one configuration and with its definition
  recorded as not printed: 18,616 lb for `CFG-F1` and 7,750 lb for `CFG-RS25-SLS`.

### Fixed
- Engine Concept, cooling channel: the narrowest station is found with the wall thickness counted, so a channel with no room
  is refused by its width, not as a "two-phase region near 0.0 K". An area ratio for the end of the cooled wall that is not
  a number is refused; before, it was read as a wall cooled only to the throat. No value of a valid design changes.
- Engine Concept, injector: no warning that one hole is larger than required when it is exactly large enough.
- Thermochemistry, every page that uses a chamber or drive gas: soot is counted as a solid. The product list for
  carbon/hydrogen/oxygen held graphite among the gases, and NASA CEA then took it for a gas and still reported
  convergence. Fuel-rich LOX/RP-1 and LOX/CH4 gases change (LOX/RP-1 at O/F 0.4 and 100 bar: 15 % by mass of soot before, 36 % now);
  chambers near their usual mixture ratio do not. Record gas-generator and staged-combustion engines on a hydrocarbon
  fuel again. Very fuel-rich LOX/LH2 can now condense water.
- Gas constant with solids or liquids in the flow, solid propellants included: it is taken from the moles of gas alone,
  so that p = ρRT holds. Fuel-rich NTO/MMH and NTO/A-50, refused before, now solve.
- F-1 comparison: the turbine power is 8 % above the print, not 49 %. The earlier explanation, a gas that is not in
  equilibrium, is withdrawn.
- Engine Concept: jacket heat that the wall cannot give is no longer taken into the chamber. The coolant cannot leave
  hotter than the wall, and the new row **Most heat the coolant can take** says how much that is. Above it, or while it
  is not known, the rows for the propellants as injected are Unresolved, a preburner burns the coolant without that heat
  and an expander's turbine has no inlet temperature. Before, a small engine could show an Isp far too high with no
  warning. Record such engines again.
- Engine Concept, three missing warnings: a coolant that leaves the jacket below the pressure its preburner needs, a
  coolant that enters the jacket above the discharge pressure of a gas-generator engine's pump, and a coolant that enters
  colder than its pump delivers it.
- Control Surfaces and the controlled flights: a fin with an aspect ratio below 0.577 above Mach 0.5 is refused, and a
  flight stops there, because the relation for the centre of pressure has no valid value. Before, it could put the
  centre of pressure many chords ahead of the fin, or stop with an internal error.
- Fin Design: the sized span no longer depends on the span stated first. A target that was refused from a large stated
  span is now found.
- Vehicle Sizing: with a vacuum exhaust velocity stated and a site above sea level, the rocket lifts off with the stated
  thrust-to-weight ratio. Before, it flew with more (3.08 for a stated 3.0 at 1500 m). A new row shows the thrust there.
- Flight Dispersion: the shares below 1 calibre and below the least rail speed count the flights that stopped at the edge
  of the aerodynamic data too. Before, they were left out, and the shares could be far too high.
- Fin Actuators: a stepper that only lags under its load is no longer reported as having lost a step.
- Vehicle Stability: a negative pitch inertia of the propellant is refused.

### Changed
- Tests of the liquid-engine relations: each function's evidence is classed, its units are checked by scaling, and the tests
  were tried against faults put into the code. New tests cover what passed. See
  [docs/engineering/design/V2_TEST_AUDIT.md](docs/engineering/design/V2_TEST_AUDIT.md).
- Engine Concept: a liquid-hydrogen pump whose inlet temperature is stated now takes the real propellant's work in the
  power balance of every cycle, in place of a constant density. This changes the computed power of such engines; record
  them again to get the new values. Other propellants are unchanged. See
  [docs/engineering/design/T2_REAL_HYDROGEN_PUMP_WORK.md](docs/engineering/design/T2_REAL_HYDROGEN_PUMP_WORK.md).
- Reference engines: the regression-candidate check no longer counts a recorded vacuum and a recorded sea-level thrust
  or Isp as a disagreement. No configuration's status changes, and the candidates stay J-2 and J-2S. No hard regression
  is accepted, as before.
- Simplification R3 closed (R3-A to R3-F). R3-E measured start-up and test-suite performance and
  changed no code. Providers stay lazily loaded by owner decision: NASA CEA and CoolProp are loaded
  only when a workspace that needs them is first opened, as before.
- Simplification R3-D (interface code only): the Inspector of the two evidence workspaces, the
  calculators' reference-check table, the grouped result readout and the tables' reference
  comparison panel are now four shared components instead of copies in each page. Pages look and
  behave as before.
- Simplification R3-C (code only): 73 of the 103 hand-written property getter/setter/`Property`
  triples in the seven compressible-flow controllers are now one `stored_property(...)` line each.
  The QML-visible surface is unchanged and pinned by a test against the pre-refactor capture; no
  page, value or signal changes.
- Simplification R3-B:
  - Side panels that were empty, or only said "Shown with a result", before a result are hidden until
    there is one; the inputs use the width. Repeated "Nothing is computed until you do" sentences and
    the status bar's stateless warning dot are removed.
  - Fluid Properties and Line take pressure in Pa, bar or MPa, from the same unit table as
    Thermochemistry. Values are still stored and solved in pascals; Pa stays the default.
  - Fixed: switching a pressure unit could show the value rounded at the old unit's decimals (0.35 MPa
    as "0"), and the next step then wrote a wrong pressure. Thermochemistry was affected too.
  - Fixed: a field's step was written at 3 decimals whatever the field showed, so a step in MPa landed
    on a 1 kPa grid. It is now written at the field's own precision.
- Simplification R3-A, see
  [docs/design/ROCKETFORGE_R3_SIMPLIFICATION_AUDIT.md](docs/design/ROCKETFORGE_R3_SIMPLIFICATION_AUDIT.md):
  - The Compare, Charts and Gas Properties placeholder pages are removed. No status bar says
    "mock data" any more; the Equation Library states that it holds reference relations.
  - When a Liquid Engine or Propulsion System page is blocked by an upstream result that is missing,
    stale, refused or mismatched, its message now has an "Open <page>" button. The button only
    navigates; nothing is solved.
  - Oblique Shock opens on its Relation chart, like every other compressible-flow page.
  - Home describes every family, including Propulsion System.
  - Navigation families name their pages by key; unused navigation lists and three unused QML visuals
    are deleted.

### Added
- Design-chain strip (R3-F): every Liquid Engine and Propulsion System page shows its chain's five
  steps under the header, each marked Done, Stale or Not run (the requirement: Stated or
  Incomplete), with the current page highlighted. A refused or incomplete result shows its page's
  own label ("Refused", "Computed · incomplete"), and a trade with no candidate that solved shows
  "No usable candidate", in the warning colour, never Done. A step opens its page; nothing is run or
  solved.
- Reference engine regression acceptance (DB-4A): a read-only review of every current `REGRESSION_CANDIDATE`
  (J-2 230K, J-2S), quantity by quantity, against RocketForge's ideal performance model.
  - **Accepted:** 0 hard regressions, 0 validation comparisons and 0 efficiency comparisons.
  - **Why:** the candidates' thrust and Isp are delivered engine ratings, the model is ideal, the engine
    mixture ratio is not the thrust chamber's, and the Isp basis and engine size are not recorded.
  - **Usable as model inputs:** chamber pressure (nozzle stagnation) and area ratio.
  - No solver is run, nothing is calibrated, and the evidence corpus is unchanged. `REGRESSION_CANDIDATE`
    stays eligibility only.
  See [docs/engineering/design/DB4A_REFERENCE_ENGINE_REGRESSION_ACCEPTANCE.md](docs/engineering/design/DB4A_REFERENCE_ENGINE_REGRESSION_ACCEPTANCE.md).
- Reference engine corpus, DB-2B Wave 3 (Japan, Europe, China). Ten targets were evaluated against the
  frozen admission rules: LE-7, LE-7A, LE-9, Vulcain, Vulcain 2, Vinci, YF-75, YF-75D, YF-100 and YF-77.
  - **Ships:** one configuration, the LE-7 as a US panel described it in 1990, with its architecture only
    (LOX/LH2, staged combustion).
  - **Withheld:** every other target. Its primary sources carry copyright notices or restrictive terms, or
    its figures sit in open epoch conflicts.
  - **Owner decisions (2026-10-12), recorded literally:** the MEXT-hosted NASDA 1997 table is not cleared
    for shipping; the 1990 review table-mates and secondary performance values stay withheld; the rights
    reading of the newly shipped NTRS source is accepted as owner-reviewed. Nothing more is released.
  - **Earlier records:** every record shipped before is unchanged.
  See [docs/engineering/design/DB2B_WAVE3_JAPAN_EUROPE_CHINA_CORPUS.md](docs/engineering/design/DB2B_WAVE3_JAPAN_EUROPE_CHINA_CORPUS.md).
- Reference Engines (DB-3A): a read-only workspace in the **Reference**
  family over the curated, source-backed reference engine database.
  - Find a configuration by name, designation, family or alias, and filter by
    capability status or recorded cycle.
  - Read values as printed, with their conditions; an unknown condition stays
    unknown.
  - See the five capabilities one by one (regression candidate is eligibility
    only), and what the performance reference lacks.
  - Read a RocketForge drawing of each shipped topology graph: original or
    third-party reconstruction, its omissions, and engine versus stage or
    vehicle ownership. Positions are presentation only.
  - Inspect each source's authority and rights separately.
  - Nothing is edited or solved, and no record drives a design or a solver.
  See [docs/engineering/design/DB3A_REFERENCE_ENGINE_DATABASE_UI.md](docs/engineering/design/DB3A_REFERENCE_ENGINE_DATABASE_UI.md).
- Build identity. Every package names the commit it was built from: in
  `rocketforge_build.json` beside the executable, in the executable's own
  version resource, and in Settings, which shows the build and offers **Copy
  build info**. A source run calls itself development (`[DEV <commit>]`); a
  package with no readable identity calls itself unknown, never current.
  `build_exe.bat` is the one build: it refuses a dirty or unpushed tree and
  any PySide6 other than the pin, and verifies the package by running it.
  See [docs/engineering/release/BUILD_AND_LAUNCH.md](docs/engineering/release/BUILD_AND_LAUNCH.md).
- Solid propellant thermochemistry: multi-component solid formulations
  solved to NASA CEA HP chamber equilibrium, with gas and condensed products
  and full provenance. Custom reactants require a formula, a heat of
  formation, a reference temperature and a source; no binder presets are
  shipped. NASA RP-1311 Example 5 is included as the reference case. See
  [docs/engineering/design/SOLID_PROPELLANT_PHASE1.md](docs/engineering/design/SOLID_PROPELLANT_PHASE1.md).
- CEA equilibrium characteristic velocity (c*) for solid formulations,
  shown with its limitations. It is not a motor Isp. Frozen c* is refused.
- Engine Requirement (LIQ-2): a page under **Liquid Engine** that records a
  liquid-engine requirement. It holds target thrust, the design environment
  as an ambient pressure, burn time, and preferences for the propellant pair
  (a LIQ-1 catalogue pair, or Auto), chamber pressure, O/F, feed architecture,
  power cycle (pump-fed only) and design priority. It is design intent only.
  Editing it solves nothing, and Auto choices stay open. Cycles, full-flow
  staged combustion included, are recorded as intent with no model behind
  them. The record round-trips as versioned JSON. See
  [docs/engineering/design/LIQ2_ENGINE_REQUIREMENT.md](docs/engineering/design/LIQ2_ENGINE_REQUIREMENT.md).
- Propellant Trade (LIQ-3): compares the liquid propellant catalogue pairs
  for the current engine requirement at a stated operating point. The
  comparison runs through the accepted NASA CEA chamber and RocketForge
  ideal-performance chain. It reports chamber temperature, molar mass, both
  gammas and c*. With a stated area ratio it also reports Cf, c_eff and Isp
  at the design ambient, plus total, oxidiser and fuel mass flow and the
  propellant consumed. Auto values in the requirement are never filled in,
  and nothing is scored. The user chooses a pair and can write it back to the
  requirement. Only Run trade solves. See
  [docs/engineering/design/LIQ3_PROPELLANT_TRADE.md](docs/engineering/design/LIQ3_PROPELLANT_TRADE.md).
- Thrust Chamber Sizing (LIQ-4): sizes the ideal thrust chamber and nozzle at
  the candidate selected in the propellant trade. The nozzle design input is
  an explicit Ae/At: the trade's own, or one stated for the sizing. It reports
  total, oxidiser and fuel mass flow; throat and exit area and diameter; c*,
  Cf (momentum and signed pressure terms), c_eff and Isp at the design
  ambient; the exit state; and momentum, pressure and total thrust with the
  closure against the target. The trade's chamber case is replayed through
  the accepted CEA path and must reproduce the trade's recorded numbers bit
  for bit. The ideal model's refusals and overexpansion notes pass through
  unchanged. Only Size solves. No chamber geometry, L*, injector, feed,
  cooling or cycle. See
  [docs/engineering/design/LIQ4_THRUST_CHAMBER_SIZING.md](docs/engineering/design/LIQ4_THRUST_CHAMBER_SIZING.md).
- Combustion Chamber Geometry (LIQ-5): extends an accepted sizing's throat
  upstream to a cylindrical chamber with a conical convergent, from a stated
  L*, contraction ratio Ac/At and converging half-angle. None of the three
  has a default. It reports chamber volume (L* · At, injector face to
  throat), chamber area and diameter, convergent length and volume, cylinder
  length and volume, injector-face-to-throat length, and the closures. The
  convergent uses the exact frustum volume: Sutton Eq. 8-8 is printed
  without its factor 1/3. A convergent larger than the chamber volume is
  refused, with the smallest L* that would fit. Ac/At below 3 and L*
  outside Sutton's typical range are advisories, not limits. Only Compute
  computes. No injector, pressure loss, cooling, structure or cycle. See
  [docs/engineering/design/LIQ5_COMBUSTION_CHAMBER_GEOMETRY.md](docs/engineering/design/LIQ5_COMBUSTION_CHAMBER_GEOMETRY.md).
- Injector & Feed Pressure (LIQ-6): takes an accepted sizing's oxidiser and
  fuel flows. For each branch it gives the total injector orifice area,
  A = ṁ/(Cd√(2ρΔp)), and the injection velocity, v = Cd√(2Δp/ρ) (Sutton
  §8.1, Eqs. 8-1, 8-2, 8-5). Optionally it splits the area into equal holes
  from a stated count or diameter, reporting the exact count, the whole-hole
  count and the Δp that whole count gives. Δp, Cd and density have no
  default. Density is stated, or taken from the validated CoolProp model for
  LOX, LCH4 and LH2 at the stream temperature and p1 + Δp. That model is
  liquid-phase only, so a supercritical inlet is refused with its reason. The
  pair closes O/F (Eq. 8-3) and total flow against LIQ-4. Each branch also
  has a pressure ledger (Sutton Eqs. 10-7, 11-6, 11-7). It holds chamber
  pressure, injector Δp, feed line, valves, cooling jacket, dynamic head ½ρv²
  (stated or from a line diameter), other losses and margin. Each term is
  stated, not applicable or unresolved, and unresolved is never zero. The
  ledger always gives the minimum known upstream pressure, and gives the
  required pressure only when it is complete. Δp/p1 is shown as
  stability-relevant; stability is not evaluated. Sutton's §8.9 worked example
  prints areas √2 larger than its own Eq. 8-2; the equations are followed and
  the discrepancy is recorded. Only Compute computes. No element design,
  atomization, efficiency, stability, pumps, tanks, cooling channels or cycle.
  See
  [docs/engineering/design/LIQ6_INJECTOR_FEED_PRESSURE.md](docs/engineering/design/LIQ6_INJECTOR_FEED_PRESSURE.md).
- Propellant Inventory (SYS-1): the first page of a new **Propulsion System**
  family, for the stage around the engine. It takes an accepted LIQ-4
  sizing's oxidiser and fuel flows and the LIQ-2 burn time, read through the
  trade that sizing extends. Per branch it keeps a mass budget: usable
  ṁ × t, available (usable plus stated transients, chill-down, other
  allowances and reserve), residual, and loaded (present plus boil-off). The
  residual comes from a stated expulsion efficiency η, with
  present = available/η, or from a stated tank residual and trapped-line mass
  (Sutton §6.2, §11.1, Example 11-1). The reserve is a stated mass or a stated
  fraction of the usable mass. No η, reserve, trapped-line mass, boil-off,
  transient or chill-down mass has a default. Unresolved is never zero: the
  loaded mass waits on it, and the minimum known load is given instead. No
  gas-generator or other cycle flow is added. Stale, refused or mismatched
  upstream results are refused. The record round-trips through versioned,
  fingerprint-checked JSON, and only Compute computes. See
  [docs/engineering/design/SYS1_PROPELLANT_INVENTORY.md](docs/engineering/design/SYS1_PROPELLANT_INVENTORY.md).
- Tank Geometry & Packaging (SYS-2), in **Propulsion System**: from a
  complete SYS-1 inventory, each branch's tank holds its loaded mass as
  liquid at a stated storage density, or the validated LOX/LCH4/LH2 liquid
  model at a stated storage temperature and pressure. With a stated ullage
  (a fraction of the tank, or a volume), V_tank = V_liquid/(1 − u) or
  V_liquid + V_u. The internal geometry is a sphere, or a cylinder with two
  hemispherical or ellipsoidal domes (half spheroids, k = h/R stated,
  0 < k ≤ 1). A cylinder is fixed by a stated diameter, which solves the
  barrel length, or a stated total length, which solves the radius by
  bracketed Brent on its monotonic range. The result gives the volumes,
  fill fraction, dimensions, dome volume and height, and analytic internal
  surface area, with mass, ullage and geometric closures. A geometry that
  cannot hold the volume, or that exceeds a stated envelope, is refused. No
  shape, diameter or optimum is chosen. Internal geometry only: no wall,
  MEOP, mass, insulation, common bulkhead or boil-off. See
  [docs/engineering/design/SYS2_TANK_GEOMETRY_PACKAGING.md](docs/engineering/design/SYS2_TANK_GEOMETRY_PACKAGING.md).
- Propellant Management (SYS-3): from the current SYS-1 inventory and the
  SYS-2 tanks built on it, each branch states its management mode (settled
  free surface, diaphragm, bladder, piston, bellows or surface-tension
  PMD), its acceleration environment and its settling intent. Outlet
  coverage is a declaration with its basis, never a demonstration (Sutton
  §6.2). A settled free surface in low gravity with no settling is
  refused; an unstated environment is unresolved; low-gravity feed is never
  claimed from geometry. The expulsion efficiency and residual stay SYS-1's
  and are never assigned from a device type (Table 6-2 is qualitative). The
  liquid and gas volumes from loading to the end of the burn are booked
  and closed. Full slosh dynamics are not modelled. See
  [docs/engineering/design/SYS3_PROPELLANT_MANAGEMENT.md](docs/engineering/design/SYS3_PROPELLANT_MANAGEMENT.md).
- Tank Pressurization (SYS-4): regulated stored gas and blowdown per
  branch, with a perfect gas (Sutton §6.4, §6.5). The regulated mode applies
  Eq. 6-5 with explicit temperatures: mp = pp Vp/(R Tp),
  Tg = T0 (pg/p0)^((n−1)/n), V0 = mp R/(p0/T0 − pg/Tg). It reproduces
  Eq. 6-7 and Example 6-2 exactly under their conventions and reports the
  bottle mass, the residual gas, the end-of-burn regulator drop and an
  optional stated reserve. Blowdown evolves the SYS-3 ullage as pV^n =
  const, with the end-of-burn pressure and the margins. No gas, gas
  constant, exponent, temperature or pressure has a default. The required
  tank pressure is stated, or taken from the LIQ-6 ledger, and stays
  unresolved when that ledger is incomplete. Autogenous and warm-gas
  pressurization are recorded as intent only. Sutton's helium isentropic
  line in Example 6-2 prints 1.334 V0 where its equation gives 1.322; the
  equation is followed and the discrepancy pinned. Real-gas
  compressibility, heat transfer, boil-off, regulator dynamics and
  pressurant lines are not modelled. See
  [docs/engineering/design/SYS4_TANK_PRESSURIZATION.md](docs/engineering/design/SYS4_TANK_PRESSURIZATION.md).
- Feed Network (SYS-5): each branch's liquid line from the tank outlet to
  the injector inlet is an explicit series of components. Pipes use the
  Darcy friction factor of `engineering.line` (none in the transition band);
  local losses, valves and check valves use K ρv²/2 with K stated (no Cv
  conventions); filters and explicit losses take a stated Δp; static head is
  ρ a Δz with a stated sign convention; the velocity head ρv²/2 is the
  injector-inlet boundary; unknown components stay unresolved. The
  injector inlet needs the LIQ-6 terms downstream of it. LIQ-6's feed-line
  and valve terms are always replaced and recorded as excluded, the dynamic
  head and other terms are carried or replaced as stated, and carrying the
  dynamic head beside a velocity-head component is refused, so no loss is
  counted twice. The tank-outlet requirement is closed against each SYS-4
  tank pressure. Two-phase flow, cavitation and NPSH, transients, valve
  dynamics, pumps and cooling channels are not modelled. See
  [docs/engineering/design/SYS5_FEED_NETWORK.md](docs/engineering/design/SYS5_FEED_NETWORK.md).
- Atmosphere foundation (ENV-1): `rocketforge/physics/atmosphere`, a
  reusable, Qt-free atmosphere state contract with manual-pressure, vacuum
  and U.S. Standard Atmosphere 1976 sources. The Standard runs from -5 km to
  1000 km geometric, from its own equations and constants, with geometric and
  geopotential altitude kept distinct. ENV-1B adds the 80-86 km transition
  (Table 8) and the diffusive upper atmosphere: N2, O, O2, Ar, He and H
  integrated from the Standard's equations, with P = NkT. Above 86 km the
  Standard defines no speed of sound or viscosity, and the state says so
  rather than inventing them. Everything is checked against the Standard's
  printed tables, including composition at 15 heights to 1000 km. The Engine Requirement can now state an altitude as the
  source of its design ambient pressure. The requirement records it as
  intent, and the application layer resolves it. Trade and sizing read the
  resolved pressure, and an altitude gives the same results as the same
  pressure stated manually. Requirements without an altitude are unchanged,
  byte for byte. NRLMSIS 2.1 (ENV-2) is deferred: NRL licenses it for
  academic, non-commercial use only. No weather, flight condition or
  trajectory. See
  [docs/engineering/design/ENV1_ATMOSPHERE_FOUNDATION.md](docs/engineering/design/ENV1_ATMOSPHERE_FOUNDATION.md).
- Flight environment foundation (ENV-3): `rocketforge/physics/flight`, a
  Qt-free point-state calculation. From an atmosphere state and explicit
  inputs (geometric altitude, air-relative speed and, for the Reynolds number
  only, a characteristic length), it gives four quantities. Gravity is
  g = GM/r², r = R + Z, with WGS 84 GM and semi-major axis; there is no J2,
  latitude or rotation term. It also gives Mach number V/a, dynamic pressure
  ½ρV² and Reynolds number ρVL/μ. A quantity whose atmosphere ingredient is
  not defined has no value and carries the atmosphere's own reason. Above
  86 km there is no Mach or Reynolds number. In vacuum q = 0, and there is no
  Mach or Reynolds number. A manual pressure gives gravity only. The speed is
  relative to the air, and no wind is assumed inside the physics. Results
  round-trip through versioned JSON with provenance. No trajectory, drag,
  lift, losses, winds or UI. See
  [docs/engineering/design/ENV3_FLIGHT_ENVIRONMENT.md](docs/engineering/design/ENV3_FLIGHT_ENVIRONMENT.md).
- `rocketforge/comparison`: comparison against reference cases. Direct CEA
  and NASA printouts get a verdict; independent codes (PROPEP, EXPLO5) and
  experiments get differences only.
- `rocketforge/evidence/engines` (DB-1): the production schema for reference
  liquid-engine evidence. It is internal infrastructure, with no engine
  records, no UI and no solver use. It holds:
  - family, variant, configuration and operating point, with no value
    inheritance between levels;
  - typed assertions with value kinds (a limit is not an operating value) and
    structured conditions, including chamber-pressure basis and measurement
    station;
  - sources with an access state and a content hash;
  - rights records that keep a host's statement and a printed notice when
    they disagree;
  - conflicts that reference claims and never average them;
  - topology graphs with typed edges (flow, shaft, gear, linkage, actuation,
    electrical), explicit completeness, and schematic provenance (an original
    drawing or a third-party reconstruction).

  Strict versioned JSON, schema version 1. Adds `MissingReason.ACCESS_BLOCKED`.
  See
  [docs/engineering/design/DB1_REFERENCE_ENGINE_EVIDENCE_SCHEMA.md](docs/engineering/design/DB1_REFERENCE_ENGINE_EVIDENCE_SCHEMA.md).
- Reference engine seed corpus (DB-2A): the initial verified seed corpus of
  three engine configurations, shipped as data in
  `rocketforge/data/evidence/engines/reference_engines.json`. The three are
  the J-2 at the 230,000 lb rating (MR 5.5 calibration point), the
  RL10A-3-3A at 475 psia and O/F 5.0, and the Apollo SPS engine (AJ10-137)
  in its Block I configuration. It is not a complete engine database. The
  J-2 thrust and the SPS Block I chamber pressure, thrust and specific impulse
  ship by recorded owner decision for their own configuration only, while the
  research conflicts behind them stay open.
  - Every value, graph element and source was promoted one by one from the
    DB-0.5 research through a reviewable manifest
    (`tools/reference_engines/db2a_manifest.py`) and gates that refuse
    unopened sources, unsettled rights, open conflicts, inferred values and
    filled-in conditions. The application reads only the shipped file.
  - `rocketforge.evidence.engines.admission` states what a shipped corpus
    must satisfy beyond the schema. `rocketforge.evidence.engines.capabilities`
    answers five questions per configuration: identity, architecture,
    performance reference, topology and regression candidate. A regression
    candidate is eligibility only; no regression is accepted.
  - `rocketforge.application.analysis.reference_engine_catalog` is a
    read-only backend over the corpus, with no UI, no provider and no solve.
    The package verifier also loads the packaged corpus.

  See
  [docs/engineering/design/DB2A_VERIFIED_REFERENCE_ENGINE_SEED_CORPUS.md](docs/engineering/design/DB2A_VERIFIED_REFERENCE_ENGINE_SEED_CORPUS.md).
- Reference engine corpus, DB-2B Wave 1: the curated, verified reference
  corpus grows from 3 to 11 engine configurations: J-2S, F-1, H-1 188K
  (Saturn I SA-10), the LM descent engine (final design), the Space Shuttle
  OMS engine, and three RS-25 builds (original-throat baseline, Block II as of
  2003, SLS-adapted). It is not comprehensive coverage, and most new records
  are deliberately sparse: values in open research conflicts, values from
  documents with restrictive notices (Boeing-proprietary, copyrighted
  workbooks and spec sheets) and values a source states for another build are
  not shipped, and nothing missing is filled in. RS-25 Block IIA ships no
  configuration (rights). The promotion tool merges the DB-2A and Wave 1
  manifests into one corpus and adds gates: field-level conflict coverage,
  per-configuration sources, disposition accounting, graph scope and
  provenance, recorded text bases for restated graph elements, owner decisions
  limited to the recorded ones, and notice reading that recognises an explicit
  "no copyright notice". See
  [docs/engineering/design/DB2B_WAVE1_VERIFIED_HISTORICAL_CORPUS.md](docs/engineering/design/DB2B_WAVE1_VERIFIED_HISTORICAL_CORPUS.md).
- Reference engine corpus, DB-2B Wave 1 owner decisions (2026-10-09): the F-1
  "Engine Characteristics" viewgraph defines the source-scoped `CFG-F1`, so its
  vacuum thrust (1,748,200 lb), sea-level and vacuum Isp (265.4 s, 304.1 s) and
  chamber pressure (1,125 psia, station unknown) now ship for that
  configuration only. This is not a canonical flight-rating epoch: the F-1
  sea-level thrust stays withheld, and the DB-0.5 conflicts are unchanged.
  The Wave-1 rights readings are recorded as owner-reviewed (a shipping-policy
  review, not a legal determination; no restriction is lifted), and the DB-2A
  manifest metadata changes are re-approved with DB-2A's shipped data
  unchanged. The promotion gates now require a recorded owner decision for a
  value released from a withheld table, refuse an owner decision no conflict
  uses, and tie an "owner-reviewed" rights note to a recorded review.
- Reference engine corpus, owner-gate review (2026-10-10): the post-change
  review found the F-1 table's release was not enforced (the values shipped
  even with every owner record removed) and could name values the owner had
  not. Values printed in the same table as a withheld rating-epoch claim now
  ship only by a recorded owner release that names them as printed and binds
  them to the configuration the decision names; an owner decision must be its
  own conflict's; any wording claiming an owner review needs a recorded one;
  and a mixture-ratio direction must come from a DB-0.5 record, not the
  author's reading. The F-1 qualification life, which shipped from that table
  without an owner decision, is withheld pending one. One TN D-7375 sentence
  (already read) was transcribed so the SPS Block I ratio's direction rests on
  a record. DB-2A's shipped data is unchanged.
- Reference engine corpus, owner decisions of 2026-10-10: the F-1
  qualification life ships for `CFG-F1` only as "Starts 20; Duration 2,250
  seconds", qualification-life information that raises no capability; the
  printed mission duration is not admitted and the source cell is kept
  verbatim as provenance. The DB-2A manifest addition AJ10-137-025 (not
  promoted) is accepted; DB-2A's shipped data is unchanged. A text value may
  now ship a verbatim extract of its printed text, checked against the
  owner's words when an owner decision releases it.
- Reference engine corpus, text-excerpt rule (Wave 2 preflight review): an
  excerpt took any substring of the printed text, so it could drop a
  negation, "maximum", a configuration name, a value kind, "approximately", a
  ratio direction or a parenthetical limit. An excerpt is now whole printed
  statements in printed order, never drops a heading or a statement without
  its own value, applies to text values only, and needs a recorded owner
  decision. No shipped value changed.
- Reference engine corpus, DB-2B Wave 2: five more configurations from
  harder evidence — RL10B-2 (Delta IV second stage), RD-170 (from secondary
  sources only, with Rockwell's reconstruction kept as a third-party graph),
  the Integrated Powerhead Demonstrator, RS-68A (identity and its changes
  from the RS-68) and the LR87AJ-11 (Titan IIIE stage I, with its contractor
  schematic). RL10A-4-2 and Rutherford ship nothing: every document that
  states them is copyrighted. Values in open conflicts, a manufacturer's
  values known only second-hand, a mixture ratio without a printed direction
  and the copyrighted sources' content are withheld, and nothing is filled
  in. No owner decision is recorded. The corpus is a curated reference, not a
  comprehensive engine database. See
  [docs/engineering/design/DB2B_WAVE2_DIFFICULT_INTERNATIONAL_CORPUS.md](docs/engineering/design/DB2B_WAVE2_DIFFICULT_INTERNATIONAL_CORPUS.md).
- Reference engine corpus, DB-2B Wave 2 owner decisions (2026-10-10): the
  RS-68A blog thrust and the RD-170 placard values stay withheld; the Wave 2
  rights readings are owner-reviewed (a shipping-policy review, not a legal
  determination); the Wave 2 mechanism additions are accepted. The conflict
  matcher no longer reads a unit's exponent ("kgs/cm2", "m/s^2") as a claim
  value; Rockwell's RD-170 layout sentence, re-evaluated through every gate,
  now ships as a secondary statement. The owner-review check binds a rights
  note to the date of the recorded review.

### Research
- DB-0 liquid engine research map (documentation and research data only; no
  application feature, nothing shipped). A best-effort, source-traceable map
  of publicly documented liquid rocket engines: 576 variant records in 227
  families, an architecture taxonomy, 46 anchor audits with topology graphs,
  a flow-schematic index, a source registry with rights classes, a conflict
  ledger and a proposed DB-1 schema. Values were read from web-search
  summaries only, so none is regression-grade; DB-0 is recorded as partial.
  See
  [docs/research/engine_database/DB0_RESEARCH_OVERVIEW.md](docs/research/engine_database/DB0_RESEARCH_OVERVIEW.md).

### Not included
- Solid motor performance: Isp, thrust, thrust curve, Pc(t), nozzle
  expansion and internal ballistics. Rocket Performance refuses a solid
  chamber.

## [v0.1.0] — 2026-09-14

First downloadable build.

### Added
- Analysis mode: classic gas dynamics (Fanno, Rayleigh, isentropic,
  normal/oblique shock, Prandtl-Meyer, mass flow), NASA CEA-backed
  thermochemistry, CoolProp-backed fluid properties, line/transport, and a
  chamber+nozzle performance chain (c*, Cf, Isp) — all frozen, documented
  contracts (see [docs/README.md](docs/README.md)).
- Trade Study: design-space evaluation with Pareto-front visualization.
- Engine Design mode: an interactive canvas, component palette, and
  inspector — presentation-only, no component is solved end to end (see
  [Known limitations](README.md#known-limitations)).
- CI (GitHub Actions) running the full test suite, both with and without
  the NASA CEA provider installed.
- Prebuilt Windows executable, self-contained (NASA CEA and CoolProp
  bundled).

### Verified
- NASA CEA and Cantera thermochemistry providers, cross-checked against
  each other and against independent published references — see
  [docs/engineering/verification/CEA_CANTERA_VERIFICATION_R1.md](docs/engineering/verification/CEA_CANTERA_VERIFICATION_R1.md).

[v0.1.0]: https://github.com/halici21/rocketforge/releases/tag/v0.1.0
