# Cold spur fixture review

The case is a fixed 125 mm, module 2.5, 20/80 external pair, not a duty-based selection. Fix the base; Z=0 is the split and Y=0 is the nominal gear midplane. The small gear is the driver. Define both shaft rotations by the right-hand rule about +Y. In mesh the model has one ideal rotational degree of freedom, with output/input = −20/80. A tooth-count ratio alone still exists for the disengaged control; it cannot establish transmission there.

The split plane seats the lid in Z, roll and pitch. Six M12 screws clamp the faces; clearance shanks do not positively locate the lid in X, Y or yaw. Split seats locate the bearing outer rings radially. Each shaft should rotate about its journal axis. Keys transmit torque between each shaft and hub but do not retain either axially. Neither shaft inner-ring retention nor lid dowelling is proved. Seal lands and lip contact are not axial stops.

The fixed/floating arrangement is a reviewer fixture assumption, not a handbook rule or a P17 requirement. On both shafts the −Y end has an outer-ring shoulder and 1 mm packing under the cap; the +Y ring can shift axially by 1 mm in the cold nominal cavity. Seat the bearing against the inboard shoulder by inserting toward Y=0. Fit the packing only at the fixed end, insert each cap from the outside, then approach the six split screws from +Z with a socket. Installability, cap fastening, tool swing and withdrawal are not proved by this sequence.

For the input +Y outer ring, signed nominal travel in mm is +41 (nearest outboard stop) −23 (shoulder) −17 (race width) = +1. The minimum is stop-low minus shoulder-high minus width-high; the maximum uses the opposite limits. No production deviations, temperatures or preload are specified. The manifest's 0.001 mm/degree bands bound numerical comparison only. Neither those bands nor the six sampled clamp paths are manufacturing limits, thread engagement ratings or bolt tension measurements.

Run `uv run pytest -q tests/test_p17_acceptance.py` from `geometry` with Node 24.2+ and the #144 gate installed in `harness/eval/acceptance.mjs` (or set `FORGESPEC_ACCEPTANCE_GATE` to its reviewed CLI path). The test builds the three assemblies using the normal service, exports STEP, measures solids without reading design inputs, then supplies the separate [reviewer manifest](../geometry/tests/fixtures/p17_spur_acceptance.json) and observations to #144. The fourth case supplies no observations. To inspect one packet, run `PYTHONPATH=. uv run python tools/p17_controls.py trapped /tmp/trapped.step` then `uv run python tools/p17_measure.py /tmp/trapped.step`.

| Control | Expected cold evidence |
|---|---|
| Positive | Six seated clamp paths, two keyed hubs, 125 mm centres, 20 mm overlap, both fixed outer rings at zero and both floating rings at 1 mm |
| Trapped | Extra packing on input +Y moves the stop to 40 mm and removes travel; output remains free |
| Displaced | Pinion and wheel move apart along Y; overlap is zero at unchanged shaft spacing |
| Missing | No tested relationship; no engineering pass |

All four remain partial. See #34, #120, #122, #131, #134 and #135 for broader work; this check does not provide thermal or tolerance analysis, full-cycle clearance, bearing life, rated strength or serviceability.
