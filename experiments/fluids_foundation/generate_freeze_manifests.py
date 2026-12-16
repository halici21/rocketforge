"""Freeze manifests for the fluids foundation, and the CEA provider's v1.1.

The algorithm is ``rocketforge.core.freeze``'s current one
(``rocketforge-freeze-manifest/2``, canonical text), restated in every file it
writes. Production ``.py`` only: no test, no harness, no artifact, no QML.

**The CEA provider is versioned, not overwritten.** Its v1.0 manifest stays
exactly where it is, as the historical record of what was accepted at the Phase
5G freeze. This writes a *new* v1.1 manifest beside it. Nothing here rewrites
a digest that was published. The fluid domain and the CoolProp provider went to
v1.1 the same way when LIQ-13 added parahydrogen.
"""
from __future__ import annotations

import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from rocketforge.core.freeze import (  # noqa: E402
    ALGORITHM_DESCRIPTION,
    MANIFEST_ALGORITHM,
    FrozenFile,
    file_digest,
    manifest_text,
    overall_digest,
)

#: Tracked beside the tests that verify it (it was the untracked acceptance/).
OUT_DIR = ROOT / "tests" / "acceptance" / "freeze" / "fluids_foundation"

CONTRACTS = {
    "freeze_fluid_properties_api_v1_1": {
        "contract": "FLUID PROPERTIES API",
        "version": "1.1",
        "roots": ["rocketforge/physics/fluids"],
        "note": "the fluid-property domain: identity, phase, request, state, "
                "capabilities, provenance, provider protocol; v1.0 plus "
                "parahydrogen",
        "supersedes": "freeze_fluid_properties_api_v1",
        "change": ["added the fluid definition PARAHYDROGEN (LIQ-13); every "
                   "v1.0 definition is unchanged"],
    },
    "freeze_coolprop_provider_v1_1": {
        "contract": "COOLPROP FLUID PROVIDER",
        "version": "1.1",
        "roots": ["rocketforge/providers/fluid_properties"],
        "note": "the constant-property and CoolProp implementations of that "
                "domain, versioned separately from it; v1.0 plus parahydrogen",
        "supersedes": "freeze_coolprop_provider_v1",
        "change": ["COOLPROP_FLUID_NAMES gained PARAHYDROGEN -> ParaHydrogen "
                   "(LIQ-13); every v1.0 mapping is unchanged"],
    },
    "freeze_propellant_metrics_api_v1": {
        "contract": "PROPELLANT METRICS API",
        "version": "1.0",
        "roots": ["rocketforge/engineering/propellants"],
        "note": "propellant-to-fluid binding, validated stream density, "
                "additive-volume bulk density, density impulse",
    },
    "freeze_cea_provider_v1_1": {
        "contract": "NASA CEA PROVIDER",
        "version": "1.1",
        "roots": ["rocketforge/providers/cea"],
        "note": "v1.0 plus the reactant sensible-enthalpy correction. "
                "Additive: the v1.0 native policy is the default and "
                "reproduces every v1.0 result bit for bit.",
        "supersedes": "freeze_cea_provider_v1",
        "change": [
            "added rocketforge/providers/cea/enthalpy_coupling.py",
            "CEAChamberInput gained a defaulted `enthalpy_correction` field, "
            "appended last so v1.0 field order is unchanged",
            "solve_chamber_raw adds that correction to CEA's own mixture "
            "enthalpy before the HP constraint is formed",
            "build_chamber_input gained a defaulted keyword argument",
            "solve_chamber gained three defaulted keyword arguments",
            "provenance always records the reactant enthalpy policy",
        ],
    },
}


def collect(roots: list[str]) -> list[FrozenFile]:
    files: list[FrozenFile] = []
    for root in roots:
        for path in sorted((ROOT / root).rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            digest = file_digest(path)      # the one implementation of the rule
            files.append(FrozenFile(path=path.relative_to(ROOT).as_posix(),
                                    sha256=digest))
    return files


OUT_DIR.mkdir(parents=True, exist_ok=True)
combined = {
    "purpose": "the fluids-foundation freeze boundary",
    "algorithm": MANIFEST_ALGORITHM,
    "algorithm_description": list(ALGORITHM_DESCRIPTION),
    "reproducible_without_this_code": True,
    "checkable_with": "sha256sum -c <stem>.sha256",
    "python": f"{sys.version_info.major}.{sys.version_info.minor}."
              f"{sys.version_info.micro}",
    "excluded_from_every_manifest": [
        "acceptance harnesses and experiment scripts",
        "tests and fixtures",
        "QML and other interface files",
        "screenshots and generated artifacts",
        "__pycache__",
    ],
    "contracts": {},
}

print("Fluids-foundation freeze manifests")
for stem, spec in CONTRACTS.items():
    files = collect(spec["roots"])
    digest = overall_digest(files)
    record = {
        "contract": spec["contract"],
        "version": spec["version"],
        "algorithm": MANIFEST_ALGORITHM,
        "roots": spec["roots"],
        "note": spec["note"],
        "file_count": len(files),
        "digest": digest,
        "files": [{"path": f.path, "sha256": f.sha256} for f in files],
    }
    for key in ("supersedes", "change"):
        if key in spec:
            record[key] = spec[key]
    (OUT_DIR / f"{stem}.json").write_text(json.dumps(record, indent=2),
                                          encoding="utf-8")
    (OUT_DIR / f"{stem}.sha256").write_text(manifest_text(files),
                                            encoding="utf-8")
    combined["contracts"][stem] = {
        "contract": spec["contract"], "version": spec["version"],
        "file_count": len(files), "digest": digest}
    print(f"  {spec['contract']} v{spec['version']}: {len(files)} files, "
          f"digest {digest[:16]}...")

(OUT_DIR / "freeze_manifest.json").write_text(json.dumps(combined, indent=2),
                                              encoding="utf-8")
print(f"\n-> {OUT_DIR / 'freeze_manifest.json'}")
