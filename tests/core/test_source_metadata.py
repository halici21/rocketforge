"""The ``@source`` links of ``rocketforge`` against ``docs/references.json``.

Contract: ``docs/engineering/SOURCE_METADATA.md``. YKN itself is not needed here.
"""

from __future__ import annotations

import ast
import hashlib
import importlib
import json
import pathlib
import re

import pytest

from rocketforge.core._scimeta import metadata_of, scientific_method, source

ROOT = pathlib.Path(__file__).resolve().parents[2]
SHIM = ROOT / "rocketforge" / "core" / "_scimeta.py"
#: The vendored file as YKN commit b19c44a publishes it.
SHIM_SHA256 = "bd31de7c011ce1fa41a4bc55969493829ebeb7a2733a889e4fd2349ad05312cb"


def _marked() -> list[tuple[str, str, str]]:
    """(module, function, method_id) of every ``@scientific_method``, read from the source text."""
    found = []
    for path in sorted((ROOT / "rocketforge").rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        if path == SHIM or "scientific_method" not in text:
            continue
        module = ".".join(path.relative_to(ROOT).with_suffix("").parts)
        for node in ast.walk(ast.parse(text)):
            for call in getattr(node, "decorator_list", []):
                if isinstance(call, ast.Call) and getattr(call.func, "id", "") == "scientific_method":
                    found.append((module, node.name, ast.literal_eval(call.args[0])))
    return found


MARKED = _marked()
REFERENCES = json.loads((ROOT / "docs" / "references.json").read_text(encoding="utf-8"))


def test_the_marked_functions_are_the_documented_ones():
    text = (ROOT / "docs" / "engineering" / "SOURCE_METADATA.md").read_text(encoding="utf-8")
    table = text.split("## Marked functions")[1].split("\n## ")[0]
    assert set(re.findall(r"^\| `([\w.]+)` \|", table, re.MULTILINE)) == {
        f"{module.split('.')[-1]}.{name}" for module, name, _ in MARKED}


def test_method_identifiers_are_unique():
    identifiers = [method for _, _, method in MARKED]
    assert identifiers and len(identifiers) == len(set(identifiers))


@pytest.mark.parametrize(("module", "name", "method"), MARKED, ids=[m for _, _, m in MARKED])
def test_every_link_names_a_known_source_and_a_place_in_it(module, name, method):
    metadata = metadata_of(getattr(importlib.import_module(module), name))
    assert metadata["method"]["method_id"] == method
    assert metadata["sources"]
    known = {record["reference_id"] for record in REFERENCES}
    for link in metadata["sources"]:
        assert link["reference_id"] in known
        assert link["where"] and link["review"] == "equation_read"


def test_every_source_is_cited_and_has_its_own_identifier():
    identifiers = [record["reference_id"] for record in REFERENCES]
    assert len(identifiers) == len(set(identifiers))
    cited = {link["reference_id"] for module, name, _ in MARKED
             for link in metadata_of(getattr(importlib.import_module(module), name))["sources"]}
    assert cited == set(identifiers)


def test_the_decorators_return_the_same_object():
    def double(x: float) -> float:
        return 2.0 * x

    marked = scientific_method("rocketforge.test.double", operation="test.double")(
        source("REF-NASA-SP-8109", where=None)(double))
    assert marked is double


def test_the_vendored_file_is_unchanged():
    text = SHIM.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(text).hexdigest() == SHIM_SHA256
