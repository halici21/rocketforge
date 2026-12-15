"""LIQ-9: the chamber gas's transport set from NASA CEA (§3.2)."""

from __future__ import annotations

import pytest

from rocketforge.physics.thermochemistry import (
    ChamberEquilibriumRequest,
    MixtureRatio,
    PropellantStream,
)
from rocketforge.providers.cea import LIQUID_HYDROGEN, LIQUID_METHANE, LOX, check_availability
from rocketforge.providers.cea.errors import CEAMappingError
from rocketforge.providers.cea_liquid import (
    AEROZINE_50,
    NITROGEN_TETROXIDE,
    RP1,
    CEALiquidProvider,
    ChamberTransport,
)

requires_cea = pytest.mark.skipif(not check_availability().is_usable,
                                  reason="NASA CEA provider unavailable")


def request(fuel, oxidiser, ratio, pressure):
    def stream(p):
        return PropellantStream(p, p.reference_temperature, phase=p.reference_phase)
    return ChamberEquilibriumRequest(fuel=stream(fuel), oxidiser=stream(oxidiser),
                                     oxidiser_fuel_ratio=MixtureRatio(ratio),
                                     chamber_pressure=pressure)


def test_a_set_that_breaks_its_own_identity_is_refused():
    good = dict(temperature=3500.0, viscosity=1.1e-4, conductivity=0.4, cp=2400.0, prandtl=0.66)
    assert ChamberTransport(**good).prandtl == 0.66
    for bad in ({"viscosity": 1.1e-3}, {"conductivity": 4.0}, {"cp": 2.4}, {"prandtl": 0.0},
                {"viscosity": float("nan")}):
        with pytest.raises(CEAMappingError):
            ChamberTransport(**{**good, **bad})


@requires_cea
@pytest.mark.parametrize("fuel, oxidiser, ratio, pressure", [
    (LIQUID_METHANE, LOX, 3.2, 1.0e7), (LIQUID_HYDROGEN, LOX, 5.0, 1.0e7),
    (RP1, LOX, 2.4, 7.0e6), (AEROZINE_50, NITROGEN_TETROXIDE, 1.8, 1.0e7)])
def test_the_transport_solve_is_the_chamber_equilibrium(fuel, oxidiser, ratio, pressure):
    provider = CEALiquidProvider()
    asked = request(fuel, oxidiser, ratio, pressure)
    found = provider.solve_chamber_transport(asked)
    state = provider.solve_chamber(asked).value
    assert found.temperature == pytest.approx(state.temperature, rel=1e-9)
    assert found.cp == pytest.approx(state.cp_frozen, rel=1e-6)
    # magnitude, against air near 3500 K (about 1e-4 Pa s): a lost power of ten fails
    assert 5.0e-5 < found.viscosity < 2.0e-4 and 0.5 < found.prandtl < 0.9
    assert found.viscosity * found.cp / found.conductivity == pytest.approx(found.prandtl,
                                                                            rel=1e-5)
