# Image truth cases

`cases.json` holds the expected design separately from the upload. The runner sends just the image, with a neutral filename and no prompt. Read each case on its own; there is no combined photo/drawing accuracy score.

| Case | Input and truth | What it cannot establish |
|---|---|---|
| `flange-print` | Synthetic Ø120 drawing, six Ø11 holes on PCD 90. The printed bore reads Ø40. | The side view crops the boss-height label; it is not scored. |
| `block-sketch` | Synthetic sketch with jittered lines. Callouts specify 100 × 60 × 20, four M6 counterbores and 10 mm edge distance. | Four M6x20 screws are the expected assembly after recommended answers, not an observed screw length. |
| `shaft-scan` | Detail 8 from a [1914 machine drawing](https://www.flickr.com/photos/internetarchivebookimages/14777239422/), public domain. Printed 21 in × Ø1 in is 533.4 × Ø25.4 mm. | The two errors measure the envelope, not the taper-pin holes. |
| `socket-gallery` | Labelled crop of the repository's fastener gallery. The gallery spec is ISO 4762 M8x30, quantity one. | The label gives away the designation; this is not blind object recognition. |
| `screw-ruler` | Crop of [Diluvial's public-domain photograph](https://commons.wikimedia.org/wiki/File:M3_screw_and_6-32_UTS_screw_with_ruler_thread_pitch.png). The lower screw is nominal M3 with 0.5 mm pitch; the metric ruler is visible. | Nominal size is not a caliper measurement. The hex head has a Phillips recess. A generic hex bolt is a family-level proxy, not an exact standard or head-shape match. |
| `screw-no-ruler` | The same lower screw cropped with the ruler masked out. | No metric target in the event record. Even guessing M3 correctly is not a measurement. |

## Offline replay

From `geometry/`, run `uv run --frozen python -m pytest -q tests/test_survey.py ../harness/eval/images/test_replay.py`. From the repository root run `node --test harness/eval/images/score.test.mjs`. CI runs both without provider keys. Geometry's tests exercise cross-view conflicts, user overrides and standard-size snapping. The image replays send reviewed observations to the real `/analyze` endpoint; they do not test automatic extraction of those observations.

`regression.json` uses #100's reviewed `fixture`/`opposite` pairs. The diameter probe isolates the measurement rule; it does not reconstruct the objects. The drawing replay measures 40 mm from 160 px with a 480 px/120 mm reference; its opposite supplies the Ø120 text box without a calibrated span. The photo replay measures roughly 2.82 mm against nominal 3 mm. It keeps a low-confidence sample and a required gap because coplanarity is unknown. Removing the ruler yields no sample. Pixel uncertainty covers endpoint rounding, not systematic errors such as perspective.

For a new live failure, start with `node eval/capture.mjs SESSION_ID --class 'check failure' --expected '...'` in `harness/` on main. Inspect the private draft, strip identifiers, attach only redistributable evidence, then add a reviewed fixture and its opposite. Do not import user photos or live session transcripts into the repo.

## Relationship gate (#143)

Each case in `cases.json` declares `requirements` for the shared gate in `harness/eval/acceptance.mjs`. Only `block-sketch` shows more than one part, so it carries 14 relationships with values taken from the sketch callouts, not from the build: block extents 100 × 60 × 20, four screws, each screw axis 10 mm from the nearest end and side face, screw fit and no interference, each ±0.01 mm. The other five cases show a single part and mark their one relationship `notApplicable` with the reason. The gate never passes a case with zero required relationships, so those cases stay at engineering pass false; their dimensions are scored by the image truth table instead.

`block-sketch-design.json` is the design the live image session built at 079f341 (job `8cb7ad8beda0`): image observation, decomposition with evidence and recommended answers produced it, so the nominal case went through the real image path. `block-evidence.py` emits observations only; measured extents come from the exported STEP solids and screw positions from the placed nodes. From `geometry/`:

```sh
PYTHONPATH=. uv run --frozen python ../harness/eval/images/block-evidence.py nominal --job 8cb7ad8beda0 > /tmp/live.json   # the live job, if present
PYTHONPATH=. uv run --frozen python ../harness/eval/images/block-evidence.py wrong-edge > /tmp/wrong.json             # valid solids, holes at 15 mm
node ../harness/eval/acceptance.mjs <(jq '.[]|select(.id=="block-sketch")' ../harness/eval/images/cases.json) /tmp/wrong.json
```

Results at 16f1eb5 plus this change: the live job and the rebuilt nominal prove 14/14; `wrong-edge` builds valid, interference-free solids that pass every CAD check but contradicts all eight edge distances; `missing-mate` is refused by the build (unlocated screws), so all 14 stay unverified rather than passing. The live harness does not yet attach `build.acceptanceEvidence`, so `eval/run.mjs` still reports these requirements as unverified for live sessions.

## End-to-end run

With the integrated harness and geometry services running and provider spending approved, run from `harness/`:

```sh
REPEAT=1 CONC=1 node eval/run.mjs eval/images/cases.json /tmp/image-results.json
node eval/summarize.mjs /tmp/image-results.json
```

Set `ONLY` to comma-separated case IDs for a subset. `REPEAT` opens fresh sessions; the driver accepts recommended options at every clarification. Recommended values never close an image gap, so where an image-gap question offers to accept the modeled shape, the driver picks that option and records the gap ids in `acceptedIllustrative`; the summary shows the count next to the evidence style. The session row records model, runner checkout revision, rounds, tools, elapsed time, build/check outcome and reported cost. Use the same revision for service and driver. `usage.costUsd` counts the design provider at its reported list price; it does not meter vision calls. Missing cost is unknown, not zero.

Read the image table alongside those session metrics. It separates expected part types found and total types proposed, features, standard designation and root instance quantity, root mate and interference, printed token recall, final parameter error (including defaults), and each raw pixel sample's error before snapping. Token presence does not prove a callout was mapped to the right feature. Missing dimensions stay missing and reduce coverage; they are not zero error. Measurements retain the reference, image coordinates and low-confidence flag in JSON. The per-input verdict needs a paired `review:match`; a green CAD check or silhouette alone is insufficient.

Run at 079f341 (`results/images-079f341.json`, one session per case, $0.112 design cost): flange-print, block-sketch and socket-gallery built with zero failing checks and every scored dimension exact; flange-print and socket-gallery got a paired `review:match`. shaft-scan was planned as a rectangular plate and stopped on width and thickness questions. screw-ruler ended out of scope although the ruler is visible. screw-no-ruler asked for the designation without a measured scale, which is the expected stop. No case produced a raw pixel sample, so photo measurement is still unexercised end to end.

Historical evidence: three fresh sessions each on a flange drawing, mounting-block drawing and sketch reproduced the expected dimensions and passed the geometry checks (9/9 sessions, two designs). Those runs predate this scorer and the paired input review. Separate unscaled hub-photo runs built a default flange whose resemblance the owner rejected. Neither result measures real-photo accuracy.
