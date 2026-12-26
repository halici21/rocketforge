"""Record the example engine of the Engine Hardware page: 20 kN, oxygen and methane, 40 bar.

It drives the application's own chain, from the requirement to the engine concept, with NASA CEA
and CoolProp, and writes the record that the page shows when no concept of the user's exists:

    .venv-cea/Scripts/python.exe examples/engine_hardware_example.py

The numbers below are the designer's statements. Everything else in the file is computed. The
engine is an illustration of the method, not a proven design (``HW1_ENGINE_HARDWARE.md`` section 7).
"""

from __future__ import annotations

import math
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from rocketforge.application.analysis import (  # noqa: E402
    chamber_geometry_service,
    chamber_sizing_service,
    engine_concept_service,
    injector_service,
    propellant_trade_service,
)
from rocketforge.application.analysis.engine_channel_service import _coolant  # noqa: E402
from rocketforge.engine.concept import ConceptInputs, ConceptRecord  # noqa: E402
from rocketforge.engine.contour import ContourInputs  # noqa: E402
from rocketforge.engine.cooling import CoolingInputs  # noqa: E402
from rocketforge.engine.cooling_channel import ChannelInputs, ChannelRoute  # noqa: E402
from rocketforge.engine.envelope import EnvelopeInputs, NozzleShape  # noqa: E402
from rocketforge.engine.propellant_trade import PerformanceBasis  # noqa: E402
from rocketforge.engine.requirement import EngineRequirement  # noqa: E402

OUT = ROOT / "rocketforge" / "data" / "engines" / "example_lox_methane_20kn.json"
BAR, DEG, MM = 1.0e5, math.pi / 180.0, 1.0e-3
AREA_RATIO = 5.5
REQUIREMENT = EngineRequirement(thrust=20.0e3, burn_time=60.0, name="Example, 20 kN")
SETTINGS = propellant_trade_service.TradeSettings(
    chamber_pressure=40.0 * BAR, mixture_ratio_mode="explicit", mixture_ratio=2.8,
    performance_basis=PerformanceBasis.IDEAL_AREA_RATIO, area_ratio=AREA_RATIO)
GEOMETRY = chamber_geometry_service.GeometrySettings(
    characteristic_length=0.9, contraction_ratio=3.2, converging_half_angle_deg=30.0)
CONTOUR = ContourInputs(upstream_radius=1.0, downstream_radius=0.4, initial_angle=24.0 * DEG,
                        exit_angle=12.0 * DEG)
ENVELOPE = EnvelopeInputs(shape=NozzleShape.BELL, bell_fraction=0.8, forward_length=0.15)
COOLING = CoolingInputs(throat_curvature=0.7, cooled_area_ratio=AREA_RATIO, coolant="fuel",
                        coolant_share=1.0, inlet_temperature=120.0, inlet_pressure=120.0 * BAR)
CHANNEL = ChannelInputs(route=ChannelRoute.FROM_NOZZLE, channels=120.0, rib=0.8 * MM,
                        chamber_depth=1.1 * MM, throat_depth=1.1 * MM, end_depth=2.2 * MM,
                        wall_thickness=0.8 * MM, wall_conductivity=320.0, roughness=3.0e-6,
                        wall_limit=800.0)
DROP = 8.0 * BAR


def _sized():
    definition, issues = propellant_trade_service.build_definition(REQUIREMENT, SETTINGS)
    assert definition is not None, issues
    key = next(k for k in definition.candidates if "ch4" in k)
    rows = tuple(propellant_trade_service.evaluate_candidate(definition, k)
                 for k in definition.candidates)
    trade = propellant_trade_service.assemble_result(definition, rows).with_selection(key)
    point, _ = chamber_sizing_service.operating_point(trade, stale=False)
    chamber, issues = chamber_sizing_service.build_definition(
        point, chamber_sizing_service.SizingSettings())
    assert chamber is not None, issues
    return trade, chamber_sizing_service.solve_sizing(chamber)


def build() -> ConceptRecord:
    trade, sizing = _sized()
    basis, issues = chamber_geometry_service.throat_basis(sizing, False)
    definition, issues = chamber_geometry_service.build_definition(basis, GEOMETRY)
    assert definition is not None, issues
    geometry = chamber_geometry_service.solve_geometry(definition)
    inputs = ConceptInputs(contour=CONTOUR, envelope=ENVELOPE, cooling=COOLING, channel=CHANNEL)
    fuel_density = 60.0                                    # a first guess; the jacket's outlet replaces it
    for _ in range(3):
        oxidiser = injector_service.BranchSettings(DROP, 0.75, density=1140.0)
        fuel = injector_service.BranchSettings(DROP, 0.75, density=fuel_density)
        flows, issues = injector_service.flow_basis(sizing, stale=False)
        study, issues = injector_service.build_definition(flows, oxidiser, fuel)
        assert study is not None, issues
        injector = injector_service.solve_injector(study)
        chain, issues = engine_concept_service.resolve_basis(
            trade, sizing, False, geometry, False, injector, False, None, False)
        assert chain is not None, issues
        record = engine_concept_service.record_concept(chain, inputs)
        outlet = record.profile[-1].coolant_temperature
        fluid, why, _model = _coolant(COOLING, CHANNEL, "LCH4")
        assert fluid is not None, why
        fuel_density = round(fluid.state(outlet, 40.0 * BAR + DROP).density, 2)
    return record


if __name__ == "__main__":
    result = build()
    for row in result.rows:
        if row.group in ("cooling", "channel", "contour", "closure") or row.key in ("pressure_drop",):
            print(row.id, "|", row.state.value, "|", row.value if row.value is not None else row.text,
                  "|", row.reason[:90])
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(result.to_json(), encoding="utf-8", newline="\n")
    print(OUT, OUT.stat().st_size)
