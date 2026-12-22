"""The line that marks an input is visible against every surface it can sit on.

WCAG 2.2 SC 1.4.11 asks 3:1 for the boundary of an input. The resting line of
the fields once used `border`, a card outline of 1.2 to 1.8:1, and the hover
line `borderStrong` reached 2.4:1 at best. Both checks read the QML sources.
"""

from __future__ import annotations

import pathlib
import re

import pytest

UI = pathlib.Path(__file__).resolve().parents[2] / "ui"
THEME = (UI / "theme" / "Theme.qml").read_text(encoding="utf-8")
SURFACES = ("background", "surface", "surfaceElevated", "surfaceSubtle", "surfaceHover", "surfaceSunken")

#: Files that draw an input's own line, and how many inputs each one draws.
INPUTS = {
    "components/RFTextField.qml": 1,
    "components/RFNumberField.qml": 1,
    "components/RFComboBox.qml": 1,
    "components/RFToggle.qml": 1,
    "pages/engineconcept/SensitivityView.qml": 1,
    "pages/FlightSimulationPage.qml": 1,
    "pages/VehicleSizingPage.qml": 1,
}


def _palette(name: str) -> dict[str, str]:
    body = THEME.split(f"readonly property QtObject {name}: QtObject {{", 1)[1].split("\n    }", 1)[0]
    return dict(re.findall(r'readonly property color (\w+): "(#[0-9A-Fa-f]{6})"', body))


def _luminance(color: str) -> float:
    channels = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _ratio(first: str, second: str) -> float:
    low, high = sorted((_luminance(first), _luminance(second)))
    return (high + 0.05) / (low + 0.05)


@pytest.mark.parametrize("name", ["darkPalette", "lightPalette"])
@pytest.mark.parametrize("line", ["controlBorder", "textMuted"])   # at rest, under the pointer
def test_an_input_line_is_visible_on_every_surface(name, line):
    palette = _palette(name)
    ratios = {surface: round(_ratio(palette[line], palette[surface]), 2) for surface in SURFACES}
    assert min(ratios.values()) >= 3.0, ratios


@pytest.mark.parametrize("name", ["darkPalette", "lightPalette"])
def test_the_line_gets_stronger_under_the_pointer(name):
    palette = _palette(name)
    for surface in SURFACES:
        assert _ratio(palette["textMuted"], palette[surface]) > _ratio(palette["controlBorder"], palette[surface])


@pytest.mark.parametrize("path, count", INPUTS.items())
def test_inputs_use_the_control_line(path, count):
    source = (UI / path).read_text(encoding="utf-8")
    assert source.count("Theme.controlBorder") == count
