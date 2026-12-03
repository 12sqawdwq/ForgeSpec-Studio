# Held-out baseline (2026-11-30, origin/main 8d88cf8, deepseek/deepseek-flash)

Command: `REPEAT=3 node eval/run.mjs eval/heldout.json eval/results/baseline-heldout.json`, then `node eval/summarize.mjs eval/results/baseline-heldout.json`. A session passes when it ends in phase `done` with zero failing checks. Every clarify round is answered with the recommended options.

The run was cut short. The DeepSeek account ran out of balance (HTTP 402) during the third round. Four sessions that hit the 402 are excluded, and three in-flight sessions (H2#3, H4#3, H7#2) were never recorded. That leaves 17 valid sessions. The later tuned run on 82e5c9c (engine/turbofan, `eval/tuned.json`) passed 5/6 with deepseek/deepseek-flash; its raw results are in `results/baseline-tuned.json`. The incomplete held-out run is not a trend baseline.

## Root causes behind the failing checks

These come from reading the transcripts. The table below the line is the mechanical tag count.

| root cause | example session |
|---|---|
| Missing part families: gears (spur, internal, planetary), housings and covers, linear rails and carriages, impellers, couplings, reducers. The model substitutes block, wheel or flange, so mesh, guidance and bores never line up. | H5-planetary#1 `77cf04e5` |
| Standards table too small: bearings 6206, 6307 and 6005 are missing (only 6001 and 6002 exist), keys only 6x6x28, no M20, no countersunk screws. The model asks the user to pick a substitute, then builds with a wrong bore. | H3-centrifugal-pump#1 `8e99fcf6` |
| Coaxial pile-up: motors, reducers and arm links all mate to one axis with no offset or side mount, so bodies overlap (litres of interference). | H2-robot-arm#1 `a27c592b` |
| Holed parts not cut for fasteners. Screws and bolts pass through a block or plate that has no hole at that spot, or a hole count differs from the screw count (`check:count`), or through bolts are far too short (clamp length 100–130 mm through a whole housing). | H1-reducer#1 `faffad10` |
| Copies without positions. A qty-n instance mates to a single-frame interface (bearings on one shaft axis, 4 sliders on 2 rails). This is rejected, and the model splits it badly or gives up. | H6-xy-stage#1 `f57be80c` |
| Clarify degenerates. Multi-param questions are rejected (`ask_multi_param_options`, 10/17 sessions). Recommended options from the generic scale heuristic are nonsensical (gear Ø4 mm, a bolt circle smaller than the bore), and accepting them loops until 7 rounds. | H5-planetary#1 `77cf04e5` |
| Schema drift: extra fields (`description`, `instances_note`, `why2`), truncated JSON, and dangling part/instance ids, each costing a decompose round. | H3-centrifugal-pump#1 `8e99fcf6` |
| `out_of_scope` misused as a free-text note ends the session with an error. | H4-bench-vise#1 `a6636562`, H3#3 `5c773ba3` |
| Engine families reused outside engines: the compressor uses engine_block, cylinder_head and a plate valve plate, and the head and valve plate interfere with the cylinder. | H7-air-compressor#1 `f3af9024` |

## Mechanical summary

| scenario | style | pass | outcomes | tool calls (median, max) | clarify rounds | minutes (median) |
|---|---|---|---|---|---|---|
| H1-reducer | detailed | 0/3 | checks_fail×3 | 48, 70 | 2 | 15.2 |
| H2-robot-arm | concept | 0/2 | checks_fail×2 | 22, 47 | 1 | 4.0 |
| H3-centrifugal-pump | detailed | 0/3 | checks_fail×2, error×1 | 38, 39 | 2 | 3.8 |
| H4-bench-vise | detailed | 0/2 | error×1, checks_fail×1 | 17, 28 | 3 | 1.0 |
| H5-planetary | detailed | 0/2 | clarify_loop×1, checks_fail×1 | 31, 38 | 1 | 2.8 |
| H6-xy-stage | concept | 0/2 | checks_fail×2 | 22, 28 | 0 | 6.4 |
| H7-air-compressor | concept | 0/1 | checks_fail×1 | 19, 19 | 2 | 5.7 |
| H8-quadcopter | concept | 0/2 | checks_fail×2 | 19, 21 | 1 | 5.6 |

**Total: 0/17 sessions pass (0%); scenarios with at least one pass: 0/8.**

| failure mode | sessions | where |
|---|---|---|
| outcome:checks_fail | 14 | H1-reducer#1 H1-reducer#2 H1-reducer#3 H2-robot-arm#1 H2-robot-arm#2 H3-centrifugal-pump#1 H3-centrifugal-pump#2 H4-bench-vise#2 H5-planetary#2 H6-xy-stage#1 H6-xy-stage#2 H7-air-compressor#1 H8-quadcopter#1 H8-quadcopter#2 |
| check:interference | 14 | H1-reducer#1 H1-reducer#2 H1-reducer#3 H2-robot-arm#1 H2-robot-arm#2 H3-centrifugal-pump#1 H3-centrifugal-pump#2 H4-bench-vise#2 H5-planetary#2 H6-xy-stage#1 H6-xy-stage#2 H7-air-compressor#1 H8-quadcopter#1 H8-quadcopter#2 |
| rejected:ask_multi_param_options | 10 | H1-reducer#1 H1-reducer#2 H1-reducer#3 H2-robot-arm#1 H2-robot-arm#2 H3-centrifugal-pump#1 H4-bench-vise#1 H4-bench-vise#2 H5-planetary#1 H6-xy-stage#1 |
| rejected:schema_violation | 7 | H1-reducer#2 H3-centrifugal-pump#1 H4-bench-vise#1 H5-planetary#1 H5-planetary#2 H6-xy-stage#1 H8-quadcopter#2 |
| rejected:unknown_interface | 7 | H1-reducer#2 H2-robot-arm#1 H3-centrifugal-pump#2 H3-centrifugal-pump#3 H6-xy-stage#2 H8-quadcopter#1 H8-quadcopter#2 |
| rejected:dangling_reference | 6 | H1-reducer#1 H1-reducer#2 H2-robot-arm#2 H3-centrifugal-pump#1 H3-centrifugal-pump#3 H5-planetary#2 |
| rejected:copies_without_positions | 6 | H2-robot-arm#1 H3-centrifugal-pump#1 H5-planetary#2 H6-xy-stage#1 H6-xy-stage#2 H8-quadcopter#2 |
| rejected:decompose_malformed | 5 | H1-reducer#1 H2-robot-arm#2 H3-centrifugal-pump#1 H5-planetary#1 H5-planetary#2 |
| rejected:unlocated_instances | 5 | H1-reducer#3 H3-centrifugal-pump#2 H4-bench-vise#1 H5-planetary#1 H8-quadcopter#1 |
| check:count | 4 | H1-reducer#1 H1-reducer#2 H1-reducer#3 H4-bench-vise#2 |
| rejected:fastened_without_fastener | 4 | H1-reducer#1 H1-reducer#2 H2-robot-arm#1 H3-centrifugal-pump#3 |
| rejected:tool_not_in_phase | 4 | H1-reducer#2 H1-reducer#3 H3-centrifugal-pump#1 H4-bench-vise#2 |
| check:through_bolt | 3 | H1-reducer#1 H1-reducer#2 H1-reducer#3 |
| rejected:set_derived_length | 3 | H1-reducer#1 H1-reducer#3 H6-xy-stage#1 |
| outcome:error | 2 | H3-centrifugal-pump#3 H4-bench-vise#1 |
| error:out_of_scope | 2 | H3-centrifugal-pump#3 H4-bench-vise#1 |
| rejected:out_of_scope_misuse | 2 | H3-centrifugal-pump#3 H4-bench-vise#1 |
| rejected:ask_unknown_gap | 2 | H4-bench-vise#2 H5-planetary#1 |
| outcome:clarify_loop | 1 | H5-planetary#1 |
| rejected:other | 1 | H5-planetary#2 |
| rejected:unsupported_standard | 1 | H5-planetary#2 |

Failing checks and errors per session:

- H1-reducer#1 (checks_fail, 48 tool calls): assembly:interference: housing_asm/cover ∩ input_asm/in_screw_thru#1 = 75.97 mm³; housing_asm/cover ∩ input_asm/in_screw_thru#2 = 75.97 mm³; housing_asm/cover ∩ input_asm/in_screw_thru#3 = 75.97 mm³; housing_asm/cover ∩ input_asm/in_screw_thru | input_asm/in_screw_blind_fastened:count: 4 screws for 16 holes in 闷盖.holes | mid_asm/mid_screw_a_fastened:count: 4 screws for 16 holes in 闷盖.holes | mid_asm/mid_screw_b_fastened:count: 4 screws for 16 holes in 闷盖.holes | output_asm/out_screw_thru_fastened:count: 4 screws for 8 holes in 透盖.holes | output_asm/out_screw_blind_fastened:count: 4 screws for 16 holes in 闷盖.holes | housing_asm/joint_bolt:through_bolt: M10x25 through bolt too short: 25 mm vs clamp 118 + washers 0 + nut 8.4 + 2P 3 = 129.4 mm
- H1-reducer#2 (checks_fail, 70 tool calls): assembly:interference: base ∩ in_asm/shaft = 23103.39 mm³; base ∩ in_asm/brg_l = 2823.90 mm³; base ∩ in_asm/cvr_l = 6123.87 mm³; base ∩ in_asm/cvr_r = 6123.87 mm³; base ∩ in_asm/cvr_screws#1 = 397.91 mm³; base ∩ in_asm/cvr_screws#2 = 739.04 mm | mid_asm/b11:count: 4 screws for 24 holes in 轴承端盖（闷盖/透盖）.holes | out_asm/c9:count: 4 screws for 24 holes in 轴承端盖（闷盖/透盖）.holes | bolt_m10s:through_bolt: M10x80 through bolt too short: 80 mm vs clamp 120 + washers 0 + nut 8.4 + 2P 3 = 131.4 mm
- H1-reducer#3 (checks_fail, 41 tool calls): assembly:interference: housing/lower_housing ∩ housing/housing_nut#1 = 1198.44 mm³; housing/lower_housing ∩ housing/housing_nut#2 = 1198.44 mm³; housing/lower_housing ∩ housing/housing_nut#3 = 1198.44 mm³; housing/lower_housing ∩ housing/housi | housing/bolt_in_lower:count: 8 screws for 4 holes in 下箱座.holes | screw_in_cover:count: 6 screws for 36 holes in 轴承端盖（闷盖/透盖）.holes | housing/housing_bolt:through_bolt: M10x60 through bolt too short: 60 mm vs clamp 100 + washers 0 + nut 8.4 + 2P 3 = 111.4 mm
- H2-robot-arm#1 (checks_fail, 47 tool calls): assembly:interference: arm_base/base_block ∩ arm_base/waist_reducer = 219911.49 mm³; arm_base/turret ∩ arm_arm/shoulder_reducer = 190851.75 mm³; arm_base/turret ∩ arm_arm/upper_arm = 912677.10 mm³; arm_arm/shoulder_shaft ∩ arm_arm/shoulder_mot
- H2-robot-arm#2 (checks_fail, 22 tool calls): assembly:interference: base_group/j1_reducer ∩ upper_group/j2_motor = 1196946.80 mm³; base_group/j1_motor ∩ upper_group/j2_motor = 619914.77 mm³; base_group/j1_shaft ∩ upper_group/j2_motor = 185966.71 mm³; base_group/waist ∩ upper_group/j2_mot
- H3-centrifugal-pump#1 (checks_fail, 38 tool calls): assembly:interference: base ∩ motor_foot_bolt#1 = 2650.97 mm³; base ∩ motor_foot_bolt#2 = 2650.97 mm³; base ∩ motor_foot_bolt#3 = 2650.97 mm³; base ∩ motor_foot_bolt#4 = 2650.97 mm³; pump_body/casing ∩ pump_rotor/impeller = 5983.19 mm³; pump_b
- H3-centrifugal-pump#2 (checks_fail, 39 tool calls): assembly:interference: casing_body ∩ motor = 617889.45 mm³; casing_cover ∩ motor = 962505.45 mm³; pump_shaft ∩ impeller_nut = 4393.04 mm³; pump_shaft ∩ bearing_front = 4021.24 mm³; pump_shaft ∩ bearing_rear = 4021.24 mm³; pump_shaft ∩ motor = 
- H3-centrifugal-pump#3 (error, 19 tool calls): error: 不在设计范围内：x
- H4-bench-vise#1 (error, 17 tool calls): error: 不在设计范围内：重新提交分解（修正钳口板 M6 螺钉的连接与孔组，消除 M12/M6 孔规格冲突） | open gap base_body:hole_size:conflict: 螺钉 M6 与 固定钳身底座 的孔规格 M12 不一致 | open gap screw_m6_fixed:thread_into:missing: M6 内六角沉头螺钉（固定钳口） 拧入什么零件未知，决定螺钉长度（夹紧长度 90 mm + 旋合长度） | open gap screw_m6_move:thread_into:missing: M6 内六角沉头螺钉（活动钳口） 拧入什么零件未知，决定螺钉长度（夹紧长度 73.5 mm + 旋合长度）
- H4-bench-vise#2 (checks_fail, 28 tool calls): assembly:interference: fixed_base ∩ moving_jaw_plate = 12807.97 mm³; fixed_base ∩ jaw_screw_moving#2 = 1334.08 mm³; fixed_jaw_face ∩ fixed_jaw_plate = 8214.60 mm³; moving_jaw ∩ nut = 28274.33 mm³; moving_jaw ∩ bench_bolt#1 = 3.21 mm³; moving_j | m_jaw_screws_moving:count: 2 screws for 4 holes in 活动钳口板.holes | m_jaw_screws_moving_jaw:count: 2 screws for 4 holes in 活动钳身钳口座.holes
- H5-planetary#1 (clarify_loop, 38 tool calls): open gap ring_gear:bolt_circle_diameter_mm:conflict: 孔到外缘距离 3.5 mm 不足 3.6 mm；孔到中心孔距离 3.5 mm 不足 3.6 mm | open gap input_cover:thickness_mm:missing: 输入端盖 缺少必填参数：厚度 | open gap input_cover:bore_diameter_mm:missing: 输入端盖 缺少必填参数：中心孔直径 | open gap input_cover:bolt_circle_diameter_mm:missing: 输入端盖 缺少必填参数：孔分布圆直径 | open gap output_cover:outer_diameter_mm:missing: 输出端盖 缺少必填参数：外径 | open gap output_cover:thickness_mm:missing: 输出端盖 缺少必填参数：厚度 | open gap output_cover:bore_diameter_mm:missing: 输出端盖 缺少必填参数：中心孔直径 | open gap output_cover:bolt_circle_diameter_mm:missing: 输出端盖 缺少必填参数：孔分布圆直径 | open gap carrier:bore_diameter_mm:missing: 行星架 缺少必填参数：中心孔直径 | open gap carrier:hole_size:missing: 行星架 缺少必填参数：孔对应螺纹规格 | open gap carrier:hole_count:missing: 行星架 缺少必填参数：孔数 | open gap carrier:bolt_circle_diameter_mm:missing: 行星架 缺少必填参数：孔分布圆直径 | open gap output_shaft:length_mm:missing: 输出轴 缺少必填参数：长度 | open gap planet_pin:diameter_mm:missing: 行星轮销轴 缺少必填参数：直径 | open gap planet_pin:length_mm:missing: 行星轮销轴 缺少必填参数：长度
- H5-planetary#2 (checks_fail, 31 tool calls): assembly:interference: ring_gear ∩ screw#1 = 263.15 mm³; ring_gear ∩ screw#2 = 263.15 mm³; ring_gear ∩ screw#3 = 263.15 mm³; ring_gear ∩ screw#4 = 263.15 mm³; ring_gear ∩ screw#5 = 263.15 mm³; ring_gear ∩ screw#6 = 263.15 mm³; in_cover ∩ out_s
- H6-xy-stage#1 (checks_fail, 28 tool calls): assembly:interference: lower/l_base ∩ lower/l_coupling = 3084.26 mm³; lower/l_base ∩ lower/l_motor_bolt#1 = 263.15 mm³; lower/l_base ∩ lower/l_motor_bolt#2 = 263.15 mm³; lower/l_base ∩ lower/l_motor_bolt#3 = 263.15 mm³; lower/l_base ∩ lower/l_
- H6-xy-stage#2 (checks_fail, 22 tool calls): assembly:interference: module_x/rail_a ∩ module_x/rail_b = 120329.37 mm³; module_x/rail_a ∩ module_x/carriage_a#1 = 13445.82 mm³; module_x/rail_a ∩ module_x/carriage_a#2 = 13445.82 mm³; module_x/rail_a ∩ module_x/carriage_a#3 = 13445.82 mm³; m
- H7-air-compressor#1 (checks_fail, 19 tool calls): assembly:interference: cyl ∩ head = 28467.66 mm³; cyl ∩ vplate = 4319.69 mm³; head ∩ vplate = 2516.46 mm³
- H8-quadcopter#1 (checks_fail, 19 tool calls): assembly:interference: top_plate ∩ motor#1 = 1213.35 mm³; top_plate ∩ motor#2 = 1213.35 mm³; top_plate ∩ motor#3 = 1213.35 mm³; top_plate ∩ motor#4 = 1213.35 mm³; top_plate ∩ landing_leg_right = 96.00 mm³; top_plate ∩ screw_top#1 = 32.52 mm³; 
- H8-quadcopter#2 (checks_fail, 21 tool calls): assembly:interference: bottom_plate ∩ leg_screws#1 = 14.24 mm³; bottom_plate ∩ leg_screws#2 = 14.24 mm³; bottom_plate ∩ leg_screws#3 = 14.24 mm³; bottom_plate ∩ leg_screws#4 = 14.24 mm³; bottom_plate ∩ leg_screws#5 = 14.24 mm³; bottom_plate ∩ 

Excluded 4 session(s) the model provider failed: H5-planetary#3 H6-xy-stage#3 H7-air-compressor#3 H8-quadcopter#3

## Metric history

| commit | model | cohort | sessions | scored | core_match | rounds | build_rate | check_rate | tools | usd | decomposition | evidence_rate | annotated | correct | tested | required |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 82e5c9c7f97aebb333a78bf89c0053ece8ed69fe | deepseek/deepseek-flash | 088a71324f35b63f | 6 | 5 | 1 | 2 | 1 | 0.996441 | 12.666667 | 0.03746 | 1 | 0.514019 | 5 | 55 | 55 | 107 |
