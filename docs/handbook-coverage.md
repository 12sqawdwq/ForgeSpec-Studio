# Handbook coverage

P17 reducers (fixed fixtures): the case splits at the parallel shaft centres, or at the wheel centre with the worm below. Sixth edition, vol. 4, PDF pp. 127–128 (printed 17-12/13): table 17-1-5 gives casting proportions and clearances; 17-1-6 gives M12 joint flange minima C1 = 22 and C2 = 18 mm. Table 17-1-7 covers foundation bolts and has no M12 row. The box envelopes, spans, shaft lengths and selected face widths are fixture dimensions, not catalogue selections. Table 17-1-12 supplies the M10×1 vent plug (plain thread envelope and axial passage). The oil gauge and drain use the library's JB/T 7941.2 and JB/ZQ 4444 rows with M16×1.5 ports. No oil flow or leak test is implied.

Volume 2, PDF pp. 254–255: the 35 and 40 mm shafts take type B keys 10×8 and 12×8 respectively, with 5 mm shaft depth, 3.3 mm hub depth and a 20 mm standard length (tables for GB/T 1095/1096). Shaft seats and keys use nominal dimensions without edge breaks or tolerance simulation. The wheel shaft on the worm fixture uses two 6208 bearings; its integral worm shaft uses two 6204 bearings. The spur fixture uses two 6207 bearings per shaft. These are nominal journal/outer-ring and cap/seal fits in a single static pose. The existing mesh check permits tooth contact up to 0.1% of the smaller gear volume. There is no cap screw installation, shaft axial retention, thrust capacity, running clearance stack or duty sizing. Issue #118 concerns selecting and sizing drives from duty, not either fixed P17 geometry.

The Ø200 shoe brake uses a separate straight-bore wheel example from table 7-4-37 (Y30, rim width 85 mm, eight Ø30 web holes). Its web is centered at the approximate B/2 datum; the bore is plain. This is not a claim that the vendor supplies this wheel or spring with the brake.

Brakes and clutches (volume 2): the disc mounting models use one marking example per table: QPZ5-3/Ø80 (7-4-60), QPBZ12-3/Ø200 (7-4-61, continued on PDF p815) and QPWZ8-2/Ø90 (7-4-62). The bolt circle is D2, not D1. The flange pilot and hub model the mating interfaces, not housing internals, cooling or friction plates. No other transcribed row is promoted: fused H7 strings are not individual diameters, and QPWZ11 has a suspect printed OD of 40. The YWZ4-200/E23 row (7-4-15) locates the wheel axis and base holes; the Ed23/5 row (7-4-29) gives the pin spacing and diameters. Shoe arc, stock, coil count and thruster position need design inputs; the thruster and arms are schematic, with no operating linkage or release simulation. Table 7-3-10 gives jaw proportions, not a catalogue size: the Ø40 example uses five rectangular sectors per half, 1° angular allowance and 0.5 mm root clearance. The moving hub has a nominal 12 × 8 mm guide key; shaft, key fasteners, hub length selection and load capacity are not verified. Both suite cases are partial.

Hoisting (volume 2): table 9-1-104 gives load by hook number, strength and duty; 9-1-113 gives the same hook's shank dimensions. Only hook 1.6 class M, duties M3–M8, is reviewed. The 2 t row is M5. The model uses a plain M30 envelope and a user-sized circular bow: l4 ends at the inside seat, not the bottom of the forging. No load analysis or certification. For cast sheaves, the common-match band in 9-1-88 and the cast profile in 9-1-89 cover ropes over 11 through 12 mm and 11 diameters from 125 to 400 mm. Side plates and crossbeam are user-sized; groove flanks are straight and there are no bearings or rope. For drums, 9-1-81 gives 36 preferred groove-bottom diameters, not pitches. The standard groove row in 9-1-82 for ropes over 13 through 14 mm gives pitch 16, radius 7.5 and minimum depth 5 mm. The solid drum has plain runouts and omits the crest fillet. For B800, 9-2-10 gives axle diameter 25, flats 18, lengths n=10 and m=4 mm; cells merge at different belt widths. The main G404 row of 9-2-11 confirms Ø108 × 315 mm and 35°. H1 ends at the centre roller axis, H2 at the outside upper corner, from different faces. Frame, base offset and bearing internals are not inferred from other assemblies.

## Motor and isolator mounts

Volume 4, table 18-1-31 (PDF p595), gives nominal B3 foot and shaft interfaces for Y2-132S-4 and Y2-132M-4. Both have H132, A216, C89, K12, and a Ø38 × 80 shaft with a 10 mm keyseat (G33); B is 140 for S and 178 for M. The shoulder is at X0 and the shaft points along +X. Mate a base to `mount` at the foot-pattern centre, locate fasteners on the four `foot_holes` at the top of the feet, and locate the driven part on `shaft_shoulder` or `shaft_end`. Foot thickness must be supplied (12 mm only in the gallery fixture). The housing and joined feet are schematic; the keyseat runs the full projection. P18-motor-frame is partial: no matched base, grip length or four-anchor joint is verified. These rows do not select motor power, speed or duty.

Table 19-5-18 row 3 (PDF p979) gives a JG reinforced rubber isolator with a Ø12.5 H11 plain sleeve. `axis` is the bore axis at the lower envelope datum, not a thread. The model tapers linearly between Ø68 and Ø70 over 53 mm; it omits the flange, bonded inserts and rubber profile. Optional `equal_share_mass_kg` is the total mass equally supported by copies of that part. The check reports static force per mount and rejects loads above the shared JG/JF/JF-A group maximum; loads within the range still need an individual product rating. P19-isolator-mount is partial: 500 kg on four points gives 1,225.83 N each, above 980 N. No paired M12 threads, eight-fastener assembly, dynamic isolation or load certification is implied.
Hand controls and machined features: volume 1 table 1-5-14 supplies A12/14/18 through slots and row-specific pitches. The sharp section uses minimum B, C and H; C is the undercut height measured **up from the slot floor**. Table 1-5-21 supplies all four knurl modules (0.2–0.5); the smooth knob represents finished OD, not cut diamonds. Table 1-5-8 supplies B2/2.5/3.15 centre holes at the reference pilot depth with a flat drill end. Segment lengths and centre size are user inputs; the gallery uses 60/100/80 mm and B2.5. No shoulder relief or fillets; table 1-5-17 cites JB/ZQ 4238, not the requested GB/T 6403. Volume 2 table 10-1-22 specifies the B16 × 160 wheel, 5 mm keyway with 18.3 mm across-bore dimension, and matched M10 × 80 rotating handle; table 10-1-5 gives its 22 mm OD and 16 mm stud. The model simplifies the rim and spoke sections and uses a cylindrical grip with an integral plain journal rather than a retained rotating sleeve. Only the T-slot table brief is fully supported.

Planar mechanisms: table 4-2-23 gives the two parabolic halves of the roller lift; the model offsets the pitch curve along its normal, samples the metal profile every degree and checks the pressure angle every 0.1°. Return angle, roller radius, thickness and allowable pressure angle are design inputs. Table 4-2-70 supplies 11 external Geneva radius ratios checked against table 4-2-69. The single-pin model shows engagement, with rectangular slots and 5% lateral clearance but no dwell lock. Table 4-2-1 gives the four-bar Grashof criterion; the specified input must also close the linkage at both extremes. The displayed linkage has four bored links and plain pins, without retaining grooves or rings. Internal interference checks cover only the displayed pose, not an operating cycle.

Process parts: volume 1 tables 1-2-5/12 provide the selected sand-cast aluminium wall and nonferrous draft ratio. The pressure die-cast brief is partial: the sand-mould minimum does not apply. Tables 1-3-13/14/15 give the free edge ligament, condition-dependent bend radius and distance from bend centre to hole edge (not hole centre). The sheet brief needs grade, temper, grain orientation, hole diameter and location. Tables 1-9-7/9 constrain rib width and height, and raised blind pilot wall, depth and bottom thickness. The ABS brief is partial pending boss, pilot and rib height dimensions; screw selection is not verified. P03-material-assignment is supported as an unmachined rectangular blank: BOM density 7250 kg/m³ is a class value (1-1-4), and 250 MPa is the minimum for a separately cast HT250 bar (3-1-32), not guaranteed casting-body strength.

Steel sections: volume 1 tables 3-1-77/79 (GB/T 706) and 3-1-94 (GB/T 6728). Five reviewed rows: L50x4, L50x5, channels 8/10 and SHS 50x50x3. The channel flange tapers 1:10 about the mean thickness; table 1-4-87 independently gives the channel 10 flange width of 48 mm, not the web-hole location. The drilled beam uses a centered row at the requested diameter and pitch. Rolled radii are omitted. P03-angle-frame and P03-channel-beam are supported; P20-welded-frame is partial until the user supplies top plate and foot dimensions.

Detected numbered tables in the Machinery Design Handbook (6th ed.), provisionally sorted into library layers. The per-table list with page, title, cited standards and layer is `geometry/tools/handbook/inventory.csv`, built by `inventory.py`; layers were proposed by `classify.py` from each table's title, section and first lines and are open for review.

Scope: automatically detected numbered tables and provisional layer assignments. Whole-book coverage is not verified. Vendor/other candidates still require review; figures and prose rules are not systematically captured. See [review inventory](handbook-review/tables.csv), [quality flags](handbook-review/issues.csv), and [unassigned candidates](handbook-review/unassigned.csv).

Two tiers. Raw (tier 1, `raw.py`, no model): the table as printed, cell by cell, under `geometry/forgespec_geo/data/handbook/<layer>/`. Library (tier 2, `specs.py`): named and checked columns under `geometry/forgespec_geo/data/library/`, the only tier the system reads.

Detected tables: 6046; model-labelled standard-based candidates: 2322 (unverified). L1 extraction statuses: 1825 with detected table grids, 267 text-only, 1 extraction errors. These statuses do not establish completeness or numerical correctness.

Cells read `raw files / candidate tables`. Historical page-based library counts were removed because they matched unrelated tables on the same page. Six curated library files exist; this is not an engineering approval count.

| Part | L1 | L2 | L3 | L4 | L5 | vendor | other |
|---|---|---|---|---|---|---|---|
| 第1篇   一般设计资料 | 116 / 116 | 7 / 7 | 162 / 162 | 13 / 13 | 28 / 28 |  | 197 / 197 |
| 第2篇  机械制图、极限与配合、形状和位置公差及表面结构 | 89 / 89 | 6 / 6 | 19 / 19 | 8 / 8 |  |  | 28 / 28 |
| 第3篇  常用机械工程材料 | 316 / 316 | 2 / 2 | 2 / 2 |  |  | 1 / 1 | 56 / 56 |
| 第4篇  机构 | 2 / 2 |  | 2 / 2 | 89 / 90 |  | 3 / 3 | 11 / 11 |
| 第5篇  机械产品结构设计 | 32 / 32 |  | 40 / 40 | 3 / 3 | 1 / 1 |  | 13 / 13 |
| 第6篇  连接与紧固 | 207 / 207 | 17 / 17 | 6 / 6 | 44 / 44 | 4 / 4 | 43 / 43 | 12 / 12 |
| 第7篇  轴及其连接 | 90 / 90 | 28 / 28 | 19 / 19 | 83 / 83 | 2 / 2 | 135 / 135 | 16 / 16 |
| 第8篇  轴承 | 127 / 127 | 17 / 17 | 9 / 9 | 87 / 87 | 11 / 11 | 26 / 27 | 21 / 22 |
| 第9篇  起重运输机械零部件 | 166 / 166 | 10 / 10 | 2 / 2 | 26 / 26 |  | 19 / 19 | 2 / 2 |
| 第10篇  操作件、小五金及管件 | 152 / 152 | 4 / 4 |  |  |  |  | 5 / 5 |
| 第11篇  润滑与密封 | 171 / 171 | 36 / 36 | 13 / 13 | 30 / 30 | 1 / 1 | 68 / 68 | 31 / 31 |
| 第12篇  弹簧 | 43 / 43 |  | 26 / 26 | 112 / 112 | 6 / 6 | 1 / 1 | 2 / 2 |
| 第13篇  螺旋传动、摩擦轮传动 | 11 / 11 | 3 / 3 |  | 21 / 22 |  | 13 / 13 | 6 / 6 |
| 第14篇  带、 链传动 | 54 / 54 | 2 / 2 | 5 / 5 | 40 / 40 | 13 / 13 | 2 / 2 | 2 / 2 |
| 第15篇  齿轮传动 | 155 / 155 | 3 / 3 | 35 / 35 | 253 / 253 | 3 / 3 | 7 / 7 | 44 / 44 |
| 第16篇  多点啮合柔性传动 |  |  |  | 12 / 12 |  | 12 / 12 | 2 / 2 |
| 第17篇  减速器、变速器 | 80 / 81 | 126 / 126 | 6 / 6 | 19 / 19 | 10 / 10 | 58 / 58 | 5 / 5 |
| 第18篇  常用电机 电器用电动（液）推杆与升降机 | 80 / 80 | 13 / 13 | 1 / 1 | 2 / 2 |  | 124 / 124 | 12 / 12 |
| 第19篇  机械振动的控制及利用 | 14 / 14 | 2 / 2 | 2 / 2 | 53 / 53 |  | 12 / 12 | 38 / 38 |
| 第20篇  机架设计 | 1 / 1 | 2 / 2 | 35 / 35 | 39 / 39 |  |  | 10 / 10 |
| 第21篇  液压传动 | 164 / 164 | 25 / 25 | 15 / 15 | 46 / 46 | 21 / 21 | 424 / 424 | 70 / 70 |
| 第22篇  液压控制 | 5 / 5 | 6 / 6 |  | 41 / 41 | 3 / 3 | 161 / 161 | 121 / 121 |
| 第23篇  气压传动 | 17 / 17 | 34 / 34 |  | 27 / 27 | 15 / 15 | 93 / 93 | 135 / 135 |
| **Total** | **2092 / 2093** | **343 / 343** | **399 / 399** | **1048 / 1050** | **118 / 118** | **1202 / 1203** | **839 / 840** |

## Spring data and geometry

Only the Machinery Design Handbook, sixth edition, volume 3 is used. Page numbers here are PDF page indices. Page-image transcriptions live in `geometry/forgespec_geo/data/handbook/ocr/`; runtime uses the curated L1 JSON, not those transcriptions or raw handbook grids.

Helical springs use tables 12-2-9 through 12-2-12 (p523: complete mean-diameter, active-turn and free-height series) and the complete d=1.6 and d=2 blocks of table 12-2-19 (p528: 18 rows). Every transcribed row was checked against the page image. Row 2x14 retains the printed single-turn deflection 1.923 and is unverified because it disagrees with load/rate; this is not a confirmed misprint. No GB/T 2089 attribution is added to tables that do not print it. The implementation is handbook-based geometry, not a complete GB/T 2089 catalogue or GB/T 1239 manufacturing certification.

`helical_spring` table mode requires an exact verified d/D pair and the applicable active-turn/free-height series. User dimensions retain user provenance; separate table values carry standard provenance. Custom mode retains user dimensions and supplies no table load rating. Missing compression free height or active turns are required gaps. `working_length_mm` checks compression installation without changing the unloaded geometry. `axis` mates coaxially to a guide shaft; ground `bottom`/`top` seats, extension `hook_a`/`hook_b` and torsion `leg_a`/`leg_b` provide attachment frames. Guide checks compare the actual mating shaft with the published mandrel limit for compression/extension table parts, otherwise with unloaded clearance.

Geometric simplifications: circular wire, ideal support-turn pitch transitions, planar open round hooks, a 0.01d extension coil gap to avoid tangent self-contact, and straight torsion legs tangent to the helix including its axial slope. Compression uses one closed ground support turn per end and Hb=(n+1.5)d (table 12-2-14, p524). Extension theoretical free length follows LII H0=(n+1)d+2D (table 12-2-25, p544); the model's hook and clearance envelope is approximate. Torsion uses the handbook's 0.5 mm gap (table 12-2-29, p550). Engineering limits: spring index 4..22 follows the tabulated manufacturing-tolerance range; supported active turns are limited to 2..110. Hook-pin clearance is conservative for the simplified opening. Stress, fatigue, buckling, initial tension, loaded shape and torsional bore contraction are not certified.

Ground-end compression and aligned-hook extension geometry currently require whole active turns, including in custom mode. Fractional turns remain in the source series but raise a modelling conflict; torsion supports fractional turns. This is a geometric limitation, not a handbook restriction.

P12-compression-spring remains partial because free height is missing and there is no complete standard-product certification. P12-extension-torsion remains partial because turns are missing and 1.5/12 is outside the curated calculation subset; it can be built only as an explicitly custom spring, never silently replaced with 1.6/12.

## Disc stacks and leaf packs

Disc springs use table 12-6-2 (p583, cited as GB/T 1972—2005 on p582): all 22 series A category 1 and 2 rows (D8..112), transcribed from the page image and checked by H0 = t + h0 and f ≈ 0.75h0. Category 3 (bearing flats, reduced thickness t′) and series B/C are not included; requesting them raises a conflict instead of a nearby substitute. Guide clearances come from table 12-6-8 (p590, eight ranges). The handbook column says only "clearance"; the model treats it as a diametral difference, which is an engineering assumption. Stack formulas follow table 12-6-6 (p587): nested groups multiply load, opposing groups multiply deflection, and free height is i(H0 + (n−1)t).

`disc_spring` keeps the stated `outer_diameter_mm`, `inner_diameter_mm` and `thickness_mm` as user values and raises a conflict when they differ from the designation; table dimensions, reference load and deflection, and guide clearance are reported separately with standard provenance. `axis` mates a guide shaft and the check compares that shaft with bore minus clearance; `bottom`/`top` are seats. `working_height_mm` checks installation between solid and free height without deforming the geometry. Geometric simplifications: sharp-edged conical sections, no edge rounding, discs touching but kept as separate solids. Reference loads are not fatigue or friction-corrected ratings.

Leaf springs use table 12-11-1 (p617), the complete width/thickness section series for all eight widths. The handbook gives no complete leaf-pack geometry for an arbitrary vehicle, so `leaf_spring` requires explicit chord, camber, eye bore, leaf count, chord reduction per leaf and centre-bolt diameter. Table mode checks only the section; `dimension_mode: custom` accepts other sections without standard provenance. The b/h check uses the handbook's 6 < b/h < 12 recommendation (p622). Geometric simplifications: concentric circular leaves, closed circular upper eyes fused to the main leaf, rectangular unrolled ends, and an unthreaded centre bolt with a round head; the 1 mm bolt-hole clearance is an engineering assumption. Prestress, graduated stiffness, interleaf friction, fatigue and vehicle loads are not modelled.

P12-disc-spring-stack is supported: A50 matches the request exactly and six opposing discs build at 24.6 mm free height; the unstated guide diameter is taken as 25.4 − 0.4 = 25 mm under the diametral-clearance assumption. P12-leaf-spring remains partial because camber, eye bore, chord reduction and bolt diameter are not given, and "main leaf length" is read as the eye-to-eye chord.

## Trapezoidal screws and nuts

Thread dimensions come from table 6-1-8 (vol. 2 pp. 46–47, cited as GB/T 5796.3—2005): all 155 diameter/pitch rows from Tr8×1.5 to Tr300×44 with the first/second diameter series. Each row is checked against the maximum material profile of table 6-1-7 (GB/T 5796.1—2005, 22 pitches): d2 = d − 0.5P, D4 = d + 2ac, d3 = d − 2h3, D1 = d − P. Four printed rows fail and stay unverified, unused and uncorrected: Tr36×3/6/10 print D4 26.5/27/27 and Tr140×6 prints d3 153. Lengths of engagement come from table 6-1-11 (p50, 45 rows); the 90–180 mm, P = 18 row prints L > 800 while N ≤ 300 and is unverified. Transcriptions are in `data/handbook/ocr/v2-p46.json`, `v2-p47.json` and `v2-p50.json`.

`trapezoidal_screw` takes the thread, the overall length and optional plain journals at both ends (below d3, so they can be turned from the bar); `nominal_diameter_mm` or `pitch_mm` that differ from the designation raise a conflict. `trapezoidal_nut` takes the thread, its length and outside diameter; no handbook table sizes a nut body, so these are user dimensions with length options from ψ = H/d2 (table 13-1-4, solid nut 1.2–2.5). Checks: thread_from_standard on both parts, the nut's engagement group (6-1-11), thread turns n = H/P ≤ 10–12 and ψ (a warning only, design guidance); per screw–nut mate the thread match, nut on the threaded length, helix phase and stroke against the nut travel; per journal mated to a GB/T 7810 bearing unit the journal against the insert bore (`coaxial`).

Geometric simplifications: single-start right-hand threads at the maximum material profile with flat crests and roots (no R1/R2, no tolerance zones), thread runout faded at the screw ends, a plain sleeve nut without flange or lubrication groove, plain journals without shoulders, keyways or lock-nut threads. Screw and nut flanks touch at the pitch diameter (about 0.7 mm³ of common volume in a Tr24×5 pair) and OCC booleans on helical faces are unreliable, so the pair is checked by thread phase instead of the interference check. Workaround: the nut sleeve's bore overlaps the thread root by 0.05 mm (still clear of the screw crest, since ac ≥ 0.15 mm) so OCC fuses sleeve and helix into one solid for every table size; a 1 µm overlap failed for about 70 sizes. The nut's teeth are turned half a turn so a nut a whole number of pitches from the thread start engages; other positions need the mate angle the `thread_phase` check reports.

P13-trapezoidal-screw is partial: the thread, nut and bearing units build and check, but the prompt gives no nut length, nut outside diameter or journal diameter (a Tr24×5 journal must be below d3 18.5, e.g. 17 mm in UCP 203). A-bench-vise stays partial: the Tr20×4 screw and nut are supported, the vise bodies and jaws are not.

## Ball screws and bearing ends

Volume 3 page images 745, 746, 757–758 and 761 supply GB/T 17587.2 diameter/lead combinations (126), JB/T 9893 internal-circulation nut mounting dimensions (45), JB/T 3162 fixed shaft ends (21) and articulated support ends (11). Transcriptions keep merged cells explicit. Parenthesized double-nut preload alternatives are excluded. The printed 25-QFC fixed-end L1=80 disagrees with the other combinations' drive length and remains unverified, without correction or a claim of misprint.

`ball_screw` selects an exact combination and DF shaft ends, requires `thread_length_mm`, and reports both journals and the recommended support bearing. The support end includes the minimum axial margin n beyond the retaining-ring groove. `ball_nut` uses table flange, pilot and six counterbored holes; its overall length is a required user input. `fixed_end` points toward the drive journal and receives a face-to-face `bearing_pair`; `support_end` receives the table's deep-groove bearing. Checks compare bore, pair arrangement and width, support bearing, screw/nut diameter and lead, actual nut placement and available travel.

Simplifications: one semicircular helical groove of radius 0.3 lead (engineering assumption), plain lock-nut thread, no keyway or retaining-ring groove, nut bore d0+1 mm without balls or return channels. Workaround: internal 1 µm journal overlaps avoid coincident-face union failures without extending the envelope. GB/T 292 bearings stand in geometrically for the recommended JB/T 8564 60° thrust bearings; this does not certify loads or preload. Support housings are not modelled because the shaft-end tables do not supply their dimensions. TFT/QFC shaft-end data remain available but are not generated.

P13-ballscrew-module is partial: exact 1605 geometry and both bearing ends work, but the brief lacks nut length, grooved length, guide dimensions and motor/coupling interfaces. A successful demonstration with explicitly supplied lengths does not complete that brief.

## Linear guides and carriages

Table 8-3-11 (volume 2, PDF p1347, JB/T 7175.3—1996) supplies all seven sizes 20–65. C and L are carriage hole spans, not body dimensions; W runs from the carriage side to the near rail side. The symmetric envelope is B+2W. Size codes and rail widths are retained exactly as printed (size 25 has B=23); a code is not silently used as a width. Page-image transcription is `ocr/v2-p1347.json`.

`linear_rail` uses B, F and d for its width, pitch and holes. `linear_carriage` uses H, C, L and M for assembled height and four tapped mounting holes. Rail height, carriage overall length and bottom clearance are mandatory user inputs because the table does not give them. `slide` runs along Y and accepts a prismatic mate; `mount` is the carriage top. `transverse` allows explicit rail spacing. Checks use actual placements for parallel/coplanar rails, matching designation/height and carriage travel inside both rail ends; normal assembly interference detects colliding carriages.

Simplifications: rectangular rail, U-section carriage, 0.1 mm channel side/top clearance, no raceways, balls, returns, seals or load ratings. The rail pattern is centred at standard pitch with at least one hole diameter of end margin (engineering assumption); holes are plain because counterbore dimensions are absent. Rail screw size is the largest standard clearance fit; the carriage uses the table's threaded variant, while its alternate clearance-hole data remain available.

P08-linear-guide is partial: the exact size 20 and 600 mm rails work with four carriages, but rail height, carriage length/clearance, their positions, rail spacing and plate thickness are missing. P13-ballscrew-module remains partial for the same missing guide geometry and its other unresolved inputs.

## Hydraulic cylinders

Volume 5 page 30 supplies GB/T 2348 bores (table 21-1-3, bracketed values non-preferred) and rods (21-1-4) and the three GB/T 2349 stroke priority tables (21-1-5..7). Page 331 supplies all 14 GB/T 2878.1 metric O-ring ports (table 21-6-24). Pages 392 and 395 supply the light tie-rod series of section 7.5 (tables 21-6-94 SD basic and 21-6-98 CA/CB), which the handbook prints without a standard number. Transcriptions are `ocr/v5-p30.json`, `v5-p331.json`, `v5-p392.json` and `v5-p395.json`.

The extractor cross-checks every column both cylinder tables print and the chains FP+PJ+PL=HL, W+HL=ZJ and ZJ+FL=XD. Bore 63 prints tie-rod thread M20×1.25 between M10×1.25 (50) and M16×1.5 (80); the row is kept as printed and marked unverified, so it is never used, without claiming a misprint.

`hydraulic_cylinder` takes bore, the bore's B or C rod, a GB/T 2349 stroke, mounting SD or CA and the user dimensions tube wall, head and cap-end thickness (the tables omit them). The piston width is HL − head − cap end, so the piston reaches the head exactly at the stroke. Rod thread KK/A, tie rods DD/TG/BB, cap square E, ports EE (02 column, metric), and the CA eye CD/EW/FL/MR come from the tables; strokes, rods and bores outside them raise conflicts with options. Piston and rod O-ring grooves reuse the GB/T 3452.3 glands; O-rings mated coaxial to `piston_groove`/`rod_groove` are judged by the seal check. Part checks: `seal_groove_from_standard`, `stroke_reachable`, `ports_open`, `tie_rods_clear` and internal `no_interference`.

Simplifications: plain thread bores without thread form, tie rods flush at the head without nuts, tube butting on the caps without spigots, no cushions, throttle valves, guide rings or wipers. Engineering assumptions: 0.1 mm radial running clearance, tie-rod holes DD+1, port feed drillings midway between rod bore and cylinder bore and narrowed below d3 where the annulus requires (note 2 of table 21-6-24 allows a different connecting drilling). Clevis CB and the separate rod-end pieces (table 21-6-102) are not generated.

P21-hydraulic-cylinder is partial: bore 63 is unverified and rod 36 is not a B/C rod of that bore, so the brief raises conflicts; wall and cap thicknesses are missing; guide rings are not modelled.

## Valve manifolds

Volume 5 page 572 (section 21-7 4.3) prints the stack valve mounting surfaces to GB/T 8099 and ISO 4401 as dimensioned figures rather than a table; table 21-7-149 itself only lists vendor outline sizes. Figures (b) φ6 (ISO size 03), (g) φ10 type I (05) and (c) φ10 type II with T_B (05-II) are transcribed in `ocr/v5-p572.json`. The extractor checks every port lies inside the bolt rectangle and clears the other ports, and that the bolt spans and the A/B row agree with the independently printed DCG mounting faces ISO 4401-AB-03 and AC-05 on page 486 (`ocr/v5-p486.json`). The φ5, φ16, φ20 and φ32 figures are not transcribed.

`valve_manifold` centres the face on the top of a block of user length, width and height. Each port is drilled down to the channel level and met by a straight channel from one side face; the routing per size is fixed in `manifolds.ROUTES` so channels never cross. `channels_min_wall` measures the wall between every pair of drillings and to every face they do not open on; values below the limit raise a conflict naming the dimension to change. Bolt holes are tapped `bolt_holes` for fastener mates.

Engineering assumptions: channel level at half the height unless given, bolt thread depth 2d (not printed), minimum wall 2 mm unless given. Simplifications: plain thread bores, no port O-ring counterbores (not printed), no valve body.

P21-manifold is supported (ISO size 03 on 120×100×80; the handbook's stack-valve "规格 03" of table 21-7-145 means ISO 4401-05, also buildable). P22-servo-valve-base is partial: the handbook gives only vendor servo-valve outlines, and the ISO 4401-03 block provides P/T/A/B and 4×M5 but no seal grooves.

### P21 mounting and external port acceptance

The #146 fixture adds a dimensioned mating diagram, not a second valve solid. F1 is at (−20.25, 15.5, 80) mm on the block; the drawing axes are +X, −Y, −Z. The four M5 pilot holes and four Ø6 port rims must match within 0.001 mm (nominal CAD comparison, not a machining tolerance). The valve datum and block face must coincide with opposing normals. The independent functional assignment is P → supply, T → reservoir, A → cylinder cap, B → cylinder rod. Neither the side chosen for a drilling nor the hose assignment comes from ISO 4401.

From the repository root, export one manifest and three evidence packets, then run the shared #144 gate:

```sh
out=$(mktemp -d)
PYTHONPATH=geometry geometry/.venv/bin/python geometry/tools/p21_acceptance.py "$out"
node harness/eval/acceptance.mjs "$out/case.json" "$out/positive.json"
node harness/eval/acceptance.mjs "$out/case.json" "$out/crossed.json"
node harness/eval/acceptance.mjs "$out/case.json" "$out/missing.json"
```

All three controls measure the same final solid. Subtracting it from the stock exposes connected cavities: each working cavity must contain exactly one face port, one side exit and no bolt bore. The shortest distance between separate cavities is 7.559 mm. The positive case proves ten relationships. Swapping only the external −Y/+Y hookup contradicts P and T (10/10 tested); withholding the labels on the dimensioned mating drawing leaves all four destinations unverified (6/10 tested). Both controls exit 1. An unscaled drawing needs a dimension or calibration; an unknown seal-facing side needs an oriented datum or section. Neither can establish the functional map.

The measured web and sealing plane are geometry, not pressure or leak tests. Seal selection, installation, cleaning, pressure testing and leak testing require separate process evidence. No valve body, screw preload, seal groove or complete hydraulic circuit is verified here (#23, #106, #109, #122, #143).

## Hydraulic tanks

Volume 5 page 31 supplies the JB/T 7938 nominal capacities (table 21-1-9) and the GB/T 2351 tube series (table 21-1-10). Page 776 supplies the EF breathers (table 21-8-189) and page 753 the threaded TF suction filters (table 21-8-157); both are vendor series printed without a standard number. Transcriptions: `ocr/v5-p31.json`, `v5-p776.json`, `v5-p753.json`. The extractor checks the breather basket < screw circle < flange with room for the screw, and the filter's diagonal flange bolts clear its body. EF a/b/c are read from the figure as basket, screw circle and flange diameters.

`hydraulic_tank` is an open box on legs with a cover, a baffle across the width separating the suction side (TF filter through the end wall, as the series mounts) from the return side (return pipe and breather on the cover), and a level gauge on the side wall centred on the oil level. Rules from page 778 become checks: suction 2D above the bottom and 3D from walls and baffle (D read as the pipe the filter outlet thread carries), return end 3D above the bottom and under the oil, breather and gauge present, bottom 150 mm above the floor (GB/T 3766). `volume_target` computes the oil below the level, less baffle and submerged parts, against the nominal capacity; the default level, 0.8 of the inner height, is the proportion page 779 assumes.

User dimensions: outer size, wall, baffle height, return pipe OD and gauge centre distance; the handbook has no level gauge table. Engineering assumptions: 40 mm legs, 0.5 mm radial hole clearance, filter flange 8 mm and breather flange 5 mm (not printed), breather cap as a cylinder of the flange diameter, return pipe bore 0.8 OD projecting 3 OD, gauge body 30×20 mm with 15 mm bosses. Simplified: no flange bolts, drain plug, cleaning cover, heater or oil pan.

P21-tank is partial: the brief fixes only 100 L; dimensions and accessory sizes are user inputs, and the gauge is not a handbook part.

## Pneumatic cylinders and vacuum grippers

Volume 5 pages 1496–1497 supply table 23-4-96, the ISO 15552 basic dimensions for bores 32–320 (single and double rod) and the MF1/MF2 flange; pages 1498–1499 supply table 23-4-97, profile cylinders for bores 32–125 with rod MM and G ports, and the concrete flange sizes of table 23-4-98. GB/T 7307 G threads come from volume 2 page 59 (table 6-1-28) and the standard round vacuum cups from the table after example 1 on volume 5 page 1648. Transcriptions: `ocr/v5-p1496.json` to `v5-p1499.json`, `v2-p59.json`, `v5-p1648.json`.

The extractor compares the single- and double-rod rows of table 23-4-96. Where they disagree, it keeps the single-rod value only when every independent table that prints the same quantity agrees with it: TG 32.5 at bore 32 (flange table and table 23-4-97) and SW 22 at bore 100 (C1 of table 23-4-97). Bore 160 prints B 55 single-rod but 65 in the double-rod rows and as the flange centre hole D, so that row stays unverified. Table 23-4-97 also prints MM 10 for bore 50 in its double-rod rows; that is smaller than the M16×1.5 rod thread of the same row, so the single-rod MM 20 is used and the note records it. The extractor also checks ZM = 2WH + l8, W = WH − MF, ZF = WH + l8 + MF, that table 23-4-97 keeps the ISO columns of table 23-4-96, and that the table 23-4-98 flange stays within the ISO maxima. G threads satisfy P = 25.4/n and the d2/d1 formulas.

`pneumatic_cylinder` takes the bore, an optional rod that must equal the table rod, a GB/T 2349 stroke and mounting MF1, MF2 or none. Only bores 32–125 build, because only table 23-4-97 prints a rod. Checks: `mount_from_standard` (built W or ZF + stroke against the table, flange within E/UF, D = B), `stroke_reachable`, `ports_open`, optional `seal_groove_from_standard` with pneumatic GB/T 3452.3 grooves, and internal `no_interference`. The flange's four FB holes are the `frame_holes` hole set; the bolt is the largest whose ISO 273 medium hole fits FB.

`vacuum_gripper` puts cups on a columns × rows grid on a plate. Each holder's stud passes through an ISO 273 hole and is clamped by a GB/T 97.1 washer and a GB/T 6170 nut. The cup cavity has the printed effective diameter, and its depth is chosen to hold the printed volume (interpretation). Checks: `fastener_count`, `cups_clear`, and `holding_force` using the three cases of table 23-7-9 against the printed breakaway force.

User dimensions or labelled assumptions: cap thicknesses default to max(BG, PL + d/2) + 2 mm, with 0.1 mm running clearance and feed drillings as in `hydraulics.py`. Cup height, holder diameter and length, plate size and thickness are user inputs; the handbook prints no cup outline. Simplified: square-tube barrel without internal tie rods, cushions, sensor slots or wrench flats; plain thread bores; solid frustum cups; no flange screws.

P23-iso-cylinder is supported. P23-vacuum-gripper is partial: plate thickness, holder and cup heights are not in the brief or the handbook.

## Pipe flanges and fittings

Volume 2 page 1656 supplies the GB/T 9116 slip-on flanges with hub for PN10 and PN16 (tables 10-2-64/65), page 1640 the raised face d and f1 (table 10-2-40), and page 1642 the GB/T 9113 integral flange tables 10-2-43/44. Those integral tables are used only to cross-check the connection dimensions: the extractor requires D, K, L, n and bolt to agree in every row. It also checks B > A, N > B, K − L > N and B < d < K − L. Volume 5 pages 640–641 supply GB/T 3737 straight couplings and GB/T 3740 elbows (tables 21-8-28/29); thread, bore d1 and nut S must agree between the two tables. Transcriptions: `ocr/v2-p1640.json`, `v2-p1642.json`, `v2-p1656.json`, `v5-p640.json`, `v5-p641.json`. f1 is printed in merged blocks (2 for DN10–32, 3 for DN40–250, 4 for DN300–500, 5 for DN600) and is transcribed as printed. PN25 DN600 prints d 720, below PN16's 725; it is kept as printed and not used.

`pipe_flange_joint` mirrors two SO flanges about a gasket. Figure 10-2-20 measures C and H from the raised sealing face, so both include f1. Bolt holes straddle the centre lines, and `bolt_holes` passes through both flanges. The bolt clamp length is 2C + T (39 mm for DN50 PN16 with a 3 mm gasket). Checks: `dims_from_standard`, `bolt_holes_aligned` (both flanges' holes coincide and clear the hub and raised face), `gasket_seated`, and optional `pipe_fits_bore`. The gasket thickness T = 3 mm is the value the handbook's bolt length formula uses (p1690). Assumptions: the flat gasket covers the raised face down to the bore, and a pipe ends inside the plate. Simplified: straight hub without the fillet, no welds.

The type, tolerance and mass tables mention GB/T 9119 plate slip-on flanges but do not specify their nominal plate dimensions. `flange_type: PL` raises a conflict that offers SO rather than borrowing SO thicknesses.

`compression_fitting` builds a straight coupling (body hexagon S1, threads, two nuts S out to L6c) or an elbow (square S2 body, threads l5 back from L7, nuts out to L7c), with tube sockets and optional tube stubs. Checks: `dims_from_standard`, `tube_seated`, `nut_on_thread`. Interpretations: a3 is the unthreaded body centre; the elbow thread is the minimum l5. Assumptions: nuts start 0.5 mm clear of the shoulder. Simplified: plain threads, no cutting ring or 24° cone.

P10-pipe-flange is partial because the brief asks for plate slip-on flanges, which have no dimension table; the SO joint with 4 × M16 builds and passes. P10-pipe-fitting is supported for OD 12 once a series is chosen (L recommended).
