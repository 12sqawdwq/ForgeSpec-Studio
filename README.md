# ForgeSpec Studio

**Describe a part or an assembly in plain language. Get a 3D model, a 2D drawing and a BOM in which every dimension says where it came from.**

![ForgeSpec Studio start screen with the design brief, image attachment control, Decompose button and example library shortcut](docs/images/workbench-start.webp)

[Start locally with Docker Compose](#quick-start) · [Watch the 3-minute modelling demo](docs/media/forgespec-showcase.mp4)

## Windows desktop preview

Build the unsigned x64 installer from the repository root with Docker in Linux container mode:

```sh
docker build --target windows-installer --output type=local,dest=outputs/desktop .
```

Alternatively, on Windows run `./desktop/build-windows.ps1` with Node, pnpm, the Rust `x86_64-pc-windows-gnu` toolchain, MinGW-w64 and NSIS (`makensis`) on PATH.

Double-click `outputs/desktop/ForgeSpec-Studio-x64-Setup.exe`, then open **ForgeSpec Studio** from the Start menu. The installer is per-user; remove it from Windows Installed apps. The desktop window requires the Microsoft Edge WebView2 Runtime. It loads the packaged workbench without a browser or development server. This preview does not include the harness or geometry runtime: session creation, builds, downloads and CAD handoff are not available.

## Your first session

New sessions on a fresh browser profile use the Night theme. Select **Appearance → Industrial** or **Dark Industrial** for a three-pane workspace with task progress, agent activity and engineering results. The workbench remembers your choice.

In Industrial, expand execution records in the conversation to compare runs. **Review all checks** opens the latest assembly results for the current revision.

1. In **Design brief**, enter `M10x50 六角头螺栓 8.8 级` for a standard bolt that needs no model key. For a different starting point, choose **Browse the library**, filter by part family and click a card. The card fills the brief so you can edit it before choosing **Decompose**. Use **Add images** to include a drawing or photo when vision is configured.
2. In the workbench, select a part in the assembly tree on the left. **Parameters & sources** on the right shows which dimensions come from a standard and which still need input. If the session pauses, answer the **Open questions**. In Industrial, use the center conversation to send follow-up instructions. Press Shift+Enter for a new line and Enter to send.
3. After the build, switch between **3D model** and **2D drawing**. Review **Checks** before downloading the STEP, drawing or report. **Open in SOLIDWORKS** downloads the displayed revision’s STEP for you to open in the desktop app. To return to this design later, open **Recent sessions** from the start screen.

## What it does

`lookup_standard` retrieves catalog evidence before design selection. For example, designation `6307` returns the checked GB/T 276 bearing row (35 mm bore, 80 mm outside diameter, 21 mm width) and its ISO 15 generator path. A handbook reference alone does not imply build support.

Catalog substitutions require an explicit answer. For example, asking for M14 mounting bolts on UCP208 stops at the Ø13 mm mounting hole; the geometry rule gives M12. Accepting the alternative records both thread sizes and the source without changing the original brief or approving a build.

The [session API](contract/api.ts) records design edits and their derived dimensions together. Compare two revisions or undo the latest edit without losing the earlier build's artifacts.

If another harness edits the same session, a stale edit returns `409`. Fetch the current session and retry against its new revision without restarting the harness.

Export a session as a [`.forgespec` project folder](harness/README.md#offline-project-folders) to reopen its design, catalog decisions, anchored comments and build files offline. Agent messages are off by default.

Anchor comments to a part, instance, parameter, interface or 3D point. Each thread keeps its original revision. The model sees open threads during revision and can reply; only a person can resolve them.

Send a change request to revise a finished design. Lock a dimension or protect the design so model edits need explicit acceptance. For [human build review](harness/README.md#human-build-review), create the session with `requiresApproval: true`. A signature covers one revision and one build job; a replacement needs a new review.

For a four-ear wheel hub, the geometry service can build an exterior reference envelope for comparison with photographs. It does not model the bearing internals or establish a fit.

A visible round top cover and four wheel studs can be modeled separately from the metal hub body without guessing connector contacts or thread specifications.

Answers about image features carry across planning rounds. If the planner cannot apply an answer, the unresolved feature still blocks the build rather than prompting for the same decision again.

- **Reads reference images before designing.** Drop or paste up to eight PNG, JPEG or WebP images (16 MiB each) with the brief or in a later turn. With `DASHSCOPE_API_KEY` configured, Qwen reads each view separately. Large originals are kept for measurement; only the vision copy is resized. If any observation fails, the images remain available but design cannot continue with unread evidence.
- **Reads engineering drawings into a confirmed dimension table.** Each value keeps its drawing, view, tolerance and position on the sheet. Cross-drawing conflicts, missing sheets and parts without a drawing become questions or gaps, and generators accept the table only after a person confirms it. See [drawing-reading mode](harness/README.md#read-engineering-drawings).
- **Plans from multiple views.** With a vision model configured, upload views of the same object and specify whether you need the body alone or the assembly. Parts and parameters cite original-image regions. Without a scale, sizes may be illustrative; unidentified shapes and interfaces remain gaps rather than modeled parts.
- **Splits the brief into parts.** Standard parts (ISO screws, nuts, washers, pins, keys, circlips, rolling bearings, O-rings) take their dimensions from standard tables only. Custom parts come from parametric families: flange and pin and bush couplings sized from GB/T tables, O-ring pistons and rod glands, V-belt pulleys and belts, chain sprockets and roller chains, synchronous belt pulleys and belts, plates, blocks, flanges, shafts, spacers, brackets, casings, bladed disks, engine blocks, crankshafts, pistons, connecting rods, camshafts, wheels, motors, gimbals and five-bar legs.
- **Asks before it guesses.** Missing dimensions and conflicting fits share one clarification queue, with up to three questions per round. When a question has image evidence, it shows the relevant crops next to the choices. Enter a value, accept a recommendation, or add a clearer view. Required gaps block the build. If a required parameter remains unresolved after two answers and a repair attempt, the harness reports the conflict instead of asking a third time.
- **Checks its own work.** Valid solids, size against parameters, interference between parts, screw against hole and counterbore, screw length against clamp thickness, fastener counts, BOM.
- **Checks against input images.** The harness compares each reference with a model render from the corresponding view. A clear mismatch enters the same repair loop as a failed geometry check; an uncertain camera is reported as insufficient evidence.
- **Exports** STEP, GLB, STL, a 2D drawing sheet (SVG: three views, isometric view, overall dimensions, parts list, title block) and a JSON report with the source of every value: user, standard, measured, derived, default or missing. Image measurements retain the scale reference and uncertainty in mm; estimates from unscaled photos are defaults.

> Generated dimensions, materials, tolerances, fits and loads still need review by an engineer.

## Start from an image

Attach a drawing, sketch or photo in the workbench. The brief can be empty. Set `DASHSCOPE_API_KEY` to enable the default image reader or select a [hosted or local vision model](harness/README.md#model-roles).

A number read from an instrument in a photo is not a user-supplied dimension. Confirm the specific parameter before using that reading as a design input.

A plain plate or box does not need holes or fasteners to be modeled. Request its envelope and identify the target when a ruler or another object is also in the photo.

Photo dimensions are checked separately. For example, a supported width can be measured while an unsupported length stays empty for clarification.

If a ruler has no readable unit, the workbench can ask whether its numbered labels are in mm or cm. This confirms only the unit. To measure a photographed feature, the workbench checks its two edges in the original pixels along the cited axis. Ambiguous edges produce no sample. A verified ruler gives the scale; the sample records whether vision saw the feature and ruler on the same flat support in a top-down view or the user confirmed that assumption. Neither is a calibrated inspection.

[Watch the flange build](docs/media/image-flange-demo.mp4): the input drawing specifies a 120 mm flange with six Ø11 holes on a 90 mm bolt circle. The user accepts M10 for those holes, builds the flange, inspects the checks and opens its generated drawing. The [eval input](harness/eval/images/flange-drawing.png) is an earlier crop of the same drawing.

Compare a [screw beside a ruler](harness/eval/images/ruler.png) with [the same screw without it](harness/eval/images/unscaled.png). A photographed ruler gives a candidate scale only when its annotated endpoint values and unit match the same graduation row. This checks placement, not the reading of the text or the plane of the part; the size still needs confirmation. A valid STEP file and passing interference check do not establish resemblance to the photographed part. See the [image evaluation cases and limits](harness/eval/images/README.md).

The [live photo probes](harness/eval/images/README.md#live-photo-probe-on-main-b873f3e-and-the-ruler-observation-branch) show where this stops: reading numbers from a caliper display or ruler face does not establish which ticks and object edges span a dimension.

A horizontal two-row checker scale can also supply a projected size when its terminal metric total is visible. Two [original SD-card photographs](harness/eval/images/README.md#offline-replay) gave widths of 23.67 mm and 25.58 mm against a nominal 24 mm. Neither result bypassed confirmation.

## Screenshots

### Fixed-input P17 reducers

![Split-case spur and worm reducer fixtures in the workbench](docs/images/gallery/p17-reducers.png)

The [spur fixture](geometry/tests/fixtures/p17_spur.json) uses 20/80 teeth at module 2.5, 125 mm centres and four 6207 bearings. The [worm fixture](geometry/tests/fixtures/p17_worm.json) places a single-start worm 100 mm below the 40-tooth wheel, with a keyed Ø40 output shaft. Both check the assembled pose with the housing closed. They do not model end-cap screws or axial retention and do not select a drive from power, speed or torque.

![Open P17 cases: the spur gear pair on parallel shafts and the worm wheel above its input shaft](docs/images/gallery/p17-open.png)

The workbench builds these views from the same fixtures with the lid, vent and six case bolts removed. On the left both spur gears are visible; on the right the wheel hides the worm below it. These views show the layout, not backlash or axial retention.

The separate [cold spur acceptance controls](docs/p17-cold-review.md) measure exported STEP geometry against a reviewer manifest, including an intentionally trapped bearing and disengaged teeth. All controls retain partial engineering status.

### Brakes and clutches

![Closed drum brake, engaged jaw clutch and disc brake mounting geometry in the workbench](docs/images/gallery/brakes.png)

`shoe_brake` shows a Ø200 YWZ4 wheel, shoes, arms, spring and simplified Ed23/5 thruster in the closed pose. `jaw_clutch` engages two five-tooth halves on a Ø40 bore, with a guide key in the sliding hub. `disc_brake` models the mounting flange and shaft hub of three handbook examples, not the friction pack. These models check static fit, not braking torque or engagement under load.

### Belt conveyor drive on a welded skid

![Assembled conveyor drive and the same drive with the upper gearbox removed](docs/images/gallery/conveyor-drive.png)

The [fixed drive fixture](geometry/tests/fixtures/conveyor_drive.json) connects a motor through a keyed flexible pin coupling, two spur stages and a straight-tooth gear coupling to the brief's Ø500 mm drum. The drum face is 360 mm wide. The open view removes only the upper gearbox and its four screws. The motor mount uses the Y2-132S-4 B3 dimensions; the LT6-38 coupling uses GB/T 4323 envelope dimensions with illustrative pins and bushes. The drum, straight-tooth sleeve, split plain bearings and welded skid are custom designs.

**Example duty:** assume 750 N effective belt pull while running, 1,125 N at start, at most two starts per hour and 30 minutes running per hour. At 1,450 rpm, 20:80 and 20:100 teeth give 72.5 rpm at the drum, or 1.90 m/s without belt slip. The corresponding drum torques are 187.5 and 281.25 N·m. At an assumed 90% combined efficiency the running load needs 1.58 kW at the motor shaft. A nominal 5.5 kW input is a design assumption, not a verified motor rating or starting curve.

The [STEP test](geometry/tests/test_conveyor_drive.py) checks the three shaft axes, all twelve mounting screws, body interference and tooth engagement at a second pose. The spur generator can fall back to a smaller root fillet when the nominal fillet fails. This fixture does not select equipment from duty, rate the teeth or bearings, size welds, detail coupling retention or lubrication, or include guards. It models the drive unit rather than the belt loop.

### Hoisting and conveyor parts

![Single hook, cast sheave block, grooved drum and three-roller trough in the workbench](docs/images/gallery/hoisting.png)

The `crane_hook` model uses the selected shank dimensions; its bow is a user-sized approximation. `pulley_block` and `rope_drum` use the groove-bottom diameter, not the rope centreline diameter. Supply the block structure and drum flange dimensions. `trough_idler` models three G404 rollers with shaft flats, without the frame or bearings. The centre and wing heights reference different base faces; supply their offset. These are reference models, not certified lifting equipment.

### Twin worm screw lift: fixed-input reference assembly

![Custom lift in the workbench at the lower and upper ends of its 24 mm stroke](docs/images/gallery/p18-lift.png)

The [fixture](geometry/tests/fixtures/p18_lift.json) implements the brief's 400 × 400 mm platform, two jacks and one synchronizing shaft. Two single-start worms on that shaft turn 40-tooth bronze wheels with integral right-hand Tr20×4 nuts. The screws cannot rotate independently because their upper journals seat in and are welded to the table (weld beads omitted). Gravity seats both wheels against the bed. Four split bearings permit shaft installation; eight ISO 4762 M4×16 screws secure the caps. The open mechanism is for CAD inspection, not operation without guarding.

**Design assumptions, not SWL specifications:** 220 mm jack spacing, 10 mm steel table, 24 mm stroke, 50.3 mm worm centres, 0.06 mm axial allowance per nut flank. GB/T 5796 supplies the nominal thread dimensions. A centred 5 kg payload and 20 kg total moving mass are an illustrative load case (about 98 N per support at rest). An external 120 rpm input would give 12 mm/min and a two-minute upstroke; assume at most one up/down cycle per hour. These are not ratings. The STEP test checks both supports, the nominal and raised seats and a coupled intermediate pose against reversed-motion controls. It does not qualify the drive torque, losses, stiffness, fatigue, lubrication, welds, backdrive restraint or safety under load.

The lift brief fixes a 400 × 400 mm platform, two worm screw jacks and one synchronizing shaft. Compare two proposed SWL arrangements with `python geometry/tools/lift_pair.py 2.5:P:up 2.5:M:up 8`. For eight common input turns the two unloaded outputs would move 8 and 2 mm, respectively: a rigid platform cannot follow both without deformation or slip. The example rejects a mismatched pair; it is not a selection. Specify each jack's rise direction for the **same** positive shaft rotation. Equal signed rates preserve an initially level platform in the ideal motion calculation; they do not establish load sharing, alignment, stroke clearance or stiffness.

At zero turns both displacements are zero, even for mismatched jacks. `nominalRatesMatch` compares signed travel per revolution, not displacement at rest.

For catalog jack selection, use handbook vol. 4, tables 18-3-31/32 for mounting dimensions, 18-3-33/34 for travel and rated operating points, and figures 18-3-5 to 18-3-8 for compression limits. The custom assembly above does not select a catalog jack.

### Planar mechanisms

![Roller cam, external Geneva wheel and four-bar linkage in the workbench](docs/images/gallery/planar.png)

`cam_follower` builds the cam face from roller displacement, `geneva` sizes the wheel and crank from the selected slot count, and `four_bar` checks whether the specified input link can make a full turn. The gallery shows one pose per mechanism. The roller has no guide, the Geneva driver has no dwell lock, and the linkage has plain pins without retaining rings. Interference checks apply only to the displayed pose.

### Hand controls and machined features

![Keyed handwheel, plain knurl envelope, through T-slots and centre-drilled shaft](docs/images/gallery/workshop.png)

`t_slot_table` cuts open T-slots with the selected GB/T 158 section and pitch. `handwheel` fits a keyed 16 mm bore and a separate M10 × 80 grip envelope to a 160 mm wheel; it does not model the rotating sleeve. `knurled_knob` reports the knurl dimensions and drills the M6 pilot without cutting the teeth or thread. `shaft_ends` cuts chamfers and protected B centres on a three-step shaft; shoulder reliefs and fillets are not modeled.

### External gear pump on plain bearings

![External gear pump assembled and with the shaft cover removed](docs/images/gallery/gear-pump.png)

The [pump fixture](geometry/tests/fixtures/gear_pump.json) retains the module 3, 12-tooth profiles and 18 mm face width of the rotor example below. Each gear and shaft is one solid. Six ISO 4762 M8×55 screws pass through the shaft cover and body into the blind cover; two GB/T 117 6×60 taper pins locate all three. Four bronze bushes support the journals. A GB/T 13871.1 16×30×7 lip seal faces inward on the projecting shaft. Its geometry represents the nominal lip and case, not a spring or squeezed rubber.

**Design assumptions:** 104 × 72 mm housing footprint, 18.10 mm body thickness, 0.05 mm gear end clearance per side, 0.12 mm tip clearance, 16.05 mm bearing bores on 16 mm journals and two Ø8 mm ports. Cover thicknesses, pin and screw locations, seal seat and shaft projection belong to this reference. They are not measurements of a production pump.

The reference centre distance is 36.16 mm instead of 36 mm. The [STEP test](geometry/tests/test_gear_pump_rotors.py) brackets total normal free travel between 0.10 and 0.13 mm at three drive positions (0°, 7.5°, 15°), holding the drive fixed at each position and checking both idler flanks. An idler displaced 20 mm misses the upper-bound contact. The test also probes both ports, bearings, seal seat, fasteners and pin bores. These are geometric checks, not pressure, leakage, efficiency, wear or load tests.

### Baseline pump rotors (partial assembly)

![Two spur gears and their shafts in the workbench, without the pump housing](docs/images/gallery/pump-rotors.png)

The rotor fixture places two module 3, 12-tooth gears on separate shafts at a nominal centre distance of 36 mm. All four bodies clear the static interference check. The mesh check reports a tooth-thickness allowance, not measured backlash. Face width, bore and shaft lengths are fixture assumptions. This does not verify the pump body and covers, six M8 screws, two locating pins, plain bearings or input shaft seal.

To probe the exported rotor STEP, run `uv run python tools/pump_rotor_probe.py <model.step> 0.112` from `geometry/`. The pitch radius is 3 × 12 / 2 = 18 mm. At the fixture's 20° pressure angle, 0.112 mm of total normal travel corresponds to a half-angle of 0.112 / (2 × 18 × cos 20°) radians, or 0.18969°. The probe locks the drive gear and measures the two gear solids' common volume at the negative angle, nominal pose and positive angle. It rules out that much free travel only if the nominal volume is zero and both endpoints exceed 0.000001 mm³; otherwise the probe is inconclusive.

The three volumes are 0.72049, 0 and 0.72049 mm³. Moving the idler gear and shaft 20 mm farther from the drive gear gives zero at all three poses. The fixture therefore cannot provide the full 0.112 mm at this pose; the probe neither measures exact backlash nor selects a target for the pump. Handbook table 15-1-69 (vol. 3, PDF p. 1066) gives industrial-drive recommendations starting at 50 mm centres, not a target for this 36 mm pump.

### Spindle and wheel hub (fixed reference assemblies)

![Spindle from its keyed timing-pulley end and wheel hub from its five-stud face](docs/images/gallery/rotating-units.png)

The [spindle and hub fixtures](geometry/README.md#api) build the internal bearing rows as well as the visible parts. The spindle uses a 7010C front pair and a custom rear two-row section, not a handbook NN3008 library part. The hub has separate stationary and rotating flanges, two seals and an internal slotted encoder. The [STEP tests](geometry/tests/test_unit_supports.py) check these fixed geometries; they do not establish preload, service loads or ABS operation.

### Hub and spindle interfaces (partial assemblies)

![Hub mounting flange and spindle front bearing pack, not complete units](docs/images/gallery/unit-supports.png)

The hub fixture checks four M12 mounting screws in clearance holes on an illustrative 120 mm pitch circle. The knuckle, flanged bearing races, five M12×1.5 wheel studs, seals and ABS encoder are not included. The spindle fixture seats a 7010C back-to-back pack on a nominal Ø50 journal. With a 10 mm spacer, the distance between the front pair’s load centres is 43.4 mm (10 + 2 × 16.7); this is not the distance to the rear bearing. The bearing pair, spacers and locking hardware are represented by one BOM item. The nominal fit does not establish preload, tolerances or load capacity. The rear NN3008 support, drawbar collet and pulley are not included.

### Motor and isolator mounting interfaces

For motor and isolator mounting interfaces, see the [checked dimensions and mate datums](docs/handbook-coverage.md#motor-and-isolator-mounts). Use `y2_motor_frame` with a reviewed designation and measured foot thickness, or `rubber_isolator` with designation `JG` for a plain sleeve. Neither selects a motor or approves an isolator load.

![Y2 B3 foot pattern and JG sleeve envelope in the workbench](docs/images/gallery/motor-mounts.png)

### Manufacturing rules and material properties

![Sand-cast housing, bent bracket, ABS cover and HT250 blank](docs/images/gallery/process-parts.png)

For a 160 × 90 × 80 mm unmachined blank, set the block material to `HT250`. The build and exported JSON report include `bom[].materialProperties`: grey-iron class density at 20 °C and minimum tensile strength of a separately cast bar. For formed parts, `cast_shell` checks sand-cast aluminium wall and draft; `bent_sheet` checks the inner bend radius and hole edge clearance; `plastic_cover` checks the wall, rib and blind boss proportions. The casting is rounded in plan only. The cover has one straight rib and four plain pilots, with no rib draft, root fillet or self-tapping threads.

### Steel sections and welded frames

![Angle frame, perforated channel and square-tube stand in the workbench](docs/images/gallery/steel-sections.png)

Use `angle_frame` for a four-piece mitred frame, `steel_profile` for a straight channel with a centered row of web holes, and `tube_frame` for a stand with a top plate and four levelling feet. Supply plate thickness, exposed stem length, stem diameter, pad diameter and pad thickness. Corners are sharp; contacting faces represent welds, and plain stems represent adjustable screws. The foot insert is simplified to a plate one tube wall thick. These checks do not establish weld or foot load capacity.

These and the gallery below use the workbench's Night theme. The Appearance menu in the top bar also switches between five type-led looks, each with its own animated ASCII backdrop: Paper (Instrument Serif), Greige (Instrument Sans), Graphite (Geist), Cobalt (Plus Jakarta Sans) and Coral (Cal Sans).

| | |
| --- | --- |
| ![Hub bearing unit: 9 part types, 24 pieces, 29 checks passed](docs/images/hub-bearing-unit-3d.png) | ![Questions with recommended answers before the first build](docs/images/clarify-questions.png) |
| Hub bearing unit, built and checked | Questions before the first build |
| ![Inline-4 engine: block, crankshaft, 4 rods, 4 pistons, camshaft](docs/images/inline4-3d.png) | ![Generated 2D drawing sheet of the inline-4 engine](docs/images/inline4-drawing.png) |
| Inline-4 engine | Its generated 2D drawing |

## Modelling support gallery

Each sheet below is rendered by the workbench viewer from models that the real geometry service built and checked, one session per tile, with no model calls (`harness/scripts/gallery.ts` seeds the sessions, `web/scripts/gallery.ts` captures and composes them). A sheet is added when a part category is finished; assemblies and transmissions will follow the same way.

**Standard fasteners and connectors**: dimensions come only from the standard tables.

![Standard fasteners: ISO 4762, ISO 4017, ISO 4032, ISO 7089, ISO 8734, DIN 6885, DIN 471](docs/images/gallery/fasteners.png)

**Studs, pins, anchor bolts, countersunk and set screws**: a stud_joint is a GB/T 897-900 double end stud with its GB/T 6170 nut and GB/T 97.1 washer; the screw-in length bm follows the tapped part's material (d steel, 1.25d cast iron, 2d aluminium), and the check requires that engagement, the clamp with washer, nut and 2P, and a thread b that reaches below the washer. GB/T 117 taper pins sit in the pin_holes of two plates or blocks and must lie on their common axis. An anchor_bolt is a GB/T 799 hooked bolt whose exposed length (L3 = 2d, or 1.5P..5P beyond double nuts), base hole and minimum embedment come from the handbook's installation tables 1-12-4, 1-12-5 and 1-12-8. GB/T 68 and GB/T 70.3 countersunk screws sit flush in 90° countersinks, and GB/T 71, 73, 74, 75, 77 and 78 set screws take their points and lengths from the tables. Nuts (ISO 4032) and washers (ISO 7089) now read GB/T 6170 and GB/T 97.1. Threads are plain cylinders, taper pin holes are drawn straight at d, and the anchor hook is a half torus of the printed bend D.

![Fastener joints: GB/T 898 studs in cast iron, GB/T 117 taper pins, GB/T 799 anchor bolts with one and two nuts, GB/T 70.3 countersunk screws, GB/T 75 set screw](docs/images/gallery/fastener-joints.png)

**Riveted lap joints**: a riveted_lap is two lapped sheets with one row of rivet holes, and a rivet is a GB/T 12618.1 open end blind rivet or a GB/T 867 half round head solid rivet. Holes come from the blind rivet's own table or from GB/T 152.1 (fine assembly). Pitch and edge distances are checked against GB/T 152.1 table 6-2-2: multiples of d0 and of the thinner sheet for steel, and the note 3 minima for aluminium. A blind rivet's length is the one whose recommended grip range holds both sheets; a solid rivet's length is l = Σδ + 1.4d (1.12Σδ for steel). Rivets are drawn before setting, without the formed head or the mandrel.

![Riveted lap joints: GB/T 12618.1 blind rivets in 3 mm and 2 mm aluminium, GB/T 867 solid rivets in steel, a single blind rivet](docs/images/gallery/rivets.png)

**Fits and rectangular splines**: a fitted_pair is a shaft with a hub or bush on it and an ISO fit such as H7/s6. The limit deviations of holes H and shafts a..u come from GB/T 1800.2; h is derived from the GB/T 1800.1 IT values. The pair reports the limit clearance or interference, and the check confirms that a clearance fit never interferes (clearance_positive) and that an interference fit always interferes (interference_designed). A spline_joint is a GB/T 1144 rectangular spline shaft and hub of the light or medium series. Its d, D and B zones follow the use and assembly type in table 6-3-43, and their fits come from GB/T 1800.2. Both are drawn at nominal size, and the spline has no run-out, chamfer or fillet.

![Fits and splines: Ø60 H7/s6 ring, Ø40 H7/g6 bush, GB/T 1144 6x26x30x6 and 10x72x82x12 splines](docs/images/gallery/fits-splines.png)

**Rolling bearings**: deep groove, angular contact, self-aligning ball, cylindrical roller, spherical roller, single, double and four-row tapered roller, and thrust ball bearings (GB/T 276, 292, 281, 283, 288, 297, 299, 300, 301), sized from handbook tables (garbled pages transcribed from page images). Modelled with rings and rolling elements inside the standard envelope; element size and count are illustrative where the table does not give them, and cages and seals are not modelled.

![Rolling bearings: deep groove 6205, angular contact 7206C, thrust 51208](docs/images/gallery/bearings.png)

**Bearing units and housings**: housed insert bearing units from GB/T 7810 (cast pillow block UCP, square flange UCFU, rhombus flange UCFLU, each with set-screw UC or eccentric-collar UEL inserts; 203 units) and SN split plummer blocks from GB/T 7813 (41 housings). The unit or housing follows from the shaft diameter; centre height, length, bolt spacing and bolt hole come from the tables, and a shaft the table does not list is a conflict with standard options. An SN housing takes a separate GB/T 281 or GB/T 288 bearing mated coaxial to its seat; the seat check requires the table's outside diameter, a width within the seat width g and a bearing the table lists for that housing. The housing body, the insert's inner ring and round bolt holes at the printed slot width are simplified shapes, and the bolt for a unit is the largest first-choice thread through the printed hole, because the tables give mounting dimensions only.

![Bearing units and housings: UCP 205, UCFU 206, UELFLU 208, SN 507 with 1207K](docs/images/gallery/housings.png)

**Bearing arrangements**: a bearing_pair is two GB/T 297 tapered roller or GB/T 292 angular contact bearings back-to-back (O), face-to-face (X) or in tandem, with optional spacer rings and a GB/T 812 slotted round nut locked by a GB/T 858 tab washer (48 sizes each). The load centre span follows from the table's load centre distance a (O: s + 2a, X: 2W + s - 2a), and the shaft and housing shoulder diameters da/Da, the nut, washer, shaft thread and slot come from the tables. A shaft that is not the bearing bore fails the arrangement check and an unknown bearing is a conflict with standard options. Spacers run from d to da and from Da to D, and the tab washer is a plain ring (tabs not modelled).

![Bearing arrangements: 30208 pair X and O, 7008C O pair with spacers, M40x1.5 round nut and tab washer](docs/images/gallery/arrangements.png)

**Plain bearings**: a plain_bearing is a JB/T 2560 HZ solid plummer block (15 sizes) with its JB/ZQ 4613 type B bronze bush (29 bushes) chosen by journal diameter; bush wall, length, oil hole, centre height, bolt holes and the oil cup thread come from the tables, and a bush length or wall that the table does not give is a conflict. The check requires running clearance in the H8 bore, a bush that fills the housing and an open oil path from the oil cup to the bore. Spherical plain bearings come from GB/T 9163 (146 GE, GEG, GEEW/GEEM bearings). The housing body is a simplified shape and the oil groove is not modelled.

![Plain bearings: HZ050 with its bush, HZ030 on a shaft, GE30ES](docs/images/gallery/plain-bearings.png)

**Slewing bearings**: a slewing_bearing is a JB/T 2300 slewing ring (300 designations: 01 single-row four-point contact ball and 13 three-row roller, gearless, external or internal gear) chosen by designation or by series, raceway diameter, gear and module; the bolt circles, hole count and bolt size of both rings, height and the x = +0.5 ring gear (tip De with the tip reduction of note 4) come from the table, and a value the table does not give is a conflict. A pinion meshes the ring gear with the `mesh` mate, moved out by the profile shift. The rings are plain annuli; raceway, rolling elements, seals and lubrication holes are not modelled.

![Slewing bearings: 011.30.500 with a pinion, 013.40.900, 130.25.500](docs/images/gallery/slewing-bearings.png)

**Involute gears**: placed by the `mesh` mate at the nominal centre distance, in phase, with mesh and backlash checks. Bevel gears take the GB/T 12368 module series and the GB/T 12369 tooth form on the back cone (Tredgold virtual gear at the large end, ruled to the small end). A rack with screw_size gets tapped holes in its bottom face (GB/T 196 thread, 1.5 d deep, hole_spacing_mm apart; the spacing has no handbook table) for screws from below.

![Involute gears: spur, helical, NGW planetary, rack on M6 screws and pinion, worm pair, bevel pair](docs/images/gallery/gears.png)

**Shaft couplings**: rigid flange (GB/T 5843, GY1–GY13), pin and bush (GB/T 4323, LT1–LT13) and jaw couplings with a spider (GB/T 5272, LM1–LM14); the two halves can take different bores of one size. The handbook has no dimension table for LX pin couplings (GB/T 5014). Size, hole length, diameters and gap come from the tables by shaft bore and torque; a bore the standard does not list is a conflict with standard options. Flange couplings are bolted with GB/T 27 fitted bolts in reamed holes (hole = shank ds); the bolt size passes the handbook's shear check for fitted bolts (table 6-1-63, τ ≤ σs/2.5 at the nominal torque), and the bolt length follows from both flanges plus the nut. GB/T 5843 gives no bolt layout, so the bolt circle (midway between hub and rim) and the minimum bolt size (d ≥ 0.06 D) are simplifications, as is the pin layout of LT couplings. Coupling, pulley and sprocket bores carry a GB/T 1095 hub keyway (width b, depth t2 by bore diameter) unless `keyway` is `none`.

![Shaft couplings: GY4 and LT5 alone, GY6 and LT7 joining two shafts](docs/images/gallery/couplings.png)

**O-rings and glands**: O-rings (GB/T 3452.1, 483 sizes) are standard parts; piston and rod glands take groove width and depth from GB/T 3452.3 by section and service (hydraulic, pneumatic, static) and report the matching O-ring. A seated O-ring is judged by a seal check (section, squeeze, stretch) instead of the interference check, because it is squeezed by design.

![O-rings and glands: O-ring, piston, rod gland, pneumatic piston](docs/images/gallery/seals.png)

**Sealed bearing end caps**: a seal_end_cap is a through end cap for a bearing housing. Its housing bore, bolt circle, boss face and cap bolts come from table 17-1-10, and its seal from one of three tables: a GB/T 13871.1 rotary shaft lip seal (94 sizes, seat D deep a_min), a felt ring groove (table 11-5-3) or JB/ZQ 4245 labyrinth grooves (R, t, n, bore d + 1). Lip seals are standard parts mated to the cap's seal_seat. The checks compare the seat or grooves with the table (seal_from_standard, groove_from_standard) and the seated lip seal with the seat and shaft (seal_bore_fit). Simplified: the flange is 1.2 d4 thick, labyrinth grooves are semicircles without the oil return slot, and the felt ring is reported but not drawn.

![Sealed end caps: lip seal cap with 4 M6 screws, felt ring cap, labyrinth cap, GB/T 13871.1 lip seal](docs/images/gallery/end-caps.png)

**Lubrication accessories**: `lube_fitting` selects a metric JB/ZQ 4444 drain plug, JB/T 7941.2 circular sight gauge or JB/T 7940.3 screw-cap grease cup by thread, sight diameter or capacity. Mate its `axis` coaxial to a `housing_wall`'s `drain_port`, `gauge_port` or `cup_port`; `thread_hole_size` checks the thread and pitch, port purpose and engagement (the gauge's published 8 mm minimum; four pitches for plugs and cups, an engineering assumption). Tables 11-1-2, 11-1-5 and 17-1-15 are available as L1 data; press-fit gauges, nipples and G-thread plugs are data only. The requested M16 rod gauge remains unsupported: a circular sight gauge is not a substitute. Simplified: external threads and ports use major-diameter cylinders, seal rings are omitted, the sight window is a 1 mm recess and grease cups use a cylindrical cap, including type B whose actual cap is hexagonal.

![Lubrication accessories: drain plug, circular sight gauge, grease cup and housing ports](docs/images/gallery/lubrication.png)

**Helical springs**: `helical_spring` builds compression springs with closed ground ends, extension springs with round hooks, and torsion springs with tangent legs. Supply `spring_type`, `wire_diameter_mm`, `mean_diameter_mm`, `active_coils`, plus `free_length_mm` for compression or `leg_length_mm` for torsion. For example, compression 2/16/8 with free length 40 mm has a theoretical solid height of 19 mm. Table mode checks exact reviewed handbook dimensions; explicit `dimension_mode: custom` preserves other dimensions without borrowed load ratings. Checks cover spring index, working/free/solid length and guide clearance. [Coverage and simplifications](docs/handbook-coverage.md#spring-data-and-geometry) explain why the two P12 helical cases remain partial.

![Compression, extension and torsion springs rendered in the workbench](docs/images/gallery/helical-springs.png)

**Trapezoidal screws and nuts**: `trapezoidal_screw` and `trapezoidal_nut` take every thread dimension from GB/T 5796.3 by `thread` (for example `Tr24x5`); a combination outside table 6-1-8, or one of the four rows the handbook prints inconsistently, raises a conflict instead of a nearby size. Screw length, plain journals (below d3) and the nut's length and outside diameter are user dimensions, with nut lengths offered from ψ = H/d2. Checks cover the thread, the nut's engagement group, thread turns, thread match, helix phase, nut position and stroke, and journals against GB/T 7810 bearing unit bores. The gallery's nut sizes (H 48, Ø40; H 36, Ø36) are demonstration inputs. [Coverage and simplifications](docs/handbook-coverage.md#trapezoidal-screws-and-nuts).

![GB/T 5796 Tr24x5 screw and nut, a lead screw on two UCP 203 units, Tr20x4 vise screw](docs/images/gallery/lead-screws.png)

**Ball screws and bearing ends**: `ball_screw` takes an exact GB/T 17587.2 `designation` (e.g. `1605`) and `thread_length_mm`; `ball_nut` takes the designation and user-supplied `length_mm`. JB/T 9893 supplies the nut flange and holes, JB/T 3162 the DF and support journals. Mate a face-to-face `bearing_pair` to `fixed_end` and the reported deep-groove bearing to `support_end`; checks cover fit, nut position and stroke. Simplified grooves and nuts omit balls/returns, and the GB/T 292 pair is a geometric substitute for the recommended 60° bearings. Support housings and load certification are not included. [Coverage](docs/handbook-coverage.md#ball-screws-and-bearing-ends).

![1605 screw, flanged nut and screw with fixed and support bearings](docs/images/gallery/ball-screws.png)

**Hydraulic tanks**: `hydraulic_tank` builds a JB/T 7938 capacity tank with a baffle, a TF suction filter through the end wall, an EF breather, a GB/T 2351 return pipe and a level gauge, and checks the handbook's tank rules (2D/3D suction and return distances, 150 mm floor clearance) and the oil volume below the level. Box dimensions, wall, baffle and gauge are user inputs; the gallery uses 650×450×500, wall 5, baffle 260 and gauge 160 mm. [Coverage](docs/handbook-coverage.md#hydraulic-tanks).

![100 L and 250 L tanks: EF breather, return pipe, level gauge and legs; the TF filter sits on the far end wall](docs/images/gallery/hydraulic-tanks.png)

**Valve manifolds**: `valve_manifold` puts an ISO 4401 (GB/T 8099) mounting surface from the handbook's stack valve figures (sizes 03, 05, 05-II) on a block of user dimensions. Each port is drilled down and met by one straight side channel; `channels_min_wall` reports the thinnest wall, and an undersized block raises a conflict. Optional GB/T 2878.1 side ports. No O-ring counterbores or valve body. [Coverage](docs/handbook-coverage.md#valve-manifolds).

The [P21 offline acceptance fixture](docs/handbook-coverage.md#p21-mounting-and-external-port-acceptance) traces each face port through the finished block to its external destination. A valid mount does not excuse crossed P/T connections or a missing port diagram.

![ISO 4401-03 manifold 120x100x80, size 05 and 05-II blocks with side ports](docs/images/gallery/valve-manifolds.png)

**Hydraulic cylinders**: `hydraulic_cylinder` builds the handbook's light tie-rod series (tables 21-6-94/98, bores 32–250) with GB/T 2349 strokes, GB/T 2878.1 ports, SD or CA eye mounting and GB/T 3452.3 piston and rod O-ring grooves. Rod, tie rods, cap square, ports and eye come from the tables; tube wall and cap thicknesses are user inputs. Mate O-rings to `piston_groove`/`rod_groove` for the seal check. Bore 63 is printed with an out-of-sequence tie-rod thread and stays unverified. The gallery uses wall 7.5, head 75 and cap end 40 mm as demonstration inputs. [Coverage](docs/handbook-coverage.md#hydraulic-cylinders).

![Bore 80 tie-rod cylinder, CA eye mounting, and a cylinder with seated O-rings](docs/images/gallery/hydraulic-cylinders.png)

**Pneumatic cylinders and vacuum grippers**: `pneumatic_cylinder` builds ISO 15552 cylinders, bores 32–125, from handbook tables 23-4-96/97/98 with GB/T 2349 strokes, GB/T 7307 G ports and an optional MF1/MF2 flange whose `frame_holes` take bolts; `mount_from_standard` compares the built flange-to-rod-shoulder distance with W or ZF. Optional pneumatic O-ring grooves. `vacuum_gripper` puts the handbook's standard round cups (Ø20–50, p1648) on a plate with threaded holders, washers and nuts, and checks the fastener count, cup clearance and the table 23-7-9 holding force. Cup height, holder size and plate thickness are user inputs. [Coverage](docs/handbook-coverage.md#pneumatic-cylinders-and-vacuum-grippers).

![ISO 15552 bore 50 cylinders with MF1 and MF2 flanges, and a four-cup vacuum gripper](docs/images/gallery/pneumatics.png)

**Pipe flanges and fittings**: `pipe_flange_joint` builds a pair of GB/T 9116 slip-on flanges with hub (PN10/PN16, DN10–600, handbook tables 10-2-64/65), with raised faces from table 10-2-40 and a 3 mm gasket. Bolts fastened to `bolt_holes` are checked for fit, length and alignment. The handbook prints no dimension table for GB/T 9119 plate flanges, so those raise a conflict. `compression_fitting` builds GB/T 3737 straight couplings and GB/T 3740 elbows (series LL/L/S, tube OD 4–42, tables 21-8-28/29). [Coverage](docs/handbook-coverage.md#pipe-flanges-and-fittings).

![DN50 PN16 flange pair with M16 bolts, and OD 12 compression straight coupling and elbow](docs/images/gallery/piping.png)

**Linear guides and carriages**: `linear_rail` and `linear_carriage` use exact JB/T 7175.3 sizes 20–65. The table supplies rail width, hole pitch and carriage mounting dimensions; rail height, carriage overall length and bottom clearance remain explicit user inputs. Mate `slide` interfaces with `prismatic` and the carriage `mount` to a plate. Checks cover matching sizes, travel limits and parallel rails. Simplified rectangular rails and U-section carriages omit rolling elements and returns. The gallery uses demonstration height 18, carriage length 70, bottom clearance 4 and rail spacing 150 mm. [Coverage](docs/handbook-coverage.md#linear-guides-and-carriages).

![Size 20 rail, carriage and two rails with four carriages](docs/images/gallery/linear-guides.png)

**Disc and leaf springs**: `disc_spring` selects reviewed GB/T 1972 series A category 1/2 discs by `designation` (for example `A50`). `series_groups: 6, parallel_count: 1` builds six opposing discs; `series_groups: 3, parallel_count: 2` builds three opposing pairs of nested discs. Checks cover stack arrangement, free/solid height, internal interference and the clearance of the mated guide shaft. `leaf_spring` takes its width and thickness from the handbook section series and needs explicit eye-to-eye chord, camber, eye bore, leaf count, chord reduction per leaf and centre-bolt diameter. The gallery's 1000 mm, 5-leaf, 60×7 pack uses camber 80, eye bore 30, reduction 160 and bolt 10 mm as demonstration inputs, not handbook recommendations. [Coverage and simplifications](docs/handbook-coverage.md#disc-stacks-and-leaf-packs).

![GB/T 1972 A50 disc, six opposing discs on a guide, three nested pairs and a five-leaf pack](docs/images/gallery/stacked-springs.png)

**V-belt pulleys and belt drives** (transmission): pulleys take the groove section, groove angle and outer diameter from GB/T 10412 and must use a datum diameter from the standard series (table 14-1-10). Two pulleys joined by a `belt` mate sit at the given centre distance; the belt check applies the handbook's design rules (0.7 to 2 times dd1 + dd2, wrap angle at least 120°), rounds the datum length to the nearest standard length of table 14-1-22 and gives the centre distance for it, and, when the belt part has power and speed, sizes the number of belts from the ratings P1 (tables 14-1-18/19), Kα and KL. Classical belts are rated at i = 1, leaving out the ratio increment, which is conservative. The belt is swept along the pitch line inside the grooves.

![V-belt pulleys and drives: A and SPB pulleys, A drive, SPZ three-belt drive](docs/images/gallery/belt-drives.png)

**Synchronous belt pulleys and drives** (transmission): trapezoidal MXL to XXH (GB/T 11616/11361) and arc-tooth 3M to 20M (JB/T 7512). Pitch diameter z·pb/π and outside diameter d − 2δ match the handbook's printed pulley tables; pulley widths come from table 14-1-61 by belt width. A `belt` mate between two timing pulleys is checked against table 14-1-65 (centre distance range, whole number of belt teeth, at least 6 teeth in mesh), and the toothed belt sits in the grooves. Groove and tooth forms are simplified (no fillets); flanges are not modelled.

![Synchronous belt pulleys and drives: L and 8M pulleys, 5M and XL drives](docs/images/gallery/timing-drives.png)

**Roller chain sprockets and drives** (transmission): chains from GB/T 1243 (30 chain numbers, simplex to triplex); sprocket pitch, tip and root diameters and tooth width from table 14-2-11. Two sprockets joined by a `chain` mate sit at the given centre distance; the chain check applies table 14-2-2 (teeth 17 to 114, centre distance range, even link count, wrap angle). The chain is rollers and plates with the rollers in the tooth spaces; the tooth space is a seating arc with straight flanks, a simplification of the standard's arc profile.

![Roller chain sprockets and drives: 08A and 12A duplex sprockets, 08A drive, 10A duplex drive](docs/images/gallery/chain-drives.png)

**Custom structural parts**: parametric families with hole patterns that follow the screws mated to them.

![Custom structural parts: block, plate, flange, shaft, spacer, L bracket](docs/images/gallery/structural.png)

**Engine and turbomachinery parts**

![Engine and turbomachinery parts: block, crankshaft, cylinder head, piston, connecting rod, camshaft, flywheel, blisk, casing](docs/images/gallery/engine-parts.png)

Regenerate with the geometry service on port 8788:

```sh
cd harness && PORT=8797 node scripts/gallery.ts /tmp/forgespec-gallery          # seeds and serves the sessions
cd web && FORGESPEC_MOCK=0 FORGESPEC_HARNESS_URL=http://127.0.0.1:8797 pnpm exec vite --port 5199
cd web && node scripts/gallery.ts /tmp/forgespec-gallery/manifest.json ../docs/images/gallery
```

## How it works

```text
brief ─► decompose into an assembly of standard and custom parts
      ─► parameters, each with a source ─► gap analysis
      ─► questions with recommended answers ─► answers become user parameters
      ─► build (STEP, GLB, STL, 2D drawing) ─► self-checks ─► up to 2 repair rounds ─► report
```

A language model (DeepSeek by default) proposes parts and edits, and asks about missing inputs. Geometry compares catalog candidates against the brief. For example, a request for ISO 4017 bolts can match an installed M6 and M8 bolt without forcing them to share a size. If the request refers to one bolt, the user can choose its part ID. Choosing a substitute proposes a change; only accepting it records the new requirement. A selected part can still lack an assembly input, such as the installed offset of a carriage. Required gaps block the build.

Build checks belong to a job and design revision. In sessions that require approval, a human reviews that pair before signing. A successful build alone does not verify an unmodelled condition such as brake release clearance. A saved `.forgespec` project lets you inspect the design history and existing job files offline without rerunning the model or geometry.

| Directory | What it is |
| --- | --- |
| [`web/`](web/README.md) | React workbench: assembly tree, 3D viewer and 2D drawing, parameter sources, questions, checks, downloads |
| [`harness/`](harness/README.md) | Shared TypeScript session engine and its REST + SSE adapter |
| [`geometry/`](geometry/README.md) | Python service: standards, part families, gap analysis, placement, geometry, checks, drawings |
| [`contract/api.ts`](contract/api.ts) | REST + SSE contract shared by `web/` and `harness/` |

[`docs/architecture.md`](docs/architecture.md) describes the design model, the loop and its limits.

The [five-layer handbook review inventory](docs/handbook-review/README.md) tracks extracted candidate tables, source references and unresolved quality flags. These materials are awaiting source review; they are not approved runtime rules.

## Quick start

From the repository root, run `docker compose up --build -d --wait` with Docker Engine and the Compose and Buildx plugins. Open `http://127.0.0.1:8080` and enter `M10x50 六角头螺栓 8.8 级` to build a standard bolt without a model key. Edit `web/src`, `harness/src` or `geometry/forgespec_geo` on the host: Vite updates the browser, and Node and Uvicorn reload the respective services. Stop with `docker compose down`.

For the compiled workbench without source mounts or reloaders, run `docker compose -f compose.yaml up --build -d --wait`. See the [Docker guide](docs/docker.md) for switching modes, persistent data and runtime keys.

With a design model key configured, try:

```text
直列四缸发动机：缸径 80、缸心距 90、行程 80，缸体高 230、宽 180；曲轴主轴颈 Ø55、连杆轴颈 Ø45；连杆中心距 140、厚 20；活塞直径 79、高 60、销径 20；顶置凸轮轴 Ø25、长 400、8 个凸轮
```

Plain `pnpm dev` runs the workbench against a built-in mock, without the backend.

In the connected workbench, preview, checks and downloads identify their build revision even when a newer design has gaps. A catalog substitute such as ISO 4017 for a requested GB/T 5782 is a proposal: reject it to keep the design, or accept it to build without signing off.

Tests: `cd geometry && uv run pytest`, `cd harness && npm run typecheck && npm test`, `cd web && pnpm test:e2e`. On pushes to `main` and on pull requests, [CI](.github/workflows/ci.yml) checks the gallery with the harness, runs CAD tests in parallel groups, runs standards tests separately and runs P17 acceptance with the harness. The web job checks types. The handbook suite runs end to end on demand (`eval.yml`, needs the `DEEPSEEK_API_KEY` secret).

To capture a failed or user-reported session without calling a model, run `node harness/eval/capture.mjs <sessionId>` and follow the [regression review and replay instructions](harness/README.md#capture-and-replay-a-regression).

The [handbook catalogue and evaluation instructions](eval/README.md) distinguish exact support from alternatives and describe how to record a commit/model metric baseline without running another session.

Preview the full handbook run without a key: `ONLY=all REPEAT=1 node harness/eval/run.mjs --plan eval/handbook-suite.jsonl`.

Replay the [decomposition metrics](eval/README.md#decomposition-scoring) on saved sessions with `node harness/eval/summarize.mjs harness/eval/results/baseline-tuned.json`. Read the measured score together with its evidence and annotation coverage.

To check a fixed case against independently declared requirements offline, run `node harness/eval/acceptance.mjs eval/acceptance/demo.json eval/acceptance/demo-observed.json`. See the [evidence format and assembly coverage matrix](eval/README.md#fixed-case-engineering-acceptance). A completed workflow alone does not establish an engineering pass.

## Status

For a hub with an existing reviewed drawing table, the [workbench harness](harness/README.md) matches the uploaded sheets without sending them to a model. In the [workbench](web/README.md), choose Industrial for a white workspace or Dark Industrial for a near-black one, inspect highlighted callouts, enter tolerances and notes, or accept proposed readings. Watch the assembly take shape, isolate the threaded and knurled parts, and compare STEP measurements before exporting.

The workbench also generates threaded solids for `ISO 4762 M8x30 socket head cap screw`, `ISO 4017 M8x30 hex bolt` and `ISO 4032 M8 nut`. See [thread assumptions and binding roles](geometry/README.md#metric-fasteners) for the limits of the STEP checks. Thread tolerance classes remain unverified.

This is a prototype. Results from real model runs vary: complex assemblies sometimes finish with a failing interference check, which the workbench reports instead of hiding. Involute gears (spur, helical, internal, rack, worm, bevel) mesh by construction; seals, timing pulleys, linear rails and most bearing series are not covered yet.

## Legacy prototype

The first prototype (`app.py`, `planner.py`, `cad_engine.py`, `static/index.html`) still runs with `./run.sh` on port 8000. The new stack does not depend on it; see the earlier [roadmap](docs/architecture-roadmap.md).

## License

[MIT](LICENSE).
