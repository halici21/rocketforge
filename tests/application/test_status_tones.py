"""Every tone a controller gives a status chip is one the chip can draw.

``RFStatusChip`` draws an unknown tone as neutral and says nothing, so a
refusal sent as "danger" looked like a page that had not been used yet.
"""

from __future__ import annotations

import ast
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[2]
CHIP = ROOT / "ui" / "components" / "RFStatusChip.qml"
TONE_NAMES = {"statusTone", "status_tone", "_status_tone"}


def _chip_tones() -> set[str]:
    return set(re.findall(r'case "(\w+)"', CHIP.read_text(encoding="utf-8"))) | {"neutral"}


def _translated() -> set[str]:
    """Words a page turns into a chip tone itself (Fluid Properties, Line)."""
    return {word for page in (ROOT / "ui" / "pages").rglob("*.qml")
            for body in re.findall(r"function chipTone\(.*?\n    \}", page.read_text(encoding="utf-8"), re.S)
            for word in re.findall(r'case "(\w+)": return "\w+"', body)}


def _strings(node: ast.AST | None) -> set[str]:
    """The string results an expression can give: constants, branches, table values."""
    if isinstance(node, ast.Constant):
        return {node.value} if isinstance(node.value, str) else set()
    if isinstance(node, ast.IfExp):
        return _strings(node.body) | _strings(node.orelse)
    if isinstance(node, ast.Dict):
        return set().union(*(_strings(v) for v in node.values))
    if isinstance(node, ast.Subscript):
        return _strings(node.value)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "get":
        return _strings(node.func.value) | set().union(*(_strings(a) for a in node.args[1:]))
    return set()


def _tones() -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    for path in sorted((ROOT / "rocketforge" / "application").rglob("*.py")):
        found: set[str] = set()
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.FunctionDef) and node.name in TONE_NAMES:
                for inner in ast.walk(node):
                    if isinstance(inner, ast.Return):
                        found |= _strings(inner.value)
            elif (isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
                  and node.targets[0].id.endswith("STATUS_TONES")):
                found |= _strings(node.value)
        if found:
            out[path.name] = found
    return out


def test_the_scan_finds_the_controllers():
    tones = _tones()
    assert len(tones) >= 15
    assert {"flight_controller.py", "pitch_control_controller.py",
            "control_surface_controller.py", "performance_service.py"} <= set(tones)


def test_every_tone_is_one_the_chip_draws():
    known = _chip_tones()
    assert {"accent", "success", "warning", "error", "neutral"} == known
    known |= _translated()
    known.add("none")           # the Propulsion Database: not a state, so no dot is drawn
    assert "danger" not in known
    assert {name: t - known for name, t in _tones().items() if t - known} == {}
