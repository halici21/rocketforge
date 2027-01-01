"""Compressible v1.1: v1.0 with an inversion at the end of its range refused by name (audit C15).

The v1.0 manifest stays as the record. Same roots, without ``core/freeze.py`` as before and
without ``core/_scimeta.py``, the copied source-metadata helper, which computes nothing.
"""
from __future__ import annotations

import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from rocketforge.core.freeze import (  # noqa: E402
    MANIFEST_ALGORITHM,
    FrozenFile,
    file_digest,
    manifest_text,
    overall_digest,
)

OUT = ROOT / "tests" / "acceptance" / "freeze" / "phase_4g"
STEM, ROOTS = "freeze_compressible_api_v1_1", ["rocketforge/physics/compressible", "rocketforge/core"]
files = [FrozenFile(path=p.relative_to(ROOT).as_posix(), sha256=file_digest(p))
         for root in ROOTS for p in sorted((ROOT / root).rglob("*.py"))
         if "__pycache__" not in p.parts and p.name not in ("freeze.py", "_scimeta.py")]
files.sort(key=lambda f: f.path)
record = {
    "contract": "COMPRESSIBLE FLOW API", "version": "1.1", "algorithm": MANIFEST_ALGORITHM, "roots": ROOTS,
    "note": "v1.0 with a Mach inversion at the end of its range refused as a DomainError that names the quantity. "
            "Every inversion that v1.0 solved is unchanged.",
    "file_count": len(files), "digest": overall_digest(files),
    "files": [{"path": f.path, "sha256": f.sha256} for f in files],
    "supersedes": "freeze_compressible_api_v1",
    "change": ["added rocketforge/physics/compressible/_mach_range.py, a private helper",
               "the inversions of isentropic, fanno, rayleigh, prandtl_meyer and normal_shock raise DomainError "
               "where a raw BracketError came out; no equation, bracket or tolerance changed"],
}
(OUT / f"{STEM}.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
(OUT / f"{STEM}.sha256").write_text(manifest_text(files), encoding="utf-8")
print(len(files), record["digest"])
