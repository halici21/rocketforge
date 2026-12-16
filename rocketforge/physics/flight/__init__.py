"""Flight environment (ENV-3): the point state between the atmosphere and flight.

From a resolved :class:`~rocketforge.physics.atmosphere.AtmosphereState` and
explicit conditions -- geometric altitude, air-relative speed and, for the
Reynolds number only, a characteristic length -- :func:`flight_environment`
gives local gravity, Mach number, dynamic pressure and Reynolds number, each
with its relation or the reason it is not defined.

Later trajectory and aerodynamics code consumes this state; it computes no
trajectory, force, coefficient or loss itself. ``turbulence`` adds the
AER-6a pink-noise wind (OpenRocket documentation §4.1.2); ``ascent`` the
closed-form drag-free vertical ascent that AER-7 compares with.

Pure, Qt-free, SI.
"""

from __future__ import annotations

from .ascent import burnout_height, burnout_speed, coast_height, vertical_apogee
from .environment import (
    FLIGHT_ENVIRONMENT_SCHEMA,
    FLIGHT_ENVIRONMENT_VERSION,
    MINIMUM_GEOMETRIC_ALTITUDE,
    FlightEnvironment,
    FlightEnvironmentFormatError,
    flight_environment,
    standard_flight_environment,
)
from .turbulence import (
    KASDIN_ALPHA,
    KASDIN_POLES,
    GaussianStream,
    PinkNoiseWind,
    kasdin_coefficients,
    two_pole_deviation,
)
from .gravity import (
    WGS84_GM,
    WGS84_SEMI_MAJOR_AXIS,
    WGS84_SPHERICAL,
    GravityFormatError,
    SphericalGravity,
)

__all__ = [
    "burnout_height",
    "burnout_speed",
    "coast_height",
    "vertical_apogee",
    "KASDIN_ALPHA",
    "KASDIN_POLES",
    "GaussianStream",
    "PinkNoiseWind",
    "kasdin_coefficients",
    "two_pole_deviation",
    "FLIGHT_ENVIRONMENT_SCHEMA",
    "FLIGHT_ENVIRONMENT_VERSION",
    "MINIMUM_GEOMETRIC_ALTITUDE",
    "WGS84_GM",
    "WGS84_SEMI_MAJOR_AXIS",
    "WGS84_SPHERICAL",
    "FlightEnvironment",
    "FlightEnvironmentFormatError",
    "GravityFormatError",
    "SphericalGravity",
    "flight_environment",
    "standard_flight_environment",
]
