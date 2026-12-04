# Image truth cases

`cases.json` holds the expected design separately from the upload. The runner sends just the image, with a neutral filename and no prompt. Read each case on its own; there is no combined photo/drawing accuracy score.

| Case | Input and truth | What it cannot establish |
|---|---|---|
| `flange-print` | Synthetic Ø120 drawing, six Ø11 holes on PCD 90. The printed bore reads Ø40. | The side view crops the boss-height label; it is not scored. |
| `block-sketch` | Synthetic sketch with jittered lines. Callouts specify 100 × 60 × 20, four M6 counterbores and 10 mm edge distance. | Four M6x20 screws are the expected assembly after recommended answers, not an observed screw length. |
| `shaft-scan` | Detail 8 from a [1914 machine drawing](https://www.flickr.com/photos/internetarchivebookimages/14777239422/), public domain. Printed 21 in × Ø1 in is 533.4 × Ø25.4 mm. | The two errors measure the envelope, not the taper-pin holes. |
| `block-plain` | Control: the `block-sketch` drawing with the callout replaced by `4×Ø6.6 thru, counterbore Ø11×6.5`. No fastener is drawn or named, so the expected result is the block alone. | Guards against adding fasteners for every hole; it does not test hidden fasteners. |
| `socket-gallery` | Labelled crop of the repository's fastener gallery. The gallery spec is ISO 4762 M8x30, quantity one. | The label gives away the designation; this is not blind object recognition. |
| `screw-ruler` | Crop of [Diluvial's public-domain photograph](https://commons.wikimedia.org/wiki/File:M3_screw_and_6-32_UTS_screw_with_ruler_thread_pitch.png). The lower screw is nominal M3 with 0.5 mm pitch; the metric ruler is visible. | Nominal size is not a caliper measurement. The hex head has a Phillips recess. A generic hex bolt is a family-level proxy, not an exact standard or head-shape match. |
| `caliper.jpg` (replay only) | [User:cav's public-domain photograph](https://commons.wikimedia.org/wiki/File:Calibro_di_plastica_con_rondella_1.jpg) of a plastic caliper and a washer, SHA-1 `ab3cf838f526c8307c23f106cefc9c3c4ff6715c`. The main scale prints cm values and `cm`, with mm graduations. | No measured washer size exists; the replay scores a printed scale interval, not an object. |
| `screw-no-ruler` | The same lower screw cropped with the ruler masked out. | No metric target in the event record. Even guessing M3 correctly is not a measurement. |

## Offline replay

`checker-card.jpg` is a half-size JPEG derivative of [Clément Bucco-Lechat's second SD-card photograph](https://commons.wikimedia.org/wiki/File:Micro_SDCard,_SDCard_and_1_CHF_coin_with_size_2.jpg), [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/), distributed here under the same license. The live probe uploaded both original photographs, not the derivative, as `input.jpg`. The brief requested the larger card's horizontal width; the [SD Association's 24 mm width](https://www.sdcard.org/developers/sd-standard-overview/capacity-sd-sdhc-sdxc-sduc/) was used only for scoring. The verifier locates the two-row checker cells in the original pixels and requires a metric total transcribed at the right end. The numeral must agree with the number of cells and the complete strip must be visible. This is not independent OCR or a coplanarity check.

| Original by Clément Bucco-Lechat (both CC BY-SA 4.0) | Session | Horizontal card width vs nominal 24 mm | Provenance |
|---|---|---|---|
| [Bar below](https://commons.wikimedia.org/wiki/File:Micro_SDCard,_SDCard_and_1_CHF_coin_with_size_2.jpg) | `2f4ce9cb-a2a1-468b-8e5e-b1de50f28c90` | 484 px / 2045 px × 100 mm = 23.67 mm (−1.39%) | Observer supplied the feature and x axis; projected sample, low confidence, param missing. |
| [Bar above](https://commons.wikimedia.org/wiki/File:Micro_SDCard,_SDCard_and_1_CHF_coin_with_scale.jpg) | `310b3e5f-8fea-4196-93f5-b3b86cc5dea1` | 489 px / 1912 px × 100 mm = 25.58 mm (+6.56%) | Planner supplied x, absent from the observed body. Not independent feature-axis evidence. Projected sample, param missing. |

The baseline bar-below upload `e00cf69e` had the correct feature axis but rejected the single total as an invalid pair of end numerals. Bar-above baseline `fab2ff46` timed out. Neither new run received answers. The two views share the subject and photographer. Perspective and edge localization affect the result; pixel rounding alone is not an accuracy bound.

Two independent originals used for the local-row probe were [Marek M's Toshiba xD card](https://commons.wikimedia.org/wiki/File:TOSHIBA_xD-Picture_Card_M_1GB.jpg) (CC BY-SA 3.0, ruler by Masur) and [Maasaak's coin beside a ruler](https://commons.wikimedia.org/wiki/File:Eurone_lepaleht.jpg) (CC BY-SA 4.0). The targets were the card's horizontal outside width and the coin's vertical diameter, respectively. Score against the [25 mm xD card width](https://lowendmac.com/2002/xd-picture-cards/) and the [ECB's 23.25 mm diameter](https://www.ecb.europa.eu/euro/coins/common/html/index.en.html) only after the run. Neither nominal belongs in the filename, brief or clarification. Confirming a ruler unit does not prove coplanarity.

From `geometry/`, run `uv run --frozen python -m pytest -q tests/test_survey.py tests/test_scale_check.py ../harness/eval/images/test_replay.py`. From the repository root run `node --test harness/eval/images/score.test.mjs`. CI runs both without provider keys. Geometry's tests exercise cross-view conflicts, user overrides and standard-size snapping. The image replays send reviewed observations to the real `/analyze` endpoint; they do not test automatic extraction of those observations.

`../regression.json` holds two image-plan cases from live sessions: `image-callout-fastener-dropped` (c94dc4b2's block-only plan for the ISO 4762 callout, opposite e16b1a43's plan with four screws) and `image-unobserved-box-loop` (b1abe4a3's dimension-line boxes repeated five times end the run; opposite the same plan citing only observed boxes builds the block alone). Both fail on 4f6e6d2 and pass after a002c52. `block-sketch` and `block-plain` are also annotated in `../decomposition.json`; whether the screws are delivered is left unknown for `block-sketch`, so #101's decomposition score neither requires nor penalizes them.

Photo measurement end to end is still unproven. The two saved live sessions on `ruler.png` (real vision output, replayed through production `/analyze`, no new vision call) produce no measured sample. The ruler reference boxes the whole ruler with no tick-to-tick span or `lengthMm`, and the screw has no span box. `16198bff` correctly stops in clarify with the size gaps open. `cb31a50d` ended out of scope, which `photo-with-ruler-out-of-scope` in `../regression.json` now refuses for a photo with a mechanical feature (any kind except `body` or `other`) outside every scale-reference box. Its controls keep the exit for a photo of the ruler alone and for a feature that lies inside the ruler box. `ruler.png` also cannot close the gap on its own: its truth is a nominal M3, not a measured value, and the ruler's coplanarity with the screw is unknown.

`../regression.json` case `photo-ruler-part-evidence-loop` replays session `5a9ca88f` (PAS FindID 133196 from Wikimedia Commons, CC BY-SA 2.0; the photo is not in the repository, only its reviewed observation). Its five recorded plans cite the body box only on `outer_diameter_mm`, never on the part, so they are still refused as recorded; the rejection now names `parts[0].evidence` and the boxes the params cite. The accepted opposite is a simulated correction with part evidence added, not a recorded model reply: its gap cites the ruler box and the session stays in clarify with nothing measured. Controls refuse a box one pixel off, the ruler box as part or param span, and a box under an unknown image id. Without a scale reference, the ruler gap is refused. A spacer-family variant measures nothing without a scale length, nothing with a claimed 20 mm span, and nothing when the observer also claims `planar`, because none of these unchecked spans passed the pixel check; that 20 mm span is a constructed reading of the scale, not a model output. The model chose a rectangular `plate` family, which has no outer diameter, so in the recorded plan's family the diameter is dropped. The recorded plan also gave the diameter span no axis, so it could not have been measured.

`regression.json` uses #100's reviewed `fixture`/`opposite` pairs. The diameter probe isolates the measurement rule; it does not reconstruct the objects. The drawing replay measures 40 mm from 160 px with a 480 px/120 mm reference; its opposite supplies the Ø120 text box without a calibrated span. Photographed rulers are checked against the image pixels first (see `geometry/README.md`). The `ruler.png` replay used to measure about 2.82 mm from the annotated 10 mm span; it now yields no sample, because the ruler prints only `1` at the 10 mm graduation and nothing at the 0 end, so the span has no printed basis. `photo-caliper-printed-scale` is the verified positive: the span between the printed 2 and 7 cm values passes (50 graduations of 1 mm) and scales the printed 8 to 13 cm interval to 51.04 mm against 50, because 8 to 13 spans 406.0 px against 397.7 px for 2 to 7 on this photo. That sample is only offered for confirmation. Its opposite reports the printed 2 to 4 cm span as 30 mm and gets no sample. Removing the ruler yields no sample. The text boxes, span boxes and `labelTexts` in these replays and in `geometry/tests/test_scale_check.py` are hand annotations standing in for vision output; no vision model ran on them.

The same wrong readings through `/analyze` with the observer claiming `planar: true`, before (`b353c18`) and after the pixel check:

| Reading | Before | After |
|---|---|---|
| printed 2→7 cm, observer says 50 mm | measured 51.01 | missing; sample 51.04 for confirmation |
| no printed unit, observer says 50 mm | measured 51.01 | missing, `survey.scale_unverified` |
| printed 2→4 cm reported as 30 mm | measured 77.09 | missing, `survey.scale_unverified` |
| whole caliper box reported as 20 mm | measured 5.58 | missing, `survey.scale_unverified` |
| span end 4 px off a graduation | measured 50.50 | missing, `survey.scale_unverified` |
| `ruler.png`, one printed value, says 10 mm | measured 2.82 | missing, `survey.scale_unverified` |

The pixel test file adds a misread pairing (an end value two graduations or more away), the same text cited twice, and graduations covered by a patch painted in memory. Pixel uncertainty covers endpoint rounding, not systematic errors such as perspective.

For a new live failure, start with `node eval/capture.mjs SESSION_ID --class 'check failure' --expected '...'` in `harness/` on main. Inspect the private draft, strip identifiers, attach only redistributable evidence, then add a reviewed fixture and its opposite. Do not import user photos or live session transcripts into the repo.

## Relationship gate (#143)

Each case in `cases.json` declares `requirements` for the shared gate in `harness/eval/acceptance.mjs`. Only `block-sketch` shows more than one part, so it carries 14 relationships with values taken from the sketch callouts, not from the build: block extents 100 × 60 × 20, four screws, each screw axis 10 mm from the nearest end and side face, screw fit and no interference, each ±0.01 mm. The other five cases show a single part and mark their one relationship `notApplicable` with the reason. The gate never passes a case with zero required relationships, so those cases stay at engineering pass false; their dimensions are scored by the image truth table instead.

Each block-sketch requirement also has a `measure` probe: what to measure (a placed solid's extent, a screw count, a screw axis's distance to the base solid's faces, or a pass/fail check), selected by part family or standard rather than by the model's part ids. `eval/run.mjs` sends only the requirement ids and probes with the new session; expected values stay in the manifest. After each check the harness asks geometry (`POST /jobs/:id/measure`) to measure that job and returns the result as `build.acceptanceEvidence`, with the job id in each source. Any re-analysis or refused build clears it, so a changed design never shows the previous job's evidence. A probe that cannot be measured is reported as missing.

Replay without model or vision calls: the saved image session (`e16b1a43`, built at 079f341) on a copy of the session database, harness with `FORGESPEC_VISION=off`, real geometry service. `POST /api/sessions/:id/build` accepts the same `acceptance` field for a saved session. Nominal: new job, 14/14 proven. After `POST /params` sets `edge_distance_mm` 15, evidence is gone until the rebuild; the new job's valid, interference-free solids contradict all eight edge distances. A clone of that session with the mates removed is refused (409, unlocated screws) and keeps no evidence, so all 14 stay unverified instead of inheriting the previous job's proof.

A live `ONLY=block-sketch` run with these probes (session `c94dc4b2`, $0.014) passed the legacy check gate but built only the block: extents 3/3 and interference proven, screw count contradicted (0 of 4), edge distances and fit unverified because no screw was placed; engineering pass false, 5/14 relationships tested.

Missing screws, traced on the saved session `c94dc4b2`: the observation read four holes and the callout `4×M6 counterbored (ISO 4762)` and no fastener (none is drawn), so nothing was lost there. All four recorded decompose calls planned only the block, while `e16b1a43` on the same image planned four ISO 4762 screws. The callout says which screw the holes fit, not that screws are delivered, so the intent is ambiguous. Decompose now accepts a plan that includes those fasteners, or one with an imageGap citing the callout that asks whether they are delivered (the session then stops in clarify), and skips the rule when the brief asks for the body alone (`只做块体`, `body only`). Fastener names come from the standards table, not from the case truth or the probes. The `block-sketch` truth of four screws therefore holds only when that clarification includes them.

Repeated unobserved boxes, traced on the saved sessions `b1abe4a3` (35 decompose calls) and `ff6a2dce` (12): the model cited dimension-line spans with an axis, such as `[119,88,524,92] axis x` for the 100 mm arrow, which observation never reported (it reports body, hole and text boxes). The rejection named neither the valid boxes nor that a printed dimension needs only its text box. Rejections now list the observed regions and say so, and the same rejection five times in a row ends the session with that reason instead of drawing a box. Replaying the recorded calls through the current tool: `b1abe4a3` stops at call 9, `ff6a2dce` still reaches its plan at call 12, and the three sessions that planned screws are still accepted. The replays reuse the model's original arguments, so they show the stop and the routing, not whether the new message helps the model correct itself; that rate is unmeasured.

Two runs ended in observe. `texts[6].measures` was an empty string on a text where `measures` is optional; it is now treated as absent. A reply without `view.confidence` still fails observe after three attempts. The raw replies were not stored, so which text carried the empty field is not confirmed.

New sessions before these changes (`results/images-block-callout.json`, three each): `block-sketch` 2/2 completed sessions planned four screws and proved 14/14; `block-plain` 2/2 built the block alone, zero standard parts, 4/4. One session of each ended in observe. `block-plain` took 11 and 34 rejected decompose calls ($0.056 and $0.181).

`block-sketch-design.json` is the design the saved session `e16b1a43` built (job `8cb7ad8beda0`). From `geometry/`, `block-evidence.py` runs the same probes without the harness:

```sh
PYTHONPATH=. uv run --frozen python ../harness/eval/images/block-evidence.py wrong-edge > /tmp/wrong.json   # also nominal, missing-mate
node ../harness/eval/acceptance.mjs <(jq '.[]|select(.id=="block-sketch")' ../harness/eval/images/cases.json) /tmp/wrong.json
```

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

### Live photo probe on main `b873f3e` and the ruler-observation branch

Each run used `POST /api/sessions`, one original photo (or the existing masked control), a neutral filename and the same brief requesting only visible dimensions. No answers, truth values, candidate boxes or plan edits were supplied. The observer was `qwen3.8-flash`. Session IDs identify runs, not portable fixtures.

| Input | Live outcome |
|---|---|
| `caliper.jpg`, baseline `5149c0d1` | The observer cited slider markings `0.05mm` and `128in` as the endpoints of a claimed 150 mm span. The verifier rejected them. The washer feature had no axis. |
| `unscaled.png`, baseline `643cf7aa` | No ruler, no texts, no measured parameter. Defaults in the plan are not measurements. |
| `caliper.jpg`, revised instructions `35a791e7`, then `62dcc116` | The first observer returned numeral strings rather than text indices. After allowing unique literal matches and asking explicitly for a feature axis, the last observation read `0`, `15`, `cm`, but cited a strip with 12.73 px spacing, not the metric row (about 8 px). Neither proposed endpoint was on a tick. Still no washer axis or verified scale. |
| [PAS 414923](https://commons.wikimedia.org/wiki/File:Disc_(FindID_414923).jpg), `9a55d08b` | The catalogue records outer diameter 21.4 mm. The observer found `2`, `3` and `METRIC`; the latter specifies neither mm nor cm. The object is oblique and behind the ruler; its visible chord is not the recorded diameter. No sample. |
| [DigitalCaliperEuro](https://commons.wikimedia.org/wiki/File:DigitalCaliperEuro.jpg), `5f1eccb2` | The independent LCD reading visible to the scorer is 25.75 mm. Vision transcribed 25.75; the plan used it as `user` for two plate dimensions. No user gave this number, and the main-scale check failed: `mm/inch` is a selector, not a row unit. Transcription of the display is not automatic measurement from the graduation and object spans. |

The photo gate remains open. A correct numeral transcription does not fix a mislocalized graduation row. Do not snap these endpoints to nearby ticks on the other row or infer coplanarity from the observer's flag.
