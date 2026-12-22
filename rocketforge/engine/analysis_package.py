"""LIQ-18: a recorded concept as files for another program.

This module holds the shapes and their bytes: tables as CSV, values as JSON, a
manifest that names every column, every check, every absent table and the
SHA-256 of the other files. ``from_files`` reads the same bytes back and refuses
what does not match its manifest. It builds no value; the application service
does (``docs/engineering/design/LIQ18_ANALYSIS_PACKAGE.md``).

SI units, radians. The same package gives the same bytes.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final

from .concept import ConceptRecord, RowState
from .requirement import RequirementFormatError

__all__ = ["ANALYSIS_SCHEMA", "ANALYSIS_SCHEMA_VERSION", "CONDITIONS_FILE", "MANIFEST_FILE",
           "RECORD_FILE", "AnalysisPackage", "Check", "Column", "Condition", "Table"]

ANALYSIS_SCHEMA: Final = "rocketforge.analysis-package"
ANALYSIS_SCHEMA_VERSION: Final = 1
MANIFEST_FILE: Final = "manifest.json"
CONDITIONS_FILE: Final = "conditions.json"
RECORD_FILE: Final = "concept_record.json"
AXES: Final = ("x is on the engine axis, zero at the throat plane and positive towards the exit; "
               "r is the distance from the axis")
UNITS: Final = "SI; angles in radians"

Cell = float | int | str


@dataclass(frozen=True, slots=True)
class Column:
    """``name`` is the CSV header, with the unit in it where there is one."""

    name: str
    unit: str
    meaning: str
    kind: type = float               # float, int or str


@dataclass(frozen=True, slots=True)
class Table:
    """One CSV file. Every row has every column, and every number is finite."""

    file: str
    title: str
    columns: tuple[Column, ...]
    rows: tuple[tuple[Cell, ...], ...]

    def __post_init__(self) -> None:
        if not self.rows:
            raise ValueError(f"{self.file}: a table has rows")
        names = [c.name for c in self.columns]
        if len(set(names)) != len(names):
            raise ValueError(f"{self.file}: a column is written once")
        for row in self.rows:
            if len(row) != len(self.columns):
                raise ValueError(f"{self.file}: a row has every column")
            for column, cell in zip(self.columns, row):
                if type(cell) is not column.kind or (column.kind is float
                                                     and not math.isfinite(cell)):
                    raise ValueError(f"{self.file}: {column.name} holds {cell!r}")

    def column(self, name: str) -> tuple[Cell, ...]:
        at = [c.name for c in self.columns].index(name)
        return tuple(row[at] for row in self.rows)

    def to_csv(self) -> bytes:
        out = io.StringIO(newline="")
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow([c.name for c in self.columns])
        # repr is the shortest text that reads back as the same double
        writer.writerows([repr(v) if type(v) is float else v for v in row] for row in self.rows)
        return out.getvalue().encode("utf-8")

    def to_dict(self) -> dict[str, Any]:
        return {"file": self.file, "title": self.title, "rows": len(self.rows),
                "columns": [{"name": c.name, "unit": c.unit, "type": c.kind.__name__,
                             "meaning": c.meaning} for c in self.columns]}

    @classmethod
    def from_csv(cls, head: Mapping[str, Any], data: bytes) -> "Table":
        kinds = {"float": float, "int": int, "str": str}
        columns = tuple(Column(str(c["name"]), str(c["unit"]), str(c["meaning"]),
                               kinds[c["type"]]) for c in head["columns"])
        lines = list(csv.reader(io.StringIO(data.decode("utf-8"), newline="")))
        if lines[0] != [c.name for c in columns] or len(lines) - 1 != head["rows"]:
            raise ValueError(f"{head['file']} is not the table its manifest names")
        return cls(str(head["file"]), str(head["title"]), columns,
                   tuple(tuple(c.kind(cell) for c, cell in zip(columns, line, strict=True))
                         for line in lines[1:]))


@dataclass(frozen=True, slots=True)
class Condition:
    """One value of ``conditions.json``. As a ledger row: a value, or the reason there is none."""

    group: str
    key: str
    label: str
    state: RowState
    value: float | None = None
    text: str = ""
    unit: str = ""
    source: str = ""                 # the gate that produced it
    row: str = ""                    # the record's row, when it is a copy of one
    reason: str = ""
    note: str = ""

    def __post_init__(self) -> None:
        known = self.state in (RowState.COMPUTED, RowState.STATED)
        if known != (self.value is not None or bool(self.text)):
            raise ValueError(f"{self.key}: a {self.state.value} value")
        if not known and not self.reason.strip():
            raise ValueError(f"{self.key}: a {self.state.value} value says why")
        if self.value is not None and not math.isfinite(self.value):
            raise ValueError(f"{self.key}: a value is finite")

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"key": self.key, "label": self.label, "state": self.state.value,
                               "value": self.value if not self.text else self.text}
        out.update({k: getattr(self, k) for k in ("unit", "source", "row", "reason", "note")
                    if getattr(self, k)})
        return out

    @classmethod
    def from_dict(cls, group: str, payload: Mapping[str, Any]) -> "Condition":
        value = payload["value"]
        text = value if isinstance(value, str) else ""
        return cls(group, str(payload["key"]), str(payload["label"]), RowState(payload["state"]),
                   None if value is None or text else float(value), text,
                   **{k: str(payload.get(k, "")) for k in ("unit", "source", "row", "reason", "note")})


@dataclass(frozen=True, slots=True)
class Check:
    """A value built for the package beside the one the record keeps."""

    name: str
    package: float
    record: float
    tolerance: float

    @property
    def difference(self) -> float:
        """Relative to the record's value, or absolute where that is zero."""
        gap = abs(self.package - self.record)
        return gap / abs(self.record) if self.record else gap

    @property
    def ok(self) -> bool:
        return self.difference <= self.tolerance

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "package": self.package, "record": self.record,
                "tolerance": self.tolerance, "ok": self.ok}


@dataclass(frozen=True, slots=True)
class AnalysisPackage:
    """``segments`` are the wall's exact curves as plain JSON objects; ``absent`` is ``(file, why)``."""

    record: ConceptRecord
    program: str
    conditions: tuple[Condition, ...]
    segments: tuple[Mapping[str, Any], ...]
    tables: tuple[Table, ...]
    absent: tuple[tuple[str, str], ...]
    checks: tuple[Check, ...]
    notes: tuple[str, ...]

    def __post_init__(self) -> None:
        files = [t.file for t in self.tables] + [name for name, _why in self.absent]
        if len(set(files)) != len(files) or set(files) & {MANIFEST_FILE, CONDITIONS_FILE, RECORD_FILE}:
            raise ValueError("a file is written once, or is absent")
        if any(not why.strip() for _name, why in self.absent):
            raise ValueError("an absent table says why")
        keys = [(c.group, c.key) for c in self.conditions]
        if len(set(keys)) != len(keys):
            raise ValueError("a condition is written once")

    def table(self, file: str) -> Table | None:
        return next((t for t in self.tables if t.file == file), None)

    def condition(self, key: str) -> Condition | None:
        return next((c for c in self.conditions if f"{c.group}.{c.key}" == key), None)

    # -- bytes ---------------------------------------------------------------

    def to_files(self) -> dict[str, bytes]:
        """Every file by name. The manifest is the last one, so a folder without it is not whole."""
        groups: dict[str, list[dict[str, Any]]] = {}
        for c in self.conditions:
            groups.setdefault(c.group, []).append(c.to_dict())
        files = {t.file: t.to_csv() for t in self.tables}
        files[CONDITIONS_FILE] = _json({"axes": AXES, "units": UNITS, "conditions": groups,
                                        "wall_segments": [dict(s) for s in self.segments]})
        files[RECORD_FILE] = self.record.to_json().encode("utf-8")
        files[MANIFEST_FILE] = _json({
            "schema": ANALYSIS_SCHEMA, "version": ANALYSIS_SCHEMA_VERSION, "program": self.program,
            "record_fingerprint": self.record.fingerprint, "axes": AXES, "units": UNITS,
            "notes": list(self.notes), "tables": [t.to_dict() for t in self.tables],
            "absent": [{"file": name, "reason": why} for name, why in self.absent],
            "checks": [c.to_dict() for c in self.checks],
            "sha256": {name: hashlib.sha256(data).hexdigest() for name, data in files.items()}})
        return files

    @classmethod
    def from_files(cls, files: Mapping[str, bytes]) -> "AnalysisPackage":
        if MANIFEST_FILE not in files:
            raise RequirementFormatError(f"not an analysis package: no {MANIFEST_FILE}")
        try:
            head = json.loads(files[MANIFEST_FILE])
            if head.get("schema") != ANALYSIS_SCHEMA:
                raise RequirementFormatError(f"not an analysis package: {head.get('schema')!r}")
            if head.get("version") != ANALYSIS_SCHEMA_VERSION:
                raise RequirementFormatError(
                    f"analysis package version {head.get('version')!r} is not supported")
            expected = head["sha256"]
            if set(expected) != set(files) - {MANIFEST_FILE}:
                raise ValueError("its files are not the ones its manifest names")
            for name, digest in expected.items():
                if hashlib.sha256(files[name]).hexdigest() != digest:
                    raise ValueError(f"{name} was changed after it was written")
            values = json.loads(files[CONDITIONS_FILE])
            record = ConceptRecord.from_json(files[RECORD_FILE].decode("utf-8"))
            if record.fingerprint != head["record_fingerprint"]:
                raise ValueError("it belongs to another record")
            return cls(
                record, str(head["program"]),
                tuple(Condition.from_dict(group, c) for group, found in values["conditions"].items()
                      for c in found),
                tuple(values["wall_segments"]),
                tuple(Table.from_csv(t, files[t["file"]]) for t in head["tables"]),
                tuple((str(a["file"]), str(a["reason"])) for a in head["absent"]),
                tuple(Check(str(c["name"]), float(c["package"]), float(c["record"]),
                            float(c["tolerance"])) for c in head["checks"]),
                tuple(str(n) for n in head["notes"]))
        except RequirementFormatError:
            raise
        except (AttributeError, IndexError, KeyError, TypeError, ValueError) as error:
            raise RequirementFormatError(f"malformed analysis package: {error}") from error


def _json(payload: Mapping[str, Any]) -> bytes:
    return (json.dumps(payload, indent=2, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")
