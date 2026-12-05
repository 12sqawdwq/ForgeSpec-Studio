// Seeds one built session per gallery item into its own store and serves them, so the workbench
// (FORGESPEC_MOCK=0, proxied here) renders each with the real geometry service. No model calls:
// every item is a fixed DesignSpec that goes through analyze -> build -> check like a user build.
// Writes <out>/manifest.json: [{ category, slug, label, sessionId, ok, failed }].
import { mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { join, resolve } from "node:path";
import { serve } from "@hono/node-server";
import type { DesignSpec, Mate as ContractMate } from "../../contract/api.ts";
import { GeometryClient } from "../src/core/geometry.ts";
import { DesignSession, newInternal, newState } from "../src/core/loop.ts";
import { loadModelRoles } from "../src/core/model.ts";
import { createApp } from "../src/server.ts";
import { Store } from "../src/core/store.ts";

type Part = DesignSpec["parts"][number];
type Mate = [a: string, b: string, type: ContractMate["type"], extra?: Partial<Pick<ContractMate, "a" | "b" | "angle" | "offset">>];

const custom = (id: string, family: string, params: Record<string, number | string>): Part =>
  ({ id, name: id, kind: "custom", family, material: "steel", interfaces: [],
     params: Object.entries(params).map(([name, value]) => ({ name, label: name, value, source: "user", required: false })) });
const std = (id: string, standard: string, designation: string, attributes?: Record<string, string>): Part =>
  ({ id, name: `${standard} ${designation}`, kind: "standard", family: "", interfaces: [], params: [],
     standard: { standard, designation, attributes } });

function spec(name: string, parts: Part[], instances: [id: string, partId: string][] = parts.map((p) => [p.id, p.id]), mates: Mate[] = []): DesignSpec {
  return {
    name,
    assembly: {
      id: "asm", name,
      instances: instances.map(([id, partId]) => ({ id, partId, qty: 1 })),
      mates: mates.map(([a, b, type, extra], n) => ({ id: `m${n}`, a: { instanceId: a, interface: "pitch" }, b: { instanceId: b, interface: "pitch" }, type, ...extra })),
    },
    parts,
  };
}

const one = (p: Part) => spec(p.name, [p]);
// A rack fixed by M6 screws from below into its tapped holes (five at 100 mm), meshed by a pinion.
function rackDrive(): DesignSpec {
  const d = spec("rack and pinion", [custom("rack", "rack", { module_mm: 2, teeth: 80, face_width_mm: 20, height_mm: 20, screw_size: "M6" }),
    custom("pinion", "spur_gear", { module_mm: 2, teeth: 25, face_width_mm: 20 }), std("screw", "ISO 4762", "M6x10")],
    undefined, [["rack", "pinion", "mesh"], ["screw", "rack", "fastened", { a: { instanceId: "screw", interface: "thread" }, b: { instanceId: "rack", interface: "holes" } }]]);
  d.assembly.instances.find((i) => i.id === "screw")!.qty = 5;
  return d;
}
// Named-interface mates and instance quantities for the fastener joints.
const at = (a: string, ai: string, b: string, bi: string, type: ContractMate["type"]): Mate => [a, b, type, { a: { instanceId: a, interface: ai }, b: { instanceId: b, interface: bi } }];
// A nut placed along a lead screw: offset from the screw's end, a whole number of pitches from the thread start.
const slide = ([a, b, type, extra]: Mate, offset: number): Mate => [a, b, type, { ...extra, offset }];
function withQty(d: DesignSpec, qty: Record<string, number>): DesignSpec {
  for (const i of d.assembly.instances) i.qty = qty[i.id] ?? i.qty;
  return d;
}
const corners = (extra: Record<string, number | string>) => ({ hole_pattern: "corners", ...extra });
// A cast iron block with M10 tapped holes, a 20 mm cover and four GB/T 898 studs with nuts and washers.
function studJoint(): DesignSpec {
  const block = { ...custom("block", "block", corners({ length_mm: 120, width_mm: 80, height_mm: 40, hole_size: "M10", hole_type: "tapped", edge_distance_mm: 15 })), material: "HT200 铸铁" };
  return withQty(spec("stud joint", [block, custom("cover", "plate", corners({ length_mm: 120, width_mm: 80, thickness_mm: 20, hole_size: "M10", edge_distance_mm: 15 })),
    custom("stud", "stud_joint", { thread_size: "M10", screw_in_material: "cast_iron", clamp_thickness_mm: 20 })], undefined,
    [at("cover", "bottom", "block", "top", "coincident"), at("stud", "axis", "block", "holes", "coaxial")]), { stud: 4 });
}
// Two plates located by two GB/T 117 8x40 taper pins and held by four M8 screws.
function pinnedPlates(): DesignSpec {
  const plate = (id: string, extra: Record<string, number | string>) =>
    custom(id, "plate", corners({ length_mm: 120, width_mm: 80, thickness_mm: 20, hole_size: "M8", edge_distance_mm: 12, pin_diameter_mm: 8, ...extra }));
  return withQty(spec("taper pins", [plate("lower", { hole_type: "tapped" }), plate("upper", {}), std("pin", "GB/T 117", "8x40"), std("screw", "ISO 4762", "M8")], undefined,
    [at("upper", "bottom", "lower", "top", "coincident"), at("pin", "axis", "lower", "pin_holes", "coaxial"),
     at("screw", "head_seat", "upper", "holes", "fastened"), at("screw", "thread", "lower", "holes", "fastened")]), { pin: 2, screw: 4 });
}
// A 25 mm machine base held down by four GB/T 799 M20 anchor bolts (base hole D 28 from table 1-12-4).
function anchoredBase(nuts: string): DesignSpec {
  return withQty(spec("anchor bolts", [custom("base", "plate", corners({ length_mm: 600, width_mm: 400, thickness_mm: 25, hole_size: "M20", edge_distance_mm: 50, clearance_diameter_mm: 28 })),
    custom("anchor", "anchor_bolt", { thread_size: "M20", base_thickness_mm: 25, nuts })], undefined, [at("anchor", "axis", "base", "holes", "coaxial")]), { anchor: 4 });
}
// A cover held by four GB/T 70.3 countersunk screws, flush in its countersinks.
function countersunkCover(): DesignSpec {
  return withQty(spec("countersunk screws", [custom("block", "block", corners({ length_mm: 100, width_mm: 60, height_mm: 30, hole_size: "M8", hole_type: "tapped", edge_distance_mm: 12 })),
    custom("cover", "plate", corners({ length_mm: 100, width_mm: 60, thickness_mm: 12, hole_size: "M8", hole_type: "countersink", edge_distance_mm: 12 })), std("screw", "GB/T 70.3", "M8")],
    undefined, [at("cover", "bottom", "block", "top", "coincident"), at("screw", "head_seat", "cover", "holes", "fastened"), at("screw", "thread", "block", "holes", "fastened")]), { screw: 4 });
}
// Two sheets lapped and joined by one row of rivets (pitch and edge distances checked against GB/T 152.1).
function rivetLap(type: string, d: number, t: number, n: number, pitch: number, e1: number, sheet: string): DesignSpec {
  return withQty(spec("riveted lap", [custom("lap", "riveted_lap", { rivet_type: type, rivet_diameter_mm: d, sheet_thickness_mm: t, rivet_count: n, pitch_mm: pitch, edge_distance_mm: e1, sheet_material: sheet }),
    custom("rivet", "rivet", { rivet_type: type, diameter_mm: d, grip_mm: 2 * t, material: sheet })], undefined, [at("rivet", "axis", "lap", "rivet_holes", "coaxial")]), { rivet: n });
}
// Two shafts seated in a coupling: each shaft end sits on the coupling's shaft_a / shaft_b seat.
const seat = (iface: string, shaft: string, end: string) =>
  ({ a: { instanceId: "c", interface: iface }, b: { instanceId: shaft, interface: end } });
// Two pulleys joined by a belt mate (offset = centre distance) and the belts on them, one per groove.
function beltDrive(t: string, d1: number, d2: number, a: number, z: number): DesignSpec {
  const belts = Array.from({ length: z }, (_, k) => `belt${k}`);
  const parts = [custom("p1", "v_belt_pulley", { groove_type: t, datum_diameter_mm: d1, grooves: z, bore_diameter_mm: 24 }),
    custom("p2", "v_belt_pulley", { groove_type: t, datum_diameter_mm: d2, grooves: z, bore_diameter_mm: 38 }),
    custom("belt", "v_belt", { belt_type: t, drive_datum_diameter_mm: d1, driven_datum_diameter_mm: d2, centre_distance_mm: a })];
  const pitch = z > 1 ? ({ SPZ: 12, SPA: 15, SPB: 19, SPC: 25.5, Z: 12, A: 15, B: 19, C: 25.5 } as Record<string, number>)[t] : 0;
  const mates: Mate[] = [["p1", "p2", "belt", { a: { instanceId: "p1", interface: "axis" }, b: { instanceId: "p2", interface: "axis" }, offset: a, angle: 20 }],
    ...belts.map((b, k): Mate => ["p1", b, "coaxial", { a: { instanceId: "p1", interface: "axis" }, b: { instanceId: b, interface: "axis" }, angle: 20, offset: (k - (z - 1) / 2) * pitch }])];
  return spec(`${t} belt drive`, parts, [["p1", "p1"], ["p2", "p2"], ...belts.map((b): [string, string] => [b, "belt"])], mates);
}
// Two timing pulleys joined by a belt mate and the toothed belt on them.
function timingDrive(t: string, z1: number, z2: number, a: number, w: number): DesignSpec {
  const parts = [custom("p1", "timing_pulley", { belt_type: t, teeth: z1, belt_width_mm: w, bore_diameter_mm: 8 }),
    custom("p2", "timing_pulley", { belt_type: t, teeth: z2, belt_width_mm: w, bore_diameter_mm: 14 }),
    custom("b", "timing_belt", { belt_type: t, drive_teeth: z1, driven_teeth: z2, centre_distance_mm: a, direction_deg: 20, belt_width_mm: w })];
  const mates: Mate[] = [["p1", "p2", "belt", { a: { instanceId: "p1", interface: "axis" }, b: { instanceId: "p2", interface: "axis" }, offset: a, angle: 20 }],
    ["p1", "b", "coaxial", { a: { instanceId: "p1", interface: "axis" }, b: { instanceId: "b", interface: "axis" } }]];
  return spec(`${t} timing belt drive`, parts, undefined, mates);
}
// Two sprockets joined by a chain mate (offset = centre distance) and the chain on them.
function chainDrive(cn: string, z1: number, z2: number, a: number, n: number): DesignSpec {
  const parts = [custom("s1", "sprocket", { chain_number: cn, teeth: z1, strands: n, bore_diameter_mm: 20 }),
    custom("s2", "sprocket", { chain_number: cn, teeth: z2, strands: n, bore_diameter_mm: 35 }),
    custom("ch", "roller_chain", { chain_number: cn, drive_teeth: z1, driven_teeth: z2, centre_distance_mm: a, direction_deg: 20, strands: n })];
  const mates: Mate[] = [["s1", "s2", "chain", { a: { instanceId: "s1", interface: "axis" }, b: { instanceId: "s2", interface: "axis" }, offset: a, angle: 20 }],
    ["s1", "ch", "coaxial", { a: { instanceId: "s1", interface: "axis" }, b: { instanceId: "ch", interface: "axis" } }]];
  return spec(`${cn} chain drive`, parts, undefined, mates);
}
function lipCap(): DesignSpec {
  const cap = custom("c", "seal_end_cap", { shaft_diameter_mm: 40, lip_seal: "40x62x8", bolt_size: "M6", bolt_count: 4 });
  return withQty(spec("lip seal end cap", [cap, std("s", "GB/T 13871.1", "40x62x8"), std("b", "ISO 4762", "M6x20")], undefined,
    [at("c", "seal_seat", "s", "axis", "coaxial"), at("b", "head_seat", "c", "bolt_holes", "fastened")]), { b: 4 });
}

const groove = { a: { instanceId: "g", interface: "groove" }, b: { instanceId: "o", interface: "axis" } };
const shafts: Mate[] = [["c", "s1", "coincident", seat("shaft_a", "s1", "top")], ["c", "s2", "coincident", seat("shaft_b", "s2", "bottom")]];

const CYL = { bore_mm: 80, rod_mm: 45, stroke_mm: 200, mounting: "CA", tube_wall_mm: 7.5, head_cap_mm: 75, cap_end_mm: 40, o_ring_section_mm: "3.55", extension_mm: 100 };

const PNEU = { bore_mm: 50, rod_mm: 20, stroke_mm: 100, mounting: "MF1" };
const GRIP = { cup_diameter_mm: 40, cup_count: 4, plate_length_mm: 300, plate_width_mm: 200, plate_thickness_mm: 12, holder_thread: "M10", holder_diameter_mm: 20, holder_length_mm: 40, cup_height_mm: 20, payload_kg: 2 };
const TANK = { capacity_l: 100, length_mm: 650, width_mm: 450, height_mm: 500, wall_mm: 5, baffle_height_mm: 260, suction_filter: "TF-40", breather: "EF1-25", return_pipe_od_mm: 25, level_gauge_length_mm: 160 };

function p17(slug: string, lidOff = false): DesignSpec {
  const d: DesignSpec = JSON.parse(readFileSync(new URL(`../../geometry/tests/fixtures/p17_${slug}.json`, import.meta.url), "utf8"));
  if (lidOff) {
    const removed = new Set(["lid", "vent", "bolts"]);
    d.parts = d.parts.filter(p => !removed.has(p.id));
    d.assembly.instances = d.assembly.instances.filter(i => !removed.has(i.id));
    d.assembly.mates = d.assembly.mates.filter(m => !removed.has(m.a.instanceId) && !removed.has(m.b.instanceId));
  }
  return d;
}

export const GALLERY: { category: string; title: string; items: { slug: string; label: string; spec: DesignSpec; tilt?: number; cropPercent?: number }[] }[] = [
  {
    category: "conveyor-drive", title: "Belt conveyor drive | fixed reference",
    items: [false, true].map(open => {
      const spec: DesignSpec = JSON.parse(readFileSync(new URL("../../geometry/tests/fixtures/conveyor_drive.json", import.meta.url), "utf8"));
      if (open) {
        const removed = new Set(["lid", "case_bolts"]);
        spec.parts = spec.parts.filter(p => !removed.has(p.id));
        spec.assembly.instances = spec.assembly.instances.filter(i => !removed.has(i.id));
        spec.assembly.mates = spec.assembly.mates.filter(m => !removed.has(m.a.instanceId) && !removed.has(m.b.instanceId));
      }
      return { slug: open ? "open" : "assembled", label: open ? "Open gearbox | detail" : "Assembled | 500 mm drive drum", tilt: open ? 150 : 95, cropPercent: open ? 36 : 72, spec };
    }),
  },
  {
    category: "p18-lift", title: "Twin worm screw lift | reference design",
    items: [["lower", 0], ["raised", 24]].map(([slug, rise]) => {
      const spec: DesignSpec = JSON.parse(readFileSync(new URL("../../geometry/tests/fixtures/p18_lift.json", import.meta.url), "utf8"));
      for (const mate of spec.assembly.mates) if (mate.id === "left_travel" || mate.id === "right_travel") mate.offset! += Number(rise);
      return { slug: String(slug), label: `${rise} mm travel | 400 x 400 mm table`, tilt: -65, spec };
    }),
  },
  {
    category: "p17-reducers", title: "P17 fixed-input reducer assemblies",
    items: [["spur", "Spur: 125 mm, four 6207 bearings"], ["worm", "Worm below wheel: 100 mm, 40:1"]].map(([slug, label]) => ({
      slug, label, spec: p17(slug),
    })),
  },
  {
    category: "p17-open", title: "P17 transmissions with lids removed",
    items: [["spur", "Parallel shafts: 20 / 80 teeth"], ["worm", "Crossed axes: single-start worm / 40 teeth"]].map(([slug, label]) => ({
      slug, label, spec: p17(slug, true), tilt: 90,
    })),
  },
  {
    category: "pump-rotors", title: "Pump rotors only",
    items: [{ slug: "rotors", label: "Two 12-tooth gears on separate shafts",
      spec: JSON.parse(readFileSync(new URL("../../geometry/tests/fixtures/gear_pump_rotors.json", import.meta.url), "utf8")) }],
  },
  {
    category: "gear-pump", title: "External gear pump | fixed reference",
    items: [false, true].map(open => {
      const spec: DesignSpec = JSON.parse(readFileSync(new URL("../../geometry/tests/fixtures/gear_pump.json", import.meta.url), "utf8"));
      if (open) {
        const removed = new Set(["front", "front_bushes", "seal", "screws"]);
        spec.assembly.instances = spec.assembly.instances.filter(i => !removed.has(i.id));
        spec.assembly.mates = spec.assembly.mates.filter(m => !removed.has(m.a.instanceId) && !removed.has(m.b.instanceId));
        spec.parts = spec.parts.filter(p => spec.assembly.instances.some(i => i.partId === p.id));
      }
      return {slug: open ? "open" : "assembled", label: open ? "Shaft cover removed | rotor pair" : "Assembled | six M8 cover screws", tilt: open ? 145 : 135, cropPercent: open ? 85 : undefined, spec};
    }),
  },
  {
    category: "unit-supports", title: "Hub and spindle: partial assemblies",
    items: [["hub_mount_interface", "Hub mount only: four M12 screws"], ["spindle_front_support", "Spindle front only: 7010C O pair"]].map(([slug, label]) => ({
      slug, label, spec: JSON.parse(readFileSync(new URL(`../../geometry/tests/fixtures/${slug}.json`, import.meta.url), "utf8")),
    })),
  },
  {
    category: "rotating-units", title: "Spindle and wheel hub | fixed reference units",
    items: [["spindle_unit", "Draw spindle | rear timing pulley"], ["hub_unit", "Wheel hub | five M12 x 1.5 studs"]].map(([slug, label]) => ({
      slug, label, tilt: slug === "hub_unit" ? 80 : 25,
      spec: JSON.parse(readFileSync(new URL(`../../geometry/tests/fixtures/${slug}.json`, import.meta.url), "utf8")),
    })),
  },
  {
    category: "fasteners", title: "Standard fasteners and connectors",
    items: [
      { slug: "socket-head", label: "ISO 4762 M8x30", spec: one(std("p", "ISO 4762", "M8x30")) },
      { slug: "hex-bolt", label: "ISO 4017 M10x40", spec: one(std("p", "ISO 4017", "M10x40")) },
      { slug: "hex-nut", label: "ISO 4032 M10", spec: one(std("p", "ISO 4032", "M10")) },
      { slug: "washer", label: "ISO 7089 M10", spec: one(std("p", "ISO 7089", "M10")) },
      { slug: "dowel", label: "ISO 8734 8x32", spec: one(std("p", "ISO 8734", "8x32")) },
      { slug: "key", label: "DIN 6885 6x6x28", spec: one(std("p", "DIN 6885", "6x6x28")) },
      { slug: "circlip", label: "DIN 471 12", spec: one(std("p", "DIN 471", "12")) },
    ],
  },
  {
    category: "fastener-joints", title: "Studs, pins, anchor bolts, countersunk and set screws (GB/T 897-900, 117, 799, 68, 70.3, 71-78)",
    items: [
      { slug: "stud-joint", label: "GB/T 898 M10x35 studs in cast iron", spec: studJoint() },
      { slug: "taper-pins", label: "GB/T 117 8x40 pins locating two plates", spec: pinnedPlates() },
      { slug: "anchor-bolts", label: "GB/T 799 M20x300 anchor bolts", spec: anchoredBase("one") },
      { slug: "anchor-double-nut", label: "GB/T 799 M20, double nuts", spec: anchoredBase("two") },
      { slug: "countersunk", label: "GB/T 70.3 M8x20 countersunk screws", spec: countersunkCover() },
      { slug: "set-screw", label: "GB/T 75 M8x20 dog point set screw", spec: one(std("p", "GB/T 75", "M8x20")) },
    ],
  },
  {
    category: "rivets", title: "Riveted lap joints (GB/T 12618.1 blind rivets, GB/T 867 solid rivets, GB/T 152.1 spacing)",
    items: [
      { slug: "blind-lap", label: "5 x GB/T 12618.1 Φ4x10, 3 mm aluminium", spec: rivetLap("blind", 4, 3, 5, 25, 8, "aluminum") },
      { slug: "blind-thin", label: "8 x GB/T 12618.1 Φ3.2x8, 2 mm aluminium", spec: rivetLap("blind", 3.2, 2, 8, 15, 6, "aluminum") },
      { slug: "solid-steel", label: "4 x GB/T 867 6x20, 5 mm steel", spec: rivetLap("solid", 6, 5, 4, 30, 14, "steel") },
      { slug: "blind-rivet", label: "GB/T 12618.1 Φ6.4x16 blind rivet", spec: one(custom("r", "rivet", { diameter_mm: 6.4, grip_mm: 8 })) },
    ],
  },
  {
    category: "fits-splines", title: "Fits and rectangular splines (GB/T 1800.2 limit deviations, GB/T 1144)",
    items: [
      { slug: "shrink-fit", label: "Ø60 H7/s6 ring, interference 23..72 µm", spec: one(custom("p", "fitted_pair", { nominal_diameter_mm: 60, shaft_zone: "s6", fit_intent: "interference", fit_length_mm: 50, hub_outer_diameter_mm: 100 })) },
      { slug: "bush-fit", label: "Ø40 H7/g6 bush, clearance 9..50 µm", spec: one(custom("p", "fitted_pair", { nominal_diameter_mm: 40, shaft_zone: "g6", fit_length_mm: 30, hub_outer_diameter_mm: 55, shaft_length_mm: 80 })) },
      { slug: "spline-light", label: "GB/T 1144 6x26x30x6 light series", spec: one(custom("p", "spline_joint", { designation: "6x26x30x6", shaft_length_mm: 80, hub_length_mm: 40, hub_outer_diameter_mm: 50 })) },
      { slug: "spline-medium", label: "GB/T 1144 10x72x82x12 medium series", spec: one(custom("p", "spline_joint", { designation: "10x72x82x12", fit_type: "fixed", shaft_length_mm: 120, hub_length_mm: 60, hub_outer_diameter_mm: 125 })) },
    ],
  },
  {
    category: "bearings", title: "Rolling bearings (GB/T 276, 281, 283, 288, 292, 297, 299, 300, 301)",
    items: [
      { slug: "deep-groove", label: "ISO 15 / GB/T 276 6205", spec: one(std("p", "ISO 15", "6205")) },
      { slug: "angular-contact", label: "GB/T 292 7206C", spec: one(std("p", "GB/T 292", "7206C")) },
      { slug: "thrust", label: "GB/T 301 51208", spec: one(std("p", "GB/T 301", "51208")) },
      { slug: "self-aligning-ball", label: "GB/T 281 1204", spec: one(std("p", "GB/T 281", "1204")) },
      { slug: "cylindrical-nu", label: "GB/T 283 NU205E", spec: one(std("p", "GB/T 283", "NU205E")) },
      { slug: "spherical-roller", label: "GB/T 288 22208CC/W33", spec: one(std("p", "GB/T 288", "22208CC/W33")) },
      { slug: "tapered", label: "GB/T 297 30205", spec: one(std("p", "GB/T 297", "30205")) },
      { slug: "tapered-double", tilt: 160, label: "GB/T 299 351305E", spec: one(std("p", "GB/T 299", "351305E")) },
      { slug: "tapered-four-row", tilt: 160, label: "GB/T 300 382028", spec: one(std("p", "GB/T 300", "382028")) },
    ],
  },
  {
    category: "housings", title: "Bearing units and housings (GB/T 7810, GB/T 7813)",
    items: [
      { slug: "ucp", label: "UCP 205 pillow block unit", spec: one(custom("p", "bearing_unit", { bore_diameter_mm: 25 })) },
      { slug: "ucfu", tilt: 120, label: "UCFU 206 square flange unit", spec: one(custom("p", "bearing_unit", { bore_diameter_mm: 30, unit_type: "UCFU" })) },
      { slug: "uelflu", tilt: 120, label: "UELFLU 208 rhombus flange unit", spec: one(custom("p", "bearing_unit", { bore_diameter_mm: 40, unit_type: "UCFLU", insert: "UEL" })) },
      { slug: "sn-on-shaft", label: "SN 507 with 1207K on a Ø30 shaft, 2 x M12",
        spec: spec("plummer block", [custom("h", "plummer_block", { shaft_diameter_mm: 30 }), std("b", "GB/T 281", "1207K"),
          custom("s", "shaft", { diameter_mm: 30, length_mm: 160, chamfer_mm: 1 }), std("bolt", "ISO 4017", "M12"), std("nut", "ISO 4032", "M12")],
          [["h", "h"], ["b", "b"], ["s", "s"], ["bolts", "bolt"], ["nuts", "nut"]],
          [["b", "h", "coaxial", { a: { instanceId: "b", interface: "axis" }, b: { instanceId: "h", interface: "seat" } }],
            ["s", "h", "coaxial", { a: { instanceId: "s", interface: "axis" }, b: { instanceId: "h", interface: "axis" } }],
            ["bolts", "h", "fastened", { a: { instanceId: "bolts", interface: "thread" }, b: { instanceId: "h", interface: "bolt_holes" } }],
            ["bolts", "nuts", "fastened", { a: { instanceId: "bolts", interface: "thread" }, b: { instanceId: "nuts", interface: "thread" } }]]) },
    ],
  },
  {
    category: "arrangements", title: "Bearing arrangements (GB/T 297, GB/T 292, GB/T 812, GB/T 858)",
    items: [
      { slug: "tapered-x", label: "30208 X pair, span 5.7", spec: one(custom("p", "bearing_pair", { bearing: "30208", arrangement: "face_to_face" })) },
      { slug: "tapered-o", label: "30208 O pair, span 33.8", spec: one(custom("p", "bearing_pair", { bearing: "30208", arrangement: "back_to_back" })) },
      { slug: "spindle", label: "7008C O pair, spacers, M40x1.5 nut",
        spec: spec("spindle bearings", [custom("p", "bearing_pair", { bearing: "7008C", arrangement: "back_to_back", spacer_mm: 10, lock_nut: "yes" }),
          custom("s", "shaft", { diameter_mm: 40, length_mm: 120, chamfer_mm: 1 })],
          [["s", "s"], ["p", "p"]],
          [["p", "s", "coaxial", { a: { instanceId: "p", interface: "axis" }, b: { instanceId: "s", interface: "axis" }, offset: 20 }]]) },
    ],
  },
  {
    category: "plain-bearings", title: "Plain bearings (JB/T 2560, JB/ZQ 4613, GB/T 9163)",
    items: [
      { slug: "hz050", label: "HZ050 with B50x60x75 bush", spec: one(custom("p", "plain_bearing", { bore_diameter_mm: 50 })) },
      { slug: "hz030-shaft", label: "HZ030 on a Ø30 shaft",
        spec: spec("plain bearing", [custom("p", "plain_bearing", { bore_diameter_mm: 30 }), custom("s", "shaft", { diameter_mm: 30, length_mm: 140, chamfer_mm: 1 })],
          [["p", "p"], ["s", "s"]], [["s", "p", "coaxial", { a: { instanceId: "s", interface: "axis" }, b: { instanceId: "p", interface: "axis" } }]]) },
      { slug: "ge30es", tilt: 120, label: "GE30ES spherical plain bearing", spec: one(custom("p", "spherical_plain_bearing", { bearing: "GE30ES" })) },
    ],
  },
  {
    category: "slewing-bearings", title: "Slewing bearings (JB/T 2300)",
    items: [
      { slug: "011-30-500-pinion", label: "011.30.500 external gear with a z17 pinion",
        spec: spec("slewing ring drive", [custom("s", "slewing_bearing", { designation: "011.30.500" }), custom("p", "spur_gear", { module_mm: 5, teeth: 17, face_width_mm: 60 })],
          [["s", "s"], ["p", "p"]], [["s", "p", "mesh", { a: { instanceId: "s", interface: "pitch" }, b: { instanceId: "p", interface: "pitch" } }]]) },
      { slug: "013-40-900", label: "013.40.900 internal gear", spec: one(custom("s", "slewing_bearing", { designation: "013.40.900" })) },
      { slug: "130-25-500", label: "130.25.500 three-row roller, gearless", spec: one(custom("s", "slewing_bearing", { designation: "130.25.500" })) },
    ],
  },
  {
    category: "gears", title: "Involute gears (GB/T 1356 rack, GB/T 1357 modules)",
    items: [
      { slug: "spur-pair", label: "Spur pair m2 z20/z50",
        spec: spec("spur pair", [custom("g20", "spur_gear", { module_mm: 2, teeth: 20, face_width_mm: 20 }), custom("g50", "spur_gear", { module_mm: 2, teeth: 50, face_width_mm: 20 })],
          [["pinion", "g20"], ["wheel", "g50"]], [["pinion", "wheel", "mesh", { angle: 30 }]]) },
      { slug: "helical-pair", label: "Helical pair m2 15° z24/z48",
        spec: spec("helical pair", [custom("h24", "spur_gear", { module_mm: 2, teeth: 24, face_width_mm: 24, helix_angle_deg: 15, hand: "right" }),
          custom("h48", "spur_gear", { module_mm: 2, teeth: 48, face_width_mm: 24, helix_angle_deg: 15, hand: "left" })],
          [["pinion", "h24"], ["wheel", "h48"]], [["pinion", "wheel", "mesh", { angle: 30 }]]) },
      { slug: "planetary", label: "NGW planetary z18/z27/z72",
        spec: spec("planetary", [custom("sun", "spur_gear", { module_mm: 1.5, teeth: 18, face_width_mm: 15 }),
          custom("planet", "spur_gear", { module_mm: 1.5, teeth: 27, face_width_mm: 15 }), custom("ring", "internal_gear", { module_mm: 1.5, teeth: 72, face_width_mm: 15 })],
          [["sun", "sun"], ["p0", "planet"], ["p1", "planet"], ["p2", "planet"], ["ring", "ring"]],
          [["sun", "p0", "mesh", { angle: 0 }], ["sun", "p1", "mesh", { angle: 120 }], ["sun", "p2", "mesh", { angle: 240 }],
           ["sun", "ring", "coaxial"], ["p0", "ring", "mesh"], ["p1", "ring", "mesh"], ["p2", "ring", "mesh"]]) },
      { slug: "rack-pinion", label: "Rack m2 x 503 on 5 x M6 and pinion z25", tilt: 120, spec: rackDrive() },
      { slug: "worm-pair", label: "Worm pair m4 z1/z40",
        spec: spec("worm pair", [custom("wheel", "worm_wheel", { module_mm: 4, teeth: 40, face_width_mm: 30 }), custom("worm", "worm", { module_mm: 4, length_mm: 60 })],
          undefined, [["wheel", "worm", "mesh", { angle: 270 }]]) },
      { slug: "bevel-pair", label: "Bevel pair m3 z20/z40",
        spec: spec("bevel pair", [custom("b20", "bevel_gear", { module_mm: 3, teeth: 20, face_width_mm: 15, mate_teeth: 40 }),
          custom("b40", "bevel_gear", { module_mm: 3, teeth: 40, face_width_mm: 15, mate_teeth: 20 })],
          [["pinion", "b20"], ["gear", "b40"]], [["pinion", "gear", "mesh"]]) },
    ],
  },
  {
    category: "couplings", title: "Shaft couplings (GB/T 5843, GB/T 4323, GB/T 5272)",
    items: [
      { slug: "flange-gy4", tilt: 160, label: "Flange coupling GY4, bore 30", spec: one(custom("p", "flange_coupling", { bore_diameter_mm: 30 })) },
      { slug: "pin-bush-lt5", tilt: 160, label: "Pin and bush coupling LT5, bore 30", spec: one(custom("p", "pin_bush_coupling", { bore_diameter_mm: 30 })) },
      { slug: "jaw-lm3", tilt: 160, label: "Jaw coupling LM3, bores 24 / 20, 80 N·m", spec: one(custom("p", "jaw_coupling", { bore_diameter_mm: 24, second_bore_diameter_mm: 20, torque_Nm: 80 })) },
      { slug: "flange-on-shafts", label: "GY6 on two Ø40 shafts, GB/T 27 bolts",
        spec: spec("flange coupling on shafts", [custom("c", "flange_coupling", { bore_diameter_mm: 40, torque_Nm: 800 }), custom("s", "shaft", { diameter_mm: 40, length_mm: 220, chamfer_mm: 1 }),
          std("b", "GB/T 27", "M10"), std("n", "ISO 4032", "M10")],
          [["c", "c"], ["s1", "s"], ["s2", "s"], ["bolts", "b"], ["nuts", "n"]],
          [...shafts, ["bolts", "c", "fastened", { a: { instanceId: "bolts", interface: "thread" }, b: { instanceId: "c", interface: "bolt_holes" } }],
            ["bolts", "nuts", "fastened", { a: { instanceId: "bolts", interface: "thread" }, b: { instanceId: "nuts", interface: "thread" } }]]) },
      { slug: "pin-bush-on-shafts", label: "LT7 joining two Ø45 shafts, J hole",
        spec: spec("pin and bush coupling on shafts", [custom("c", "pin_bush_coupling", { bore_diameter_mm: 45, hole_type: "J" }), custom("s", "shaft", { diameter_mm: 45, length_mm: 220, chamfer_mm: 1 })],
          [["c", "c"], ["s1", "s"], ["s2", "s"]], shafts) },
    ],
  },
  {
    category: "seals", title: "O-rings and glands (GB/T 3452.1, GB/T 3452.3)",
    items: [
      { slug: "o-ring", label: "O-ring 50x3.55", spec: one(std("p", "GB/T 3452.1", "50x3.55")) },
      { slug: "piston", label: "Piston Ø43, O-ring 36.5x3.55",
        spec: spec("piston seal", [custom("g", "o_ring_piston", { bore_diameter_mm: 43, o_ring_section_mm: "3.55", length_mm: 30 }), std("o", "GB/T 3452.1", "36.5x3.55")],
          [["g", "g"], ["o", "o"]], [["g", "o", "coaxial", groove]]) },
      { slug: "rod-gland", label: "Rod gland Ø25, O-ring 25x3.55",
        spec: spec("rod seal", [custom("g", "o_ring_rod_gland", { rod_diameter_mm: 25, o_ring_section_mm: "3.55", length_mm: 30 }), std("o", "GB/T 3452.1", "25x3.55")],
          [["g", "g"], ["o", "o"]], [["g", "o", "coaxial", groove]]) },
      { slug: "pneumatic-piston", label: "Pneumatic piston Ø80, 5.3 section",
        spec: spec("pneumatic piston", [custom("g", "o_ring_piston", { bore_diameter_mm: 80, o_ring_section_mm: "5.3", service: "pneumatic", length_mm: 40 }), std("o", "GB/T 3452.1", "69x5.3")],
          [["g", "g"], ["o", "o"]], [["g", "o", "coaxial", groove]]) },
    ],
  },
  {
    category: "end-caps", title: "Sealed end caps (GB/T 13871.1, JB/ZQ 4245)",
    items: [
      { slug: "lip-cap", label: "Ø40 cap, GB/T 13871.1 40x62x8, 4 x M6", spec: lipCap() },
      { slug: "felt-cap", label: "Ø45 cap, felt ring groove D0 60 x b 7", spec: one(custom("c", "seal_end_cap", { shaft_diameter_mm: 45, seal_type: "felt" })) },
      { slug: "labyrinth-cap", label: "Ø45 cap, 3 labyrinth grooves R 1.5", spec: one(custom("c", "seal_end_cap", { shaft_diameter_mm: 45, seal_type: "labyrinth" })) },
      { slug: "lip-seal", label: "GB/T 13871.1 100x125x12 lip seal", spec: one(std("p", "GB/T 13871.1", "100x125x12")) },
    ],
  },
  {
    category: "lubrication", title: "Lubrication fittings (JB/ZQ 4444, JB/T 7941.2, JB/T 7940.3)",
    items: [
      { slug: "plug", label: "Drain plug M16x1.5, socket S8", spec: one(custom("p", "lube_fitting", { fitting: "drain_plug", thread: "M16x1.5" })) },
      { slug: "gauge", label: "Circular sight gauge M16x1.5", spec: one(custom("p", "lube_fitting", { fitting: "oil_gauge", thread: "M16x1.5" })) },
      { slug: "cup", label: "Grease cup A25, M14x1.5", spec: one(custom("p", "lube_fitting", { fitting: "oil_cup", capacity_cm3: 25 })) },
      { slug: "wall", label: "Housing ports with three fittings", spec: spec("Lubrication ports", [
        custom("w", "housing_wall", { length_mm: 180, width_mm: 60, thickness_mm: 12, drain_thread: "M16x1.5", gauge_thread: "M16x1.5", cup_thread: "M14x1.5" }),
        custom("p", "lube_fitting", { fitting: "drain_plug", thread: "M16x1.5" }),
        custom("g", "lube_fitting", { fitting: "oil_gauge", thread: "M16x1.5" }),
        custom("c", "lube_fitting", { fitting: "oil_cup", capacity_cm3: 25 }),
      ], undefined, [
        ["w", "p", "coaxial", { a: { instanceId: "w", interface: "drain_port" }, b: { instanceId: "p", interface: "axis" } }],
        ["w", "g", "coaxial", { a: { instanceId: "w", interface: "gauge_port" }, b: { instanceId: "g", interface: "axis" } }],
        ["w", "c", "coaxial", { a: { instanceId: "w", interface: "cup_port" }, b: { instanceId: "c", interface: "axis" } }],
      ]) },
    ],
  },
  {
    category: "helical-springs", title: "Helical springs (Handbook 6th ed., part 12)",
    items: [
      { slug: "compression", label: "2 x 16, 8 active turns, ground ends", spec: one(custom("s", "helical_spring", { wire_diameter_mm: 2, mean_diameter_mm: 16, active_coils: 8, free_length_mm: 40 })) },
      { slug: "extension", label: "Custom 1.5 x 12, round hooks", spec: one(custom("s", "helical_spring", { spring_type: "extension", dimension_mode: "custom", wire_diameter_mm: 1.5, mean_diameter_mm: 12, active_coils: 8 })) },
      { slug: "torsion", label: "2 x 20, 4 turns, 30 mm tangent legs", spec: one(custom("s", "helical_spring", { spring_type: "torsion", wire_diameter_mm: 2, mean_diameter_mm: 20, active_coils: 4, leg_length_mm: 30 })) },
    ],
  },
  {
    category: "lead-screws", title: "Trapezoidal screws and nuts (GB/T 5796.3, GB/T 7810 supports)",
    items: [
      { slug: "screw", label: "Tr24x5 screw, 120 mm, 17 mm journals", spec: one(custom("s", "trapezoidal_screw", { thread: "Tr24x5", length_mm: 120, journal_diameter_mm: 17, journal_length_mm: 20 })) },
      { slug: "nut", label: "Tr24x5 bronze nut, H 48 (psi 2.2), OD 40", spec: one({ ...custom("n", "trapezoidal_nut", { thread: "Tr24x5", length_mm: 48, outer_diameter_mm: 40 }), material: "bronze" }) },
      { slug: "drive", label: "Tr24x5 x 400 on two UCP 203 units, stroke 250", spec: spec("Lead screw drive", [
        custom("s", "trapezoidal_screw", { thread: "Tr24x5", length_mm: 400, journal_diameter_mm: 17, journal_length_mm: 40, stroke_mm: 250 }),
        { ...custom("n", "trapezoidal_nut", { thread: "Tr24x5", length_mm: 48, outer_diameter_mm: 40 }), material: "bronze" },
        custom("u1", "bearing_unit", { bore_diameter_mm: 17 }), custom("u2", "bearing_unit", { bore_diameter_mm: 17 }),
      ], undefined, [slide(at("s", "axis", "n", "axis", "coaxial"), 150), at("s", "end_a", "u1", "axis", "coaxial"), at("s", "end_b", "u2", "axis", "coaxial")]) },
      { slug: "vise-screw", label: "Tr20x4 vise screw and nut", spec: spec("Vise screw", [
        custom("s", "trapezoidal_screw", { thread: "Tr20x4", length_mm: 250, journal_diameter_mm: 15, journal_length_mm: 25, stroke_mm: 150 }),
        { ...custom("n", "trapezoidal_nut", { thread: "Tr20x4", length_mm: 36, outer_diameter_mm: 36 }), material: "bronze" },
      ], undefined, [slide(at("s", "axis", "n", "axis", "coaxial"), 105)]) },
    ],
  },
  {
    category: "ball-screws", title: "Ball screws and bearing ends (Handbook 6th ed.)",
    items: [
      { slug: "screw", label: "1605, grooved length 100, DF shaft end", spec: one(custom("s", "ball_screw", { designation: "1605", thread_length_mm: 100 })) },
      { slug: "nut", label: "JB/T 9893 1605 nut, user length 30", spec: one(custom("n", "ball_nut", { designation: "1605", length_mm: 30 })) },
      { slug: "drive", label: "1605, 7001C DF pair and 6301 support", spec: spec("Ball screw drive", [
        custom("s", "ball_screw", { designation: "1605", thread_length_mm: 150, stroke_mm: 100 }),
        custom("n", "ball_nut", { designation: "1605", length_mm: 30 }),
        custom("f", "bearing_pair", { bearing: "7001C", arrangement: "face_to_face" }), std("b", "GB/T 276", "6301"),
      ], undefined, [slide(at("s", "groove_start", "n", "axis", "coaxial"), 60), at("s", "fixed_end", "f", "axis", "coaxial"), at("s", "support_end", "b", "axis", "coaxial")]) },
    ],
  },
  {
    category: "brakes", title: "Brakes and clutches: static reference geometry",
    items: [
      { slug: "shoe", tilt: 75, label: "YWZ4-200/E23: closed shoes", spec: one(custom("b", "shoe_brake", { diameter_mm: 200, stock_mm: 14, shoe_angle_deg: 70, spring_turns: 12, thruster_x_mm: 240 })) },
      { slug: "jaw", tilt: 65, label: "Five jaws, Ø40 sliding keyed hub", spec: one(custom("j", "jaw_clutch", { bore_mm: 40, teeth: 5, hub_length_mm: 16 })) },
      { slug: "disc", tilt: 95, label: "QPWZ8-2: mounting flange and hub", spec: one(custom("d", "disc_brake", { designation: "QPWZ8-2" })) },
    ],
  },
  {
    category: "hoisting", title: "Hoisting reference geometry — not load certified",
    items: [
      { slug: "hook", label: "M30 shank, illustrative hook bow", spec: one(custom("h", "crane_hook", { designation: "1.6 M M5", capacity_t: 2, thread: "M30", stock_mm: 36, bend_radius_mm: 48 })) },
      { slug: "block", label: "Cast sheave block for Ø12 rope", spec: one(custom("p", "pulley_block", { diameter_mm: 200, rope_mm: 12, side_gap_mm: 3, plate_mm: 6, bore_mm: 20, crossbeam_mm: 30 })) },
      { slug: "drum", tilt: 125, label: "Ø400 drum, 16 mm helical pitch", spec: one(custom("d", "rope_drum", { diameter_mm: 400, rope_mm: 14, length_mm: 800, flange_diameter_mm: 460, flange_thickness_mm: 10 })) },
      { slug: "idler", tilt: 95, label: "G404: three Ø108 × 315 rollers", spec: one(custom("i", "trough_idler", { designation: "G404", belt_width_mm: 800, diameter_mm: 108, base_face_offset_mm: 8 })) },
    ],
  },
  {
    category: "planar", title: "Planar mechanisms in a single pose",
    items: [
      { slug: "cam", label: "Roller cam: 20 mm lift over 120°", spec: one(custom("c", "cam_follower", { base_radius_mm: 40, roller_radius_mm: 6, lift_mm: 20, rise_deg: 120, return_deg: 90, pressure_limit_deg: 30, thickness_mm: 8 })) },
      { slug: "geneva", tilt: 165, label: "Geneva: four slots and a single-pin driver", spec: one(custom("g", "geneva", { slots: 4, center_distance_mm: 80, pin_radius_mm: 4, thickness_mm: 6 })) },
      { slug: "four-bar", label: "Four-bar: 200 mm ground, four Ø10 pins", spec: one(custom("l", "four_bar", { ground_mm: 200, crank_mm: 60, coupler_mm: 180, rocker_mm: 150, pin_diameter_mm: 10, link_width_mm: 18, thickness_mm: 6 })) },
    ],
  },
  {
    category: "motor-mounts", title: "Mounting interfaces (schematic bodies)",
    items: [
      {slug:"motor",tilt:110,label:"Y2-132M-4 B3 | four foot holes",spec:one(custom("frame","y2_motor_frame",{designation:"Y2-132M-4",foot_thickness_mm:12}))},
      {slug:"isolator",tilt:65,label:"JG | plain sleeve, not a tapped mount",spec:one(custom("mount","rubber_isolator",{designation:"JG"}))},
    ],
  },
  {
    category: "process-parts", title: "Manufacturing rules and material assignment",
    items: [
      {slug:"casting", tilt:185,label:"Sand cast aluminium (not die cast)",spec:one({...custom("shell","cast_shell",{process:"sand_aluminium",length_mm:150,width_mm:100,height_mm:60,radius_mm:3}),material:"aluminium"})},
      {slug:"bend",tilt:160,label:"2 mm sheet, R1, Ø6 hole",spec:one(custom("bracket","bent_sheet",{length_mm:60,width_mm:50,height_mm:40,wall_mm:2,bend_condition:"08/10 annealed perpendicular",hole_diameter_mm:6,hole_center_mm:35}))},
      {slug:"cover",tilt:185,label:"ABS, 2 mm wall, four plain pilots",spec:one({...custom("cover","plastic_cover",{length_mm:120,width_mm:80,height_mm:25,wall_mm:2,rib_mm:1,rib_height_mm:3,pilot_mm:3,boss_od_mm:8,boss_height_mm:7}),material:"ABS"})},
      {slug:"blank",label:"HT250 bearing housing blank",spec:one({...custom("blank","block",{length_mm:160,width_mm:90,height_mm:80}),material:"HT250"})},
    ],
  },
  {
    category: "steel-sections", title: "Rolled sections and welded frames",
    items: [
      {slug:"angle", label:"Q235, L50x5, 600 x 400",spec:one({...custom("angle", "angle_frame", {section:"L50x5",length_mm:600,width_mm:400}),material:"Q235"})},
      {slug:"channel", label:"Channel 10, 5 x Ø13 on 300 pitch",spec:one(custom("channel", "steel_profile", {section:"[10",length_mm:1500,hole_pitch_mm:300,hole_diameter_mm:13}))},
      {slug:"frame", label:"50 x 50 x 3, four levelling feet",spec:one(custom("frame", "tube_frame", {section:"50x50x3",length_mm:1200,width_mm:800,height_mm:700,plate_mm:10,extension_mm:35,stem_diameter_mm:20,pad_mm:12,pad_diameter_mm:48}))},
    ],
  },
  {
    category: "hydraulic-tanks", title: "Hydraulic tanks (JB/T 7938, handbook 21-8 5.2)",
    items: [
      { slug: "tank-100", tilt: 200, label: "100 L, TF-40, EF1-25, return OD 25", spec: one(custom("t", "hydraulic_tank", TANK)) },
      { slug: "tank-250", tilt: 200, label: "250 L, TF-100, EF3-40, return OD 32", spec: one(custom("t", "hydraulic_tank", {
        ...TANK, capacity_l: 250, length_mm: 950, width_mm: 600, height_mm: 600, wall_mm: 6, baffle_height_mm: 320,
        suction_filter: "TF-100", breather: "EF3-40", return_pipe_od_mm: 32, level_gauge_length_mm: 200 })) },
    ],
  },
  {
    category: "valve-manifolds", title: "Valve manifolds with ISO 4401 mounting surfaces (handbook 21-7 4.3)",
    items: [
      { slug: "size-03", label: "ISO 4401-03, 120 x 100 x 80", spec: one(custom("m", "valve_manifold", { size: "03", length_mm: 120, width_mm: 100, height_mm: 80 })) },
      { slug: "size-05", label: "Size 05, side ports M14x1.5", spec: one(custom("m", "valve_manifold", { size: "05", length_mm: 120, width_mm: 100, height_mm: 80, side_port: "M14x1.5" })) },
      { slug: "size-05-ii", label: "Size 05-II with T_B", spec: one(custom("m", "valve_manifold", { size: "05-II", length_mm: 120, width_mm: 100, height_mm: 80, side_port: "M14x1.5" })) },
    ],
  },
  {
    category: "piping", title: "Pipe flanges (GB/T 9116) and compression fittings (GB/T 3737/3740)",
    items: [
      { slug: "flange-joint", label: "DN50 PN16 SO pair, gasket, 4 x M16", spec: withQty(spec("Flange joint", [
        custom("f", "pipe_flange_joint", { dn: 50, pn: "16", pipe_length_mm: 120, pipe_wall_mm: 3.5 }), std("bolt", "ISO 4017", "M16"), std("nut", "ISO 4032", "M16")],
        [["f", "f"], ["bolts", "bolt"], ["nuts", "nut"]],
        [at("bolts", "thread", "f", "bolt_holes", "fastened"), at("bolts", "thread", "nuts", "thread", "fastened")]), { bolts: 4, nuts: 4 }) },
      { slug: "straight", label: "Straight coupling L12 with tubes", spec: one(custom("k", "compression_fitting", { tube_od_mm: 12, series: "L", tube_length_mm: 40, tube_wall_mm: 1.5 })) },
      { slug: "elbow", label: "Elbow L12 with tubes", spec: one(custom("k", "compression_fitting", { tube_od_mm: 12, series: "L", shape: "elbow", tube_length_mm: 40, tube_wall_mm: 1.5 })) },
    ],
  },
  {
    category: "pneumatics", title: "ISO 15552 pneumatic cylinders and vacuum grippers (handbook 23-4, 23-7)",
    items: [
      { slug: "mf1", tilt: 200, label: "Bore 50, stroke 100, MF1 front flange", spec: one(custom("c", "pneumatic_cylinder", PNEU)) },
      { slug: "mf2", tilt: 200, label: "MF2 rear flange, O-rings 45x2.65 / 20x2.65, extended 50", spec: spec("Sealed pneumatic cylinder", [
        custom("c", "pneumatic_cylinder", { ...PNEU, mounting: "MF2", o_ring_section_mm: "2.65", extension_mm: 50 }), std("op", "GB/T 3452.1", "45x2.65"), std("or", "GB/T 3452.1", "20x2.65")],
        undefined, [at("c", "piston_groove", "op", "axis", "coaxial"), at("c", "rod_groove", "or", "axis", "coaxial")]) },
      { slug: "gripper", label: "4 x Ø40 cups on 300 x 200, M10 holders", spec: one(custom("g", "vacuum_gripper", GRIP)) },
    ],
  },
  {
    category: "hydraulic-cylinders", title: "Tie-rod hydraulic cylinders (handbook tables 21-6-94/98)",
    items: [
      { slug: "sd", label: "Bore 80, rod 45, stroke 200, SD basic", spec: one(custom("c", "hydraulic_cylinder", { ...CYL, mounting: "SD", extension_mm: 0 })) },
      { slug: "ca", label: "CA eye mounting, extended 100", spec: one(custom("c", "hydraulic_cylinder", CYL)) },
      { slug: "sealed", label: "O-rings 73x3.55 piston, 45x3.55 rod", spec: spec("Sealed cylinder", [
        custom("c", "hydraulic_cylinder", CYL), std("op", "GB/T 3452.1", "73x3.55"), std("or", "GB/T 3452.1", "45x3.55")],
        undefined, [at("c", "piston_groove", "op", "axis", "coaxial"), at("c", "rod_groove", "or", "axis", "coaxial")]) },
    ],
  },
  {
    category: "linear-guides", title: "Linear guide mounting geometry (JB/T 7175.3)",
    items: [
      { slug: "rail", label: "Size 20, length 600, pitch 60; user height 18", spec: one(custom("r", "linear_rail", { designation: "20", length_mm: 600, rail_height_mm: 18 })) },
      { slug: "carriage", label: "Size 20, C53 x L40; user length 70", spec: one(custom("c", "linear_carriage", { designation: "20", carriage_length_mm: 70, rail_height_mm: 18, bottom_clearance_mm: 4 })) },
      { slug: "pair", label: "Two rails, four carriages; user spacing 150", spec: spec("Linear slide", [
        custom("r1", "linear_rail", { designation: "20", length_mm: 600, rail_height_mm: 18 }),
        custom("r2", "linear_rail", { designation: "20", length_mm: 600, rail_height_mm: 18 }),
        ...["c1", "c2", "c3", "c4"].map(id => custom(id, "linear_carriage", { designation: "20", carriage_length_mm: 70, rail_height_mm: 18, bottom_clearance_mm: 4 })),
      ], undefined, [slide(at("r1", "transverse", "r2", "transverse", "coaxial"), 150),
        slide(at("r1", "slide", "c1", "slide", "prismatic"), -100), slide(at("r1", "slide", "c2", "slide", "prismatic"), 100),
        slide(at("r2", "slide", "c3", "slide", "prismatic"), -100), slide(at("r2", "slide", "c4", "slide", "prismatic"), 100)]) },
    ],
  },
  {
    category: "stacked-springs", title: "Disc stacks and custom leaf springs (Handbook 6th ed.)",
    items: [
      { slug: "disc", label: "GB/T 1972 A50, single disc", spec: one(custom("s", "disc_spring", { designation: "A50" })) },
      { slug: "series", label: "A50, six alternating discs, guide 25 mm", spec: spec("Disc stack on guide", [
        custom("s", "disc_spring", { designation: "A50", series_groups: 6 }),
        custom("g", "shaft", { diameter_mm: 25, length_mm: 35 }),
      ], undefined, [["s", "g", "coaxial", { a: { instanceId: "s", interface: "axis" }, b: { instanceId: "g", interface: "axis" } }]]) },
      { slug: "parallel", label: "A50, three pairs (3 series x 2 parallel)", spec: one(custom("s", "disc_spring", { designation: "A50", series_groups: 3, parallel_count: 2 })) },
      { slug: "leaf", label: "5 leaves, 1000 x 60 x 7; custom camber 80", spec: one(custom("s", "leaf_spring", { length_mm: 1000, width_mm: 60, thickness_mm: 7, leaf_count: 5, camber_mm: 80, eye_bore_mm: 30, leaf_step_mm: 160, bolt_diameter_mm: 10 })) },
    ],
  },
  {
    category: "belt-drives", title: "V-belt pulleys and belt drives (GB/T 10412, GB/T 11544)",
    items: [
      { slug: "pulley-a", label: "A pulley dd 100, 2 grooves", spec: one(custom("p", "v_belt_pulley", { groove_type: "A", datum_diameter_mm: 100, grooves: 2, bore_diameter_mm: 24 })) },
      { slug: "pulley-spb", label: "SPB pulley dd 400, 4 grooves, web", spec: one(custom("p", "v_belt_pulley", { groove_type: "SPB", datum_diameter_mm: 400, grooves: 4, bore_diameter_mm: 55 })) },
      { slug: "drive-a", label: "A drive 100 / 250, a = 400", spec: beltDrive("A", 100, 250, 400, 1) },
      { slug: "drive-spz", label: "SPZ 3-belt drive 112 / 315, a = 500", spec: beltDrive("SPZ", 112, 315, 500, 3) },
    ],
  },
  {
    category: "timing-drives", title: "Synchronous belt pulleys and drives (GB/T 11361, JB/T 7512)",
    items: [
      { slug: "pulley-l", label: "L pulley z 30, width 25.4", spec: one(custom("p", "timing_pulley", { belt_type: "L", teeth: 30, belt_width_mm: 25.4, bore_diameter_mm: 20 })) },
      { slug: "pulley-8m", label: "8M pulley z 36, width 30", spec: one(custom("p", "timing_pulley", { belt_type: "8M", teeth: 36, belt_width_mm: 30, bore_diameter_mm: 30 })) },
      { slug: "drive-5m", label: "5M drive 20 / 40, a = 150", spec: timingDrive("5M", 20, 40, 150, 15) },
      { slug: "drive-xl", label: "XL drive 15 / 45, a = 160", spec: timingDrive("XL", 15, 45, 160, 9.5) },
    ],
  },
  {
    category: "chain-drives", title: "Roller chain sprockets and drives (GB/T 1243)",
    items: [
      { slug: "sprocket-08a", label: "08A sprocket z 17", spec: one(custom("p", "sprocket", { chain_number: "08A", teeth: 17, bore_diameter_mm: 20 })) },
      { slug: "sprocket-duplex", label: "12A duplex sprocket z 25", spec: one(custom("p", "sprocket", { chain_number: "12A", teeth: 25, strands: 2, bore_diameter_mm: 35 })) },
      { slug: "drive-08a", label: "08A drive 17 / 34, a = 40 p", spec: chainDrive("08A", 17, 34, 508, 1) },
      { slug: "drive-10a-duplex", label: "10A duplex drive 19 / 38, a = 35 p", spec: chainDrive("10A", 19, 38, 555.6, 2) },
    ],
  },
  {
    category: "workshop", title: "Hand controls and machined features",
    items: [
      {slug:"wheel", tilt:95, label:"160 mm keyed wheel, M10 x 80 grip", spec:one({...custom("w","handwheel",{diameter_mm:160,bore_diameter_mm:16}),material:"HT200"})},
      {slug:"knob", tilt:125, label:"M6 knob, knurl envelope only", spec:one({...custom("k","knurled_knob",{diameter_mm:30,height_mm:20,module_mm:0.3,thread:"M6"}),material:"aluminium"})},
      {slug:"table", tilt:70, label:"Three 14 mm through T-slots", spec:one({...custom("t","t_slot_table",{length_mm:400,width_mm:250,height_mm:60,slot_count:3,slot_width_mm:14,pitch_mm:80}),material:"HT250"})},
      {slug:"shaft", tilt:100, label:"C1 shaft, B2.5 centres", spec:one({...custom("s","shaft_ends",{left_length_mm:60,middle_length_mm:100,right_length_mm:80,left_diameter_mm:30,middle_diameter_mm:40,right_diameter_mm:35,chamfer_mm:1,center_diameter_mm:2.5}),material:"45 steel"})},
    ],
  },
  {
    category: "structural", title: "Custom structural parts",
    items: [
      { slug: "block", label: "Block, 4x M6 counterbore", spec: one(custom("p", "block", { length_mm: 100, width_mm: 60, height_mm: 20, hole_pattern: "corners", hole_size: "M6", hole_type: "counterbore", edge_distance_mm: 10 })) },
      { slug: "plate", label: "Plate, 4x M5", spec: one(custom("p", "plate", { length_mm: 160, width_mm: 90, thickness_mm: 8, hole_pattern: "corners", hole_size: "M5", edge_distance_mm: 12 })) },
      { slug: "flange", label: "Round flange, 6x M8 on PCD", spec: one(custom("p", "flange", { outer_diameter_mm: 120, thickness_mm: 14, bore_diameter_mm: 40, hole_pattern: "bolt_circle", hole_size: "M8", hole_count: 6, bolt_circle_diameter_mm: 95, hub_diameter_mm: 60, hub_height_mm: 16 })) },
      { slug: "shaft", label: "Shaft Ø30x160", spec: one(custom("p", "shaft", { diameter_mm: 30, length_mm: 160, chamfer_mm: 1 })) },
      { slug: "spacer", label: "Spacer Ø40/Ø30x20", spec: one(custom("p", "spacer", { outer_diameter_mm: 40, inner_diameter_mm: 30, length_mm: 20 })) },
      { slug: "bracket", label: "L bracket, M6 holes", spec: one(custom("p", "bracket", { width_mm: 60, base_length_mm: 80, height_mm: 70, thickness_mm: 8, hole_size: "M6", holes_per_leg: 2, edge_distance_mm: 14 })) },
    ],
  },
  {
    category: "engine-parts", title: "Engine and turbomachinery parts",
    items: [
      { slug: "engine-block", label: "Inline-4 block", spec: one(custom("p", "engine_block", { cylinders: 4, bore_diameter_mm: 86, bore_spacing_mm: 96, deck_height_mm: 220, width_mm: 210 })) },
      { slug: "crankshaft", label: "Inline-4 crankshaft", spec: one(custom("p", "crankshaft", { cylinders: 4, cylinder_spacing_mm: 96, stroke_mm: 86, main_diameter_mm: 55, pin_diameter_mm: 48 })) },
      { slug: "cylinder-head", label: "DOHC cylinder head", spec: one(custom("p", "cylinder_head", { cylinders: 4, bore_diameter_mm: 86, bore_spacing_mm: 96, width_mm: 180 })) },
      { slug: "piston", label: "Piston Ø86", spec: one(custom("p", "piston", { diameter_mm: 86, height_mm: 70, pin_diameter_mm: 22 })) },
      { slug: "connecting-rod", label: "Connecting rod 145", spec: one(custom("p", "connecting_rod", { center_distance_mm: 145, big_end_diameter_mm: 52, small_end_diameter_mm: 24, thickness_mm: 22 })) },
      { slug: "camshaft", label: "Camshaft, 8 lobes", spec: one(custom("p", "camshaft", { diameter_mm: 26, length_mm: 420, lobe_count: 8 })) },
      { slug: "flywheel", label: "Flywheel with ring gear", spec: one(custom("p", "flywheel", { diameter_mm: 300 })) },
      { slug: "blade-disk", label: "Compressor blisk, 24 blades", spec: one(custom("p", "blade_disk", { hub_diameter_mm: 120, tip_diameter_mm: 300, blade_count: 24, axial_width_mm: 40 })) },
      { slug: "casing", label: "Revolved casing", spec: one(custom("p", "casing", { length_mm: 600, inlet_diameter_mm: 320, outlet_diameter_mm: 240 })) },
    ],
  },
];

const out = resolve(process.argv[2] || "/tmp/forgespec-gallery");
const port = Number(process.env.PORT || 8797);
rmSync(out, { recursive: true, force: true });
mkdirSync(out, { recursive: true });

const store = new Store(join(out, "sessions.db"));
const deps = { geo: new GeometryClient(process.env.FORGESPEC_GEOMETRY_URL || "http://127.0.0.1:8788"), ...loadModelRoles(out), store };
const manifest = [];
const only = process.env.GALLERY_ONLY?.split(",");
for (const cat of GALLERY) {
  if (only && !only.includes(cat.category)) continue;
  for (const item of cat.items) {
    const s = new DesignSession(deps, newState(`${cat.category}--${item.slug}`, item.label, "gallery"), newInternal());
    const a = await deps.geo.analyze(item.spec);
    s.applyAnalysis(a);
    const gaps = await s.buildNow("gallery seed");
    const failed = (s.state.build?.checks ?? []).filter((c) => c.status === "fail").map((c) => `${c.id}: ${c.message}`);
    const ok = !gaps.length && !s.state.error && !!s.state.build?.artifacts.glb;
    manifest.push({ category: cat.category, title: cat.title, slug: item.slug, tilt: item.tilt, cropPercent: item.cropPercent, label: item.label, sessionId: s.state.id, ok, failed,
      problems: [...gaps.map((g) => `gap ${g.partId}.${g.param}`), ...(s.state.error ? [s.state.error] : [])] });
    console.log(`${ok ? (failed.length ? "WARN" : "ok  ") : "FAIL"} ${cat.category}/${item.slug}${failed.length ? ` ${failed.join("; ")}` : ""}${ok ? "" : ` ${JSON.stringify(manifest.at(-1)!.problems)}`}`);
  }
}
writeFileSync(join(out, "manifest.json"), JSON.stringify(manifest, null, 2));

const { app } = createApp(deps);
serve({ fetch: app.fetch, port, hostname: "127.0.0.1" }, () => console.log(`gallery harness on :${port}, manifest ${join(out, "manifest.json")}`));
