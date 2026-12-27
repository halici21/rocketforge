"""V2: numbers in the services' tables that come from a source, and the table of the upstream results."""

from __future__ import annotations

import pytest

import test_engine_concept as concept_tests  # noqa: E402  (same directory)
import test_engine_power as power_tests  # noqa: E402

from rocketforge.application.analysis import engine_concept_service as service
from rocketforge.application.analysis import engine_turbopump_service as pumps
from rocketforge.application.analysis import injector_service
from rocketforge.engine.chamber_sizing import SIZING_SCHEMA_VERSION


@pytest.mark.parametrize("ratio, kind", [
    (0.199, "two-row velocity-compounded"), (0.201, "two-stage pressure-compounded"),
    (0.339, "two-stage pressure-compounded"), (0.341, "reaction"), (0.9, "reaction")])
def test_the_turbine_types_change_where_sp8107_p46_says(ratio, kind):
    assert pumps._velocity_ratio_note(ratio) == f"NASA SP-8107 p. 46 uses a {kind} turbine at this ratio"


def test_the_upstream_table_names_every_result_and_says_when_a_feed_network_is_not_used(stub_gateway):
    for with_feed in (True, False):
        r = concept_tests.record(concept_tests.chain(with_feed=with_feed))
        found = service.upstream_rows(r)
        assert [x["gate"] for x in found] == ["LIQ-2", "LIQ-3", "LIQ-4", "LIQ-5", "LIQ-6", "SYS-5"]
        for shown, kept in zip(found, r.upstream):
            assert (shown["identity"], shown["rowStatus"]) == (kept.fingerprint[:12], kept.status)
            assert len(shown["identity"]) == 12
        assert (found[-1]["identity"] == "—") == (not with_feed)
        if not with_feed:
            assert found[-1]["rowStatus"] == r.feed_reason != ""


def test_power_inputs_belong_to_an_engine_with_a_modelled_cycle(stub_gateway):
    assert not service.power_applies(None)
    for requirement, applies in ((concept_tests.BASE, False), (power_tests.GG, True)):
        basis, _ = concept_tests.resolve(concept_tests.chain(requirement, with_feed=False))
        assert service.power_applies(basis) == applies


def test_the_pair_table_of_an_injector_has_one_unit_for_each_row(stub_gateway):
    import test_injector as injector_tests

    result = injector_tests.study(injector_tests.sizing())
    for row in injector_service.pair_rows(result):
        assert row["unit"] == injector_service.DISPLAY[row["key"]][0]
        assert isinstance(row["unit"], str)


def test_the_number_of_a_sizing_file_is_the_one_that_files_carry():
    """A new number needs a new reader; it does not change alone."""
    assert SIZING_SCHEMA_VERSION == 1
