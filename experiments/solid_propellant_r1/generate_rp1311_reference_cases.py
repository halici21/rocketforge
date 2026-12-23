"""Generate rocketforge/comparison/rp1311.py from NASA's shipped examples.

Runs NASA's own ``cea/samples/rp1311/example{5,12,13}.py`` unmodified, parses
the first printed column, and writes each value with the precision it was
printed at. Generated rather than hand-typed so a transcription error cannot
enter; re-running reproduces the module byte for byte.
"""

from __future__ import annotations

import pathlib
import subprocess
import sys

import cea

ROOT = pathlib.Path(__file__).resolve().parents[2]
OUT = ROOT / "rocketforge" / "comparison" / "rp1311.py"
SAMPLES = pathlib.Path(cea.__file__).parent / "samples" / "rp1311"


def run(n: int) -> str:
    return subprocess.run([sys.executable, str(SAMPLES / f"example{n}.py")],
                          capture_output=True, text=True, check=True).stdout


def columns(text: str) -> tuple[dict[str, str], dict[str, str]]:
    """First printed column: scalar rows, and the mole-fraction block."""
    scalars, fractions, block = {}, {}, None
    for line in text.splitlines():
        if line.startswith("MOLE FRACTIONS"):
            block = fractions
            continue
        if line.startswith("TRACE SPECIES"):
            break
        parts = line.split()
        if not parts:
            continue
        if block is fractions:
            fractions[parts[0]] = parts[1]
        elif len(line) > 16 and line[16:].split():
            scalars[line[:16].strip()] = line[16:].split()[0]
    return scalars, fractions


#: printed label -> (quantity key, unit, precision kwarg), per NASA's own
#: format strings in the example scripts.
EX5_SCALARS = {
    "P, atm": ("chamber_pressure", "atm", "decimals=3"),
    "T, K": ("chamber_temperature", "K", "decimals=3"),
    "Density, g/cc": ("density", "g/cm^3", "significant_figures=4"),
    "H, cal/g": ("enthalpy", "cal/g", "decimals=3"),
    "S, cal/g-K": ("entropy", "cal/(g*K)", "decimals=3"),
    "M, (1/n)": ("molar_mass", "kg/kmol", "decimals=3"),
    "Gamma_s": ("gamma_s", "1", "decimals=4"),
    "Cp_eq, cal/g-K": ("cp_equilibrium", "cal/(g*K)", "decimals=4"),
    "Cp_fr, cal/g-K": ("cp_frozen", "cal/(g*K)", "decimals=4"),
    "Cv_fr, cal/g-K": ("cv_frozen", "cal/(g*K)", "decimals=4"),
}
EX12_SCALARS = {
    "P, bar": ("chamber_pressure", "bar", "decimals=3"),
    "T, K": ("chamber_temperature", "K", "decimals=3"),
    "C*, m/s": ("characteristic_velocity", "m/s", "decimals=2"),
}
EX13_SCALARS = {
    "P, atm": ("chamber_pressure", "atm", "decimals=3"),
    "T, K": ("chamber_temperature", "K", "decimals=3"),
    "C*, ft/s": ("characteristic_velocity", "ft/s", "decimals=2"),
}


def quantity_lines(scalars, mapping, fractions=None) -> list[str]:
    out = []
    for label, (key, unit, precision) in mapping.items():
        out.append(f'        ReferenceQuantity("{key}", {scalars[label]}, '
                   f'"{unit}", {precision}),')
    for name, value in (fractions or {}).items():
        out.append(f'        ReferenceQuantity("mole_fraction:{name}", {value}, '
                   f'"1", significant_figures=5),')
    return out


def database_version(version: str) -> str:
    """The thermo.lib the samples ran against: the installed package's, measured.

    The sample scripts run unmodified with the installed cea, which reads the
    thermo.lib shipped inside its package; its hash is taken here, not assumed.
    """
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from rocketforge.providers.cea.resources import discover_resources

    sha = discover_resources(cea).thermo_sha256
    if not sha:
        return "not stated"
    return f"thermo.lib distributed with NASA CEA {version}, sha256 {sha}"


def main(argv: list[str] | None = None) -> int:
    """Write the module; ``argv[0]``, if given, is an alternative output
    path (used to check the committed module is reproduced byte for byte)."""
    argv = sys.argv[1:] if argv is None else argv
    out = pathlib.Path(argv[0]) if argv else OUT
    s5, f5 = columns(run(5))
    s12, _ = columns(run(12))
    s13, _ = columns(run(13))
    version = getattr(cea, "__version__", "not stated")
    database = database_version(version)
    parts = [HEADER.format(version=version)]
    parts.append(CASE.format(
        name="RP1311_EXAMPLE5_PUBLISHED", case_id="rp1311-example5-published",
        title="NASA RP-1311 Example 5, first pressure column", klass="A",
        example=5, version=version, database=database,
        quantities="\n".join(quantity_lines(s5, EX5_SCALARS, f5)),
        notes=EX5_NOTES))
    parts.append(CASE.format(
        name="RP1311_EXAMPLE12_PUBLISHED", case_id="rp1311-example12-published",
        title="NASA RP-1311 Example 12 chamber and c* (not a solid)",
        klass="B", example=12, version=version, database=database,
        quantities="\n".join(quantity_lines(s12, EX12_SCALARS)),
        notes=EX12_NOTES))
    parts.append(CASE.format(
        name="RP1311_EXAMPLE13_PUBLISHED", case_id="rp1311-example13-published",
        title="NASA RP-1311 Example 13 chamber and c* (not a solid)",
        klass="B", example=13, version=version, database=database,
        quantities="\n".join(quantity_lines(s13, EX13_SCALARS)),
        notes=EX13_NOTES))
    out.write_text("".join(parts), encoding="utf-8", newline="\n")
    print(f"wrote {out}: Example 5 {len(EX5_SCALARS)} "
          f"scalars + {len(f5)} species; Examples 12 and 13 "
          f"{len(EX12_SCALARS)} scalars each")
    return 0


HEADER = '''"""NASA RP-1311 reference cases, as NASA's shipped examples print them.

GENERATED by experiments/solid_propellant_r1/generate_rp1311_reference_cases.py
from ``cea/samples/rp1311/example{{5,12,13}}.py`` (cea {version}), run
unmodified. Do not edit by hand; re-run the generator.

Each value carries the precision it was printed at, because that is all a
printout can vouch for. What is cited is the printout of NASA's shipped
cea {version} scripts, not the tables printed in RP-1311 Part II (1996). Those
came from the Fortran program with the thermodynamic data of its time and need
not agree numerically: for Example 5 the 1996 chamber temperature is 2724.46 K
against 2723.021 K here. The 1996 Example 5 table is recorded separately, and
compared without a verdict, in :mod:`.rp1311_historical`.
"""

from __future__ import annotations

from .cases import CaseOrigin, ReferenceCase, ReferenceQuantity, SourceKind

__all__ = [
    "RP1311_EXAMPLE5_PUBLISHED",
    "RP1311_EXAMPLE12_PUBLISHED",
    "RP1311_EXAMPLE13_PUBLISHED",
]
'''

CASE = '''

{name} = ReferenceCase(
    case_id="{case_id}",
    title="{title}",
    source_kind=SourceKind.NASA_PUBLISHED,
    benchmark_class="{klass}",
    source=("NASA RP-1311 Example {example} as printed by the NASA-shipped "
            "cea {version} sample cea/samples/rp1311/example{example}.py"),
    code="NASA CEA",
    code_version="{version}",
    database_version="{database}",
    origin=CaseOrigin.IMPORTED,
    inputs={{"example": {example}, "column": "first printed column"}},
    quantities=(
{quantities}
    ),
    notes=({notes}),
)
'''

EX5_NOTES = '''"The one solid-propellant end-to-end benchmark. Not compared, because "
           "RocketForge does not report them: M (1/n), U, G, volume and the "
           "equilibrium Cv. Mole fractions are the species NASA prints (any "
           "column above 5e-6), at %10.5g."'''

EX12_NOTES = '''"A bipropellant rocket problem, used only as a mechanism check on "
           "c* extraction. Its c* is an equilibrium c*: the run freezes from "
           "the throat (n_frz=2, a 1-based station number), after c* is fixed."'''

EX13_NOTES = '''"A hybrid rocket problem, used only as a mechanism check. NASA's run "
           "passes a BeO(L) insert; its throat sits at BeO's melting point, "
           "2851.000 K, where the answer depends on the starting phase. "
           "RocketForge passes no insert and its c* prints one digit lower "
           "(6386.74 against 6386.75 ft/s): a measured, explained difference, "
           "reported as such rather than tolerated away."'''


if __name__ == "__main__":
    raise SystemExit(main())
