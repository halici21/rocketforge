"""LIQ-18: the package's shapes and bytes (``LIQ18_ANALYSIS_PACKAGE.md`` §3)."""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import replace

import pytest

from rocketforge.engine.analysis_package import (
    CONDITIONS_FILE,
    MANIFEST_FILE,
    RECORD_FILE,
    AnalysisPackage,
    Check,
    Column,
    Condition,
    Table,
)
from rocketforge.engine.concept import ConceptInputs, ConceptRecord, FeedState, RowState
from rocketforge.engine.propulsion_system.records import Upstream
from rocketforge.engine.requirement import RequirementFormatError

S, C, U = RowState.STATED, RowState.COMPUTED, RowState.UNRESOLVED
#: Doubles whose short decimal forms are not themselves.
AWKWARD = (0.1 + 0.2, 1.0 / 3.0, 5e-324, 1.7976931348623157e308, -0.0, 2.0 ** 53 + 2.0, 1e22)

RECORD = ConceptRecord(tuple(Upstream(f"LIQ-{n}", "ab" * 32, "ok") for n in range(2, 7)),
                       FeedState.NONE, ConceptInputs(eta_cf=0.97), (), feed_reason="no feed network")
COLUMNS = (Column("part", "", "a word, with a comma", str), Column("n", "", "a count", int),
           Column("x_m", "m", "a length"))
TABLE = Table("a.csv", "A table", COLUMNS,
              tuple(('throat arc, "ahead"', i, v) for i, v in enumerate(AWKWARD)))
PACKAGE = AnalysisPackage(
    RECORD, "RocketForge test",
    (Condition("gas", "gamma", "γ", C, 0.1 + 0.2, unit="", source="LIQ-18", note="a note"),
     Condition("gas", "zero", "Ambient", S, 0.0, unit="Pa", source="LIQ-2", row="requirement.x"),
     Condition("inlet", "pair", "Pair", S, text="Oxygen / Methane"),
     Condition("inlet", "open", "Open", U, reason="not stated")),
    ({"name": "cylinder", "curve": "line", "start": [-0.1, 0.2], "end": [0.0, 1.0 / 3.0]},),
    (TABLE,), (("b.csv", "no wall"),), (Check("area", 1.0, 1.0 + 1e-9, 1e-6),), ("a note",))


def resealed(files, **changed):
    """The files with other content and a manifest that agrees with it."""
    out = {**files, **{k.replace("__", "."): v for k, v in changed.items()}}
    head = json.loads(out[MANIFEST_FILE])
    head["sha256"] = {n: hashlib.sha256(d).hexdigest() for n, d in out.items() if n != MANIFEST_FILE}
    out[MANIFEST_FILE] = json.dumps(head).encode()
    return out


def test_the_bytes_read_back_as_the_same_package():
    files = PACKAGE.to_files()
    assert list(files)[-1] == MANIFEST_FILE               # a folder without it is not whole
    assert set(files) == {"a.csv", CONDITIONS_FILE, RECORD_FILE, MANIFEST_FILE}
    back = AnalysisPackage.from_files(files)
    assert back == PACKAGE
    assert back.to_files() == files == PACKAGE.to_files()
    for one, two in zip(back.table("a.csv").column("x_m"), AWKWARD):
        assert one == two and math.copysign(1.0, one) == math.copysign(1.0, two)
    assert files[RECORD_FILE].decode("utf-8") == RECORD.to_json()


def test_the_csv_is_plain():
    text = PACKAGE.to_files()["a.csv"].decode("utf-8")
    lines = text.split("\n")
    assert lines[0] == "part,n,x_m" and lines[-1] == ""
    assert "\r" not in text
    assert lines[1] == '"throat arc, ""ahead""",0,0.30000000000000004'


def test_the_manifest_names_everything():
    files = PACKAGE.to_files()
    head = json.loads(files[MANIFEST_FILE])
    assert head["schema"] == "rocketforge.analysis-package" and head["version"] == 1
    assert head["record_fingerprint"] == RECORD.fingerprint
    assert head["tables"][0]["columns"][2] == {"name": "x_m", "unit": "m", "type": "float",
                                               "meaning": "a length"}
    assert head["absent"] == [{"file": "b.csv", "reason": "no wall"}]
    assert head["checks"][0]["ok"] is True
    assert head["sha256"] == {n: hashlib.sha256(d).hexdigest() for n, d in files.items()
                              if n != MANIFEST_FILE}
    values = json.loads(files[CONDITIONS_FILE])["conditions"]
    assert values["inlet"][1] == {"key": "open", "label": "Open", "state": "unresolved", "value": None,
                                  "reason": "not stated"}
    assert values["gas"][1]["value"] == 0.0               # a stated zero is not an open value


@pytest.mark.parametrize("name", ["a.csv", CONDITIONS_FILE, RECORD_FILE])
def test_a_changed_or_missing_file_is_refused(name):
    files = PACKAGE.to_files()
    with pytest.raises(RequirementFormatError, match="was changed"):
        AnalysisPackage.from_files({**files, name: files[name] + b" "})
    with pytest.raises(RequirementFormatError, match="not the ones"):
        AnalysisPackage.from_files({k: v for k, v in files.items() if k != name})
    with pytest.raises(RequirementFormatError, match="not the ones"):
        AnalysisPackage.from_files({**files, "c.csv": b""})


def test_another_kind_of_folder_is_refused():
    files = PACKAGE.to_files()
    with pytest.raises(RequirementFormatError, match="no manifest.json"):
        AnalysisPackage.from_files({})
    for key, value, words in (("schema", "other", "not an analysis package"),
                              ("version", 2, "version 2 is not supported"),
                              ("record_fingerprint", "0", "another record")):
        head = {**json.loads(files[MANIFEST_FILE]), key: value}
        with pytest.raises(RequirementFormatError, match=words):
            AnalysisPackage.from_files({**files, MANIFEST_FILE: json.dumps(head).encode()})
    with pytest.raises(RequirementFormatError, match="malformed"):
        AnalysisPackage.from_files({**files, MANIFEST_FILE: b"{"})
    with pytest.raises(RequirementFormatError, match="malformed"):
        AnalysisPackage.from_files({**files, MANIFEST_FILE: b"[]"})


def test_a_table_that_is_not_the_manifests_is_refused_even_with_its_digest():
    files = PACKAGE.to_files()
    lines = files["a.csv"].split(b"\n")
    for data in (b"\n".join(lines[:-2]) + b"\n",                              # a row short
                 files["a.csv"].replace(b"part,n,x_m", b"part,n,y_m"),        # another column
                 files["a.csv"].replace(b",0,", b",0,1.0,"),                  # a cell too many
                 files["a.csv"].replace(b"0.30000000000000004", b""),         # a blank
                 files["a.csv"].replace(b"0.30000000000000004", b"nan")):
        assert data != files["a.csv"]
        with pytest.raises(RequirementFormatError):
            AnalysisPackage.from_files(resealed(files, a__csv=data))


@pytest.mark.parametrize("rows", [(), (("a", 1),), (("a", 1, math.nan),), (("a", 1, math.inf),),
                                  (("a", 1.0, 1.0),), (("a", 1, 1),), ((1, 1, 1.0),)])
def test_a_table_has_every_cell_in_its_own_type(rows):
    with pytest.raises(ValueError):
        Table("a.csv", "A table", COLUMNS, rows)


def test_a_condition_has_a_value_or_a_reason():
    for bad in ({"state": C}, {"state": U, "value": 1.0, "reason": "x"}, {"state": U},
                {"state": C, "value": math.nan}):
        with pytest.raises(ValueError):
            Condition("gas", "k", "K", **bad)


def test_a_package_names_each_file_once():
    for bad in ({"absent": (("a.csv", "why"),)}, {"absent": (("b.csv", " "),)},
                {"absent": ((MANIFEST_FILE, "why"),)}, {"tables": (TABLE, TABLE)},
                {"conditions": (PACKAGE.conditions[0],) * 2}):
        with pytest.raises(ValueError):
            replace(PACKAGE, **bad)
    with pytest.raises(ValueError):
        replace(TABLE, columns=(COLUMNS[0], COLUMNS[1], replace(COLUMNS[2], name="n")))


def test_no_file_holds_a_number_that_json_does_not_have():
    with pytest.raises(ValueError):
        replace(PACKAGE, checks=(Check("area", math.nan, 1.0, 1e-6),)).to_files()


def test_a_check_is_relative_and_absolute_at_zero():
    assert Check("a", 101.0, 100.0, 0.011).ok and not Check("a", 101.0, 100.0, 0.009).ok
    assert Check("a", -99.0, -100.0, 0.011).ok and not Check("a", -99.0, -100.0, 0.009).ok
    assert Check("a", 1e-7, 0.0, 1e-6).ok and not Check("a", 1e-5, 0.0, 1e-6).ok
