"""RFEquationBlock: the relation in notation, the source wrapped.

The vehicle pages pass plain relations ("δ_c = K_p e") and long sources into a
420 px panel; the Equation Library passes authored markup. Both must reach the
screen whole, with no raw underscore and no visible tag.
"""

from __future__ import annotations

import ast
import pathlib
import re

import pytest
from PySide6.QtCore import Qt, QUrl
from PySide6.QtQml import QQmlComponent, QQmlEngine, QQmlExpression, qmlContext
from PySide6.QtQuick import QQuickItem

ROOT = pathlib.Path(__file__).resolve().parents[2]
UI = ROOT / "ui"
SERVICES = ROOT / "rocketforge" / "application" / "analysis"

LONG_SOURCE = ("a pitch rate ω adds the local angle ω (x − x_cg)/V (Box et al. Eq. 13, per "
               "component); C_da as stated (Eq. 34)")


@pytest.fixture(scope="module")
def make_block(qt_app):
    engine = QQmlEngine()
    warnings: list[str] = []
    engine.warnings.connect(lambda found: warnings.extend(w.toString() for w in found))
    component = QQmlComponent(engine)
    component.setData(b'import QtQuick\nimport "components"\nRFEquationBlock { width: 380 }',
                      QUrl.fromLocalFile(str(UI / "_equation_block_probe.qml")))
    blocks = []

    def make(equation, caption="", width=380):
        block = component.createWithInitialProperties(
            {"equation": equation, "caption": caption, "width": width})
        assert block is not None, component.errorString()
        blocks.append(block)
        texts = []
        stack = [block]
        while stack:
            node = stack.pop(0)
            if node.metaObject().className().startswith("QQuickText"):
                texts.append(node)
            stack.extend(node.childItems())
        assert len(texts) == 2
        assert warnings == []
        return block, texts[0], texts[1]

    yield make
    for block in blocks:
        block.deleteLater()
    engine.deleteLater()


def _shown(text: QQuickItem) -> str:
    """What the item draws: tags removed when it is rich, everything when it is not."""
    raw = text.property("text")
    # PySide has no converter for the QQuickText enum, so QML reads it
    drawn_as, _ = QQmlExpression(qmlContext(text), text, "Number(textFormat)").evaluate()
    rich = drawn_as == Qt.TextFormat.RichText.value
    return re.sub(r"<[^>]*>", "", raw) if rich else raw


def test_a_plain_relation_is_set_in_subscripts(make_block):
    _, equation, _ = make_block("δ_c = K_p e − Z_α α")
    assert "<i>K</i><sub>p</sub>" in equation.property("text")
    assert "<i>Z</i><sub><i>α</i></sub>" in equation.property("text")
    assert _shown(equation) == "δc = Kp e − Zα α"


@pytest.mark.parametrize("authored", [
    "<i>p</i><sub>0</sub>/<i>p</i> = [ 1 + ½ (γ−1) <i>M</i><sup>2</sup> ]",
    "<i>m</i> d<b>v</b>/d<i>t</i> = <i>T</i>",
])
def test_authored_markup_is_untouched(make_block, authored):
    _, equation, _ = make_block(authored)
    assert equation.property("text") == authored
    assert _shown(equation) == re.sub(r"<[^>]*>", "", authored)


def test_a_relation_already_set_by_the_caller_is_not_set_twice(make_block):
    """Controlled Flight and Three-Axis Control call Notation.rich themselves."""
    _, once, _ = make_block("δ_c < δ_max")
    _, twice, _ = make_block(once.property("text"))
    assert twice.property("text") == once.property("text")


@pytest.mark.parametrize("relation", ["SE = s / √n", "x < y & y > z"])
def test_a_relation_without_notation_shows_every_character(make_block, relation):
    """As rich text a literal "<" would open a tag and swallow the rest."""
    _, equation, _ = make_block(relation)
    assert _shown(equation) == relation


def test_a_long_source_wraps_inside_the_block(make_block):
    block, _, caption = make_block("D = C_da", LONG_SOURCE)
    short, _, one_line = make_block("D = C_da", "Eq. 34")
    assert caption.property("contentWidth") <= caption.width()
    assert caption.property("contentHeight") > 1.5 * one_line.property("contentHeight")
    # the block grows with it, so the next row does not cover the last line
    assert block.implicitHeight() - short.implicitHeight() == pytest.approx(
        caption.implicitHeight() - one_line.implicitHeight())


def _strings(node: ast.AST) -> list[str]:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    if isinstance(node, ast.IfExp):
        return _strings(node.body) + _strings(node.orelse)
    if isinstance(node, ast.BinOp):
        return [a + b for a in _strings(node.left) for b in _strings(node.right)]
    if isinstance(node, ast.JoinedStr):
        return ["".join(part.value if isinstance(part, ast.Constant) else "0"
                        for part in node.values)]
    return []


def _stated() -> list[tuple[str, str, str]]:
    """(service, field, text) for each equation, source and value line a service states."""
    out = []
    for path in sorted(SERVICES.glob("*_service.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Dict):
                continue
            fields = {k.value: v for k, v in zip(node.keys, node.values)
                      if isinstance(k, ast.Constant)}
            if "equation" in fields:
                out += [(path.stem, name, text) for name in ("equation", "source", "substituted")
                        for text in _strings(fields.get(name))]
    return out


def test_no_stated_text_shows_an_underscore(make_block):
    stated = _stated()
    assert len({service for service, _, _ in stated}) >= 9
    assert len(stated) > 100
    raw = []
    for service, _, text in stated:
        _, equation, caption = make_block(text, text)
        raw += [(service, text) for item in (equation, caption) if "_" in _shown(item)]
    assert raw == []


def test_no_stated_source_is_wider_than_the_teaching_panel(make_block):
    wide = []
    for service, field, text in _stated():
        if field == "source":
            _, _, caption = make_block("F = m a", text)
            if caption.property("contentWidth") > caption.width():
                wide.append((service, text))
    assert wide == []


def test_every_value_line_is_set_in_notation():
    """The line under each equation names the same symbols: K_p there, not only above."""
    pages = {path.name: path.read_text(encoding="utf-8")
             for path in (UI / "pages").glob("*Page.qml")}
    showing = {name: text for name, text in pages.items() if "eq.substituted" in text}
    assert len(showing) >= 10
    for name, text in showing.items():
        assert "text: Notation.rich(eq.substituted)" in text, name
        assert "textFormat: Notation.textFormat(eq.substituted)" in text, name
