# Engine concept animation — the teaching layer of the Liquid Engine chain

**Status: ACCEPTED under delegation and IMPLEMENTED (2026-12-16, §12); merged into
`master` the same day.** The owner asked on
2026-12-16 for interactive animations of the cycles and of the whole engine
concept, with <https://sunumatik.vercel.app/> as an example, and delegated the
design decisions of this track. Each decision taken is in §10 and can be
reopened.

[VEHICLE_AERO_CONTROL_SCOPE.md](VEHICLE_AERO_CONTROL_SCOPE.md) D9 left the engine
teaching layer to "a later, separate track". This is that track. It overrules one
decision: **S9 of [LIQ12_CYCLE_SCHEMATIC.md](LIQ12_CYCLE_SCHEMATIC.md), "no
motion"**. S9's three reasons are answered here: what a mark means (§4.1), what
its speed means (§4.2), and when the page paints (§4.4).

It adds no physics, no ledger row and no record version. The one thing it
computes is the what-if preview of §8, with a relation LIQ-8 already has.

**The example site.** Looked at on 2026-12-16: engines (Cooling, Cycles), engine
parts, propellant tanks, nozzle flow. Taken from it, as interaction ideas only:
one large moving scene per topic, labels on leader lines, a side panel of values,
Pause at the bottom, tabs per topic, chips for the variant. **Not taken:** its
code, models, numbers, textures and pictures; its licence is not known here. Two
things it does are refused: a coloured Mach field and a glowing flame (§2.2).

## 1. Where it lives

| Part | Location |
| --- | --- |
| Steps, explanations, stream values, what a pick lights up | `rocketforge/application/analysis/engine_tour_service.py` |
| A cycle's topology without a record, stream marks | `rocketforge/application/analysis/engine_schematic_service.py` |
| The component scenes: geometry, labels, bars | `rocketforge/application/analysis/engine_scene_service.py` |
| The what-if preview | `rocketforge/application/analysis/engine_preview_service.py` |
| The QObject behind all of it | `rocketforge/application/analysis/engine_animation_controller.py` |
| The animated cycle drawing, shared by three pages | `ui/pages/engineconcept/CycleSchematic.qml` |
| Motion bar, marks, explanation strip, scene renderer | `ui/pages/engineanimation/` |
| The page | `ui/pages/EngineAnimationPage.qml` |

**A new page, Engine Animation**, after Engine Concept in the Liquid Engine group.
It is not a step of the design chain: it produces nothing.

**The drawing that exists also moves.** Engine Concept's Cycle view and Engine
Design's concept tab use the same `CycleSchematic.qml` (LIQ-12 S13), so the marks,
the motion bar and the steps appear there too.

## 2. What may be shown

### 2.1 Numbers

| Source | Where |
| --- | --- |
| The record's rows, with the ledger's text, unit and state letter | every view of a recorded concept |
| A model call of the preview (§8) | only in the preview panel, labelled Preview |
| Nothing | every view without a record: names, connections and words |

An explanation holds no number. A test reads every text of §5 for digits.

### 2.2 Not shown, because no model has it

Blade shapes, the order of the wheels on a shaft, valves, tanks; where combustion is
complete, a flame, a plume, a shock, a Mach or temperature field; the place of a turbopump
around the chamber.

Later phases gave the ledger more than the page draws. A pump's or turbine's speed, stages
and size (LIQ-16) and the coolant's direction, channels and wall thickness (LIQ-15) are
rows in Engine Concept. The page does not draw them, and its words say "not drawn", never
"not in the model". The bell contour (LIQ-14) is drawn (§6).

## 3. Two sources

| Source | Content |
| --- | --- |
| **Recorded concept** | the concept as recorded, with its values; stale is said as in LIQ-12 |
| **All cycles** | the five cycles the program models, without a record and without a number |

Without a record the page opens on All cycles, with a record on the record. The
user's choice stays until the program ends.

**One topology.** Both drawings come from the same function of five choices: feed,
cycle, coolant, rich side, and whether a direct line exists. For a record the
choices are read from its rows, as in LIQ-12 §3; for All cycles the user sets them
with chips. So the lesson cannot teach a cycle that the record would draw
otherwise.

| Choice in All cycles | Values |
| --- | --- |
| Cycle | pressure-fed, gas generator, closed expander, staged combustion, full-flow |
| Cooling jacket | none, fuel, oxidiser (an expander: fuel or oxidiser) |
| Preburner, staged only | fuel-rich, oxidiser-rich |

**Comparison.** Under the lesson drawing a table compares the five cycles in words
and counts: what drives the pumps, where the drive gas comes from, where the
turbine exhaust goes, pumps, turbines, burners. The counts are counted from the
five topologies, not typed. A row opens its cycle.

## 4. Motion

### 4.1 What moves

| Mark | Stream | Meaning |
| --- | --- | --- |
| round | oxidiser | direction |
| diamond | fuel | direction |
| bar along the line | drive or chamber gas | direction |
| ring | heat | direction |
| turning symbol on the shaft | shaft | power goes through a turning shaft |

Every kind has its own shape, so the streams differ without colour. That also
closes a gap of LIQ-12 S8, where the two liquids differed only by the names at
their ends. A shaft carries no marks: marks along it would look like a flow.

### 4.2 What the speed means

Nothing, and the drawing says so at all times:

> MOVING MARKS SHOW DIRECTION ONLY: ONE SPEED FOR EVERY STREAM, NOT A FLOW RATE OR
> A VELOCITY

Every stream has the same mark spacing and the same speed. The number of marks on a
line is its length over the spacing, computed in Python. The speed slider changes
the playback, which the label calls playback.

A turning wheel has the same label: the model has no pump speed.

### 4.3 What is scaled by a value

Four lengths, each from ledger rows, each computed in Python and each said in
words beside it or in the step that shows it:

| Length | Rows |
| --- | --- |
| power bars | turbine power × mechanical efficiency; the pump powers on that shaft |
| heat arrows at the cylinder and at the throat | the two recorded heat fluxes |
| O/F bars of a burner and of the chamber | the two recorded mixture ratios; in each pair the fuel bar is one unit |
| the section of chamber, nozzle and envelope | recorded diameters and lengths, one scale on both axes |

### 4.4 When it moves

- The app's motion setting decides the start: Full plays, Reduced and Off start
  paused, as the 3D flow cues do. A press on Play or Pause wins from then on, on
  every page.
- Paused, the marks stay where they are, so the drawing still shows direction.
- One clock drives a drawing. It runs only while the drawing is on screen and
  playing. A hidden page has no drawing at all (LIQ-12 loads it on demand), and a
  minimised window stops the clock.
- No canvas is repainted by the motion: marks are scene-graph items.

## 5. Steps and explanations

Each cycle and each component scene has a short sequence of steps. A step has a
title, one to three sentences on which stream goes where and why, the relation it
rests on with the design document that has it, and the components and streams it
lights up. Previous and Next walk through them; Whole shows everything.

- What is not lit is dimmed, never hidden, and the step names its subject in words.
- A step is built only from what the topology has. A step about a kick pump does
  not exist in a record whose rich side is open.
- Every component and every stream of a drawing is in at least one step.

**Picking.** A press on a component or a stream lights it with what it touches. The
strip then says what it does and gives its ledger rows. A stream whose own flow has
no row says that the ledger has none (LIQ-12 S6); it is never worked out from
others. Streams can also be picked from a list, so a pointer is not needed.

## 6. The component scenes

One renderer draws every scene from rows that Python computes: outlines, streams,
wheels, words, tables and bars. So geometry is tested without a window. The letters of
the dimension lines (Dc, Dt, Ln and others) stand in words under the drawing.

| Scene | Model | With a record | Without one |
| --- | --- | --- | --- |
| Turbopump | LIQ-8 §3.1–3.3, LIQ-10 §3 | pumps, turbine(s) and kick pump on their shafts, the rows, the power balance as bars | the same parts, no bars |
| Drive gas | LIQ-8 §3.2, LIQ-10 §3.3–3.7 | gas generator or preburner(s) with O/F split; for an expander the jacket | the same, no split |
| Cooling | LIQ-9, LIQ-14 | the cooled wall to scale, two heat arrows, the coolant's inlet and outlet | an outline |
| Injector and chamber | LIQ-5, LIQ-6, LIQ-14 | chamber to scale, flows, Δp and velocity per branch | an outline |
| Nozzle | LIQ-4, LIQ-11, LIQ-14 | throat to exit to scale, the states at three stations | an outline |
| Envelope | LIQ-11, LIQ-14 | the engine in its envelope, dimension by dimension | an outline |

**No scene for a part the engine lacks.** A pressure-fed engine has no turbopump and
no drive gas; the scene says so and says why.

**The wheels face the reader.** In the turbopump scene every wheel is turned to face
you, with its stream drawn upwards through a pump (low pressure to high) and downwards
through a turbine. The order on the shaft is not in the model. The label says both.

**Coolant.** LIQ-9 balances the coolant's enthalpy and does not say which way it runs
along the wall. A LIQ-15 channel states a route, and this scene does not draw it. The scene shows the cooled wall with heat crossing it, and the
coolant as a separate strip from inlet to outlet. No mark runs along the wall. The
scene needs a stated coolant; the expander's drive gas is that coolant, so its scene
needs it too. The cooling scene does not need the cycle: a staged engine whose drive is
open still has its cooled wall.

**Chamber gas.** The marks run straight, inside the throat radius, at one speed. This
is the convention of the 3D viewport: they claim no velocity field. Propellant marks
end and gas marks begin at a fixed place that the label calls illustrative.

**Geometry that is missing is not drawn.** Without a nozzle length (no nozzle shape
stated) the section ends at the throat and the scene gives the ledger's reason. Without a
recorded contour a bell has only a length (LIQ-11 §3.1), so its wall is a dashed straight
line and the label says so. A cone is drawn solid: the straight wall is its model.

**A recorded contour is the wall** (LIQ-14 §3). The scene service makes the wall again from
the record's own rows with the functions of `engineering.nozzle_contour` that made it, and
draws it through that wall's stations. The four scenes then use the contour's cylinder and
its length to the throat, because the rounded edge takes its volume from the cylinder; so
Lf + Lc + Ln is L. The ledger has no row for the rounded part alone, so the chamber scene
gives Lcyl and Lc in place of Lcyl and Lcon. The two halves are independent. A half without
a contour keeps the wall of LIQ-5 or LIQ-11, and the label says which half is which. When
the ledger has no engine length, no envelope is drawn.

**Thrust** is an arrow against the gas. It shows the direction only, and its text says so.

**The outline without a record** is fixed, cannot be reached by a record's values,
and is labelled illustrative.

## 7. The page

Left, the scene with its tabs and, under it, the motion bar. Right, a panel: the
step, its relation, the values of what is lit, and what the motion means. At
1366 × 768 the panel stays and the scene scrolls: a step scrolls to what it lights.
While a preview runs, its panel takes the place of the step's words.

## 8. What-if preview

Sliders are allowed only where an existing model answers them exactly and at once.
Today that is one case:

**Gas generator.** LIQ-8 §3.3 closes in one step. All its operands are rows of the
record: chamber flows, pressure rises, densities, efficiencies, and the drive gas's
T, cp, γ. The preview calls `close_balance` with them and with the slider values.

| Slider | Range |
| --- | --- |
| Turbine pressure ratio | above 1; from half to twice the recorded value |
| Turbine efficiency | up to 1; ± 30 % of the recorded value |
| Oxidiser and fuel pump efficiency | up to 1; ± 30 % of the recorded value |

The slider starts at the recorded value, where the preview must equal the record.
It shows drive flow, turbine power, pump powers, and the Isp with the dumped
exhaust when the record has the exhaust's Isp, beside the recorded values. It is
labelled **Preview, not recorded**, it never writes an input or a record, and it
ends when the record changes. Nothing is called until Start preview is pressed.

The drive gas is held at the recorded one, so its O/F and pressure have no slider:
another O/F needs a chemistry call.

**Left for a later phase**, with the reason:

| Case | What it needs |
| --- | --- |
| Staged, full-flow | the gas depends on the preburner pressure, which is an output: one to three CEA calls per slider position, so a worker and a debounce |
| Expander | CoolProp along the expansion, and the jacket balance for another coolant flow |
| Cooling | the hot-gas transport properties are in the record, but the wall integral is not a row |
| Chamber pressure, area ratio, thrust | the whole chain from LIQ-4 |

## 9. Verification

1. **One topology**: for every record the lesson with the record's choices has the
   same components and streams.
2. **Steps**: every component and stream of every topology is in a step; no step
   names one that is absent; no digit in a text; every relation names its document.
3. **Values**: every value in the strip, the labels and the panel equals the
   ledger's text, unit and state; none appears without a record.
4. **Marks**: the same speed on every stream, within rounding; none on a shaft.
5. **Scaled lengths**: bars and arrows in the ratio of their rows; the section's
   points against the record's diameters and lengths on one scale.
6. **Scene geometry**: labels inside the scene and clear of each other.
7. **Preview**: at the recorded values equal to the record; by hand elsewhere; the
   record and the inputs unchanged.
8. **Runtime**: playing, stepping, picking and browsing call no solver and record
   nothing; a hidden or paused drawing has no running clock; no QML warning.
9. **Cost**: frame time and memory of a running animation, with a positive control.
10. **Deliberate faults**, one at a time.
11. **Screenshots** at 1920 × 1080 and 1366 × 768, dark and light, and several
    frames in time.

## 10. Decisions taken under delegation (2026-12-16)

| # | Decision | Alternative not taken | Reason |
| --- | --- | --- | --- |
| A1 | S9 is overruled: the drawing moves | a moving copy beside a still one | the owner's request; two drawings of one record can differ |
| A2 | a new page for the lesson and the component scenes | more tabs in Engine Concept | that page records; its result panel has 416 px at 1366 × 768 |
| A3 | the page is not a step of the design chain | a seventh step | a step produces a result |
| A4 | one speed for every stream | speed from the flow rows | several streams have no flow row, and kg/s is not a velocity: hydrogen would look slow |
| A5 | each stream kind has its own mark shape | colour and names | a still or colourless picture must read the same |
| A6 | a turning symbol on the shaft | marks along the shaft | a shaft carries power, not a stream |
| A7 | the motion setting decides the start, a press wins | always start paused, or always play | the same rule as the 3D flow cues |
| A8 | one topology function for record and lesson | a lesson table of its own | a second table can teach another cycle |
| A9 | what is not lit is dimmed | hidden | the reader keeps the place |
| A10 | scenes are data from Python, one renderer in QML | one QML file per component | geometry is tested without a window, and no relation enters QML |
| A11 | the coolant runs in a strip apart from the wall | marks along the wall from the nozzle to the injector | LIQ-9 does not give the direction |
| A12 | heat arrows at two places | a curve along the wall | the record has two heat fluxes |
| A13 | a bell without a recorded contour is a dashed straight line; one with a contour is drawn as recorded (§12.5) | a bell-shaped curve for every bell | no invented shape |
| A14 | no geometry is filled in when a length is missing | a typical nozzle length | no invented number |
| A15 | preview for the gas generator only | no preview, or all cycles | it is exact, immediate and needs no provider |
| A16 | 2D scenes | Qt Quick 3D | 3D is an optional install here, so it could not carry the lesson; the 3D nozzle is in Rocket Performance (§11) |
| A17 | no section switch | a closed outside view | the program has no outside: no wall thickness, no manifold. Every scene is a section |
| A18 | explanations cite the design documents | cite textbooks | those documents were read and hold their own sources |

## 11. Not here

Engine start and shutdown, throttling, any time history; tanks and valves; a
preburner's or pump's inner design; sound; export of an animation; a 3D view of the
recorded chamber, which the shared viewport could draw from the same section.

## 12. Implementation (2026-12-16)

Built on the branch `claude/engine-concept-animations-dd2c2c`, one part per commit:
this document, the moving cycle on the record, the lesson page, the component scenes,
the preview. No file under `rocketforge/engine/` or `rocketforge/engineering/` changed,
and no record version or ledger row.

**Changed against the design above while building**

| Point | Built |
| --- | --- |
| Labels on leader lines (§6) | names beside the parts and a table of rows under them: rows stay aligned and nothing crosses a pipe |
| Scaled lengths (§4.3) | O/F bars added |
| Cooling without a cycle | the scene needs only a stated coolant |
| Thrust | an arrow in the nozzle scene, direction only |

**Found while building, and corrected**

- The shaft's symbol stood on a fuel line that turns back. The symbol now takes a free
  place, with a test on every recorded topology.
- With an open coolant the jacket's stream was drawn with drive-gas marks. Such a record
  now has no cooling scene and says why.
- At the end of a preview slider's range the same value called the model again.
- Two faults passed the first tests: a throat drawn at twice its height, and a scene that
  showed a label in place of its value. Both have a test now.

### 12.1 Measured

On the development machine, Windows 11, PySide6 6.12.0, Direct3D 11, display 165 Hz,
stub chemistry provider. Other machines will differ.

**Frame cost**, window 1920 × 1080, 5 s per view, staged and full-flow records:

| State | Frames/s | Median gap | 99th percentile | Longest | Processor, share of one core |
| --- | --- | --- | --- | --- | --- |
| Cycle, playing | 165 | 6.2 ms | 7.5 ms | 8.6 ms | 44 to 56 % |
| Six scenes, playing | 165 | 6.1 to 6.4 ms | 7.2 to 7.6 ms | 10.8 ms | 21 to 46 % |
| Cycle at 2× | 165 | 6.3 ms | 7.5 ms | 14.4 ms | 52 % |
| Paused | 0 | – | – | – | 3 % |
| Another page shown | 0 | – | – | – | 1 % |

The clock follows the display, so a 60 Hz display asks for fewer frames.

**Memory**, private bytes after collection, deferred deletions dispatched:

| State | Private | Items in the window |
| --- | --- | --- |
| Control: 40 MB held, then released | +40.6 MB, then +0.6 MB | 845 |
| After 5 rounds of 49 views | 771.9 MB | 1 162 |
| After 20 rounds | 774.7 MB | 1 162 |
| After 40 rounds | 775.8 MB | 1 162 |
| After 60 rounds (2 940 views) | 775.6 MB | 1 162 |
| Playing for 3 minutes | 775.6 MB, no growth | 1 899 |
| After 3 000 slider changes in the preview | 777.3 MB | 1 706 |

The first rounds load components and fonts; from round 30 on there is no growth.

### 12.2 Checks

- **Deliberate faults**, one at a time in an exported copy: 23 of 23 caught, two of them
  only after the tests above were added.
- **Screenshots** at 1920 × 1080 and 1366 × 768, dark and light, for each cycle, with a
  bell and a cone, and four frames in time of the turbopump and the cooling scene: looked
  at, no QML warning. The captures show a concept loaded from a file, so they carry the
  stale notice. Each cycle, size and theme was seen, not every combination of them.
- **Motion audit** of `ui/pages/engineanimation`: 0 warnings, every duration a token.
- **Solver calls**: 0 while opening, playing, stepping, picking and browsing; one per
  changed slider while a preview runs. Records made: 0.
- **Full suite** in the PySide6 6.12.0 environment: **11 135 passed, 24 skipped,
  0 failed** (19 min 38 s, 2026-12-16, commit `9a48b9a`). Of the skips, 20 need evidence held only on
  the developer's machine (`/acceptance/`, the research registry), 3 describe an environment
  without CEA or CoolProp, and 1 needs SciPy.
- **The first full run was not clean**: 2 failed, 17 errors. Two causes were in this work:
  the window test imported the stub provider from another folder's `conftest`, and the
  singleton scan did not know `EngineAnimation`. Both are corrected. The third,
  `test_vehicle_sizing_controller.py::test_the_trade_runs_on_request_one_rocket_per_turn`,
  ran over its own 60 s limit in that run, and took 6 s alone and in the second run. This work
  does not touch its code. Other test runs were using the machine afterwards; whether they
  did at that moment was not recorded, so **the cause is unknown**.

- **Full suite on the merge** with AER-8 and the Vehicle page fixes: 11 226 passed,
  24 skipped, 0 failed (23 min 45 s). The sizing test above passed.

### 12.3 Not verified

- The two older environments with PySide6 6.10.2, `.venv` and `.venv-cea`.
- A display other than 165 Hz, and a machine without Direct3D 11.
- A screen reader on the scenes. Their names and roles are set.
- A recorded concept inside the packaged build: there the lesson was opened (§12.4).

### 12.4 After the merge: real providers and the package

- **Records from NASA CEA 3.3.4 and CoolProp 8.1.0**, one per cycle, LOX and methane, 1 MN
  at 100 bar: 35 views and one preview looked at, no QML warning. The drive gas is at 700 to
  933 K, below the stated 1 000 K limit. The expander does not close at this size (339 kg/s
  of coolant needed, 92 kg/s there): its rows read Unresolved and no bar is drawn.
- **Two defects found there and corrected**, each with a test that failed first: the
  envelope scene had the name "Nozzle" over no row, and the turbopump scene named another
  row's reason in place of the reason.
- **The package** built from `af38d58` in another session: its `ui/` is the source's file
  for file, and the page opens in it, dark and light, at both sizes. On Qt's `offscreen`
  platform lines run past the edge of the scrolled drawing at 1366 × 768; on the real
  display they do not, so judge that only there. This package does not have the two
  corrections.

### 12.5 The recorded contour (2026-12-22)

LIQ-14 to LIQ-16 were merged after this page. With a contour in the record the scenes were
then wrong: they said that a bell has no contour, drew a straight wall, and showed Lf, Lc and
Ln that missed L by 21 mm in the test case, because L used the contour and Lc did not. The
cooled wall ended at the throat. Several texts denied a pump speed, channels or a coolant
direction, which a record can now hold.

- **Corrected** as §6 says. The page also no longer draws an engine length that the ledger
  leaves open.
- **Tests**: seven more; five fail on the old code. The drawn wall is read back from its
  pixels and compared with a wall made by hand from the same numbers. No straight piece
  leaves the wall by 0.2 px.
- **Deliberate faults**: 12 of 12 caught.
- **Looked at** on the real display: 13 scenes of five records with the stub gas (bell, cone,
  one half only, refused, with a channel), 1920 × 1080 and 1366 × 768, dark and light; not
  every combination. No QML warning.
- **Full suite** (PySide6 6.12.0, CEA and CoolProp), in six processes side by side: 11 878
  passed, 23 skipped, 0 failed.
- **Not done**: the coolant's route, the channels and the pump sizes are not drawn. The
  package was not built from this change.
