# RocketForge reference

Reference material that used to live in the root README, moved here unchanged
when the README became a product overview. Token values (colour, type,
spacing, motion) live in `ui/theme/`, and the component library in
`ui/components/`. Where this page and the source disagree, the source wins.

## Workspaces in detail

- **Compressible flow.** Isentropic flow, mass flow, normal and oblique shocks,
  Prandtl–Meyer, Fanno and Rayleigh flow. Each module opens on its relation,
  with a calculator and a generated table beside it.
- **Nozzle Lab.** Back-pressure regimes of a converging–diverging nozzle, from
  unchoked through internal normal shock to over- and underexpanded. It shows
  the solved station distribution across the shock and the shock station
  against back pressure.
- **Thermochemistry.** HP chamber equilibrium from NASA CEA 3.3.4, for
  bipropellant and solid formulations. Mixture-ratio sweeps show temperature,
  molar mass, isentropic exponent and species.
- **Rocket Performance.** The ideal rocket model from a solved chamber: c\*, Cf
  with its signed pressure term, c_eff and Isp. It is drawn from the solved
  area ratio in 2D or 3D.
- **Trade Study.** Design variables, hard constraints and objectives, evaluated
  over a sampled grid. Pareto membership is decided on every objective, not
  only the two plotted. It evaluates a sample and is not an optimiser.
- **Fluids and Feed.** Fluid properties from CoolProp, and pressure drop in a
  straight line with the Darcy friction factor stated as such. Pressures are
  entered in Pa, bar or MPa and solved in pascals.
- **Liquid Engine.** The design chain starts from a requirement (thrust,
  design environment, burn time). The design ambient is stated directly, or
  taken from an altitude in the U.S. Standard Atmosphere 1976. The chain goes
  through a propellant trade, thrust-chamber and nozzle sizing, and chamber
  geometry, to injector orifice hydraulics with a pressure ledger for each
  branch. These
  five pages use the ideal model. The Engine Concept page records the chain as
  one engine and adds first-order estimates of the cycle power balance,
  regenerative cooling, turbopump, length and envelope. Engine Animation
  explains the recorded cycle with moving drawings.
- **Propulsion System.** The stage around the engine, built on the liquid
  engine chain. Nothing is defaulted, and an unknown term stays unresolved
  rather than becoming zero.
  - *Propellant inventory:* usable, residual, reserved and loaded
    propellant per branch.
  - *Tank sizing and packaging:* liquid, ullage and tank volume, and the
    internal geometry of a sphere or a cylinder with hemispherical or
    ellipsoidal domes. No wall or structural sizing.
  - *Propellant management:* how each outlet is kept covered, as a stated
    and checked declaration. Full slosh dynamics are not modelled.
  - *Tank pressurization:* regulated stored gas and blowdown, with a perfect
    gas. Autogenous and warm-gas pressurization are future work.
  - *Feed network:* pressure losses from tank outlet to injector inlet,
    closed against the injector ledger without counting a loss twice. No
    cavitation, transients, pumps, turbopumps or engine cycles.

  Every Liquid Engine and Propulsion System page shows its chain under the
  header, each step marked Done, Stale or Not run. A page blocked by a
  missing, stale or refused upstream result links to that page. Opening a
  step or following a link only navigates; nothing is solved.
- **Vehicle.** A stated or sized rocket, from its mission to its flight. Each
  page computes only on an explicit action.
  - *Vehicle Sizing:* the smallest one-stage rocket for a stated payload and
    apogee.
  - *Vehicle Stability:* centre of pressure, centre of gravity over the burn
    and static margin, with the Barrowman method. Subsonic.
  - *Fin Sizing & Flutter:* fin span for a stated margin, the load on one fin
    and the flutter screen of NACA TN 4197. It is never a clearance.
  - *Control Surfaces and Pitch Control:* control power, trim, hinge moment,
    and PID and LQR loops with actuator limits at one instant of the flight.
  - *Actuators:* a DC servo and a stepper motor against the hinge load of one
    control panel.
  - *Flight Simulation and Flight Dispersion:* a flight from the pad to apogee
    in three or six degrees of freedom, and the same flight repeated with
    stated input spreads.
  - *Controlled Flight and Three-Axis Control:* the control loops inside the
    flight, with perfect sensors and a stated attitude program.
- **Reference.** The Equation Library; Reference Cases, which set published
  1985 code printouts beside NASA CEA; the Propulsion Database of propellant
  formulations, which opens a case in Thermochemistry; and Reference Engines,
  a curated, source-backed set of liquid-engine configurations. It shows
  values as printed with their conditions, what each record can support, and
  a drawing of its topology. It is read-only: no record drives a design or a
  solver, and a value whose source or rights are unsettled is withheld, not
  filled in.
- **Engine Design.** The recorded engine concept as a cycle schematic with its
  ledger rows, read-only, and a separate topology sketch with typed ports and
  structural checks that holds no values (see
  [Known limitations](#known-limitations)).

### Interactive views

The views work on results that already exist; they never re-solve. A plot, its
table and the Inspector share one selection per workspace, so picking a point,
a row or a station shows the same solved sample everywhere. The tools are:

- plots that zoom, pan, probe and lens;
- a hover peek that enlarges a small multiple in place, with Focus one click
  further;
- table lenses and range selection;
- pinned table snapshots that compare two blocks side by side;
- 2D/3D engineering views that take their stations from the solved state.

Motion has Full, Reduced and Off settings, and the hover preview can be turned
off.

![Nozzle Lab distribution table with a lens across the internal normal shock:
the pre-shock and post-shock rows at the same x are kept as two marked rows,
with the rows above and below the lens counted](images/screenshots/nozzle-distribution-lens.png)

*A table lens across the shock in Nozzle Lab's station distribution. The
pre-shock and post-shock states share one axial position and stay two rows,
because the jump between them is the result.*

![Thermochemistry sweep in the light theme: chamber temperature, mean molar
mass, isentropic exponent and species mole fractions against O/F, all from a
41-point NASA CEA sweep](images/screenshots/thermochemistry-sweep-light.png)

*The light theme is a complete palette of its own, not a filter over the dark
one.*

---

## Keyboard

Application-wide:

| Shortcut       | Action                             |
| -------------- | ---------------------------------- |
| `Ctrl+E`       | Switch between Analysis and Engine Design |
| `Ctrl+B`       | Show / hide the navigator          |
| `Ctrl+Shift+T` | Cycle light / dark / system        |
| `↑` `↓`        | Move through modules (nav focused) |
| `Tab`          | Move focus through controls        |

Engine Design:

| Shortcut          | Action                                   |
| ----------------- | ---------------------------------------- |
| `Ctrl+K`          | Command palette                          |
| `Ctrl+Shift+F`    | Focus the workspace (fold both side panels) |
| `Ctrl+0`          | Fit the architecture to the view         |
| `F`               | Frame the selection, or the engine when nothing is selected |
| `Ctrl+A`          | Select all components                    |
| `Ctrl+D`          | Duplicate the selection                  |
| `Delete`          | Delete the selection                     |
| `Escape`          | Cancel a pending connection / deselect   |
| Wheel             | Zoom about the cursor                    |
| Middle-drag, `Space`-drag | Pan                              |
| Shift-click, drag on empty canvas | Extend / marquee selection |

---

## Project structure

```
rocket/
├── main.py                     application bootstrap (Qt start, App singleton, QML load)
├── requirements.txt
└── ui/
    ├── Main.qml                window, mode switching, theme and page state
    ├── theme/                  design tokens (QML singletons)
    │   ├── qmldir
    │   ├── Theme.qml           colour tokens, light and dark palettes
    │   ├── Typography.qml      families, sizes, weights, tracking
    │   ├── Metrics.qml         spacing scale, radii, shell dimensions
    │   └── Motion.qml          durations and easing curves
    ├── components/             the RF* control library (47 components)
    ├── shell/                  TopBar, SideNav, WorkspaceHost, StatusBar, SettingsPanel
    ├── pages/                  analysis modules
    ├── data/                   Navigation (information architecture) and MockData (equation text)
    │   └── qmldir
    └── engine/                 the Engine Design mode
        ├── EngineWorkspace.qml     mode shell: sidebar | documents | inspector | panel
        ├── CollapsiblePanel.qml    a SplitView child that folds away and returns
        ├── PanelRail.qml           the strip a folded panel leaves behind
        ├── EngineSidebar.qml       Project / Components switch
        ├── ConceptPanel.qml        the recorded concept's components
        ├── EngineProjectPanel.qml  sketch tree, grouped by subsystem
        ├── ComponentPalette.qml    catalogue, search, port-type legend
        ├── ComponentPaletteItem.qml  one palette row and the drag it starts
        ├── EngineCanvas.qml        pan, zoom, grid, marquee, drops, pending connection
        ├── EngineNode.qml          one component, driven entirely by registry data
        ├── EnginePort.qml          one typed port
        ├── EngineConnection.qml    one routed line
        ├── Routing.js              orthogonal routing and rounded-path geometry
        ├── EngineToolbar.qml       pointer tool, view controls
        ├── EngineInspector.qml     context panel router
        ├── WorkspaceTabs.qml       open-document bar
        ├── BottomPanel.qml         Sketch problems / Messages
        ├── ProblemsPanel.qml       structural checks, click to locate
        ├── CommandPalette.qml      Ctrl+K
        ├── model/
        │   ├── qmldir
        │   ├── ComponentRegistry.qml   component catalogue and node/port geometry
        │   └── EngineModel.qml         the sketch: names, places and lines
        ├── inspector/              reusable sections and the inspector states:
        │                           InspectorHeader, InspectorStatusSection,
        │                           InspectorConnectionsSection,
        │                           InspectorEngineContextSection,
        │                           InspectorNavigationSection, InspectorSection,
        │                           InspectorRow, NodeInspector,
        │                           ComponentContextInspector, ConnectionInspector,
        │                           EngineOverviewInspector, ConceptInspector, SketchNote
        ├── visuals/                ComponentGlyph, PortShape, CycleThumbnail
        ├── workspaces/             ConceptDocument, EngineLayoutDocument,
        │                           SketchComponentDocument
        └── dialogs/                NewEngineDialog
```

```
├── build_exe.bat               the canonical Windows build
├── run.bat                     development launcher (source only)
└── packaging/
    ├── build_release.py        the build: preconditions, identity, package, verify
    ├── verify_package.py       is dist\RocketForge the build of this commit?
    ├── RocketForge.spec        PyInstaller build description
    ├── make_brand_icon.py      the product mark; --icons-only writes the .ico files
    └── RocketForge.ico         generated by the build; not in version control
```

Analysis pages call into `rocketforge/application/analysis/` controllers,
which are thin Qt adapters over the real, frozen physics in
`rocketforge/physics/` and `rocketforge/engineering/` — see
[Verification and freeze status](#verification-and-freeze-status).
`ui/data/MockData.qml` holds only the Equation Library's relations as text.
Engine Design has no fixed value: its first tab shows the recorded engine concept,
read from the `EngineConcept` controller, and its sketch has no values
([design](engineering/design/LIQ12_CYCLE_SCHEMATIC.md)).

---

## Engine workspace architecture

**Three layers, and this build implements the first.**

```
UI graph model  ->  engineering configuration  ->  solver
   EngineModel        (partly: node meta)         (does not exist)
```

**Canvas.** `EngineCanvas` owns the view and the transient interactions - pan,
zoom, the dot grid, marquee selection, palette drops and the connection being
drawn. It owns no data. The grid is painted once per zoom level into a tile one
cell larger than the viewport and then only translated, so panning repaints
nothing.

**Node model.** `EngineModel` holds components and connections in two
`ListModel`s so that moving one component updates one row rather than rebuilding
the scene. Because QML cannot track reads inside a ListModel, two revision
counters exist: bindings that depend on positions read `geometryRevision`,
bindings that depend on graph shape read `graphRevision`.

**Component model.** `ComponentRegistry` is the extension point. A component
type is one entry - display name, category, glyph and port topology - and the
palette, the canvas, the node renderer and the inspector all read from it. Adding a heat exchanger is a registry
entry plus a glyph; there is no per-type node file to write. Node size and port
offsets are registry functions too, so the node item and the connection router
derive port positions from one source and cannot disagree.

**Port model.** A port is `{ id, label, type, direction, subtype, side,
required }`. Type (fluid / mechanical / thermal) decides compatibility and is
drawn as a shape - circle, diamond, square. Subtype (fuel, oxidiser, coolant,
hot gas, ...) is metadata that tints the line and names it; it never blocks a
connection. Sides encode the convention that makes a cycle readable: fluid in
on the left, out on the right, mechanical drive on top, thermal below.

**Connection model.** Connections are stored in flow direction whichever way
they were drawn, and are routed orthogonally with rounded corners by
`Routing.js`. Each leg carries its own hit rectangle, so a line is as
selectable as a node without any invisible padding on screen. A connection is a
first-class object with its own inspector. It carries no value.

**Inspector model.** One panel. Beside the recorded concept it shows the record
or the picked component's rows. Beside the sketch it has four states (overview,
component, connection, multiple selection), assembled from `InspectorSection` and
`InspectorRow`. Every selection source - canvas, project tree, problems list,
connection - writes to the same selection in `EngineModel`, so the panel never
has to know where a selection came from.

**Workspace navigation.** The mode holds a list of open documents. The recorded
engine concept is document zero and the sketch is document one; neither can be
closed. Double-clicking a sketch component opens its own tab. Documents stay instantiated once opened, which preserves canvas
pan, zoom and per-workspace state across tab switches. Tabs answer *what is
open*; the breadcrumb in the application bar answers *where am I*.

### The inspector is context-sensitive

The panel on the right is chosen from two inputs, not one: what is selected,
**and which document is open**.

| Where the user is | Selection | Inspector shows |
| ----------------- | --------- | --------------- |
| Engine Concept | nothing | the record: its cycle, its status and why it is stale |
| Engine Concept | one component | its ledger rows, each with state, source and reason |
| Sketch | nothing | the sketch: cycle name and contents |
| Sketch | one component | its metadata, its connections, and the way into its tab |
| Sketch | one connection | the connection and its endpoints |
| Sketch | several | the selection, with actions on all of it |
| Component tab | its own component | status, its connections, the sketch, and the way back to it |
| Component tab | a different component | that component, with its tab offered |

The last two rows are why the rule is about context. Selection alone cannot
tell "the injector is selected on the canvas" from "the injector tab is open",
and in the second case an *Open injector tab* button opens the page it is drawn
on. Picking the fuel pump in the project tree while the injector tab is open
makes offering the *pump* tab navigation, not repetition.

Sections are shared between the states (`InspectorHeader`,
`InspectorStatusSection`, `InspectorConnectionsSection`,
`InspectorEngineContextSection`, `InspectorNavigationSection`) rather than each
state re-implementing rows, and `InspectorNavigationSection` exists as its own
component so that whether navigation appears is a decision the caller has to
take rather than one buried in a condition.

### Typed ports: shape is the domain, colour is the subtype

Two levels, so the vocabulary can grow without running out of distinguishable
colours:

| Shape | Physical domain |
| ----- | --------------- |
| circle | fluid |
| diamond | mechanical / shaft |
| triangle | thermal |
| square | signal / control |

Colour then carries the subtype *within* a domain - fuel, oxidiser, coolant,
hot gas, pressurant, mixture. A new propellant is a new tint inside an existing
shape; a genuinely new physical domain is a new shape. Shape leads because it
is what survives a greyscale screenshot, a colour-blind reader and a line seen
at 40 % zoom. Drawn by `visuals/PortShape.qml`, named once in the palette
legend, and the editor still refuses to connect two different domains.

---

## Design system

### Colour

Two complete palettes live side by side in `Theme.qml` and are swapped as a
unit, so a token can never exist in one scheme and be missing from the other.
Call sites only see semantic names (`Theme.surface`, `Theme.textMuted`).

| Role | Dark | Light |
| ---- | ---- | ----- |
| window background | `#131519` | `#EFEDE8` |
| surface (panels) | `#191C21` | `#FAF9F6` |
| elevated (popups) | `#1F232A` | `#FFFFFF` |
| subtle (chrome, sunken) | `#16191E` | `#F4F2ED` |
| hover | `#232830` | `#EAE7E0` |
| text | `#E7E9EC` | `#1C1F24` |
| text secondary | `#A4ABB5` | `#565D67` |
| text muted | `#727A85` | `#7A828C` |
| text disabled | `#4E555F` | `#AEB4BC` |
| divider / border | `#232830` / `#2B313A` | `#E3E0D9` / `#D6D2CA` |
| accent (ember) | `#D97F45` | `#BE5F2B` |
| success / warning / error | `#5FAE8C` `#D9B25B` `#D9695E` | `#3E8A69` `#9E7A26` `#B44B41` |
| grid / axis | `#232830` / `#3E4650` | `#E4E1DA` / `#B9B4AB` |

Neither scheme uses pure black or pure white. The accent is a single ember hue
reserved for state — focus, current selection, the inspected operating point,
the shock station — and never used for decoration. It sits at the *end* of the
data-series ramp so a curve is never the same colour as a marker on it.

**Surface hierarchy:** window background → shell chrome (subtle) → panels
(surface) → popups (elevated). Elevation is a colour step, not a shadow. There
are no gradients in the interface; the one wash inside the nozzle drawing peaks
at 7 % alpha.

### Typography

Two families: a humanist sans for prose (Inter → Segoe UI Variable → Segoe UI
→ …) and a monospaced face for every engineering quantity (JetBrains Mono →
Cascadia Mono → Consolas → …). The mono face is what gives readouts their
column alignment and keeps γ, ρ, ṁ, subscripts and exponents on a predictable
rhythm. The family is resolved at runtime from what is installed.

| Role | Size | Face |
| ---- | ---- | ---- |
| page title | 21 semibold | sans |
| page subtitle | 12.5 | sans |
| section label | 10.5 semibold, +1.1 tracking, uppercase | sans |
| body / secondary | 13 / 12 | sans |
| input label | 11.5 | sans |
| input value | 15 medium | mono |
| readout hero / large / medium / small | 32 / 20 / 15 / 12.5 | mono |
| axis tick | 11.5 | mono |
| axis title / chart annotation | 12 / 11 | sans |
| nav item / nav group | 12.5 / 10 | sans |
| status / meta | 11 / 10.5 | sans |

A plot carries its own three sizes rather than borrowing `meta`: a tick label
sitting beside a 600px-tall scientific chart is a different reading task from
a caption inside a dense rail, and the chart scale is what keeps every plot in
the application agreeing with every other.

### Spacing, radii, motion

* Spacing scale: 2, 4, 8, 12, 16, 20, 24, 32, 40 — nothing off-scale.
* Radii: 4 small marks · 6 chips · 8 inputs, buttons, segments · 10 grouped
  controls and popups · 12 panels and workspace surfaces. No pill shapes.
* Strokes: one hairline everywhere; focus rings 1.5.
* Motion: 110 ms hover/focus · 160 ms selection and panel state · 220 ms page
  entry and shock-marker travel. `OutCubic` and `InOutCubic` only — no
  overshoot, no bounce.

### Interaction rules

* Hover lifts a surface one colour step; press goes one further.
* Focus is a 1.5 px accent ring drawn *outside* the control, so focus never
  changes layout.
* Selection is marked twice: a 2 px accent bar plus a weight change in the
  navigator, an accent rule plus a colour change on the band scale. State is
  never carried by colour alone.
* Unavailable actions stay legible — a bordered surface with muted text and a
  note saying when they arrive — rather than being hidden or faded out.
* Guides are dashed; data is solid. A reference level can never be mistaken
  for a curve.

---

## Component inventory

| Component | Role |
| --------- | ---- |
| `RFPanel` | The only surface container: title, optional trailing slot, column body |
| `RFPageHeader` | Page title, subtitle and page-level actions |
| `RFSectionLabel` | The one label style that opens a group of content |
| `RFDivider` | Hairline separator, horizontal or vertical |
| `RFDashedLine` | Dashed guide line for reference levels |
| `RFDashedFrame` | Dashed outline marking reserved space |
| `RFNumberField` | Primary engineering input: label, mono value, unit, hover steppers, focus rule |
| `RFTextField` | Prose twin of the number field |
| `RFComboBox` | Selector with the same anatomy as a field; fully restyled popup |
| `RFSegmentedControl` | Mutually exclusive choices with a sliding selection |
| `RFSlider` | Instrument-style slider: hairline track, tick scale, square handle |
| `RFToggle` | Binary switch |
| `RFButton` | Text button in primary / default / quiet weights |
| `RFIconButton` | Square quiet action button with tooltip |
| `RFIcon` | The complete icon set, drawn as strokes on a 16×16 grid |
| `RFNavItem` | Navigator row with accent marker and future-state badge |
| `RFResultValue` | One quantity: label above, mono value with baseline-aligned unit |
| `RFReadoutStrip` | Horizontal instrument readout — the alternative to KPI tiles |
| `RFStatusChip` | Small state marker, dot plus word |
| `RFBandScale` | Labelled range scale with one active band |
| `RFPlotSurface` | Scientific plot frame: axes, grid, ticks, legend, data↔pixel mapping |
| `RFEquationBlock` | A relation shown as static rich text |
| `RFEmptyState` | Message for content that does not exist yet |
| `RFMenu` / `RFMenuItem` | Popup surface and menu row |
| `RFTooltip` | Tooltip matched to the panels rather than the platform |
| `RFScrollBar` | Thin auto-fading scrollbar |
| `RFIssueLine` | One reason a study cannot run yet, with an "Open <page>" link when the fix is on an upstream page |

No Qt Quick Controls default styling is visible anywhere: Qt controls are used
for behaviour, and every painted part is replaced.

### Engine Design components

| Component | Role |
| --------- | ---- |
| `EngineWorkspace` | The mode shell: sidebar, documents, inspector, bottom panel |
| `EngineSidebar` | Project / Components switch |
| `ConceptPanel` | The components of the recorded concept |
| `EngineProjectPanel` | Sketch hierarchy; the component group is the live graph |
| `ComponentPalette` | Catalogue generated from the registry, with search and a port legend |
| `ComponentPaletteItem` | One palette row and the drag it starts |
| `EngineCanvas` | View, grid, marquee, drops, pending connection, context menus |
| `EngineNode` | One component - registry-driven, so there is no per-type node file |
| `EnginePort` | One typed port: shape by type, tint by subtype, mark when required |
| `EngineConnection` | One orthogonally routed line with per-leg hit areas |
| `EngineToolbar` | Pointer tool, grid/snap/detail, zoom |
| `EngineInspector` | Context panel router: the concept, or a state of the sketch |
| `ConceptInspector` | The record, or the picked component's rows with state, source and reason |
| `InspectorSection` / `InspectorRow` | The two pieces every inspector state is built from |
| `EngineOverviewInspector` | The sketch, when nothing is selected |
| `NodeInspector` | Component metadata, connections and the way into its tab |
| `ConnectionInspector` | A connection as a first-class object |
| `WorkspaceTabs` | Open-document bar |
| `BottomPanel` / `ProblemsPanel` | Sketch problems and messages; click a problem to locate it |
| `CommandPalette` | Ctrl+K command list |
| `ConceptDocument` | The recorded concept's drawing, or the page to open when there is none |
| `EngineLayoutDocument` | Toolbar plus canvas, as one document |
| `SketchComponentDocument` | The tab of one sketch component, which has no values |
| `NewEngineDialog` | A sketch's name plus cycle, with a schematic preview |
| `ComponentGlyph` | The schematic symbol for every component type |
| `CycleThumbnail` | The cycle picture in the new-sketch dialog |
| `Routing.js` | Orthogonal routing and rounded-path geometry |

**Component catalogue** (16 types, all draggable, all from the registry):
Tank · Pump · Valve · Regulator · Orifice · Injector · Combustion Chamber ·
Igniter · Nozzle · Turbine · Shaft · Gas Generator · Preburner · Cooling Jacket ·
Heat Exchanger · Film Cooling.

### Implemented interactions

Drag a component from the palette onto the canvas (with a live snapped drop
preview) or click it to place it at the centre · move one or several components
· marquee-select on empty canvas · shift-click to extend a selection · draw a
connection by dragging port to port, or click-to-click in Connect mode ·
incompatible ports dim and refuse · select a connection · rename, duplicate,
disable, disconnect and delete from the context menu · double-click a component
to open its workspace · switch and close document tabs · click a problem to
select and frame the component it refers to · select in the project tree and the
canvas follows, and the reverse · collapse the bottom panel · fold the project
panel and the inspector away and bring them back from their rails · focus the
workspace with Ctrl+Shift+F · pan, zoom, reset · fit the engine, or the
selection when there is one · reveal a connection's flow direction by hovering
it · toggle grid, snap and node density · Ctrl+K command palette · create an
engine from a cycle template.

---

## Screens

**Analysis mode — fully designed and solver-backed**

* Application shell — top bar, a narrow family rail with a contextual
  module drawer, a context-sensitive Inspector drawer, a collapsible Analysis
  Dock, status line, settings
* Home — the workbench overview: every workspace's own current state
  (solved / evaluated / not configured), in one place
* Isentropic Flow, Mass Flow, Normal Shock, Oblique Shock, Prandtl–Meyer,
  Fanno Flow, Rayleigh Flow — each a thin QML/controller adapter over its own
  frozen relation in `rocketforge.physics.compressible`
* Thermochemistry — NASA CEA primary provider, Cantera dev-only independent
  oracle, both verified (see
  [Verification and freeze status](#verification-and-freeze-status))
* Fluid Properties — `rocketforge.physics.fluids`
* Line — pressure-drop / friction transport, `rocketforge.engineering.line`
* Rocket Performance — chamber + nozzle scalar performance chain (c*, Cf, Isp)
* Trade Study — a parametric sweep (the primary grammar: response curves
  against the swept variable) or, once two or more variables are varied, a
  generic-axis design-space/Pareto projection — both views over
  already-solved points; the workspace itself runs no new solves beyond the
  study evaluation the user explicitly requests
* Nozzle Lab — nozzle drawing, back-pressure control, operating-band scale
* Liquid Engine — Engine Requirement, Propellant Trade, Thrust Chamber
  Sizing, Combustion Chamber Geometry, Injector & Feed Pressure, Engine
  Concept, Engine Animation
* Propulsion System — Propellant Inventory, Tank Geometry & Packaging,
  Propellant Management, Tank Pressurization, Feed Network. Every page of
  these two families shows its chain as a strip under the header (Done,
  Stale or Not run per step), and a page blocked by an upstream result links
  to it; neither solves anything
* Vehicle — Vehicle Sizing, Vehicle Stability, Fin Sizing & Flutter, Control
  Surfaces, Actuators, Pitch Control, Flight Simulation, Flight Dispersion,
  Controlled Flight, Three-Axis Control
* Equation Library — reference relations as static rich text
* Propulsion Database — the shipped propellant-formulation records,
  read-only, with Open in Thermochemistry
* Reference Engines — the curated reference-engine corpus, read-only: values
  as printed, five capabilities per configuration, topology drawings
* Reference Cases — published 1985 code printouts beside NASA CEA, computed on
  request

**Engine Design mode — the recorded concept, and a sketch without values**

* Engine Concept tab — the drawing of the recorded concept, its components and
  their ledger rows with state, source and reason; read-only
* Engine workspace — project panel (subsystem-grouped tree), canvas,
  inspector, bottom panel, document tabs, both side panels collapsible to a
  rail
* Component palette — 16 component types with schematic glyphs
* Sketch canvas — real pan/zoom/grid/marquee-select, port-typed
  connection drawing with real compatibility validation, structural-problem
  detection; the example sketch loads 7 components
* New-sketch dialog — six cycle templates with schematic previews

---

## Verification and freeze status

Analysis mode is backed by a real physics stack under `rocketforge/physics/`
and `rocketforge/engineering/`, built and verified in a sequence of gated,
documented campaigns (`engineering/implementation/`,
`engineering/verification/`):

| Area | Status |
| --- | --- |
| Classic gas dynamics (Fanno, Rayleigh, isentropic, normal/oblique shock, Prandtl-Meyer, mass flow) | Frozen, `rocketforge.physics.compressible` |
| Thermochemistry (NASA CEA primary provider, Cantera dev-only independent oracle) | **Verified** — CEA and Cantera both confirmed correct against external published references, cross-provider consistency confirmed within an evidenced envelope; see `engineering/verification/CEA_CANTERA_VERIFICATION_R1.md` |
| Fluid properties | Frozen, `rocketforge.physics.fluids` |
| Line / transport (pressure drop, friction) | Frozen v1.0, `rocketforge.engineering.line` |
| Chamber + nozzle performance (c*, Cf, Isp) | Frozen v1.0 — scalar-only: no geometry, no contour, no dimensions |

The full paper trail — specs, implementation phases, verification
campaigns, and the design tooling stack — is indexed in
**[docs/README.md](README.md)**.

**Engine Design solves nothing.** Its first tab displays the recorded engine
concept, whose values the Liquid Engine pages computed. Its sketch has 16
component types and no value for any of them; nothing in a sketch should be read
as a solved result.

## Known limitations

**Engine Design shows a record and edits a sketch; the two are not joined.**
Specifically:

* **The concept tab is read-only.** It shows the concept as recorded. A change is
  made on the Liquid Engine pages and recorded on the Engine Concept page.
* **A sketch has no values and no solver.** It cannot be turned into a concept, and
  a concept cannot be edited as a sketch.
* **Nothing is transported along a sketch connection.** Joining two components
  records an edge in the editor graph. No pressure, temperature, mass flow or
  enthalpy is propagated, balanced or checked.
* **Validation is structural only.** The problems panel checks required ports,
  orphaned components, duplicate names and one architecture-completeness rule.
  It says nothing about whether an architecture would work.
* **The nozzle is a drawing.** Its contour is an authored profile. Moving the
  back-pressure control hit-tests the slider position against authored bands
  and transitions to that band's authored shock station and trace. No regime is
  being determined and no shock position is being computed.
* **No persistence.** Nothing is saved or loaded. The engine graph lives for the
  length of the session; New / Open / Save / Export are present for layout and
  are disabled.
* **No undo/redo.** The graph model is centralised so it can be added, but no
  command history exists yet, and deleting is immediate.
* **No nested subsystems.** The data model and the breadcrumb are shaped for
  them; grouping components into an openable subsystem is not implemented.

**Across both modes:**

* **SI only.** The unit system is fixed to SI, and the top bar's indicator
  says so. The one exception is pressure entry in Thermochemistry, Fluid
  Properties and Line, which takes Pa, bar or MPa from one shared table and
  still stores and solves in pascals.
* **The command palette is engine-mode only.** `Ctrl+K` does nothing in
  Analysis mode.
* Window minimum is 1120×700. Below roughly 800 px of height the dense analysis
  pages scroll rather than compress; in engine mode the toolbar sheds its view
  selector and detail toggle as the canvas narrows.

---

## Engine Design, as captured

![Engine Design: the recorded gas-generator concept as a cycle schematic with the Turbine selected, and its five ledger rows with state and source in the inspector](images/screenshots/engine-design.png)

**Engine Design** — a recorded gas-generator concept with its turbine selected.
Every value is a row of the record and carries its state: computed, stated,
unresolved or not applicable. The mode itself solves nothing
([Known limitations](#known-limitations)).

## Why PyInstaller, and a directory build

PyInstaller rather than `pyside6-deploy`, because the official tool wraps
Nuitka and needs a C toolchain on the build machine. A directory build rather
than `--onefile`, because one-file unpacks the entire Qt runtime to a temporary
folder on every launch, which is both slow to start and a poor fit for QML -
imports resolve against real paths. `ui/` travels as data and stays readable
inside the bundle; `main.py` finds it through `sys._MEIPASS`, so nothing
depends on the working directory.
