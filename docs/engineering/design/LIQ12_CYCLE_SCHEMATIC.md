# LIQ-12 — Cycle schematic and the Engine Design canvas

**Status: part 1 IMPLEMENTED, part 2 in design (2026-12-16).** The owner delegated the decisions on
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

**Motion.** None. The arrowheads give the direction. A moving mark would add no
information, would need a speed the record does not have for every stream, and
would keep the page painting while nobody changes anything.

**For a screen reader** the drawing has a text alternative: its streams as a list.

## 7. Part 2: the Engine Design canvas

Written before part 2 is built; see the commit that follows part 1.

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
| S9 | no motion | dashes that move along each stream |
| S10 | geometry in Python, with tests | JavaScript in the page |
| S11 | supply and dumped exhaust as a dashed boundary | a tank: the concept has no tank, only SYS-5's required tank pressure |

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

**Size.** The widest drawing is 820 px; the view has 821 px at 1366 × 768. The
drawing is up to 630 px high, so at 1366 × 768 (a view of 416 px) it scrolls.
