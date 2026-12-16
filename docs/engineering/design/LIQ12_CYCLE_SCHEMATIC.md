# LIQ-12 — Cycle schematic and the Engine Design canvas

**Status: IMPLEMENTED (2026-12-16).** The owner delegated the decisions on
2026-12-13 ("kararları sen alıp iteratif ilerle") and asked for the LIQ track to
go on on 2026-12-16. Each decision taken is in §9 and can be reopened.

Scope decision D8 kept two questions for the time when pumps and a turbine have
a model. [LIQ8_POWER_BALANCE.md](LIQ8_POWER_BALANCE.md) §10 repeated them:

1. Should the concept page show a cycle schematic with the ledger rows on it?
2. Should the Engine Design canvas read the concept?

LIQ-12 answers both with yes, in two parts. **Part 1** is the schematic (§2 to
§6). **Part 2** is the canvas (§7). LIQ-12 adds no physics, no input, no ledger
row and no record version: it draws a record that LIQ-7 to LIQ-11 already write.

## 1. Where it lives

| Part | Location |
| --- | --- |
| Topology and geometry of the drawing, from a record | `rocketforge/application/analysis/engine_schematic_service.py` |
| Row models for the page | `rocketforge/application/analysis/engine_concept_controller.py` |
| The drawing | `ui/pages/engineconcept/CycleSchematic.qml` |
| The switch between ledger and schematic | `ui/pages/EngineConceptPage.qml` |
| The concept in Engine Design (part 2) | `ui/engine/workspaces/ConceptDocument.qml`, `ui/engine/ConceptPanel.qml`, `ui/engine/inspector/ConceptInspector.qml` |

No new page. The page's result panel gets two views of one record: **Ledger**,
which stays the first, and **Cycle**.

## 2. What the drawing reads

The **recorded** concept, and nothing else. It never reads an input field or an
upstream page. It is rebuilt when a concept is recorded or loaded, which are the
only two ways a record changes. Opening the page, the switch, the theme and the
window size call no solver and record nothing.

A stale concept stays drawn, as its ledger does. A line above the drawing says
that it shows the concept as recorded.

## 3. Which components exist

The topology follows from the record's feed-architecture and power-cycle rows.
A component is drawn only when a model of the chain gives it rows:

| Component | Model | Drawn for |
| --- | --- | --- |
| Main injector | LIQ-6 | every engine |
| Combustion chamber | LIQ-4, LIQ-5 | every engine |
| Nozzle | LIQ-4, LIQ-11 | every engine |
| Pump, per branch | LIQ-8, LIQ-10 | pump-fed |
| Turbine, and its shaft | LIQ-8, LIQ-10 | gas generator, expander, staged; two for full-flow |
| Gas generator | LIQ-8 §3.2 | gas generator |
| Preburner | LIQ-10 §3.3, §3.4 | staged; two for full-flow |
| Kick pump | LIQ-10 §3.3 | staged, on the branch that is not the drive branch |
| Cooling jacket | LIQ-9 | when the coolant is stated; always for an expander |

Two things are the engine's **boundary**, not components. They have a dashed
outline: the propellant **supply** of each branch, and the **dumped exhaust** of
a gas generator.

**Not drawn, because no model has them:** tanks, valves, regulators, igniters,
boost pumps, gears, a preburner's injector, ducts, the turbine-exhaust nozzle.

### 3.1 Streams, per cycle

"→" is a stream. The drive branch `d` is the one that carries the turbine
exhaust, `m` is the other one.

| Cycle | Streams |
| --- | --- |
| Pressure-fed | supply → injector, both branches |
| Gas generator | supply → pump → injector, both; each pump → gas generator → turbine → dumped exhaust |
| Expander | supply → pump, both; pump m → injector; pump d → jacket → turbine → injector; jacket → injector past the turbine |
| Staged | supply → pump, both; pump m → injector; pump m → kick pump → preburner; pump d → preburner → turbine → injector; pump d → injector when y is below 1 |
| Full-flow | supply → pump, both; each pump → both preburners; preburner b → turbine b → injector |

Shafts: one turbine on both pumps and the kick pump, as LIQ-8 §3.3 and LIQ-10
§3.3 balance them; in full-flow each turbine on its own pump.

The **drive branch is read, not decided again**: in a staged record the kick-pump
rows of the drive branch are Not applicable (LIQ-10 §4); in an expander it is the
stated coolant's branch.

**The jacket** stands right after its branch's pump. LIQ-6 puts the jacket loss in
that branch's pressure ledger, LIQ-10 adds that loss to every stream of the
branch, and LIQ-9 takes the coolant share of the whole LIQ-4 branch flow. So
**every** stream of the cooled branch leaves from the jacket: to the injector, to
the preburner, to the kick pump. Read the table with "jacket" for that pump. The
one exception is the feed of a gas generator, which LIQ-8 adds to the pump flow
on top of the LIQ-4 branch flow: it leaves from the pump.

When only a share of the branch is coolant, the rest passes beside the jacket.
The ledger has no row for that stream, so no line is drawn for it and a note says
so.

### 3.2 When the topology itself is open

A connection that depends on something unresolved is not drawn, and a note under
the drawing says what is missing and why.

| Open | Drawn | Note |
| --- | --- | --- |
| Feed architecture | injector, chamber, nozzle | the feed path is open in LIQ-2 |
| Power cycle | also supplies and pumps | what drives the pumps, and where their streams go, is open in LIQ-2 |
| Coolant of an expander | pumps, jacket, turbine, gas line | which branch feeds the jacket is not stated |
| Rich side of a staged engine | pumps, preburner, turbine, gas line; no kick pump, no pump → injector | the preburner-O/F reason from the ledger |
| Coolant, any other cycle | no jacket | cooling is not on the drawing: coolant not stated |

## 4. The rows on the drawing

Each component carries a few ledger rows. The value text is the ledger's own, with
the same digits and the same unit, so the two views cannot disagree.

| Component | Rows |
| --- | --- |
| Supply | inlet temperature; pressure-fed also LIQ-6's required upstream pressure and SYS-5's required tank pressure |
| Pump | inlet pressure, discharge pressure, flow, power |
| Kick pump | pressure rise, flow, power |
| Gas generator, preburner | O/F, pressure, gas temperature; staged also the share y |
| Turbine | pressure ratio, exit pressure, exit temperature, flow, power |
| Jacket | heat load, coolant flow, coolant share, outlet temperature, outlet pressure; expander also the bypass |
| Injector | flow and Δp, per branch |
| Chamber | pressure, temperature, flow |
| Nozzle | target thrust, exit pressure, exit temperature, ideal Isp |
| Dumped exhaust | stated Isp of the exhaust, Isp penalty |

A gas generator's pump has no discharge row of its own: LIQ-8 P3 takes LIQ-6's
required upstream pressure as the discharge, and the drawing shows that row. With
the cycle open nothing says what a pump delivers, so the drawing shows the
pressure-rise row, which is Unresolved.
Every other row stays in the ledger.

## 5. States

| State | On the drawing |
| --- | --- |
| Computed | the value and the mark **C** |
| Stated | the value and the mark **S** |
| Unresolved | the word "Unresolved" in the warning colour, and the mark **U** |
| Not applicable | the words "Not applicable", muted, and the mark **N** |

The marks are letters, and a legend under the drawing names them, so no state
depends on colour. A value's tooltip gives the ledger's full label, the state in
words, the source gate, and the reason or the note. The reason of each Unresolved
value on the drawing is also listed under it, so it does not need a pointer.

A record written by an older version can lack a row that the drawing asks for.
That value reads "Not in this record". It is never left out.

## 6. The drawing

**Geometry.** Four columns at most: the drive gas's source; the pumps and
turbines; whatever lies between them and the thrust chamber; the thrust chamber.
The oxidiser is at the top, the fuel at the bottom. Positions are presentation,
computed in Python and tested. A column or row that a cycle does not use is
closed up. A permanent line says that connections come from the recorded cycle
and that positions and sizes carry no meaning.

**Streams.** Oxidiser, fuel, drive gas, shaft and heat each have a colour and a
line pattern, named in the legend; liquid streams share a pattern and are told
apart by the names of the pumps and supplies at their ends. An arrowhead at the
end gives the direction.

**Size.** The drawing grows with the panel up to 1.5 times and never shrinks
below its natural size, because 11 px text would not be readable. A smaller panel
scrolls.

**Motion.** Overruled by the owner on 2026-12-16: the drawing now moves, as
[ENGINE_CONCEPT_ANIMATION.md](ENGINE_CONCEPT_ANIMATION.md) §4 says. The decision as it was
taken: none. The arrowheads give the direction. A moving mark would add no
information, would need a speed the record does not have for every stream, and
would keep the page painting while nobody changes anything.

**For a screen reader** the drawing has a text alternative: its streams as a list.

## 7. Part 2: the Engine Design canvas

### 7.1 What the mode showed before (audit of 2026-12-16)

No value in Engine Design came from a model. Every place that held one:

| Place | What it held |
| --- | --- |
| `MockEngineData.qml`, demo engine | "LOX / CH₄", "Vacuum", "Pintle", "Regen cooled", "Bell", em-dash rows; called a gas generator, with neither a gas generator nor a turbine |
| `MockEngineData.qml`, injector and nozzle forms | invented inputs that nothing read: pintle 38.00 mm, annulus gap 1.150 mm, 24 slots, area ratio 12.400, throat 120.00 mm, half-angle 15.00°, "Bell (80 %)" |
| `MockEngineData.qml`, rest | two studies that do not exist, a fixed "Incomplete" state; also the cycle thumbnails and the command list, which are interface text |
| `ComponentRegistry.qml` | a readout per component type: em dashes, and words that state a design ("Pintle", "Torch", "Open", "Centrifugal", "Milled channel", "Fuel rich") |
| `EngineModel.qml` | defaults "Gas generator", "LOX / CH₄", "Vacuum" for an engine nobody described |
| Injector and nozzle drawings | a pintle and a nozzle contour drawn by hand (`MockData.nozzleContour`) |
| Inspectors, bottom panel, toolbar, status bar | em-dash rows and disabled "Results" and "Flow" views "until a solver exists" |

### 7.2 Two documents that cannot be confused

Engine Design opens with two fixed tabs.

**Engine Concept** (first). The recorded concept, with the same drawing component
as the Engine Concept page, so the two pages cannot differ. Here a component can be
selected, with the pointer or the keyboard. The left panel lists the components of
the record. The inspector gives each row of the selected component with its full
label, value, unit, state in words, source, and reason or note. It is read-only:
Record stays on the Engine Concept page, and a button goes there.

Without a record there is no drawing, list or row. The tab says that no concept is
recorded and that the **Engine Concept** page in the Liquid Engine group records one,
with a button that opens it.

**Sketch** (second). The editor as it was: palette, canvas, connections, structural
checks. It holds **no value at all**: a node has a name and a type. A permanent line
on the canvas says so. The sketch is not read from the concept and does not write to
it.

### 7.3 What is removed

`MockEngineData.qml`; the registry's readouts and design words; the injector and
nozzle workspaces with their forms and drawings, and the contour in `MockData.qml`;
the em-dash rows of the inspectors; the planned "Studies"; the disabled Results and
Flow views. The cycle thumbnails move into the new-sketch dialog and the command list
into the command palette, the only users of each. The example arrangement stays as a
sketch of names and lines without a cycle name.

A sketch component's own tab keeps its frame and says that a sketch holds no values.

### 7.4 States

| State | Concept tab |
| --- | --- |
| No record | empty state that names the page to open |
| Recorded, current | drawing, list, inspector |
| Stale | the same, with the stale line above the drawing and the status in the inspector |
| The selected component is not in a new record | the selection is cleared |

## 8. Verification

1. **Topology, by hand**: the streams of §3.1 for each cycle, written in the test
   and not read from the service.
2. **Open topologies**: each row of §3.2.
3. **Parity**: every value on the drawing equals the ledger's text, unit, state
   and source for the same row.
4. **States**: each state on the drawing; no Unresolved value shows a digit; every
   Unresolved value has its reason in the list.
5. **Only the record**: the same record gives the same drawing; a changed input
   leaves it unchanged until the next Record; a loaded record draws itself.
6. **Geometry**: no two boxes overlap; every stream starts and ends on the edge
   of its own box; no stream passes through a box; every label lies in its box.
7. **Runtime**: the switch, the theme and the size solve and record nothing; no
   QML warning.
8. **Screenshots** at 1920 × 1080 and 1366 × 768, dark and light, for every cycle
   and the open states.
9. **Engine Design without a record**: no drawing, no row, and the page to open is
   named; its button opens it.
10. **Engine Design with a record**: the drawing, the list and the inspector give the
    record's rows; selecting, switching tabs, theme and size record and solve nothing.
11. **No mock value**: no file of the mode names `MockEngineData` or `MockData`, and no
    text on screen in the sketch is an em dash or a number other than a count or the zoom.

## 9. Decisions taken under delegation (2026-12-16)

| # | Decision | Alternative not taken |
| --- | --- | --- |
| S1 | a second view of the result panel; the ledger stays first | a new page, or a drawing above the ledger that takes its height |
| S2 | drawn from the record only | also preview the live inputs: a drawing beside a result that does not match it |
| S3 | an unknown connection is left out and named in a note | draw it dashed: a dashed line still says "there is a pipe here" |
| S4 | the drive branch is read from the rows | compare the two O/F values again in the view: a second place that decides it |
| S5 | a jacket after its branch's pump, and every stream of that branch from the jacket | only the injector's stream from the jacket: at a coolant share of 100 % more would then leave the pump than enters it |
| S6 | a stream without a ledger row of its own is drawn only when the model has it as a stream (a pump's feed to the gas generator, the part 1 − y) | a line for the uncooled part too, whose destination the model does not say |
| S7 | the ledger's text, digit for digit | fewer digits on the drawing: two views of one value that differ |
| S8 | state as a letter with a legend, plus words for a missing value | colour alone, or the full word on every row |
| S9 | no motion (overruled by the owner on 2026-12-16, [ENGINE_CONCEPT_ANIMATION.md](ENGINE_CONCEPT_ANIMATION.md) A1) | dashes that move along each stream |
| S10 | geometry in Python, with tests | JavaScript in the page |
| S11 | supply and dumped exhaust as a dashed boundary | a tank: the concept has no tank, only SYS-5's required tank pressure |
| S12 | the concept and the sketch are two tabs | load the record into the editor's nodes: a user could then move a line or rename a pump, and the canvas would show an engine that nobody recorded; the editor's ports also cannot express a record's streams (two streams into one injector inlet, a kick pump) |
| S13 | the same drawing component on both pages | a second renderer of the same record, which can differ |
| S14 | the concept is the first tab, also without a record | the sketch first: the mode would open on the part that is not an engine |
| S15 | a sketch holds no values, not even empty rows | keep em-dash rows: a row that nothing can ever fill |
| S16 | the injector and nozzle forms are removed | fill them from the record: a third copy of rows that the concept ledger and their own pages (Injector, Chamber Geometry) already show |
| S17 | the selected component's rows are those of the drawing; the button leads to the full ledger | all ledger rows in the inspector: a second ledger in a narrow column |
| S18 | `loadDemo()` keeps its name | rename it: capture scripts under `experiments/` call it |

## 10. Not in LIQ-12

Any new physics, row, input or record version; editing on the drawing; pressures
between components that no row holds; a turbopump, preburner or channel layout;
export of the drawing.

## 11. Implementation, part 1 (2026-12-16)

The files are those of §1. `engine_concept_service.py` gained two small public
readers of a row, its display unit and its state in words, so the drawing and the
ledger use one formatter.

| Check | File |
| --- | --- |
| Streams of each cycle by hand, open topologies, parity with the ledger, states, round trip, geometry | `tests/application/test_engine_schematic.py` (40 tests over 42 records) |
| The page: the switch, theme and size record and solve nothing, parity on screen, no cut value, the drawing stays the record's while an input is edited | `tests/application/test_engine_concept_runtime.py` |

**Found by looking.** The first version sent a staged engine's direct stream from
the pump although the whole branch was coolant, so more left the pump than entered
it. Every test passed, because the expected streams had the same error. The
numbers on the screenshot showed it. §3.1 now has one rule: every stream of the
cooled branch leaves from the jacket. A second look found LIQ-6's required
pressure labelled as the pump discharge while the cycle was open (§4).

**Deliberate faults.** 14 faults were put into the source one at a time, among
them an unresolved value shown as 0, a swapped drive branch, a missing note, a
line through a box and a drawing that is not rebuilt. The tests caught all 14.

**No cycle puts a Not applicable row on its drawing today**: those rows belong to
parts the cycle does not have. The state is drawn and tested on a changed record.

**Size.** The widest drawing is 820 px; the view has 833 px at 1366 × 768. The
drawing is up to 630 px high, so at 1366 × 768 (a view of 416 px) it scrolls.

## 12. Implementation, part 2 (2026-12-16)

Added: the three files of §1 and `SketchComponentDocument.qml`, `SketchNote.qml`.
Removed: `MockEngineData.qml`, the injector and nozzle forms, their frame and
field, the placeholder workspace and both section drawings. The picture in the
new-sketch dialog is now `CycleThumbnail.qml`, so its name no longer equals the
record's drawing. `CycleSchematic.qml` gained a selection, off on the concept page.

| Check | Measured |
| --- | --- |
| Engine Design in the running application | 5 new tests and 1 static test in `tests/application/test_engine_concept_runtime.py`; the file has 19 |
| Recording and solving while Engine Design is used | 0 solver calls, 0 provider calls, 0 records |
| Deliberate faults | 15 put in one at a time, 15 caught |
| Screenshots | 72 captures: 6 records and the sketch states, 1920 × 1080 and 1366 × 768, dark and light; no QML warning, no cut value; a sample was looked at |
| A chain solved with NASA CEA | gas generator, O₂/CH₄: (4,059.8 + 4,347.9) kW ÷ 0.98 = 8,579.3 kW, the turbine power on the drawing |
| Full suite at `bcf03f4` (PySide6 6.12, NASA CEA, CoolProp) | 10865 passed, 24 skipped, 0 failed, 24 min 25 s; 20 of the skips need untracked developer-machine evidence, 4 describe another environment |

**A fault the first test missed.** A selection kept after the new record lost the
component was not caught, because the inspector was empty in both cases. The test
now reads the selection itself.

**Found by looking.** At 1366 × 768 the tab is 736 px wide and the drawing up to
820 px, so the thrust chamber was cut off with no sign that the view scrolls. The
scroll bars now stay on while something lies outside, and a component picked in
the list is scrolled into view. The shared `RFScrollBar` sets only a width, so a
horizontal bar has no height; the height is set here, and the shared component is
left as a follow-up.

**Limits.** At 1366 × 768 the widest drawings need scrolling; a closed side panel
makes room. The `engine-design` capture of `experiments/readme_r3/capture_readme.py`
now opens on the concept tab; its picture in `docs/images` was taken from the CEA
chain above.
