"""Turning CEA's species names into RocketForge :class:`Species` records.

Two pieces of information are needed per species and they come from different
places, deliberately:

* **molar mass -- from CEA itself.** ``Mixture.moles_to_weights`` with a unit
  vector returns the molar mass CEA's own database uses, in kg/kmol. Taking it
  from CEA rather than from a shipped periodic table removes the
  atomic-weight-vintage problem entirely: CEA's data predates the current
  IUPAC values, and a table of our own would disagree with it in the fifth
  digit and quietly widen every element balance.
* **elemental formula -- curated here.** CEA exposes no per-species elemental
  composition through its public API (``Reactant.formula`` is populated only
  for caller-defined custom reactants), so the formulas have to come from
  somewhere. They are integers, they are unambiguous, and they are listed
  below with their source.

**Why a curated list and not a name parser.** CEA product names are not
formulas: ``C2H2,acetylene``, ``HCHO,formaldehy``, ``CH3C(CH3)2CH3``,
``(HCOOH)2``, ``HO(CO)2OH``. Deriving composition from those needs a parser
handling parentheses, multipliers and comma-suffixed common names -- exactly
the fragile universal parser Phase 5A ``09`` §2.3 warns against. A bounded,
sourced table for a bounded, declared species set is the honest alternative.

**Why the species set is bounded at all.** With ``products_from_reactants``,
CEA selects 124 species for LOX/CH4, most of them below 1e-20. Curating 124
formulas by hand would be a large, error-prone, unsourced data set. Measured
cost of the 53-species set below instead, against CEA's own selection, over
1 to 400 bar and O/F 0.05 to 12 for LOX/RP-1 and 0.1 to 15 for LOX/CH4:

    dTc <= 3.3e-05 K    drho/rho <= 9.0e-08    dM/M <= 7.4e-08

Below O/F 0.05 CEA's own selection also returns a cold, soot-free LOX/RP-1
state (286 K at 0.04); that is a limit of the library and it is not hidden here.

The set actually used is recorded in provenance, so no result hides which
species it was solved with.

**Condensed species come last, always.** CEA takes the condensed products from
the end of the list. Until provider v1.2 ``C(gr)`` stood among the gases: CEA
still reported convergence, but counted soot as a gas, and a fuel-rich chamber
was up to 106 K and 49 % in density away from CEA's own answer. The error is
invisible where no soot forms, which is where the set had been checked.
:func:`gases_first` now orders every list that reaches CEA.
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from types import ModuleType

import numpy as np

from rocketforge.physics.thermochemistry import (
    ElementalComposition,
    Phase,
    Species,
)

from .errors import CEAMappingError
from .units import molar_mass_to_si

__all__ = [
    "CEA_FORMULAS",
    "CHO_PRODUCT_SPECIES",
    "HO_PRODUCT_SPECIES",
    "gases_first",
    "phase_of_cea_name",
    "build_species_table",
    "cea_molar_masses",
]

#: Elemental formulae for the CEA species RocketForge supports as products or
#: reactants. Integers, and checkable: multiplying by standard atomic weights
#: must reproduce CEA's own molar mass to within the atomic-weight vintage
#: difference, which ``tests/providers/cea/`` asserts.
#:
#: Source: the species identities are those of the NASA Glenn thermodynamic
#: database shipped as ``cea/data/thermo.lib`` with cea 3.3.4; the formulae are
#: the standard chemical compositions of the named substances.
CEA_FORMULAS: Mapping[str, Mapping[str, float]] = MappingProxyType({
    # --- reactants -------------------------------------------------------
    "O2": {"O": 2.0},
    "O2(L)": {"O": 2.0},
    "H2": {"H": 2.0},
    "H2(L)": {"H": 2.0},
    "CH4": {"C": 1.0, "H": 4.0},
    "CH4(L)": {"C": 1.0, "H": 4.0},
    # --- H/O products ----------------------------------------------------
    "H": {"H": 1.0},
    "O": {"O": 1.0},
    "OH": {"O": 1.0, "H": 1.0},
    "H2O": {"H": 2.0, "O": 1.0},
    "HO2": {"H": 1.0, "O": 2.0},
    "H2O2": {"H": 2.0, "O": 2.0},
    "O3": {"O": 3.0},
    "H2O(L)": {"H": 2.0, "O": 1.0},
    "H2O(cr)": {"H": 2.0, "O": 1.0},
    # --- C/H/O products --------------------------------------------------
    "C": {"C": 1.0},
    "C(gr)": {"C": 1.0},
    "CO": {"C": 1.0, "O": 1.0},
    "CO2": {"C": 1.0, "O": 2.0},
    "CH": {"C": 1.0, "H": 1.0},
    "CH2": {"C": 1.0, "H": 2.0},
    "CH3": {"C": 1.0, "H": 3.0},
    "CH2OH": {"C": 1.0, "H": 3.0, "O": 1.0},
    "CH3O": {"C": 1.0, "H": 3.0, "O": 1.0},
    "CH3OH": {"C": 1.0, "H": 4.0, "O": 1.0},
    "HCO": {"C": 1.0, "H": 1.0, "O": 1.0},
    "COOH": {"C": 1.0, "H": 1.0, "O": 2.0},
    "HCOOH": {"C": 1.0, "H": 2.0, "O": 2.0},
    "HCHO,formaldehy": {"C": 1.0, "H": 2.0, "O": 1.0},
    "C2H": {"C": 2.0, "H": 1.0},
    "C2H2,acetylene": {"C": 2.0, "H": 2.0},
    "C2O": {"C": 2.0, "O": 1.0},
    "HCCO": {"C": 2.0, "H": 1.0, "O": 1.0},
    "C2H2,vinylidene": {"C": 2.0, "H": 2.0},
    "C2H3,vinyl": {"C": 2.0, "H": 3.0},
    "C2H4": {"C": 2.0, "H": 4.0},
    "C2H5": {"C": 2.0, "H": 5.0},
    "C2H6": {"C": 2.0, "H": 6.0},
    "C2H5OH": {"C": 2.0, "H": 6.0, "O": 1.0},
    "CH2CO,ketene": {"C": 2.0, "H": 2.0, "O": 1.0},
    "CH3CO,acetyl": {"C": 2.0, "H": 3.0, "O": 1.0},
    "CH3CHO,ethanal": {"C": 2.0, "H": 4.0, "O": 1.0},
    "CH3COOH": {"C": 2.0, "H": 4.0, "O": 2.0},
    "C3H3,2-propynl": {"C": 3.0, "H": 3.0},
    "C3H4,allene": {"C": 3.0, "H": 4.0},
    "C3H4,propyne": {"C": 3.0, "H": 4.0},
    "C3H5,allyl": {"C": 3.0, "H": 5.0},
    "C3H6,cyclo-": {"C": 3.0, "H": 6.0},
    "C3H6,propylene": {"C": 3.0, "H": 6.0},
    "C3H8": {"C": 3.0, "H": 8.0},
    "C3H6O,acetone": {"C": 3.0, "H": 6.0, "O": 1.0},
    "C3H6O,propanal": {"C": 3.0, "H": 6.0, "O": 1.0},
    "C3O2": {"C": 3.0, "O": 2.0},
    "C4H2,butadiyne": {"C": 4.0, "H": 2.0},
    "C4H6,butadiene": {"C": 4.0, "H": 6.0},
    "C4H8,1-butene": {"C": 4.0, "H": 8.0},
    "C10H8,naphthale": {"C": 10.0, "H": 8.0},
})

#: The curated product set for carbon/hydrogen/oxygen propellants. See the
#: module docstring for the measured cost of using it instead of CEA's full
#: automatic selection. The heavier hydrocarbons matter below about O/F 1,
#: where a gas generator runs. Naphthalene is there for the solver, not the
#: answer: with no hydrocarbon that heavy CEA does not converge for LOX/RP-1
#: below O/F 0.12, and with benzene in its place it "converges" at 0.05 on a
#: soot-free 234 K where its own selection gives 825 K. Gases alphabetical,
#: condensed phases last.
CHO_PRODUCT_SPECIES: tuple[str, ...] = (
    "C", "C2H2,acetylene", "C2H2,vinylidene", "C2H3,vinyl", "C2H4", "C2H5",
    "C2H5OH", "C2H6", "C2O", "C3H3,2-propynl", "C3H4,allene", "C3H4,propyne",
    "C3H5,allyl", "C3H6,cyclo-", "C3H6,propylene", "C3H6O,acetone",
    "C3H6O,propanal", "C3H8", "C3O2", "C4H2,butadiyne", "C4H6,butadiene",
    "C4H8,1-butene", "C10H8,naphthale", "CH", "CH2", "CH2CO,ketene", "CH2OH",
    "CH3", "CH3CHO,ethanal", "CH3CO,acetyl", "CH3COOH", "CH3O", "CH3OH", "CH4",
    "CO", "CO2", "COOH", "H", "H2", "H2O", "H2O2", "HCCO", "HCHO,formaldehy",
    "HCO", "HCOOH", "HO2", "O", "O2", "O3", "OH",
    "C(gr)", "H2O(L)", "H2O(cr)",
)

#: The curated product set for hydrogen/oxygen propellants, where no carbon
#: species can form. A smaller set is not an optimisation: including carbon
#: species in a system with no carbon would leave them at exactly zero and
#: add nothing but noise to the composition. This is CEA's own selection: water
#: condenses in a very fuel-rich gas (18 % by mass at O/F 0.35, 80 bar).
HO_PRODUCT_SPECIES: tuple[str, ...] = (
    "H", "H2", "H2O", "HO2", "H2O2", "O", "O2", "OH", "O3",
    "H2O(L)", "H2O(cr)",
)

#: CEA marks condensed phases with a parenthesised suffix on the species name.
#: This is a naming *convention* of the database, not a formula parse: the
#: suffix is read, the rest of the name is not interpreted.
_CONDENSED_SUFFIXES: Mapping[str, Phase] = {
    "(L)": Phase.LIQUID,
    "(l)": Phase.LIQUID,
    "(cr)": Phase.SOLID,
    "(gr)": Phase.SOLID,
    "(s)": Phase.SOLID,
    "(a)": Phase.SOLID,
    "(b)": Phase.SOLID,
    "(c)": Phase.SOLID,
    "(II)": Phase.SOLID,
    "(III)": Phase.SOLID,
}


def phase_of_cea_name(name: str) -> Phase:
    """The phase a CEA species name declares.

    Gas is the default because CEA names gaseous species without a suffix --
    which is a fact about the database, not an assumption about the substance.
    A suffix that is present but unrecognised raises rather than silently
    defaulting to gas, because "unknown phase treated as GAS" is exactly what
    Phase 5B forbids.
    """
    for suffix, phase in _CONDENSED_SUFFIXES.items():
        if name.endswith(suffix):
            return phase
    if name.endswith(")") and "(" in name:
        # A parenthesised tail that is not a known phase marker. Some product
        # names legitimately end in ')' as part of a chemical name, so this is
        # only a problem when the tail looks like a phase marker we do not know.
        tail = name[name.rfind("("):]
        if len(tail) <= 5 and tail not in _CONDENSED_SUFFIXES:
            raise CEAMappingError(
                f"CEA species {name!r} ends in {tail!r}, which is not a known "
                "phase marker. Refusing rather than assuming it is a gas.")
    return Phase.GAS


def gases_first(names: tuple[str, ...]) -> tuple[str, ...]:
    """The product list in the order CEA needs: gases, then condensed species.

    CEA does not object to another order; it solves and returns a wrong state
    (module docstring). The order within each group is kept.
    """
    condensed = tuple(name for name in names
                      if phase_of_cea_name(name.split(",", 1)[0]).is_condensed)
    return tuple(name for name in names if name not in condensed) + condensed


def cea_molar_masses(cea_module: ModuleType,
                     names: tuple[str, ...]) -> dict[str, float]:
    """CEA's own molar mass for each species, in kg/kmol.

    Obtained by asking a mixture to convert one mole of a single species into
    a mass. This is CEA's internal value, so nothing here can disagree with the
    database the solve used.
    """
    if not names:
        return {}
    try:
        mixture = cea_module.Mixture(list(names))
    except Exception as exc:  # noqa: BLE001
        from .errors import translate_cea_exception
        raise translate_cea_exception(
            exc, f"building a mixture of {len(names)} species") from exc

    masses: dict[str, float] = {}
    count = len(names)
    for index, name in enumerate(names):
        unit = np.zeros(count, dtype=float)
        unit[index] = 1.0
        weights = mixture.moles_to_weights(unit)
        masses[name] = float(np.sum(np.asarray(weights, dtype=float)))
    return masses


def build_species_table(
    cea_module: ModuleType,
    names: tuple[str, ...],
    *,
    database: str = "",
    database_version: str = "",
) -> dict[str, Species]:
    """Build RocketForge :class:`Species` records for CEA species names.

    Molar masses come from CEA; formulas come from :data:`CEA_FORMULAS`; phase
    comes from the name suffix. A name with no curated formula raises
    :class:`CEAMappingError` -- it is never dropped, and never given an empty
    formula, because either would break element conservation while leaving the
    composition summing to one.
    """
    missing = [name for name in names if name not in CEA_FORMULAS]
    if missing:
        raise CEAMappingError(
            f"no curated elemental formula for CEA species {missing!r}. "
            "Add them to CEA_FORMULAS with their source, or restrict the "
            "product set; they are not dropped, because a missing species "
            "breaks element conservation silently.")

    masses = cea_molar_masses(cea_module, names)
    table: dict[str, Species] = {}
    for name in names:
        molar_mass = molar_mass_to_si(masses[name])
        table[name] = Species(
            name=name,
            phase=phase_of_cea_name(name),
            molar_mass=molar_mass,
            formula=ElementalComposition.from_mapping(CEA_FORMULAS[name]),
            source=(f"NASA CEA {database or 'thermo.lib'}"
                    f"{(' ' + database_version) if database_version else ''}; "
                    "molar mass from the provider, formula curated in "
                    "rocketforge.providers.cea.species"),
        )
    return table
