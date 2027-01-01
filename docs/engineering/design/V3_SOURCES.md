# V3: sources of the LIQ relations

**Status: done on 2026-12-27, except a second person's review (§6).** The owner decided §4 on the same day: hydrogen
has NASA's equation now. Phase V3 of the [LIQ verification roadmap](LIQ_VERIFICATION_ROADMAP.md).

Three results:

1. Every one of the 56 public functions has a class. No equation in the code differs from the page it cites. The review
   itself changed no computed value; the change of §4 followed it.
2. The Sutton pages are settled. The owner's copy of the 9th edition was read, and the records that called chapters 3, 8 and
   10 unread are corrected.
3. **One correlation was used outside the range its own field tested.** The coolant side of the cooling channel was 1.7 to
   2.9 times too good for hydrogen against NASA's measurements, and hid wall temperatures hundreds of kelvin higher. See §4.

## 1. Every function and its class

**S**: a printed equation, opened and compared. **P**: first principles; the derivation is in the function's design record or
fits in the table. **T**: a choice or a table entry from a source, no equation. No function is without a source of one kind.
"Marked" means the function carries `@source` ([SOURCE_METADATA.md](../SOURCE_METADATA.md)).

| Function | Class | Source, or derivation | Marked |
| --- | --- | --- | --- |
| `orifice_sizing` | S | Sutton p. 280 Eqs. 8-1, 8-2; p. 282 Eq. 8-5 | yes |
| `holes_from_count`, `holes_from_diameter` | P | A = n π d²/4 | |
| `dynamic_head` | S | Sutton p. 423 Eqs. 11-6, 11-7, the term ½ρv² | yes |
| `branch_budget` | S | Sutton p. 377 Eq. 10-7 | yes |
| `conical_nozzle_length` | P | (√ε − 1) R_t / tan α | |
| `bell_nozzle_length` | S | SP-8120 p. 12: a fraction of the 15° cone | yes |
| `combustion_pressure_ratio` | S | TM-100785 p. 3 Eq. 4 | yes |
| `conical_frustum_volume`, `converging_length` | P | geometry of a frustum | |
| `cylindrical_conical_chamber` | S | Sutton p. 285 Eq. 8-8 with the 1/3 it lacks; p. 287 Eq. 8-9 | yes |
| `property_correction`, `heat_transfer_coefficient` | S | TR 32-387 p. 30 Eqs. 49, 50. Second: TM-X-61900 p. 13 Eq. 15; Sutton p. 313 Eq. 8-22 | yes |
| `adiabatic_wall_temperature` | S | TR 32-387 p. 39 Eq. 65 | yes |
| `heat_flux`, `wall_heat`, `contour_heat` | P | q = h (T_aw − T_w), and its integral over the wall | |
| `sound_speed` | P | thermodynamic identity from h(T, p) and ρ(T, p) | |
| `channel_width`, `fin_efficiency` | P | pitch less rib; k b θ'' = 2 h θ with an insulated end | |
| `colburn_coefficient` | S | TM-107318 pp. 14, 120-121. Second: Sutton p. 318 Eq. 8-24. **Limited by** TN D-4332, §4 | yes |
| `heated_tube_coefficient` | S | TN D-4332 p. 12 Eqs. 19, 20 | yes |
| `coolant_equation` | T | hydrogen has TN D-4332, every other coolant TM-107318; §4 | |
| `march_channel` | P | energy and momentum of a one-dimensional flow; Colebrook-White from `engineering.line` | |
| `coolant_fluid` | T | J. Res. NBS 60(3) p. 221: stored liquid hydrogen is 90 to 97 % para | |
| `coolant_heat_ceiling`, `coolant_outlet` | P | first law; heat flows from the hotter side | |
| `channel_passes` | T | SP-8087 p. 5 Table I: 1, 1½ and 2 passes | |
| `solve_loop` | P | shaft power balance. Second: MIT 16.512 Lecture 25 Eqs. 8-16 | |
| `staged_split`, `full_flow_split`, `close_balance` | P | mass and power balances. Second for the power: Sutton p. 376 Eq. 10-3 | |
| `fluid_compression`, `fluid_expansion` | P | dh = dp/ρ at constant entropy | |
| `turbine_expansion` | S | Sutton p. 389 Eq. 10-18 | yes |
| `pump_head` | P | H = Δp/(ρ g₀). With the efficiency: Sutton p. 386 Eq. 10-16 | |
| `chamber_enthalpy_gain`, `mixed_enthalpy_gain` | P | first law | |
| `dumped_exhaust_impulse` | P | mass-weighted mean of two impulses | |
| `march_nozzle`, `nozzle_field` | P | Euler equations with axial symmetry; compared with SP-8120 p. 18 Fig. 7 | |
| `conical_wall`, `converging_wall`, `wall_segments`, `wall_points` | P | arcs and straight lines that meet at one tangent | |
| `bell_wall` | S | SP-8120 p. 15 Fig. 5(a), a canted parabola; the figure prints no equation | yes |
| `net_positive_suction_head` | S | SP-8109 p. 88. Second: Sutton p. 383 Eq. 10-15 | yes |
| `specific_speed` | S | SP-8109 p. 6 Eq. 1. Second: Sutton p. 381 Eq. 10-10 | yes |
| `specific_speed_si` | S | Sutton p. 381 Eq. 10-9 | yes |
| `suction_specific_speed` | S | SP-8109 p. 11 Eq. 8. Second: Sutton p. 383 Eq. 10-14 | yes |
| `speed_at_suction_limit`, `impeller_diameter`, `pitch_line_velocity` | P | the same relations solved for the speed; u = ω D/2 | |
| `tip_speed` | S | SP-8109 p. 8 Eq. 7. Second: Sutton p. 382 Eq. 10-11, whose ψ is 1/√(2ψ) of ours | yes |
| `spouting_velocity` | S | SP-8107 p. 111 Eq. 24, denominator | yes |
| `vapour_pressure` | P | where the fluid model's phase changes | |

A test holds this table complete: a new public function in these six packages needs a row.

## 2. What was opened

The pages with an equation were read as images. The rest was read in the text layer of the scan.

| Source | Pages |
| --- | --- |
| Sutton & Biblarz, *Rocket Propulsion Elements*, 9th ed. (2017), the owner's copy | 86-88, 279-282, 285-287, 313, 318, 332, 337, 376-377, 381-383, 386-389, 423-424; in the text layer also 196, 212-217, 399-402 |
| JPL TR 32-387 | 29, 30, 39, 70, 72 |
| NASA TM-X-61900 | 5, 6, 13 |
| NASA TM-107318 | 4, 5, 13-15, 109, 119-123, 131, 136, 140, 158 |
| NASA TM-100785 | 3, 4 |
| NASA TM X-53053 | 9, 10, 16-19 |
| NASA SP-8052, SP-8087 | 12, 13; 5, 15, 16, 59, 61, 62 |
| NASA SP-8107, SP-8109, SP-8120 | 46, 111; 6-9, 11, 63, 65, 88; 10-12, 15, 17, 18, 67, 68 |
| J. Res. NBS 60(3); MIT 16.512 Lecture 25 | 221; the whole lecture |
| NASA TN D-4332, NASA TM X-52437 (new) | 1-14; 1-3 |

**Corrected in our records**

- `LIQ6`, `pressure_budget.py`: Eqs. 11-6 and 11-7 print the static head with a plus sign. The book's text says that it helps
  the gas. We subtract it, and the record now says that this is our reading. The remark on margins is on p. 424, not p. 423.
- `LIQ7` §5.1: the mapping is confirmed. Sutton Eq. 3-40 (p. 87) is ζ_v = ζ_c\*·ζ_CF, and Eq. 3-41 gives the actual Isp.
- `LIQ8` §3.6, `LIQ9` §10, `LIQ10` §10, `LIQ15` §1, `LIQ16` §§1, 3.2, 12, and the scope §4: the open Sutton citations.
- `LIQ16`, `similarity.py`: SP-8052 p. 13 does not name the unit of the head. The constant 8147 on p. 12 does.
- `LIQ9` §3.1: what Bartz prefers as the reference temperature (p. 72).

**Slips in the sources themselves**

| Place | Slip | What we do |
| --- | --- | --- |
| Sutton Eq. 8-8 | the frustum lacks its 1/3 | restored (LIQ-5) |
| Sutton §8.9 | the orifice areas are √2 too large for Eq. 8-2 | the equation is kept (LIQ-6) |
| Sutton Eqs. 11-6, 11-7 | sign of the static head | see above |
| Sutton Eq. 10-10 | 21.2 belongs to ft³/s; the text says gal/min | SP-8109's gpm |
| Sutton Example 6-2 | 1.334 should be 1.322 | the equation is kept (SYS-4) |
| Sutton Example 10-1 | takes 80 % of 100.6 ft; the available suction head it finds is 56.0 ft | only its arithmetic after that is used in a test |

## 3. A second source for what had one

`tests/engineering/test_second_sources.py`. Before V3 the coolant equation had no independent check (V2 §3).

| Relation | Checked against | Agreement |
| --- | --- | --- |
| specific speed, suction speed, tip speed | Sutton Example 10-1, pp. 386-387: 7174 rpm, 1388, 352 ft/s | within 0.2 %, the book's rounding |
| specific speed × diameter × √ψ | SP-8109 p. 9 Fig. 3: 108.3 for every pump | within 0.05 % |
| dimensionless specific speed | Sutton Eq. 10-9 in feet and seconds | exact |
| turbine work | Sutton Eq. 10-18 | exact |
| Colburn's equation | Sutton Eq. 8-24 | exact but for Pr^(1/15), the difference between the two prints |

## 4. Finding: the coolant side was too good when the wall is hot

This section keeps the finding as it was made. The last paragraph says what was changed.

**What the program did.** `h_c = 0.023 (k_f/D) Pr_f^0.4 (G D/μ_f)^0.8`, with the properties at the film temperature and the
mass flux G. TM-107318 prints exactly this on pp. 14 and 120. The code is a faithful copy.

**What the measurements say.** NASA TN D-4332 (Taylor, 1968) took the hydrogen data of ten investigations in heated tubes:

- It uses film properties with the *film's density*: Re_f = ρ_f V_b D/μ_f (p. 3), not G D/μ_f. For a gas the coefficients
  differ by about (T_f/T_b)^0.8, because G holds the density of the cold gas.
- Even that form failed above a wall-to-bulk temperature ratio of about 3.5 (p. 6).
- Its own equation is `Nu_b = 0.023 Re_b^0.8 Pr_b^0.4 (T_w/T_b)^−(0.57 − 1.59 D/x)` (p. 1). Outside the near-critical region
  87 % of 3674 points lie within 25 % of it (p. 14). The data cover ratios of 1.1 to 27.6, bulk Reynolds numbers of 7500 to
  1.4·10⁷, and up to 17.2 MPa (p. 2). It also met 98 % of the helium and nitrogen points.
- TM X-52437 (Taylor) recommends the same equation for nozzle cooling passages, and compares it with passages heated on one
  side at the NERVA and Phoebus-2 throats.

At a ratio near 1 all three are the same equation, so no earlier test could see the difference.

**How far the program was from it.** Coefficient over TN D-4332's, station by station, far from the inlet (exponent 0.57):

| Case | T_w/T_b, coolant side | At the throat | Along most of the channel | At the inlet |
| --- | --- | --- | --- | --- |
| RL10A-3-3A, heights of the figure | 2.9 to 7.5 | 2.4 | 2.1 to 2.7 | 4.8 |
| RL10A-3-3A, printed volume | 2.1 to 5.4 | 1.9 | 1.7 to 2.0 | 3.5 |
| 100 bar chamber, 4 kg/s hydrogen | 2.8 to 19 | 2.4 | 1.9 to 2.9 | 9.7 |

**What that does to the results.** The same cases marched again outside the repository, with only the coefficient exchanged:

| Case | | Program | Film density, 0.023 | TN D-4332 |
| --- | --- | --- | --- | --- |
| RL10, figure | heat | 8.44 MW | 6.35 | 6.12 |
| | highest gas-side wall | 1188 K | 1620 | 1687 |
| RL10, printed volume | heat | 9.19 MW | 8.16 | 7.92 |
| | highest gas-side wall | 1039 K | 1259 | 1297 |
| 100 bar chamber, inlet 30 K | highest gas-side wall | 991 K | 1809 | beyond the fluid model |
| 100 bar chamber, inlet 60 K | highest gas-side wall | 1006 K | 1593 | 1785 |

The RL10's engine tests give 8.36 MW at this mixture ratio, and NASA's curves a highest wall of about 1040 to 1140 K
(TM-107318 p. 131).

**What this does not settle**

- The RL10 comparison does not choose between the forms. Its passage area is unknown (LIQ-15 §10), the curvature factor is
  left out, and Bartz's side has its own error. NASA's models for that engine used the form that the program has.
- Curvature raises the coefficient at the throat. TM-107318's factor is not in the program. It would take back a part.
- For methane there was no measured comparison here. There is one since 2026-12-31, and it gives methane the same equation:
  [METHANE_COOLANT_SIDE.md](METHANE_COOLANT_SIDE.md).
- Near the inlet x/D is small and the measured coefficient is higher than the table's 0.57 gives.

**Direction.** The error was on the unsafe side: the wall was shown colder than the measurements support. The page's note that
such predictions are good to "10 to 20 %" does not cover it.

**Changed on 2026-12-27 by the owner's order.** Hydrogen has TN D-4332's equation with its entrance term (`LIQ15` §3.3).
Every other coolant keeps the film equation, and a warning names a ratio above 3.5. The RL10 before and after is in `LIQ15`
§10. The 100 bar chamber above now reaches 1648 K with the 30 K inlet and 1489 K with the 60 K inlet. That is less than the
table's last column, which left the entrance term out. A test keeps the distance of the two equations (1.0, 1.6 and 2.4 at
ratios of 1.0, 2.0 and 4.6).

## 5. Printed range against accepted range

| Relation | Range in the source | What the program accepts | |
| --- | --- | --- | --- |
| Colburn, coolant side, not hydrogen or methane | none printed in TM-107318 or Sutton | Re ≥ 4000, any temperature ratio | wider; warns above a ratio of 3.5 |
| TN D-4332, hydrogen | x/D 3.4 to 252 (p. 12); ratio 1.1 to 27.6, Re_b from 7500, to 17.2 MPa and 3110 K (p. 2) | Re ≥ 4000, any ratio, any pressure of the fluid model; below x/D 3.4 the value there | wider; the near-critical region (p. 14) has a warning |
| TN D-4332, methane | CR-171051: ratio 1.2 to 2.5, 196 to 334 bar, bulk 193 to 274 K; CR-168277: from 73 bar | the same as hydrogen | wider; warns below 130 bar with an inlet under 289 K |
| Colebrook-White | turbulent | 4000 to 10⁸ | the project's own limits (`engineering.line`) |
| Bartz | none printed; "about 10 %" from the inlet boundary layer (TR 32-387 p. 30), and measured differences of −45 to +126 % | any station of the wall | shown under the flux, VAL-2 |
| Eq. 4 of TM-100785 | negligible speed at the injector face | contraction ratio from 1 up | equal; a real face speed is left out |
| Sutton L\* | 0.8 to 3.0 m "for several bipropellants" (p. 287) | any, with an advisory outside | wider, and says so |
| Sutton contraction ratio | losses "may become appreciable" under 3 (p. 286) | above 1, with an advisory under 3 | wider, and says so |
| Bell length fraction | none printed; SP-8120 p. 12 names an "80% bell" as its example | any above zero, stated by the designer | |
| Suction specific speed | 40 000 and 12 000 as limits of practice (SP-8109 p. 63) | any; the limit is stated by the designer | wider, and says so |
| Coolant speed | 61 m/s for liquids; Mach 0.3 for gases (SP-8087 p. 62) | any, with a warning | wider, and says so |

**Said here only:** hydrogen above 17.2 MPa, and between Re 4000 and 7500, is outside the data and has no warning.

## 6. Open

- **A second person's review.** Every link says `equation_read`. `mapping_reviewed` needs somebody other than the author.
- The coolant equation for coolants other than hydrogen and methane on a hot wall.
