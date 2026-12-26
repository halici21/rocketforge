# AER-6c — Flight dispersion (Monte Carlo)

Status: ACCEPTED under delegation (2026-12-14; the owner's /goal "kararları
sen alıp iteratif ilerle"). Builds on AER-6a (`AER6_FLIGHT_SIMULATION.md`)
and AER-6b (`AER6B_SIX_DOF.md`); their decisions hold unless an H decision
below replaces them.

## 1. What AER-6c adds

AER-6a and AER-6b fly one nominal vehicle in one stated wind. A real launch
differs from the nominal: the motor gives a little more or less impulse, the
built vehicle is heavier or lighter, the CG sits a few millimetres off, the
rail is set a little off, and the wind is not the forecast. AER-6c flies the
same vehicle many times, each time with the stated inputs drawn from stated
distributions, and reports how far the apogee, its position, the peak loads
and the stability spread. It answers "how sure is this apogee?", not "what
is the apogee?".

The liquid-engine thrust link that the AER-6 split (AER-6a F1) put here
becomes its own step, AER-6d, after the LIQ-7 code exists (H8).

## 2. Sources read

- The OpenRocket technical documentation 13.05 (Niskanen), §4.1.2 for the
  turbulence the runs keep, and ch. 4 for the simulation the runs reuse.
  It describes no Monte Carlo method; the method below is RocketForge's.
- Python's `statistics` module documentation for the "inclusive" quantile
  method (linear interpolation between order statistics, R and NumPy's
  default, Hyndman and Fan type 7).
- The 95 % ellipse of a bivariate normal: the squared Mahalanobis distance
  is χ² with two degrees of freedom, so the ellipse is k = √(−2 ln 0.05) =
  2.4477 standard deviations along each principal axis. This is a property
  of the χ² distribution, stated here, not taken from a rocketry source.

## 3. Decisions

### H1 — What varies

Each run draws, independently, from a normal distribution with the stated
standard deviation (σ) around the nominal value:

| Input | Varies | Applies to |
|---|---|---|
| thrust scale | the whole curve × (1 + σ z); burn time and propellant mass unchanged, so the total impulse scales | both models |
| drag scale | C_D0 × (1 + σ z), estimate or table | both |
| dry mass scale | every non-propellant part's mass and own inertia × (1 + σ z) at the same CG | both |
| dry CG shift | every non-propellant part moved aft by σ z | both |
| rail elevation | + σ z | both |
| launch azimuth | + σ z | 6-DOF |
| wind speed | + σ z | both |
| wind direction | + σ z | 6-DOF with a stated direction |
| gusts | a new turbulence seed per run (on by default) | both |

Every σ defaults to zero except the gusts; the page offers an "illustrative
set" button (thrust 2 %, drag 5 %, dry mass 1 %, CG 5 mm, elevation 0.5°,
azimuth 1°, wind 1 m/s, direction 15°). These numbers are illustrative,
not sourced: they are stated on the page as such, and a user who knows the
motor's certification spread or the build tolerance enters it instead.
Inputs are independent; correlation (a heavier vehicle with an aft CG) is
not modelled.

### H2 — Bounds on the draws

A scale σ is at most 20 % and the CG shift at most 0.1 of the body length,
so (1 + σ z) stays positive for |z| < 5. A drawn elevation above 90° is
clipped to 90°, and the count of clipped draws is reported. A draw is never
silently repeated: a run that the flight model refuses is counted as
refused, with its codes.

### H3 — Random numbers

The draws come from the SplitMix64 + Box–Muller stream of AER-6a's
turbulence (`GaussianStream`), seeded by the stated dispersion seed. Each
run takes its draws in a fixed order (thrust, drag, mass, CG, elevation,
azimuth, wind speed, wind direction, gust seed), whether or not a σ is zero,
so changing one σ does not reshuffle the others: run k with drag σ 0 and
run k with drag σ 5 % share every other draw. The gust seed of run k is the
stream's next 64-bit value reduced to 31 bits.

### H4 — The model per run

The model the Flight Simulation page holds (3-DOF or 6-DOF) and its nominal
inputs, with the drawn changes applied through four new neutral-default
fields of `FlightInputs` (`thrust_scale`, `drag_scale`, `dry_mass_scale`,
`dry_cg_shift`); the nominal flight is the run with every draw zero. A run
that stops at the aerodynamic domain edge (AER-6a F12) is counted as
stopped and its apogee is not used.

### H5 — Statistics

For each quantity (apogee, apogee downrange, apogee crossrange, time to
apogee, maximum q, maximum Mach, rail exit speed, least margin, largest
angle of attack) over the runs that reached apogee:

- mean, sample standard deviation (n − 1), minimum and maximum;
- the 5th, 50th and 95th percentiles by the inclusive method (H5 source);
- the standard error of the mean, s / √n, so the reader sees how well n
  runs pin the mean.

Fractions (stopped, refused, least margin below 1 calibre, rail exit
speed below a stated minimum) are reported with the binomial standard
error √(p (1 − p) / n). The last two count every flown run that has the
value, stopped flights included (corrected 2026-12-26): a flight stops at
the domain edge after it left the rail, and it is a fast one, so leaving it
out overstates the slow share. In one case of 60 runs, 48.3 % were below the
stated rail speed and the page said 100 %. A stopped flight's least
margin is the one up to its stop. The apogee position in 6-DOF is summarised by its
2×2 covariance and the 95 % ellipse (H5 source). Percentiles from fewer
than 20 runs are reported but marked as coarse: with n runs the 5th and
95th percentiles rest on the extreme one or two values.

### H6 — Execution

A run is a generator: one flight per step. The controller advances it one
flight per event-loop turn on a zero-interval timer (the Trade Study
pattern: serial, cancellable, with progress), so the page stays live and a
Cancel is answered within one flight (0.3 s in 3-DOF, up to 2 s in 6-DOF
for the small example). A cancelled run keeps and reports the runs that
finished. The run count is 2 to 1000; the page shows the estimated time
from the nominal flight's own compute time before Run is pressed.

A run keeps the flight's scalar results and 40 points of its path, evenly
spaced in time; the samples and the drag curve are dropped. One flight of
the small example holds 2.83 MB (measured with `tracemalloc`), so 1000 full
flights would hold about 2.8 GB; the slim runs hold a few kilobytes each.

The page reads the nominal case from Flight Simulation only when that
flight is computed, fresh and reached apogee (`nominal_case()`); a stale or
stopped flight offers nothing to disperse.

### H7 — The page

A Flight Dispersion page in the vehicle family, after Flight Simulation.
It reads the vehicle, model and nominal inputs from Flight Simulation and
is stale when they change. Views: an apogee histogram with the nominal and
the 5/50/95 % lines; the apogee positions (downrange against crossrange in
6-DOF, downrange against apogee in 3-DOF) as dots with the nominal and the
95 % ellipse; the running mean of the apogee with ±2 standard errors
against the run count (how the estimate settles); the statistics table;
the equations (mean, s, SE, quantile, ellipse) and the assumptions.

The charts refresh at most 20 times during a run and once at its end; the
progress and status move every flight (rf-qml-architecture rule 1: a
re-read list costs QML memory). A fifth view draws up to 60 run paths
(altitude against downrange in 3-DOF, the ground track in 6-DOF).

`RFLineChart` gains four opt-in properties, each defaulting to the old
behaviour so no other page changes: `pointsAlone` (draw reference points
with no curve, for the scatter), `fillUnder` (off for the path bundle),
`minLineWidth` (thin paths) and `pointColor`. Its tick labels also had a
defect every page shared: a 2.5 step was printed with the decimals of its
decade, so 2.5 read "3" and 7.5 read "8". A 2.5 step now gets one decimal
more.

### H8 — The liquid-engine link

The vehicle's motor would come from the LIQ-7 engine concept record, whose
code does not exist yet. The LIQ-7 record itself keeps vehicle work out
(LIQ7_ENGINE_CONCEPT_RECORD.md §9: "The Vehicle family reads no engine
concept until AER-6 links them"), so the link stays on the AER side. It
becomes AER-6d, built after the LIQ-7 code: a motor made from a recorded
concept (thrust at the design point for the stated burn time, the
propellant mass that flow and time give, the exit diameter and design
ambient as AER-6a's pressure term), with every value the concept leaves
Unresolved refused rather than assumed. AER-6c does not include it.

### H9 — Verification

- With every σ zero and gusts off, every run equals the nominal flight
  exactly, and the standard deviations are zero.
- The same seed gives the same runs; a different σ for one input leaves
  the other inputs' draws unchanged (H3).
- The mean and deviation of the drawn thrust scales over 2000 draws match
  1 and σ within 3 standard errors.
- Apogee sensitivity check: with only the thrust σ, the apogee deviation is
  close to |∂h/∂k| σ from two nominal flights at k = 1 ± 0.01 (the linear
  estimate; within 15 % for σ = 2 %).
- The quantile function matches `statistics.quantiles(method="inclusive")`
  and a hand example; the ellipse of a stated covariance matches the
  eigen-decomposition by hand.
- Each input takes its own draw: the drawn inputs equal nominal + σ z of
  that input's z, for every input.
- The controller advances one flight per turn, cancels, keeps partial
  runs, and computes nothing while browsing.

Mutation check (2026-12-14), each applied alone and the dispersion tests
run: CG shift sign flipped — 1 failed; drag scale ignored — 1 failed;
quantile position shifted — 1 failed; ellipse angle doubled — 1 failed;
the thrust draw reused for the drag scale — 0 failed at first, so the
per-input draw test above was added, after which 1 failed. Both files were
restored.

Measured (2026-12-14, small example, gusts off): with only the thrust
σ = 2 %, the apogee deviation is 1.016 times the linear estimate over 40
runs and 1.033 times over 200 runs (26.5 m linear); one 3-DOF run takes
0.37–0.41 s.
