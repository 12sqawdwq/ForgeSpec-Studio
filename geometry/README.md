# ForgeSpec geometry service

Internal FastAPI service called by the harness. It owns the DesignSpec validation, the standards table, custom part generators (build123d + bd_warehouse), gap analysis, placement from mates, self-checks and exports. It has no auth: bind it to `127.0.0.1`.

## Run

```sh
cd geometry
uv sync                      # Python 3.11 venv in geometry/.venv from uv.lock
uv run uvicorn forgespec_geo.server:app --host 127.0.0.1 --port 8788
uv run pytest -q             # rule and build tests
```

| Env var | Default | Meaning |
|---|---|---|
| `FORGESPEC_GEOMETRY_DATA` | `geometry/.data` | Job directory root (`jobs/<jobId>/model.glb`, `model.step`, `model.stl`, `report.json`, `design.json`) |

## API

Generators that build from 2D drawings read a confirmed drawing table with `forgespec_geo.drawing_table.load_confirmed(path)`. It refuses drafts and tables whose values changed after confirmation; see [drawing-reading mode](../harness/README.md#read-engineering-drawings). [drawing_table_synthetic.json](tests/fixtures/drawing_table_synthetic.json) is a confirmed synthetic table.

Pass [spindle_unit.json](tests/fixtures/spindle_unit.json) or [hub_unit.json](tests/fixtures/hub_unit.json) in `design` to `POST /build`. Run `uv run pytest -q tests/test_unit_supports.py` to rebuild both, reopen their STEP files and run the 36-tooth pulley and short mounting bolt counterexamples. Both are fixed sections, not configurable production units.

The spindle front pair uses the library's 7010C envelope (50 × 80 × 16 mm) and arrangement hardware. Row centres at Z = 8 and 34 mm, opposed 15° raceways, a 10 mm spacer and an M50×1.5 nut define the nominal axial stack, not an applied preload. The custom rear interface at Z = 100–121 mm uses a straight Ø40 seat, Ø68 housing and two illustrative rows of 18 rollers. Sixth-edition volume 2, PDF p. 1054 identifies the NN 3000 series but gives no verified NN3008 dimension row. [NSK E1102m, PDF p. 245](https://www.nsk.com/content/dam/nsk/common/catalogs/ctrgPdf/e1102m.pdf#page=245) cross-checks the envelope only; roller layout, spacers, retaining geometry, collet, draw rod and drive are reference design decisions, not catalogue internals. The four rear M5 screw axes are on Ø90; the 30-tooth 8M drive clears all four heads without moving the bearing or suppressing a collision.

The hub's outer race bolts to a 20 mm knuckle (Z = −8 to 12 mm). Its tapped steel flange occupies Z = 12–24 mm: 20 mm grip + one diameter of engagement = 32 mm minimum. M12×35 leaves 3 mm beyond the flange. The Ø120 bolt circle, Ø110 wheel-stud circle, D-shaped stud seats, opposed 30° rows and 32-slot encoder are reference geometry, not vehicle dimensions. The encoder sits on the inner race between the rows; the two lip sections enclose it. Nominal interfaces do not establish a retention fit, actual seal compression, magnetic response, load rating or service life.

A third-generation hub bearing unit can also be built from a confirmed drawing table ([contract/drawing-table.schema.json](../contract/drawing-table.schema.json)) and a binding that names the table row behind each generator role, part colours and the press fits:

```sh
uv run python -m forgespec_geo.hub_unit tests/fixtures/hub_unit_table.json tests/fixtures/hub_unit_binding.json --out /tmp/hub
```

It writes `model.step`, `spec.json` (part names, materials, colours, unverified placeholders, derived ball rows) and the drawing-vs-model check as `check.json` and `check.md`, and exits 1 when a row fails. The generator models every dimension at the middle of its tolerance zone, places the balls from the raceway curvature centres and centres the outer ring in its axial play; the flange spline is an internal involute spline to GB/T 3478.1. The check reads the STEP back with OCP and measures each bound row, the press fits, part quantities against the parts list, ball positions against the measured raceways, the axial play and overlaps between bodies. Parts without a drawing (table `gaps`) or marked `placeholder` in the binding get simplified geometry, `_UNVERIFIED` STEP names and "not checked" rows. A binding `modelValues` entry models a role at a stated value inside its tolerance zone with a reason, which the check report repeats. `--set ROLE=VALUE` builds with a wrong value to show the check catching it; `--draft` accepts an unconfirmed table and marks every result provisional. Keep customer tables and bindings outside the repository; [test_hub_unit.py](tests/test_hub_unit.py) runs the synthetic fixture. Boss lobe radii, fillets and unrelated chamfers remain simplified.

#### Metric fasteners

The hub reads `thread.pitch` from the rows bound to `bolt.thread` and `outer.hole_thread`. A missing pitch uses the catalog coarse pitch and records the assumption; an unknown size then requires an explicit pitch. `bolt.knurl_span` is the axial tooth width ending at `bolt.knurl_length` below the head (default: full length). `bolt.knurl_module` defaults to 0.5 mm. Straight teeth use rounded diameter/module count and 0.75 module radial depth. The effective module read from STEP is crest diameter divided by tooth count. `bolt.tip_d` defaults to d − 1.3P; `bolt.tip_angle` is the full included cone angle in degrees (default 90).

ISO 4762, ISO 4017, mating GB/T 27 ends and ISO 4032 use catalog coarse pitch. Thread geometry assumes a single right-hand start, 60° flanks, flat roots and 0.04P radial tap allowance. The hub check intersects each thread at two azimuths in STEP. Pitch and phase are geometric checks only; neither these nor assembly clearance qualify a tolerance class. The service reports assumptions in `spec.json` and check rows for hubs and `report.json` for standard parts.

Pass [gear_pump.json](tests/fixtures/gear_pump.json) in the `design` field of `POST /build` for the fixed pump. `uv run pytest -q tests/test_gear_pump_rotors.py` reopens both this assembly and the original 36 mm rotor pair. It tests the reference backlash bracket separately from static interference and pin-hole alignment. The new pump retains the existing spur generator's root-fillet fallback; the test measures the exported teeth rather than assuming a fillet radius.

Pass [conveyor_drive.json](tests/fixtures/conveyor_drive.json) in the `design` field of `POST /build` for the fixed two-stage conveyor drive. Its motor and pin coupling share one axis; the countershaft and drum use parallel axes 100.15 and 250.3 mm away. `uv run pytest -q tests/test_conveyor_drive.py` rebuilds the assembly and reopens the STEP file to check shaft alignment, tooth counts and engagement, the Ø500 drum and screw locations. The `conveyor_*` families encode this layout only.

The `four_ear_hub_envelope` family describes the outside of a wheel flange and its four-ear mounting housing as a single reference solid. Supply `outer_diameter_mm`; `wheel_pitch_ratio` and `ear_pitch_ratio` are the respective pitch diameters divided by that diameter, and `neck_height_ratio` sets the exposed neck height on the same scale. Its axis and wheel face locate the envelope, not individual bearing races. The profile and access-hole pattern are illustrative; studs and the cover are not part of this solid.

For a visible round cover with an upright connector, mate the `hub_socket_cover` part's `mount` to the body's `cover_seat`. `cover_diameter_mm` scales the exterior; the connector shell has an open mouth but no inferred pins.

Mate four `wheel_stud_envelope` instances by `head_seat` to `stud_seats`, using the body's flange diameter as `flange_diameter_mm`. The heads seat on the pads; the smooth shanks project through the wheel face. Neither thread pitch nor press fit is inferred.

| Method | Path | Body / query | Returns |
|---|---|---|---|
| GET | `/health` | | standards and families |
| GET | `/standards` | `query`, `standard`, `limit` | matching standards with size tables |
| GET | `/candidates` | `query` keywords, exact `standard` or alias, exact `designation`, repeated family `interfaces`, `limit` (1–100; default 10) | `exact` identifier hits, `approximate` keyword hits, `total` before the limit, `truncated`; exact hits consume the limit first |
| GET | `/families` | | custom family param schemas |
| GET | `/rules` | | rule catalogue from `forgespec_geo/data/rules/*.json`: id, layer, kind, basis |
| GET | `/library` | `?standard=&key=` | standards library: catalogue, one standard with its rows, or one row by key |
| POST | `/analyze` | `{ design, images?, affectedPartIds? }` | `{ design, gaps, questions, errors, warnings, ready }` |
| POST | `/build` | `{ design, jobId? }` | `{ ok, jobId, bboxMm, files, bom, notes, design }`, or 409 `{ ok: false, gaps, errors }` for unresolved inputs or a part that generated no solid |
| POST | `/check` | `{ jobId }` | `{ checks }` (also written into `report.json`) |
| POST | `/jobs/{jobId}/input-view` | `{ azimuth, elevation, roll, alpha_input? }` (degrees, optional base64 isolated CAD PNG) | `{ png, silhouette }`: base64 orthographic render of the placed STL and normalized IoU/opening counts, or `null` for an unusable mask |
| GET | `/jobs/{jobId}/files/{name}` | | `model.glb`, `model.step`, `model.stl`, `report.json` |

`design` is the `DesignSpec` from `contract/api.ts`. `/analyze` recomputes every param that is not `user`: standard dimensions come from `forgespec_geo/data/standards.json`, derived params carry their rule (for example `ISO 273 medium: M6 -> 6.6`), and missing required params become gaps with suggested questions.

For an image measurement, put `{ imageId, box, axis }` in `Param.evidence` and send the corresponding `ImageRef` in `images`. Both the feature and the scale reference need an axis (`x` or `y`) and a box around the physical span in original pixels. A printed label's text box is not a scale. The reference supplies `lengthMm`, or for a `standard_part`, `standard`, `designation` and the dimension `field` to look up. For example, ISO 4017 M6 `width_across_flats` supplies 10 mm even if the observation suggests another length.

`Param.measurement.samples` records each image, both spans, the scale and the pixel error in mm. The error allows one pixel of rounding on each span; it does not bound lens distortion or a misidentified feature. Orthographic views use the ratio directly. Other views require a front-facing, coplanar reference (`planar: true`); without it the samples are kept as options for a required `survey.uncertain` confirmation and the param stays `missing`, never `measured`. A photo's scale always counts as low confidence: the observer's `planar` claim is not evidence that the scale lies in the measured plane.

A photographed `ruler` scales only after `POST /scale/verify` (`scale_check.py`) checks it against the original image; the harness calls it right after observation and stores the result as the reference's `check`. The reference's box must start and end on graduation lines, and `labelTexts` names the two observed texts printed at those ends. The pixels must show regular graduation lines along the span with both ends on a line and every graduation in between; the printed values and a printed `mm` or `cm` unit must give exactly one length whose graduation is 0.5 or 1 mm, and a stated `lengthMm` must equal it. The length comes from the printed values; equal spacing alone never fixes a unit. Covered: straight, axis-aligned rules and a caliper's main scale with dark or light lines, mm or half-mm graduations, printed values at both ends and a printed unit. Not covered, so they stay unverified: block scale bars without printed values, inch scales, tilted or curved rules and vernier readings. A ruler that fails or was never checked yields no sample; its reasons stay in `measurement.rejected` and a required `survey.scale_unverified` question asks for the size. The service intersects the sample intervals. Disjoint intervals raise `survey.conflict`; a half-width above the greater of 0.5 mm and 5% of the value also requires confirmation. These are screening thresholds, not manufacturing tolerances. A unique compatible standard or preferred value is `derived` with its rule. A pitch shared by two chain designations does not pick either chain. Builds and repeat analyses reuse the saved samples without needing the image files.

The endpoint readings and unit come from observation annotations, not independent OCR. They must share a text row next to the selected ticks. A unit legend beyond the endpoints counts only if regularly spaced ticks continue to its position on that same strip. Conflicting unit annotations on the row or competing numbers at an endpoint leave the ruler unverified. An `mm` legend does not by itself justify interpreting its numbers as centimetres.

With just one readable number, the verifier can count intervals if the number anchors a major tick on a unique continuous row and a printed pitch legend gives the size of a major or minor division. A lone number and evenly spaced lines do not distinguish a millimetre rule from a half-millimetre rule. The check records the anchor, pitch legend and interval count in its `basis`.

When a view is added, append its regions to the affected parameters' evidence. Send the normalized design with just the new `images` and their `affectedPartIds`. Only those parts refresh their pixel samples. Existing samples from other images stay with their regions, and the usual assembly rules still run on the whole design.

## Rules

- Standards: ISO 4762, ISO 4017, ISO 4032, ISO 7089, ISO 8734, ISO 15 (6001/6002), DIN 6885, DIN 471, migrated from `standards/*.json`. Clearance holes follow ISO 273 (medium series); counterbores for ISO 4762 follow DIN 974-1 with depth = head height + 0.5 mm.
- Custom families: `block`, `plate`, `flange`, `shaft`, `spacer`, `bracket`. Hole patterns: `corners`, `bolt_circle`, `per_leg` (bracket), and `match`, which cuts clearance holes along the screws that pass through the part. A spacer's `bore` takes screws like a hole.
- Gear families (`forgespec_geo/gears.py`, involute teeth from bd_warehouse, module from the GB/T 1357 first series): `spur_gear` (helical with `helix_angle_deg`), `internal_gear`, `rack`, `worm`, `worm_wheel`, `bevel_gear` (straight; approximate tooth form, flagged by the checks). A `mesh` mate between two `pitch` interfaces places the gear at the nominal centre distance with its teeth in phase; `angle` sets where it sits around the other gear. Each mesh mate gets a check (module, hand, ring size, pairing) that reports the centre distance and the minimum backlash of ISO/TR 10064-2, to be taken by the tooth thickness allowance.
- Mechanism families (`forgespec_geo/mechanisms.py`): `casing` (revolved shell), `blade_disk` (fan, compressor or turbine stage), `engine_block`, `crankshaft`, `piston`, `connecting_rod`, `camshaft`, `wheel`, `motor`, `gimbal`, `five_bar_leg`. `/families` lists their params and interfaces.
- Standards library (`forgespec_geo/data/library/L1..L5/*.json`, one file per standard, compiled on first use into `library.sqlite`, which git ignores; `forgespec_geo/library.py`): L1 holds GB/T 276, GB/T 292 (angular contact ball bearings), GB/T 301 (thrust ball bearings), GB/T 196, GB/T 1095, GB/T 1800.1, GB/T 894.1 and GB/T 1357, extracted from the Machinery Design Handbook (6th ed.) by `tools/handbook/extract.py`; every file records its handbook volume and pages, and rows that fail the extraction checks are marked `unverified` and never used. `standards.json` entries link to a library table with `library`, so ISO 15 now covers every GB/T 276 size, the standard parts GB/T 292 and GB/T 301 read every size of their tables (bearings are modelled as rings), and `thread()` reads coarse pitches up to M64 from GB/T 196.
- Standards database (`forgespec_geo/standards_db.py`, built with `uv run python -m forgespec_geo.standards_db build` into `data/standards.sqlite`, which git ignores): one SQLite file compiled from every handbook table (`data/handbook/`, candidates, including failed extractions as placeholders), layer-review decisions (`docs/handbook-review/layer-review.csv` when present), extraction issues, the curated library datasets and the rule library, with Chinese full-text search. The JSON and CSV files stay the reviewed source; the database is rebuilt from them. Not yet read by the build pipeline.
- Rule library (`forgespec_geo/data/rules/*.json`, loaded by `forgespec_geo/rules/`): declarative rules with a layer, a basis (GB/T first, ISO next to it, or handbook practice) and examples that run as tests. Derived params name their rule as `[rule id]`, and gaps they raise carry `ruleId`. Today it holds the engine layout inheritance, bolted joints, mounting faces and layout axes; see `docs/rules-library-plan.md`.
- Limits: lengths 0.1–5000 mm, thicknesses and walls up to 500 mm, counts per family (for example 2–120 blades, 1–16 cylinders); values outside raise a required conflict.
- Screw length: clamp length (all clamped parts, minus the counterbore) plus thread engagement (1.0d steel, 1.25d cast iron, 2.0d aluminium), or plus washers + nut + 2P for through bolts (nut fastened to the same part or mated to the screw), rounded up to the next preferred length.
- Quantities: screws get one per hole of the head-side part; nuts and washers follow their screws. The model's count is replaced and reported in `warnings`.
- Sources: model-proposed sizes are `default`. A design with `estimated: true` can use `TYPICAL_SIZES` for missing dimensions in an unscaled photo. These values remain `default`, never `measured`. User-supplied dimensions take precedence.
- Checks: valid BRep, bbox vs params, interference between placed bodies, screw/hole/counterbore fit, screw length, through-bolt length recomputed from the design, screw count vs holes, BOM vs placed bodies.

## Placement

Every interface is a list of frames (origin, z axis, x axis) in part-local coordinates. A mate puts the free instance's first frame of its interface onto the placed instance's frames: copy n goes to the n-th target frame, then `angle` rotates it about the shared z axis and `offset` moves it along z. `coincident` flips the free frame so the face normals oppose; `coaxial`, `revolute`, `prismatic` and `fastened` keep the directions. Screws seat on the counterbore floor or hole entry; nuts and washers stack on their screw below the clamped parts. The first custom instance is the root, and the analysis rejects any instance with no mate chain to it. Side faces (`left`, `right`, `front`, `back`) use x = up, so motors, legs and wheels mounted on either side stay upright.

## Exports

- GLB: metres, Y-up (glTF). Mesh nodes are named `<instanceId>`, or `<instanceId>#<n>` with n = 1..qty.
- STEP and STL: millimetres, Z-up. STEP product names are ASCII: the designation for standard parts (`ISO 4762 M6x20`) and `<name or id> (<family>)` for custom parts.
