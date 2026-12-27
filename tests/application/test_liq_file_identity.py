"""V2: how the identity of a saved LIQ-2 to LIQ-6 record is made (``V2_TEST_AUDIT.md`` §4).

A saved file names the record it was made from by this number. With another way to make it, every old file
would look as if its engine had changed.
"""

from __future__ import annotations

import hashlib
import json

import test_engine_concept as concept_tests  # noqa: E402  (same directory)


def _text(content) -> str:
    """Compact JSON with sorted keys, written here without the option that sorts them."""
    if isinstance(content, dict):
        return "{" + ",".join(f"{json.dumps(k)}:{_text(content[k])}" for k in sorted(content)) + "}"
    if isinstance(content, (list, tuple)):
        return "[" + ",".join(map(_text, content)) + "]"
    return json.dumps(content, ensure_ascii=False)


def _identity(content) -> str:
    return hashlib.sha256(_text(content).encode("utf-8")).hexdigest()


def test_an_identity_is_the_sha256_of_the_sorted_content(stub_gateway):
    c = concept_tests.chain()
    trade = c.trade.definition
    requirement = trade.requirement
    unnamed = {k: v for k, v in requirement.to_dict().items() if k != "name"}
    assert requirement.fingerprint == _identity(unnamed)
    assert trade.fingerprint == _identity({**trade.to_dict(), "requirement": unnamed})
    for record in (c.sizing, c.geometry, c.injector):
        content = record.definition.to_dict()
        assert record.definition.fingerprint == _identity(content), type(record.definition).__name__
        assert list(content) != sorted(content)          # so the sorting is seen
