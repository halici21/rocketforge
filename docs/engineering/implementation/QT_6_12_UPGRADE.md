# Qt 6.12 upgrade — PySide6 6.10.2 → 6.12.0

**Verdict: PASS.** RocketForge runs on PySide6 6.12.0 with the whole base
suite green, no QML warning, and no crash, hang or warning in the navigation
smoke test or the session soak after the QML fix (one cold-start hang before
it is explained under the smoke results). `QV4_GC_TIMELIMIT=0` stays: see
[GC decision](#gc-decision).

Branch `claude/deps-pyside6-6-12-fbc36c`, from `master` at `9cd8878`. It
replaces Dependabot PRs #9 (PySide6-Addons 6.12.0) and #10
(PySide6-Essentials 6.12.0), which the owner closed on 2026-12-14.

## What changed

| File | Change |
| --- | --- |
| `requirements.txt` | `PySide6-Essentials==6.12.0` |
| `requirements-3d.txt` | `PySide6-Addons==6.12.0`, in step with Essentials |
| `ui/components/RFToolButton.qml` | the redeclared `property bool enabled` removed; Item's own `enabled` is used |
| `ui/pages/thermochemistry/ThermoSweepFocus.qml` | `palette` renamed `seriesColours` |
| `ui/pages/thermochemistry/ThermoSweepSpeciesChart.qml` | `palette` renamed `seriesColours` |
| `tests/test_package_verification.py` | the pin assertion reads 6.12.0 |
| `README.md`, `docs/engineering/INTERACTIVE_VISUALIZATION_CONTRACT.md` | the stated pin reads 6.12.0 |

No physics, controller or scientific result changed.

## Why PR #10 failed

Qt 6.12 warns when a QML component declares a member that its base object
already has:

    Member enabled of the object RFToolButton_QMLTYPE_… overrides a member of
    the base object. Consider renaming it or adding final or override specifier

Every QML warning fails a RocketForge test, so 30 base tests failed in
PR #10's CI (9519 passed). The production-profile job also showed `palette`
in `ThermoSweepFocus` and `ThermoSweepSpeciesChart` (the "…epFocus" line):
those two load only with NASA CEA present.

### Every shadowed member, measured

A probe compiled all 227 QML files of the interface through
`main.build_engine()` and recorded every "overrides a member" message:

| Tree | Qt 6.12.0 | Qt 6.10.2 |
| --- | --- | --- |
| `master` 9cd8878 | **3**: `RFToolButton.enabled`, `ThermoSweepFocus.palette`, `ThermoSweepSpeciesChart.palette` | 0 |
| this branch | **0** | 0 |

That is exactly the set the PR #10 CI logs show, across all three jobs.

### The fix

- `RFToolButton` declared `property bool enabled: true` on a `Rectangle`.
  Item already has `enabled`, and Item's version already disables the child
  `MouseArea` and key delivery, which is what the button wanted. So the
  redeclaration is removed, not renamed: the seven call sites keep writing
  `enabled:` and now set Item's property. The explicit `root.enabled` guards
  stay; they are now redundant but harmless.
- `ThermoSweepFocus` and `ThermoSweepSpeciesChart` declared
  `readonly property var palette: Theme.series` on an `Item`, which shadows
  Item's `palette`. Both are renamed `seriesColours`. No other file reads them.

Renaming was preferred to the `override` keyword: the fix must also keep
Qt 6.10.2 warning-free, so it can land before the pin bump.

### Shadowing that Qt 6.12 does not report

The crash closure (`NOTATION_NAVIGATION_CRASH.md`, "Found on the way") lists
four other redeclarations: `decimals` in `RFBoundNumberField` (redeclares
`RFNumberField.decimals`), `scale` in `RFReadoutStrip` and `RFResultValue`,
and `state` in a `SideNav` delegate. Qt 6.12.0 emits no warning for any of
them (probe above: 0). They are unchanged here and stay latent.

## Environments

Built for this work only; the owner's `.venv` and `.venv-cea` are untouched.
All packages from PyPI.

| Environment | Contents |
| --- | --- |
| `.venv-qt612` (base) | PySide6-Essentials 6.12.0, shiboken6 6.12.0, numpy 2.5.2, pytest 9.1.1 |
| `.venv-qt612-prod` (production profile) | the above plus PySide6-Addons 6.12.0, cea 3.3.4, CoolProp 8.1.0 |
| `.venv` (owner's, read only) | PySide6-Essentials 6.10.2, numpy 2.5.2, pytest 9.1.1 |

Both new environments sit in the repository root, not in the worktree: the
PySide6 wheel failed to install under the longer worktree path (Windows
long-path limit). Python 3.13 writes a `.gitignore` of `*` into each venv, so
git ignores them.

## Results

All runs on the developer machine (Windows 11, CPython 3.13.2) under heavy
load from other sessions' jobs. The worktree has no `/acceptance/` folder, so
tests that read that evidence skipped themselves, as in CI.

### Full base suite — `-m pytest -q -p no:cacheprovider`

| Qt | Passed | Failed | Skipped | Time |
| --- | --- | --- | --- | --- |
| 6.12.0 (`.venv-qt612`) | 10 155 | **0** | 459 | 876.7 s |
| 6.10.2 (`.venv`) | 10 155 | **0** | 459 | 973.6 s |

The two runs ran at the same time as each other and as the session soak.
Neither timing test (`test_theme_repaint.py`, `test_visual_polish.py`)
failed.

### Production profile, targeted — Qt 6.12.0 with CEA, CoolProp, Addons

`test_species_display_contract.py`, `test_thermochemistry_controller.py`,
`test_thermochemistry_ui_architecture.py`, `test_workspace_consolidation.py`,
`test_viewport_fallback.py`, `test_qt3d_packaging.py`,
`test_shell_navigation_smoke.py`: **160 passed, 0 failed** in 190.1 s. These
load the two sweep components that carried `palette`, solve real chemistry,
and open the Qt Quick 3D view with the 6.12.0 Addons wheel. With Addons
present, all 227 QML files compile (0 component errors).

The full production-profile suite (CEA + CoolProp) was not run under 6.12.

### Navigation smoke test — `tests/application/test_shell_navigation_smoke.py`

13 tests: the eight routes, the audit route under 5 ms incremental steps,
the one-pass unit test, and the three negative controls (warning, crash,
hang). "GC 5" sets `QV4_GC_TIMELIMIT=5` in the environment, which
`configure_application()` respects, so every route runs under Qt's
incremental collector.

| Qt 6.12.0, environment | `QV4_GC_TIMELIMIT` | Passed | Failed | Time |
| --- | --- | --- | --- | --- |
| base (`.venv-qt612`) | 0, as shipped | 13 | 0 | 237.4 s |
| base (`.venv-qt612`) | 5, incremental | 13 | 0 | 201.7 s |
| production (`.venv-qt612-prod`, real chemistry) | 5, incremental | 13 | 0 | 238.3 s |
| production (`.venv-qt612-prod`, real chemistry) | 0, as shipped | 13 of the 160 above | 0 | — |
| base, within the full suite | 0, as shipped | 13 | 0 | — |

The first 6.12 run of the smoke file, before the QML fix, failed one route,
`engine_design_and_back`, as a hang: 0 of 5 steps within 120 s. It was the
first route of the first run under 6.12, so the QML disk cache was cold, and
the machine was loaded. The same route then passed 3 of 3 (5/5 steps,
0 warnings), and passed in every later run above. Recorded because PySide6
6.11.2 once hung opening Thermochemistry; this does not reproduce that.

### Session soak — 40 rounds, one process, every workspace

One process drives the real shell (`shell_navigation_driver.py`, the route
engine of `rocketforge/application/navsmoke.py`) through 40 rounds of a mixed
route: every Analysis workspace, every Navigation page of the liquid-engine,
propulsion-system and vehicle lines, Nozzle Lab sections, solid
(`rp1311-example5`) and bipropellant chemistry, Engine Design and back. 53
steps a round plus one `solve`: 2121 steps. Base environment, so
Thermochemistry shows its "provider unavailable" state. A run passes only if
it exits cleanly, completes every step and logs no Qt/QML warning. The route
exceeds the Windows command-line limit, so a two-line shim passes it to the
unchanged driver through a file.

| Qt | `QV4_GC_TIMELIMIT` | Runs | Clean | Crash | Hang | Runs with a warning |
| --- | --- | --- | --- | --- | --- | --- |
| 6.12.0 | 0, as shipped | 2 | 2 | 0 | 0 | 0 |
| 6.12.0 | 5, incremental | 6 | 6 | 0 | 0 | 0 |
| 6.10.2, **control** | 5, incremental | 4 | 3 | 0 | 0 | **1** |

Every run took 1436–1656 s. The 6.12 runs at GC 0 and the first two at GC 5
ran four at once; the other four 6.12 runs ran beside the four controls,
eight at once.

The control shows that the soak can still see the defect: on Qt 6.10.2 with
the incremental collector, one run logged

    RFSegmentedControl.qml:25: TypeError: Value is undefined and could not be
    converted to an object

which is one of the freed-object signatures that preceded every crash in
`NOTATION_NAVIGATION_CRASH.md`. Qt 6.12.0 logged nothing in 6 of 6 runs with
the same route and collector setting.

## GC decision

**Keep `QV4_GC_TIMELIMIT=0`.** `main.configure_application()` is
unchanged.

CLAUDE.md allows removing the setting only after the navigation smoke test
and the session soak both pass with the incremental collector on the new Qt.
Both passed here: smoke 13/13 (base) and 13/13 (production), soak 6 of 6
clean runs. That meets the gate. It does not yet show that the defect is
gone:

- Before the closure, 6.10.2 logged a warning in 2 of 8 soak runs under the
  incremental collector; the control here logged one in 1 of 4. At a 25 %
  rate per run, 6 clean runs happen by chance with a probability of
  0.75^6 = 18 %. About 20 clean runs would bring that under 0.5 %.
- No Qt 6.11 or 6.12 change note was found that names the collector defect.
  None was searched for beyond the 6.10.2 note cited in the crash closure.
- The cost of keeping it is small: a one-pass cycle took 12.8 ms at the
  median on 6.10.2 (crash closure, "Cost").

So the upgrade keeps one-pass collection, and the smoke test keeps its 5 ms
incremental route, which still guards the notation allocation pattern.
Removing the setting is a separate decision for the owner, with a longer soak
(for example 20 runs at GC 5 on 6.12.0) as its evidence.

## After the merge (2026-12-15)

- **CI on the merged `master` (062d692):** all three jobs passed, the
  production profile (NASA CEA + CoolProp) included.
- **Addons list re-measured under 6.12.0.** `addons_usage_probe.py` drove the
  real window (windows platform, Direct3D 11) through the 3D view, the
  standard views, both projections, the cutaway, the flow and a theme switch.
  It loaded the same 8 Addons modules as under 6.10.2, with no QML warning.
  With the 5 QML metadata files, `packaging/qt3d_runtime.py` keeps its 13
  entries; all 13 exist in the 6.12.0 wheel (13.6 MB).

## Not done here

- The canonical package (`build_exe.bat` → `dist/RocketForge/`) was not
  rebuilt. `.venv-cea` must move to 6.12.0 first: the build refuses any
  PySide6 other than the pinned one.
