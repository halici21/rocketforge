"""LIQ-7 data: the ledger row, the stated inputs, the cycle table and the record."""

from __future__ import annotations

import math

import pytest

from rocketforge.engine.concept import (
    CYCLE_ROWS,
    ConceptInputs,
    ConceptRecord,
    ConceptRow,
    FeedState,
    MassBasis,
    RowState,
    cycle_state,
)
from rocketforge.engine.propulsion_system.records import Upstream
from rocketforge.engine.requirement import CyclePreference as Cy
from rocketforge.engine.requirement import FeedArchitecture as Fa

UP = tuple(Upstream(g, g.lower() * 8, "ok") for g in ("LIQ-2", "LIQ-3", "LIQ-4", "LIQ-5",
                                                       "LIQ-6"))
ROW = ConceptRow("burn_time", "Burn time", "requirement", RowState.STATED, value=200.0,
                 unit="s", source="LIQ-2")


def test_a_known_row_has_a_value_and_an_unknown_row_says_why():
    with pytest.raises(ValueError):
        ConceptRow("x", "x", "requirement", RowState.STATED, source="LIQ-2")
    with pytest.raises(ValueError):
        ConceptRow("x", "x", "requirement", RowState.UNRESOLVED, value=0.0, source="LIQ-2",
                   reason="r")
    with pytest.raises(ValueError):
        ConceptRow("x", "x", "requirement", RowState.UNRESOLVED, source="LIQ-2")
    with pytest.raises(ValueError):
        ConceptRow("x", "x", "requirement", RowState.COMPUTED, value=math.nan, source="LIQ-4")
    for bad in ({"group": "nozzle"}, {"branch": "both"}, {"source": "LIQ-10"}):
        with pytest.raises(ValueError):
            ConceptRow(**{**ROW.to_dict(), "state": RowState.STATED, **bad})
    assert ConceptRow.from_dict(ROW.to_dict()) == ROW and ROW.id == "requirement.burn_time"


@pytest.mark.parametrize("feed, cycle, key, state, reason", [
    (Fa.PRESSURE_FED, None, "turbine_power", RowState.NOT_APPLICABLE, "pressure-fed"),
    (Fa.AUTO, None, "turbine_power", RowState.UNRESOLVED, "feed architecture open in LIQ-2"),
    (Fa.PUMP_FED, Cy.AUTO, "pump_power", RowState.UNRESOLVED, "cycle open in LIQ-2"),
    (Fa.PUMP_FED, Cy.GAS_GENERATOR, "dumped_exhaust_penalty", RowState.UNRESOLVED,
     "power balance not computed"),
    (Fa.PUMP_FED, Cy.STAGED_COMBUSTION, "engine_impulse", RowState.NOT_APPLICABLE,
     "staged combustion"),
    (Fa.PUMP_FED, Cy.EXPANDER, "dumped_exhaust_penalty", RowState.UNRESOLVED,
     "no cycle model in this build"),
    (Fa.PUMP_FED, Cy.STAGED_COMBUSTION, "dumped_exhaust_penalty", RowState.NOT_APPLICABLE,
     "staged combustion"),
    (Fa.PUMP_FED, Cy.FULL_FLOW_STAGED_COMBUSTION, "dumped_exhaust_penalty",
     RowState.NOT_APPLICABLE, "staged combustion"),
    (Fa.PUMP_FED, Cy.STAGED_COMBUSTION, "turbine_power", RowState.UNRESOLVED,
     "no cycle model in this build"),
])
def test_the_cycle_table(feed, cycle, key, state, reason):
    got, why = cycle_state(feed, cycle, key)
    assert got is state and why.startswith(reason)


def test_no_cycle_row_is_ever_computed():
    for feed in Fa:
        for cycle in (None, *Cy):
            for key, *_ in CYCLE_ROWS:
                assert cycle_state(feed, cycle, key)[0] is not RowState.COMPUTED


def test_stated_inputs():
    assert ConceptInputs().issues() == ()
    assert [c for c, *_ in ConceptInputs(engine_mass=10.0).issues()] == ["MASS_BASIS_UNRESOLVED"]
    assert ConceptInputs(engine_mass=10.0, mass_basis=MassBasis.WET).issues() == ()
    assert [c for c, *_ in ConceptInputs(eta_cstar=1.2, eta_cf=0.0).issues()] == [
        "ETA_CSTAR_INVALID", "ETA_CF_INVALID"]
    inputs = ConceptInputs(1.0, MassBasis.DRY_WITH_ACCESSORIES, 1.0, 0.5)
    assert ConceptInputs.from_dict(inputs.to_dict()) == inputs
    assert inputs.fingerprint != ConceptInputs().fingerprint


def test_a_record_names_every_required_gate_and_sys5_only_when_current():
    ok = ConceptRecord(UP, FeedState.NONE, ConceptInputs(), (ROW,), feed_reason="none")
    assert ok.open_count == 0 and ok.row("requirement.burn_time") == ROW
    with pytest.raises(ValueError):                    # a gate missing
        ConceptRecord(UP[:4], FeedState.NONE, ConceptInputs(), (), feed_reason="none")
    with pytest.raises(ValueError):                    # SYS-5 recorded but not current
        ConceptRecord(UP + (Upstream("SYS-5", "f", "ok"),), FeedState.NONE, ConceptInputs(),
                      (), feed_reason="none")
    with pytest.raises(ValueError):                    # current without its identity
        ConceptRecord(UP, FeedState.CURRENT, ConceptInputs(), ())
    with pytest.raises(ValueError):                    # unused without a reason
        ConceptRecord(UP, FeedState.STALE, ConceptInputs(), ())
    with pytest.raises(ValueError):                    # a row twice
        ConceptRecord(UP, FeedState.NONE, ConceptInputs(), (ROW, ROW), feed_reason="none")
    current = ConceptRecord(UP + (Upstream("SYS-5", "f", "ok"),), FeedState.CURRENT,
                            ConceptInputs(), ())
    assert current.upstream_of("SYS-5").fingerprint == "f"
