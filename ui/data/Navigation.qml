pragma Singleton
import QtQuick

/*
 * Navigation — the application's information architecture.
 *
 * `items` is the flat, ordered list of reachable pages; its index is the page
 * index used by the workspace. `families` is what the rail shows, naming its
 * pages by key, so adding a module means adding one entry to `items`, its key
 * to a family, and one file in pages/.
 */
QtObject {
    readonly property var items: [
        // The workbench overview. Index 0, so Main.qml's default
        // currentPageIndex lands here rather than on a calculator module --
        // the structural-recovery finding that the app previously had no
        // Home at all and opened on legacy IsentropicPage.qml instead.
        { key: "home", label: "Home", page: "HomePage.qml" },
        // `computed` marks a module whose numbers come from the engineering
        // backend rather than from MockData. Absent means a reference page
        // (Home, Equation Library) that solves nothing.
        { key: "isentropic",  label: "Isentropic Flow",  page: "IsentropicPage.qml", computed: true },
        { key: "massflow",    label: "Mass Flow",        page: "MassFlowPage.qml", computed: true },
        { key: "normalshock", label: "Normal Shock",     page: "NormalShockPage.qml", computed: true },
        { key: "obliqueshock",label: "Oblique Shock",    page: "ObliqueShockPage.qml", computed: true },
        { key: "prandtlmeyer",label: "Prandtl–Meyer", page: "PrandtlMeyerPage.qml", computed: true },
        { key: "fanno",       label: "Fanno Flow",       page: "FannoPage.qml", computed: true },
        { key: "rayleigh",    label: "Rayleigh Flow",    page: "RayleighPage.qml", computed: true },
        { key: "nozzlelab",   label: "Nozzle Lab",       page: "NozzleLabPage.qml", computed: true },
        // A reference page: it solves nothing, so its notes say so and the
        // status bar shows them instead of a solver.
        { key: "equations",   label: "Equation Library", page: "EquationLibraryPage.qml",
          solverNote: "Reference relations",
          computedNote: "The relations the compressible-flow modules implement; nothing is solved" },
        // Chemistry. A second analysis domain, not a compressible module: its
        // numbers come from a thermochemistry provider rather than from
        // rocketforge.physics.compressible.
        // `solverNote` overrides the status bar's default wording. It exists
        // because "Verified perfect-gas model" is true of every compressible
        // page and false of this one: these numbers come from a chemical
        // equilibrium provider, not from the frozen perfect-gas model.
        { key: "thermochem",  label: "Thermochemistry",  page: "ThermochemistryPage.qml",
          computed: true, solverNote: "NASA CEA · HP equilibrium provider",
          computedNote: "Solved by the provider, mapped and validated by RocketForge" },
        // Rocket performance. A third analysis domain, and the first one whose
        // numbers RocketForge computes itself from a chamber state a provider
        // supplied. The solver note says so, because "NASA CEA" would be wrong
        // here in both directions: CEA did not compute these, and the chamber
        // state they start from is not RocketForge's.
        { key: "performance", label: "Rocket Performance", page: "RocketPerformancePage.qml",
          computed: true, solverNote: "RocketForge ideal rocket model",
          computedNote: "Computed by RocketForge from a provider chamber state" },
        // Trade study. A decision layer rather than a physics one: it evaluates
        // the accepted thermochemistry and performance stack over a grid and
        // helps a person choose. The solver note says so, because naming a
        // provider here would credit the chemistry library with the ranking.
        { key: "tradestudy", label: "Trade Study", page: "TradeStudyPage.qml",
          computed: true, solverNote: "Design-space evaluation over the accepted stack",
          computedNote: "Evaluated samples, constraints and Pareto analysis" },
        // Fluid properties. The fundamental layer beneath the propellant
        // states everything else starts from: what a substance is doing at a
        // temperature and a pressure. The solver note names the provider
        // because, unlike performance, these numbers are the provider's own.
        { key: "fluidproperties", label: "Fluid Properties", page: "FluidPropertiesPage.qml",
          computed: true, solverNote: "CoolProp reference equations of state",
          computedNote: "Provider property evaluation at an explicit T and p" },
        // Line. The first hydraulic component, and the first consumer of a
        // transport property. The solver note names RocketForge because the
        // friction factor and the pressure drop are this program's own; the
        // density and viscosity behind them are the provider's, which is what
        // the provenance panel is for.
        { key: "line", label: "Line", page: "LinePage.qml",
          computed: true, solverNote: "RocketForge Darcy-Weisbach with Colebrook-White",
          computedNote: "Straight circular liquid line, distributed wall friction only" },
        // Propulsion Database. Evidence, not a calculation: shipped source
        // records read as they are stored. `computed` in this list's own sense
        // -- its numbers come from the backend, not from MockData -- so the
        // status bar shows the page's own notes instead of the mock chips; the
        // notes say the numbers are the sources', and that nothing is solved.
        { key: "evidence", label: "Propulsion Database", page: "PropulsionEvidencePage.qml",
          computed: true, solverNote: "Shipped evidence records, read-only",
          computedNote: "Source values as stored, with their locators; nothing is solved" },
        // Engine Requirement (LIQ-2). Design intent for a liquid engine, not a
        // calculation: `computed` because its content comes from the backend
        // rather than from MockData, and the notes say nothing is solved.
        { key: "requirement", label: "Engine Requirement", page: "EngineRequirementPage.qml",
          computed: true, solverNote: "Design intent only, nothing solved",
          computedNote: "Target, environment and preferences; no sizing or cycle analysis" },
        // Propellant Trade (LIQ-3). Compares catalogue pairs for the current
        // requirement through the accepted chamber and ideal-performance chain;
        // solves only on its explicit Run action. No score, no cycle analysis.
        { key: "propellanttrade", label: "Propellant Trade", page: "PropellantTradePage.qml",
          computed: true, solverNote: "NASA CEA chamber · RocketForge ideal performance",
          computedNote: "Candidate pairs at a stated operating point; no sizing or cycle analysis" },
        // Thrust Chamber Sizing (LIQ-4). Sizes the ideal throat and nozzle exit
        // at the candidate selected in the trade, for a stated Ae/At; solves
        // only on its explicit Size action. No chamber geometry or cycle.
        { key: "chambersizing", label: "Thrust Chamber Sizing", page: "ChamberSizingPage.qml",
          computed: true, solverNote: "NASA CEA chamber · RocketForge ideal performance",
          computedNote: "Ideal throat and exit at the selected operating point; no chamber geometry or cycle" },
        // Combustion Chamber Geometry (LIQ-5). Extends the sized throat upstream
        // to a cylinder + conical convergent from stated L*, Ac/At and
        // half-angle; computes only on its explicit Compute action.
        { key: "chambergeometry", label: "Combustion Chamber Geometry", page: "ChamberGeometryPage.qml",
          computed: true, solverNote: "RocketForge chamber geometry · Sutton §8.2",
          computedNote: "Chamber volume, diameter and lengths from stated L*, Ac/At and half-angle; no injector, cooling or cycle" },
        // Injector & Feed Pressure (LIQ-6). Sizes each branch's total injector
        // orifice from the sized flows and adds its pressure ledger; computes
        // only on its explicit Compute action.
        { key: "injector", label: "Injector & Feed Pressure", page: "InjectorPage.qml",
          computed: true, solverNote: "RocketForge injector hydraulics · Sutton §8.1, §11.5",
          computedNote: "Orifice area, injection velocity and branch pressure ledger; no stability, atomization, pump or cycle" },
        // Engine Concept (LIQ-7 to LIQ-11). Records the Liquid Engine chain as one
        // engine at its design point, with its cycle's power balance
        // a first-order regenerative-cooling estimate and its length and
        // envelope; computes and records
        // only on its explicit Record action.
        { key: "engineconcept", label: "Engine Concept", page: "EngineConceptPage.qml",
          computed: true, solverNote: "Record of the Liquid Engine chain · cycle power balance · Bartz heat flux · 1-D cooling channel · 2-D nozzle flow",
          computedNote: "One ledger: every term Computed, Stated, Unresolved or Not applicable; no pump, turbine, preburner, cooling-channel or nozzle-contour design, no mass model" },
        // Engine Animation: the cycles and the engine's parts explained by moving
        // drawings. Not a step of the chain: it reads the recorded concept and
        // records nothing.
        { key: "engineanimation", label: "Engine Animation", page: "EngineAnimationPage.qml",
          computed: true, solverNote: "Teaching view of the Engine Concept record",
          computedNote: "Moving marks show direction only; values are the record's rows, and the lesson has none" },
        // Engine Hardware (HW-1): the recorded concept, or a shipped example, as
        // solid parts with calculated sizes, its coolant and its hot gas.
        { key: "enginehardware", label: "Engine Hardware", page: "EngineHardwarePage.qml",
          computed: true, solverNote: "Strength rules · LIQ-15 channel · 2-D nozzle flow",
          computedNote: "Needed sizes are calculated and made sizes are the next half millimetre; fitting shapes are chosen" },
        // Propulsion System (SYS gates): what the stage carries and delivers to
        // the engine. Each computes only on its explicit Compute action.
        { key: "propellantinventory", label: "Propellant Inventory", page: "PropellantInventoryPage.qml",
          computed: true, solverNote: "RocketForge propellant inventory · Sutton §6.2, §11.1",
          computedNote: "Usable, residual, reserved and loaded propellant per branch; no tanks or cycle flows" },
        { key: "tankgeometry", label: "Tank Geometry & Packaging", page: "TankGeometryPage.qml",
          computed: true, solverNote: "RocketForge tank geometry · Sutton §6.2",
          computedNote: "Liquid, ullage and tank volume and internal sphere or capsule geometry; no wall, mass or insulation" },
        { key: "propellantmanagement", label: "Propellant Management", page: "PropellantManagementPage.qml",
          computed: true, solverNote: "RocketForge propellant management · Sutton §6.2",
          computedNote: "Management intent, outlet-coverage declaration and liquid/gas volumes; no slosh dynamics" },
        { key: "tankpressurization", label: "Tank Pressurization", page: "TankPressurizationPage.qml",
          computed: true, solverNote: "RocketForge tank pressurization · Sutton §6.4, §6.5",
          computedNote: "Regulated stored gas and blowdown with a perfect gas; autogenous and warm gas are intent only" },
        // Tank Hardware (HW-3): the computed tanks, or a shipped example, as solid
        // parts with calculated walls, their expulsion and their stress.
        { key: "tankhardware", label: "Tank Hardware", page: "TankHardwarePage.qml",
          computed: true, solverNote: "Pressure-vessel rules · Huzel and Huang ch. 8 · SYS-4 gas",
          computedNote: "Needed walls are calculated and made walls are the next tenth of a millimetre; pressure loads only" },
        { key: "feednetwork", label: "Feed Network", page: "FeedNetworkPage.qml",
          computed: true, solverNote: "RocketForge feed network · engineering.line, Sutton Eqs. 11-6, 11-7",
          computedNote: "Series line losses from tank outlet to injector inlet; no cavitation, transients or pumps" },
        // Reference (DB-3A): the shipped reference-engine corpus, read-only.
        { key: "engines", label: "Reference Engines", page: "ReferenceEnginesPage.qml",
          computed: true, solverNote: "Shipped reference-engine records, read-only",
          computedNote: "Values as printed, capabilities, topology and sources; nothing is solved" },
        // Reference Cases (DB-4C display): published 1985 TDK printouts beside
        // NASA CEA, and RocketForge's reduction beside CEA. Computes only on its
        // explicit Run; compared, never judged.
        { key: "referencecases", label: "Reference Cases", page: "ReferenceCasesPage.qml",
          computed: true, solverNote: "NASA CEA · RocketForge ideal performance, run on request",
          computedNote: "Published code printouts beside NASA CEA; compared, never judged" },
        // Vehicle Stability (AER-1/AER-2): Barrowman CP, CG over the burn and
        // static margin of a stated vehicle; evaluates on a user action only.
        { key: "vehiclestability", label: "Vehicle Stability", page: "VehicleStabilityPage.qml",
          computed: true, solverNote: "RocketForge Barrowman static stability · OpenRocket techdoc ch. 3",
          computedNote: "Subsonic CP, CG over the burn and static margin; no drag, trajectory or control" },
        // Vehicle Hardware (HW-2): the vehicle in use, or a shipped example, as
        // solid parts with calculated walls, its burn and its flight loads.
        { key: "vehiclehardware", label: "Vehicle Hardware", page: "VehicleHardwarePage.qml",
          computed: true, solverNote: "Rigid-body flight loads · NASA SP-8007 shell buckling · NACA TN 4197",
          computedNote: "Needed walls are calculated and made walls are the next tenth of a millimetre; below Mach 1, one instant" },
        // Fin Sizing & Flutter (AER-3): span for a target margin, fin load and
        // the NACA TN 4197 flutter screen; computes on its Compute action only.
        { key: "findesign", label: "Fin Sizing & Flutter", page: "FinDesignPage.qml",
          computed: true, solverNote: "RocketForge fin design · NACA TN 4197 Eq. 18, Barrowman",
          computedNote: "Span for a stated margin, one-fin load and a flutter screen; never a clearance" },
        // Control Surfaces (AER-4): all-moving fins and TVC -- control power,
        // trim over the burn, hinge moment, actuator check. Computes on Compute.
        { key: "controlsurface", label: "Control Surfaces", page: "ControlSurfacePage.qml",
          computed: true, solverNote: "RocketForge control · NACA Report 1307, OpenRocket Eqs. 3.34–3.36",
          computedNote: "Subsonic all-moving panels and TVC; canard–tail interference not modelled" },
        // Actuators (AER-10): a DC servo and a hybrid stepper against the hinge
        // load of Control Surfaces. Computes on Compute.
        { key: "actuators", label: "Actuators", page: "ActuatorPage.qml",
          computed: true, solverNote: "RocketForge DC servo and hybrid stepper · Jones, AN907, maxon key information",
          computedNote: "One panel, frozen hinge load; winding inductance (servo), detent torque and drive resonance (stepper) not modelled" },
        // Pitch Control (AER-5): linear pitch-plane dynamics, PID and LQR with
        // the stated actuator, step and gust responses. Computes on Compute.
        { key: "pitchcontrol", label: "Pitch Control", page: "PitchControlPage.qml",
          computed: true, solverNote: "RocketForge pitch dynamics · Box, Bishop & Hunt 2011; LQR (NumPy)",
          computedNote: "Linear pitch plane, frozen q, rigid body; PID and LQR with actuator limits" },
        // PID Design (AER-12): the gain map of the Pitch Control loop, and the
        // gains the M_s rule picks on it. Computes on Design.
        { key: "piddesign", label: "PID Design", page: "PidDesignPage.qml",
          computed: true, solverNote: "RocketForge loop design · Åström & Murray margins; Åström & Hägglund integral gain under a sensitivity limit",
          computedNote: "Linear loop at one flight condition; actuator limits are left to Pitch Control and Controlled Flight" },
        // Flight Simulation (AER-6a): 3-DOF pad-to-apogee flight with the drag
        // build-up, wind and turbulence. Computes on Compute.
        { key: "flightsimulation", label: "Flight Simulation", page: "FlightSimulationPage.qml",
          computed: true, solverNote: "RocketForge 3-DOF and 6-DOF flight · OpenRocket techdoc 13.05 drag, turbulence and roll; RK4",
          computedNote: "Pitch plane or six degrees of freedom, pad to apogee; linear normal force; stops where the aerodynamic source ends" },
        // Flight Dispersion (AER-6c): the nominal flight flown again with
        // stated input spreads. Runs on Run, one flight per event-loop turn.
        { key: "flightdispersion", label: "Flight Dispersion", page: "FlightDispersionPage.qml",
          computed: true, solverNote: "RocketForge Monte Carlo · SplitMix64 + Box–Muller draws over the Flight Simulation model",
          computedNote: "Independent normal input spreads; statistics over the runs that reach apogee" },
        // Controlled Flight (AER-8): the Pitch Control loops inside the flight,
        // beside the airframe alone. Flies on Fly, one flight per event-loop turn.
        { key: "controlledflight", label: "Controlled Flight", page: "ControlledFlightPage.qml",
          computed: true, solverNote: "RocketForge 3-DOF flight with actuator, PID and LQR · Åström & Murray gain scheduling and anti-windup",
          computedNote: "Pitch plane, perfect sensors; a stated attitude program, no guidance; deflected-panel drag not modelled" },
        // Three-Axis Control (AER-9): pitch, yaw and roll loops in the 6-DOF
        // flight. Flies on Fly, one flight per event-loop turn.
        { key: "threeaxiscontrol", label: "Three-Axis Control", page: "ThreeAxisControlPage.qml",
          computed: true, solverNote: "RocketForge 6-DOF flight with four panels or a gimbal · the AER-5 law in pitch and yaw, a PID in roll",
          computedNote: "Perfect sensors; a stated attitude program, no guidance; canard wake on the tail and induced roll not modelled" },
        // Vehicle Sizing (AER-7): the smallest one-stage rocket for a stated
        // payload and apogee. Computes on Size; the trade runs on request.
        { key: "vehiclesizing", label: "Vehicle Sizing", page: "VehicleSizingPage.qml",
          computed: true, solverNote: "RocketForge point-mass ascent with drag · NASA TM X-52390 closed form beside it",
          computedNote: "One stage; the structural coefficient is stated, never estimated; no strength or heating" }
    ]

    // ---- Analysis Experience R2: progressive-disclosure families --------
    // A family is what the narrow rail shows permanently; its groups are
    // what the contextual drawer reveals once that family is active. Group
    // members are named by key and resolved to page indices here, so adding
    // or removing a page never shifts a family. `hasStatus: true` marks a
    // family whose members carry persistent solve state (rendered with
    // RFBrowserItem, two lines); false means the compressible-flow/reference
    // treatment (RFNavItem, one line, no persistent state to show).
    readonly property var families: [
        {
            key: "compressible", label: "Compressible Flow", short: "FLOW", icon: "flow",
            hasStatus: false,
            groups: [
                { label: "Fundamentals", items: keys(["isentropic", "massflow"]) },
                { label: "Wave systems", items: keys(["normalshock", "obliqueshock", "prandtlmeyer"]) },
                { label: "Duct flow", items: keys(["fanno", "rayleigh"]) },
                { label: "Nozzle", items: keys(["nozzlelab"]) }
            ]
        },
        {
            key: "thermochem", label: "Thermochemistry", short: "CHEM", icon: "chem",
            hasStatus: true,
            groups: [ { label: "", items: keys(["thermochem"]) } ]
        },
        {
            key: "propulsion", label: "Rocket Performance", short: "PROP", icon: "prop",
            hasStatus: true,
            groups: [ { label: "", items: keys(["performance"]) } ]
        },
        {
            key: "tradestudy", label: "Trade Study", short: "TRADE", icon: "trade",
            hasStatus: true,
            groups: [ { label: "", items: keys(["tradestudy"]) } ]
        },
        {
            key: "fluids", label: "Fluids and Feed", short: "FLUID", icon: "fluid",
            hasStatus: true,
            groups: [ { label: "", items: keys(["fluidproperties", "line"]) } ]
        },
        {
            // The liquid engine being designed, starting from what is wanted
            // of it. No persistent solve state: a requirement is not a result.
            key: "liquidengine", label: "Liquid Engine", short: "ENG", icon: "target",
            hasStatus: false,
            groups: [ { label: "", items: keys(["requirement", "propellanttrade", "chambersizing",
                                                 "chambergeometry", "injector", "engineconcept",
                                                 "engineanimation", "enginehardware"]) } ]
        },
        {
            // The stage around the engine: inventory, tanks, propellant
            // management, pressurization and feed lines (SYS gates).
            key: "propulsionsystem", label: "Propulsion System", short: "SYS", icon: "tank",
            hasStatus: false,
            groups: [ { label: "", items: keys(["propellantinventory", "tankgeometry", "propellantmanagement",
                                                 "tankpressurization", "feednetwork", "tankhardware"]) } ]
        },
        {
            // The vehicle around the engine: geometry, mass, stability and,
            // in later AER phases, control (VEHICLE_AERO_CONTROL_SCOPE.md).
            key: "vehicle", label: "Vehicle", short: "VEH", icon: "rocket",
            hasStatus: false,
            groups: [ { label: "", items: keys(["vehiclesizing", "vehiclestability", "vehiclehardware", "findesign", "controlsurface", "actuators", "pitchcontrol", "piddesign",
                                                       "flightsimulation", "controlledflight", "threeaxiscontrol", "flightdispersion"]) } ]
        },
        {
            key: "reference", label: "Reference", short: "REF", icon: "reference",
            hasStatus: false,
            groups: [ { label: "", items: keys(["equations", "evidence", "engines", "referencecases"]) } ]
        }
    ]

    // The one item a single-module family opens directly, or -1 for a
    // family whose rail click must open the contextual drawer instead.
    function directTargetOf(family) {
        var total = 0
        for (var g = 0; g < family.groups.length; ++g)
            total += family.groups[g].items.length
        if (total !== 1)
            return -1
        return family.groups[0].items[0]
    }

    // Which family owns a given page index, for the rail's own current-
    // family highlight. Returns -1 for Home (index 0), which is not a
    // member of any family.
    function familyOfIndex(index) {
        for (var f = 0; f < families.length; ++f) {
            var groups = families[f].groups
            for (var g = 0; g < groups.length; ++g)
                if (groups[g].items.indexOf(index) !== -1)
                    return f
        }
        return -1
    }

    // The page an issue code points at, for the issue codes that mean "an
    // upstream page has not been solved, is stale, was refused, or does not
    // match": in every case the fix is on that page. The backend's message
    // names the same page or its study; tests/application/test_issue_links.py
    // checks that the two agree. A code that is not here has no link.
    readonly property var upstreamPageOfIssue: ({
        "REQUIREMENT_INCOMPLETE": "requirement",
        "BURN_TIME_UNRESOLVED": "requirement",
        "NO_TRADE": "propellanttrade",
        "TRADE_STALE": "propellanttrade",
        "TRADE_MISMATCH": "propellanttrade",
        "NO_SELECTION": "propellanttrade",
        "SELECTION_FAILED": "propellanttrade",
        "SELECTION_INCOMPLETE": "propellanttrade",
        "NO_SIZING": "chambersizing",
        "SIZING_STALE": "chambersizing",
        "SIZING_REFUSED": "chambersizing",
        "SIZING_INCOMPLETE": "chambersizing",
        "REQUIREMENT_MISMATCH": "chambersizing",
        "NO_GEOMETRY": "chambergeometry",
        "GEOMETRY_STALE": "chambergeometry",
        "GEOMETRY_REFUSED": "chambergeometry",
        "GEOMETRY_MISMATCH": "chambergeometry",
        "NO_INJECTOR": "injector",
        "INJECTOR_STALE": "injector",
        "INJECTOR_REFUSED": "injector",
        "INJECTOR_MISMATCH": "injector",
        "NO_INVENTORY": "propellantinventory",
        "INVENTORY_INCOMPLETE": "propellantinventory",
        "INVENTORY_STALE": "propellantinventory",
        "INVENTORY_REFUSED": "propellantinventory",
        "NO_TANKS": "tankgeometry",
        "TANKS_STALE": "tankgeometry",
        "TANKS_REFUSED": "tankgeometry",
        "TANKS_MISMATCH": "tankgeometry",
        "NO_MANAGEMENT": "propellantmanagement",
        "MANAGEMENT_STALE": "propellantmanagement",
        "MANAGEMENT_REFUSED": "propellantmanagement",
        "NO_PRESSURIZATION": "tankpressurization",
        "PRESSURIZATION_STALE": "tankpressurization",
        "PRESSURIZATION_REFUSED": "tankpressurization"
    })

    function upstreamPageOf(code) {
        var key = upstreamPageOfIssue[code]
        return key === undefined ? -1 : indexOfKey(key)
    }

    // Page indices of the given keys, in order. A key that names no page is a
    // programming error, so it fails loudly instead of yielding -1.
    function keys(list) {
        var out = []
        for (var i = 0; i < list.length; ++i) {
            var index = indexOfKey(list[i])
            if (index < 0)
                throw new Error("Navigation: no page with key " + list[i])
            out.push(index)
        }
        return out
    }

    function indexOfKey(key) {
        for (var i = 0; i < items.length; ++i) {
            if (items[i].key === key)
                return i
        }
        return -1
    }

    function pageSource(index) {
        if (index < 0 || index >= items.length)
            return ""
        return items[index].page
    }
}
