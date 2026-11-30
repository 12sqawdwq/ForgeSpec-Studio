# Rule coverage

Which design principles the harness enforces, per layer of `docs/rules-library-plan.md`. Status:

- **data**: a rule in `geometry/forgespec_geo/data/rules/*.json`, with examples that run as tests.
- **code**: enforced, but still hard-coded in `geometry/forgespec_geo/analysis.py` or a family module; to be moved into data.
- **partial**: enforced for some cases only.
- **missing**: not enforced.

The basis column names the GB/T standard first and its ISO equivalent after it. "Handbook" marks design-handbook practice with no single standard clause. Standards tables still cite ISO and DIN only; the GB/T tables are not built yet.

## 1. Standard data

| Principle | Basis | Status |
|---|---|---|
| Metric thread basic sizes and pitches | GB/T 196, GB/T 193 / ISO 724 | data: 389 rows, coarse M1–M64 (library L1) |
| Socket head cap screws | GB/T 70.1 / ISO 4762 | code (ISO table) |
| Hex bolts and screws | GB/T 5782, GB/T 5783 / ISO 4014, ISO 4017 | partial: ISO 4017 only |
| Hex nuts | GB/T 6170 / ISO 4032 | code (ISO table) |
| Plain washers | GB/T 97.1 / ISO 7089 | code (ISO table) |
| Spring washers | GB/T 93 | missing |
| Parallel pins | GB/T 119.1 / ISO 2338 | partial: ISO 8734 only |
| Deep groove ball bearings | GB/T 276 / ISO 15 | data: 261 sizes (library L1) |
| Cylindrical and tapered roller bearings | GB/T 283, GB/T 297 | missing |
| Parallel keys and keyways | GB/T 1095, GB/T 1096 | keyways: 26 sizes (library L1); keys not wired into parts yet |
| Retaining rings | GB/T 894 (shaft), GB/T 893 (bore) | shaft rings: 77 sizes (library L1); not wired into parts yet |
| O-rings | GB/T 3452.1 | missing |
| Gear modules | GB/T 1357 / ISO 54 | data: 36 modules (library L1); no gear family yet |
| Standard sizes and preferred numbers | GB/T 2822, GB/T 321 | missing |
| Standard tolerance grades IT1–IT18 | GB/T 1800.1 / ISO 286-1 | data: 21 size ranges (library L1) |

## 2. Standard-part rules

| Principle | Basis | Status |
|---|---|---|
| Screw length from clamp length + thread engagement (steel 1d, cast iron 1.25d, aluminium 2d), next preferred length | Handbook | code |
| Through bolt length: clamp + washers + nut + 2P | Handbook | code |
| Bigger size when no standard length fits | Handbook | code |
| Tapped depth covers the threaded-in length | Handbook | code |
| Hole size follows the screw fastened to it | Design practice | code |
| Fits and tolerances for bores and shafts | GB/T 1800 / ISO 286 | partial: running clearance only |
| Property classes | GB/T 3098.1 / ISO 898-1 | partial: recorded, not checked |

## 3. Custom-part rules

| Principle | Basis | Status |
|---|---|---|
| Clearance holes, medium series | GB/T 5277 / ISO 273 | code (ISO 273 values) |
| Counterbores for socket head screws | GB/T 152.3 | code (DIN 974-1 values) |
| Hole edge distance and corner holes that fit the part | Handbook | code |
| Size and count limits per family | Design practice | code |
| Minimum wall, minimum feature size | Handbook | missing |
| General tolerances | GB/T 1804 / ISO 2768-1 | missing |
| Undercuts and grinding-wheel overrun grooves | GB/T 6403.5 | missing |
| Casting draft and uniform walls | Handbook | missing |
| Sheet metal bend radius, minimum flange, hole-to-bend distance | Handbook | missing |

## 4. Joint patterns

| Principle | Basis | Status |
|---|---|---|
| Bolted joint: clearance side and tapped side share size and layout | Design practice | data (engine joints), code (generic links) |
| Missing side of a known bolted joint is completed | Design practice | data (engine joints) |
| Nuts and washers placed on their screw's axis | Design practice | code |
| Rotor or wheel bore = shaft + running clearance | Handbook | code |
| Axial stack along a shaft or casing, in order, one stack per axis | Design practice | code |
| Prismatic joints only locate otherwise unlocated parts | Design practice | code |
| Slider-crank sweep without collision | Kinematics | code |
| Gear mesh: centre distance (z1+z2)·m/2, same module and pressure angle | GB/T 1357 | missing |
| Key, press fit, bearing seat with shoulder and ring | GB/T 1095, GB/T 1800 | missing |
| Belt, chain, hinge, slide rail | Handbook | missing |

## 5. Assembly schemes

| Scheme | Status |
|---|---|
| Inline engine layout: parts bolted to the block copy its layout | data |
| Mounting faces with one correct partner (pan, head, cover, caps) | data |
| Layout axes ignore model offsets (cams, crank) | data |
| Piston height, deck height at top dead centre, crank tail clearance | code |
| Bearing-supported shaft, bolted cover, gear stage, planetary stage, motor + coupling, lead-screw slide, hinged arm link | missing |

## Output

| Principle | Basis | Status |
|---|---|---|
| Sheet sizes, title block, parts list | GB/T 14689, GB/T 10609.1/.2 | missing |
| Views, line types, dimensioning | GB/T 4458.1, GB/T 4457.4, GB/T 4458.4 | missing |
| Simplified thread representation | GB/T 4459.1 | missing |
| Surface roughness, geometric tolerances | GB/T 131, GB/T 1182 | missing |
